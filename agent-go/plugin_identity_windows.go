//go:build windows

package main

import (
	"errors"
	"fmt"
	"os/exec"
	"runtime"
	"syscall"
	"unsafe"
)

// These seams exercise launch failures without changing account privileges.
var (
	pluginThreadToken  = openPluginThreadToken
	pluginPrimaryToken = duplicatePluginPrimaryToken
	pluginStart        = (*exec.Cmd).Start
	pluginRestoreToken = restorePluginThreadToken
)

// errPluginNeedsLogon signals that the plugin child cannot be started with
// CreateProcessAsUser (SeAssignPrimaryTokenPrivilege absent) but stored
// make_token credentials are available for a CreateProcessWithLogonW fallback.
// The credentials are captured atomically with the identity check to prevent
// a TOCTOU race where concurrent credential changes could cause the fallback
// to launch under a different identity than the one verified.
var errPluginNeedsLogon = errors.New("plugin child needs CreateProcessWithLogonW fallback")

// pluginNeedsLogonError carries the verified credentials alongside the sentinel
// so callers can pass them straight to runPluginWithLogonW without re-reading
// global state.
type pluginNeedsLogonError struct {
	creds winrmCredentials
}

func (e *pluginNeedsLogonError) Error() string { return errPluginNeedsLogon.Error() }
func (e *pluginNeedsLogonError) Is(target error) bool { return target == errPluginNeedsLogon }

// logonCredsFromError extracts the snapshotted credentials from a
// pluginNeedsLogonError. Returns zero-value and false for any other error.
func logonCredsFromError(err error) (winrmCredentials, bool) {
	var e *pluginNeedsLogonError
	if errors.As(err, &e) {
		return e.creds, true
	}
	return winrmCredentials{}, false
}

// tokenAuthLUID returns the authentication LUID from a token's TOKEN_STATISTICS.
// Two tokens belong to the same logon session when their LUIDs match.
func tokenAuthLUID(token syscall.Token) (uint64, error) {
	var buf [64]byte
	var size uint32
	if err := syscall.GetTokenInformation(token, 10, &buf[0], uint32(len(buf)), &size); err != nil {
		return 0, err
	}
	if size < 16 {
		return 0, errors.New("token statistics too short")
	}
	return *(*uint64)(unsafe.Pointer(&buf[8])), nil
}

// openPluginThreadToken captures the calling thread's actual identity. Only
// ERROR_NO_TOKEN permits a process-identity launch; access failures are errors.
func openPluginThreadToken() (syscall.Token, error) {
	var token syscall.Token
	ok, _, err := advapi32.NewProc("OpenThreadToken").Call(
		^uintptr(1), 0x0008|0x0002|0x0004, 1, uintptr(unsafe.Pointer(&token)))
	if ok == 0 {
		if errors.Is(err, syscall.Errno(1008)) {
			return 0, nil
		}
		return 0, err
	}
	return token, nil
}

// duplicatePluginPrimaryToken makes a separately owned primary token for
// CreateProcessAsUser, preserving the captured token's authentication session.
func duplicatePluginPrimaryToken(token syscall.Token) (syscall.Token, error) {
	var primary syscall.Token
	// TOKEN_ASSIGN_PRIMARY | TOKEN_DUPLICATE | TOKEN_QUERY.
	ok, _, err := advapi32.NewProc("DuplicateTokenEx").Call(
		uintptr(token), 0x0001|0x0002|0x0008, 0, 2, 1, uintptr(unsafe.Pointer(&primary)))
	if ok == 0 {
		return 0, err
	}
	return primary, nil
}

// restorePluginThreadToken restores the exact captured identity after launch.
func restorePluginThreadToken(token syscall.Token) error {
	if ok, _, err := procImpersonateLoggedOnUser.Call(uintptr(token)); ok == 0 {
		return err
	}
	return nil
}

// runPluginCommand releases launch-only token handles before waiting for a
// potentially persistent child. A failed launch never retries another identity.
func runPluginCommand(cmd *exec.Cmd) error {
	if err := startPluginCommand(cmd); err != nil {
		return err
	}
	return cmd.Wait()
}

// startPluginCommand pins capture, process creation, and caller restoration to
// one OS thread. The caller owns Wait after a successful return.
func startPluginCommand(cmd *exec.Cmd) error {
	if identityBoundaryFault.Load() {
		return errIdentityUnsafe
	}
	runtime.LockOSThread()
	unlock := true
	defer func() {
		if unlock {
			runtime.UnlockOSThread()
		}
	}()
	token, err := pluginThreadToken()
	if err != nil {
		return fmt.Errorf("capture plugin thread identity: %w", err)
	}
	// Do not retain a caller-supplied token or mutate shared process attributes.
	attributes := syscall.SysProcAttr{}
	if cmd.SysProcAttr != nil {
		attributes = *cmd.SysProcAttr
	}
	attributes.Token = 0
	cmd.SysProcAttr = &attributes
	if token != 0 {
		defer token.Close()
		// If the process lacks SeAssignPrimaryTokenPrivilege, the
		// DuplicateTokenEx→CreateProcessAsUser path will fail. When
		// make_token stored plaintext credentials, signal the caller to
		// fall back to CreateProcessWithLogonW instead of failing outright.
		// Verify the thread token belongs to the same logon session as the
		// stored make_token handle — a mismatched thread identity must not
		// be silently replaced by the stored credentials.
		if !commandTokenPrivilegeHeld() {
			// Hold the lock through the stored-token LUID read so a
			// concurrent token replacement cannot close the handle
			// between the copy and the GetTokenInformation call.
			// The thread token is owned by this goroutine (opened above,
			// deferred close below) and needs no lock protection.
			tokenMu.Lock()
			creds := spawnCredentials
			storedToken := activeToken
			var storedLUID uint64
			var sErr error
			if creds.user != "" && storedToken != 0 {
				storedLUID, sErr = tokenAuthLUID(storedToken)
			}
			tokenMu.Unlock()
			if creds.user != "" && storedToken != 0 {
				threadLUID, tErr := tokenAuthLUID(token)
				if tErr == nil && sErr == nil && threadLUID == storedLUID {
					return &pluginNeedsLogonError{creds: creds}
				}
				// LUID mismatch or unreadable: the thread identity does not
				// correspond to the stored credentials. Fall through to the
				// normal CreateProcessAsUser path, which will likely fail
				// with ERROR_PRIVILEGE_NOT_HELD — that is the correct outcome
				// when the caller's identity is unknown.
			}
		}
		primary, err := pluginPrimaryToken(token)
		if err != nil {
			return fmt.Errorf("prepare plugin child identity: %w", err)
		}
		defer primary.Close()
		cmd.SysProcAttr.Token = primary
	}
	startErr := pluginStart(cmd)
	if token != 0 {
		if err := pluginRestoreToken(token); err != nil {
			// Do not return an uncertain thread to the runtime pool, and do not
			// emit plugin lifecycle details through agent diagnostics.
			unlock = false
			identityBoundaryFault.Store(true)
			if startErr == nil {
				_ = cmd.Process.Kill()
				_ = cmd.Wait()
			}
			return errors.Join(errIdentityUnsafe, startErr, fmt.Errorf("restore plugin caller identity: %w", err))
		}
	}
	runtime.UnlockOSThread()
	unlock = false
	if startErr != nil {
		return fmt.Errorf("start plugin child: %w", startErr)
	}
	return nil
}
