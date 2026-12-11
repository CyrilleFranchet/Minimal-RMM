package main

import (
	"errors"
	"net/http"
	"strings"
	"testing"
)

// loadPluginPE runs one-shot plugins in a sacrificial child from every
// hosting mode: an on-disk session keeps the copy-of-self child loader,
// while a memory-hosted session passes the hosting guard and reaches the
// PowerShell child loader. On the host, both paths end at the platform
// stub, which pins the decision without executing anything.
func TestLoadPluginPEChoosesTheChildHost(t *testing.T) {
	cfg := &config{BaseURL: "http://127.0.0.1:1", BeaconSecret: "s", SessionID: "go-test"}
	_, err := loadPluginPE(&http.Client{}, cfg, "/tools/plugins/test.dll", "Run", "")
	if err == nil {
		t.Skip("only the platform boundary ends the host run")
	}
	if errors.Is(err, errMemoryHosted) {
		t.Fatal("an on-disk session must never hit the memory-hosted guard")
	}
	if want := "PE plugins require the Windows agent build"; err.Error() != want {
		t.Fatalf("unexpected disk-path error: %v", err)
	}

	t.Setenv(memoryHostedEnv, "1")
	_, err = loadPluginPE(&http.Client{}, cfg, "/tools/plugins/test.dll", "Run", "")
	if err == nil || errors.Is(err, errMemoryHosted) {
		t.Fatalf("the memory-hosted path must exist without the hosting guard: %v", err)
	}
	if want := "PE plugins require the Windows agent build"; err.Error() != want {
		t.Fatalf("unexpected memory-path error: %v", err)
	}
}

// The PowerShell host child implements the standard plugin child contract
// with zero disk writes: the framing helpers and the Add-Type mapper mirror
// the copy-of-self child byte for byte, and the embedded export name cannot
// escape its single-quoted literal.
func TestPowerShellHostScriptMapsPluginBytesWithoutFiles(t *testing.T) {
	script := pluginPowershellHostScript("Run")
	for _, want := range []string{
		"$exportName = 'Run'",
		"Add-Type -TypeDefinition @'",
		"VirtualAlloc",
		"LoadLibraryA",
		"GetProcAddress",
		"DLL_PROCESS_ATTACH",
		"plugin PE must be PE32+ amd64",
		"forwarded plugin exports are unsupported",
		"unchecked((long)K(b, e + 24 + 24))",
		"invalid plugin frame sizes",
		"ReadUInt32",
		"[Console]::Out.Write([P]::Invoke($exportName, 16777216))",
	} {
		if !strings.Contains(script, want) {
			t.Fatalf("PowerShell host script missing %q", want)
		}
	}
	// No loading from any path: the plugin bytes come from the stdin frame.
	if strings.Contains(script, "LoadLibrary($") || strings.Contains(script, "LoadLibrary(\"") {
		t.Fatal("the host must map the streamed bytes, not load a file path")
	}
	// Quote doubling keeps the export literal closed.
	hostile := pluginPowershellHostScript("Run'; Remove-Item C:\\ -Recurse; #")
	if !strings.Contains(hostile, "$exportName = 'Run''; Remove-Item C:\\ -Recurse; #'") {
		t.Fatalf("single quotes must be doubled to keep the export literal: %s", hostile)
	}
	for _, forbidden := range []string{"stageWindowsPlugin", "plugin.dll", "WriteAllBytes", "[System.IO.File]"} {
		if strings.Contains(script, forbidden) {
			t.Fatalf("the host script must not touch the filesystem: found %q", forbidden)
		}
	}
	if strings.Contains(script, "g.ToInt64() - (long)U(b, e + 24 + 24)") {
		t.Fatal("the PE32+ mapper must not truncate the 64-bit image base before applying relocations")
	}
}

// ---------------------------------------------------------------------------
// Tests for the library-host script generator (pluginPowershellLibraryHostScript)
// and the in-memory routing changes that enable document-embeddings-autonomous
// and channel plugins (socks, tun) to run from memory-hosted sessions.
// ---------------------------------------------------------------------------

// The library-host PowerShell script loads a staged DLL through the Windows
// loader instead of mapping PE bytes in memory. It must contain the
// LoadLibraryExW / GetProcAddress path and must NOT contain any manual-mapper
// machinery (VirtualAlloc for image mapping, relocation patching, import
// resolution).
func TestPowerShellLibraryHostScriptLoadsViaNativeLoader(t *testing.T) {
	script := pluginPowershellLibraryHostScript("Run", `C:\staging\plugin.dll`)
	required := []string{
		"$exportName = 'Run'",
		`$dllPath = 'C:\staging\plugin.dll'`,
		"Add-Type -TypeDefinition @'",
		"LoadLibraryExW",
		"LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR",
		"LOAD_LIBRARY_SEARCH_SYSTEM32",
		"GetProcAddress",
		"PLib",
		"Console.In.ReadToEnd()",
		"Marshal.StringToHGlobalAnsi",
		"Marshal.PtrToStringAnsi",
		"[PLib]::Invoke($dllPath, $exportName, 16777216)",
		"exit 0",
		"exit 1",
	}
	for _, want := range required {
		if !strings.Contains(script, want) {
			t.Fatalf("library host script missing %q", want)
		}
	}
}

// The library-host script must not contain manual-mapper primitives: image
// VirtualAlloc, relocation patching, DLL_PROCESS_ATTACH, section copying, or
// the stdin binary frame reader — the DLL is already on disk and the Windows
// loader handles all of that.
func TestPowerShellLibraryHostScriptExcludesManualMapper(t *testing.T) {
	script := pluginPowershellLibraryHostScript("Run", `C:\staging\plugin.dll`)
	forbidden := []string{
		"VirtualAlloc",
		"DLL_PROCESS_ATTACH",
		"ReadUInt32",
		"ReadBytes",
		"relocation",
		"forwarded plugin exports",
		"class P {", // must use PLib, not the manual-mapper class
		"class P\n",
	}
	for _, bad := range forbidden {
		if strings.Contains(script, bad) {
			t.Fatalf("library host script must not contain manual-mapper code: found %q", bad)
		}
	}
}

// The library-host script reads plugin input from stdin as plain text
// (Console.In.ReadToEnd), not the length-prefixed binary frame that the
// manual mapper uses (BinaryReader + ReadUInt32).
func TestPowerShellLibraryHostScriptUsesPlainTextInput(t *testing.T) {
	script := pluginPowershellLibraryHostScript("Run", `C:\staging\plugin.dll`)
	if !strings.Contains(script, "Console.In.ReadToEnd()") {
		t.Fatal("library host must read plain-text input from stdin")
	}
	if strings.Contains(script, "BinaryReader") {
		t.Fatal("library host must not use BinaryReader (that is the framed manual-mapper path)")
	}
	if strings.Contains(script, "OpenStandardInput") {
		t.Fatal("library host must not use OpenStandardInput (that is the framed path)")
	}
}

// Both the export name and the DLL path are injected into single-quoted
// PowerShell literals. A hostile value with embedded single quotes must be
// doubled to prevent injection, and the quote-closing pattern must hold.
func TestPowerShellLibraryHostScriptQuoteEscaping(t *testing.T) {
	hostileExport := "Run'; Remove-Item C:\\ -Recurse; #"
	hostilePath := `C:\staging'; Remove-Item C:\ -Recurse; $x='`
	script := pluginPowershellLibraryHostScript(hostileExport, hostilePath)

	// Export name: single quotes doubled
	if !strings.Contains(script, "$exportName = 'Run''; Remove-Item C:\\ -Recurse; #'") {
		t.Fatalf("export name injection not prevented:\n%s", script)
	}
	// DLL path: single quotes doubled
	if !strings.Contains(script, "$dllPath = 'C:\\staging''; Remove-Item C:\\ -Recurse; $x='''") {
		t.Fatalf("DLL path injection not prevented:\n%s", script)
	}
}

// The manual-mapper (pluginPowershellHostScript) and library-host
// (pluginPowershellLibraryHostScript) scripts must use distinct C# class
// names (P vs PLib) so they cannot collide if both paths are compiled in the
// same PowerShell session for different plugins.
func TestPowerShellHostScriptsUseDistinctClassNames(t *testing.T) {
	manual := pluginPowershellHostScript("Run")
	library := pluginPowershellLibraryHostScript("Run", `C:\staging\test.dll`)
	if !strings.Contains(manual, "class P {") {
		t.Fatal("manual mapper script must use class P")
	}
	if !strings.Contains(library, "class PLib {") {
		t.Fatal("library host script must use class PLib")
	}
	// Cross-check: neither script uses the other's class name in its Invoke call.
	if strings.Contains(manual, "[PLib]::Invoke") {
		t.Fatal("manual mapper must not invoke PLib")
	}
	if strings.Contains(library, "[P]::Invoke(") {
		t.Fatal("library host must not invoke P")
	}
}

// In a memory-hosted session, loadPluginPE must delegate to the PowerShell
// host path — it must never return errMemoryHosted. On a non-Windows host,
// both on-disk and in-memory paths reach the platform stub, which is the
// correct termination point.
func TestLoadPluginPEInMemoryDelegatesToPowershellHost(t *testing.T) {
	cfg := &config{BaseURL: "http://127.0.0.1:1", BeaconSecret: "s", SessionID: "mem-test"}

	// On-disk: must not hit the memory guard.
	_, err := loadPluginPE(&http.Client{}, cfg, "/tools/plugins/test.dll", "Run", "")
	if err == nil {
		t.Skip("only the platform boundary ends the host run")
	}
	if errors.Is(err, errMemoryHosted) {
		t.Fatal("on-disk session must never hit errMemoryHosted")
	}

	// In-memory: must also not hit the memory guard.
	t.Setenv(memoryHostedEnv, "1")
	_, err = loadPluginPE(&http.Client{}, cfg, "/tools/plugins/test.dll", "Run", "")
	if err == nil {
		t.Fatal("expected an error from the platform stub, not success")
	}
	if errors.Is(err, errMemoryHosted) {
		t.Fatal("memory-hosted one-shot plugins must delegate to the PowerShell host, not return errMemoryHosted")
	}
}

// The library-host script must use the LoadLibraryExW flags that restrict
// the DLL search order to the DLL's own directory and System32. This
// prevents search-order hijacking where an attacker plants a dependency DLL
// adjacent to the staged file.
func TestPowerShellLibraryHostScriptSearchFlags(t *testing.T) {
	script := pluginPowershellLibraryHostScript("Run", `C:\staging\plugin.dll`)
	if !strings.Contains(script, "LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR = 0x100") {
		t.Fatal("script must define LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR = 0x100")
	}
	if !strings.Contains(script, "LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x800") {
		t.Fatal("script must define LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x800")
	}
	if !strings.Contains(script, "LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32") {
		t.Fatal("script must combine both search flags in the LoadLibraryExW call")
	}
}

// The library-host script must report the Win32 error code on both
// LoadLibraryExW and GetProcAddress failures — silent zeroes make
// operational debugging impossible.
func TestPowerShellLibraryHostScriptReportsWin32Errors(t *testing.T) {
	script := pluginPowershellLibraryHostScript("Run", `C:\staging\plugin.dll`)
	// SetLastError = true on the DllImport declarations
	if count := strings.Count(script, "SetLastError = true"); count < 2 {
		t.Fatalf("both P/Invoke declarations must set SetLastError = true, found %d", count)
	}
	// GetLastWin32Error in the error messages
	if count := strings.Count(script, "GetLastWin32Error()"); count < 2 {
		t.Fatalf("both failure branches must report GetLastWin32Error, found %d", count)
	}
}

// Verify that the manual mapper script (the existing one) has NOT been
// broken by the changes — it must still contain its core manual-mapping
// markers and must NOT contain any library-host machinery.
func TestPowerShellManualMapperScriptUnchanged(t *testing.T) {
	script := pluginPowershellHostScript("Run")
	required := []string{
		"VirtualAlloc",
		"DLL_PROCESS_ATTACH",
		"ReadUInt32",
		"class P {",
		"[P]::Invoke($exportName, 16777216)",
		"forwarded plugin exports are unsupported",
		"plugin PE must be PE32+ amd64",
	}
	for _, want := range required {
		if !strings.Contains(script, want) {
			t.Fatalf("manual mapper script lost required content: %q", want)
		}
	}
	// Must not contain library-host markers.
	if strings.Contains(script, "LoadLibraryExW") {
		t.Fatal("manual mapper must not use LoadLibraryExW")
	}
	if strings.Contains(script, "PLib") {
		t.Fatal("manual mapper must not reference PLib class")
	}
	if strings.Contains(script, "Console.In.ReadToEnd") {
		t.Fatal("manual mapper must not use ReadToEnd (it uses the binary frame)")
	}
}
