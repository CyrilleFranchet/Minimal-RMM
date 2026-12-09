package main

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"time"
)

const (
	// One-shot plugins get a bounded preparation phase before the child
	// execution deadline starts. Large DLL downloads must not consume the
	// plugin's own runtime budget before Run is even invoked.
	pluginPreparationTimeout = 2 * time.Minute
	pluginRunTimeout         = 10 * time.Minute
	pluginErrorDetailBytes   = 4096
)

func newPluginPreparationContext(parent context.Context) (context.Context, context.CancelFunc) {
	return context.WithTimeout(parent, pluginPreparationTimeout)
}

func newPluginRunContext(parent context.Context) (context.Context, context.CancelFunc) {
	return context.WithTimeout(parent, pluginRunTimeout)
}

// pluginPreparationError keeps one-shot preparation failures distinct from
// child execution timeouts. Persistent plugins continue to use caller-owned
// contexts directly.
func pluginPreparationError(ctx context.Context, err error) error {
	if err == nil {
		return nil
	}
	if errors.Is(ctx.Err(), context.DeadlineExceeded) {
		return fmt.Errorf("plugin preparation timed out after %s", pluginPreparationTimeout)
	}
	if ctx.Err() != nil {
		return ctx.Err()
	}
	return err
}

// pluginRunError keeps one-shot plugin timeout reporting consistent across
// normal child launches and CreateProcessWithLogonW fallbacks.
func pluginRunError(ctx context.Context, err error) error {
	if err == nil {
		return nil
	}
	if errors.Is(ctx.Err(), context.DeadlineExceeded) {
		return fmt.Errorf("plugin timed out after %s", pluginRunTimeout)
	}
	if ctx.Err() != nil {
		return ctx.Err()
	}
	return err
}

// pluginRunErrorWithOutput preserves bounded child diagnostics from the
// CreateProcessWithLogonW fallback while keeping timeout errors stable.
func pluginRunErrorWithOutput(ctx context.Context, err error, output string) error {
	normalized := pluginRunError(ctx, err)
	if normalized == nil || ctx.Err() != nil {
		return normalized
	}
	detail := strings.TrimSpace(output)
	if detail == "" {
		return normalized
	}
	if len(detail) > pluginErrorDetailBytes {
		detail = detail[:pluginErrorDetailBytes] + "..."
	}
	return fmt.Errorf("%w: %s", normalized, detail)
}
