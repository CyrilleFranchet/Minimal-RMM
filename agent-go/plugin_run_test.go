package main

import (
	"context"
	"errors"
	"strings"
	"testing"
)

func TestPluginRunErrorNormalizesContextFailures(t *testing.T) {
	plain := errors.New("child failed")
	if got := pluginRunError(context.Background(), plain); !errors.Is(got, plain) {
		t.Fatalf("plain error = %v", got)
	}

	canceled, cancel := context.WithCancel(context.Background())
	cancel()
	if got := pluginRunError(canceled, plain); !errors.Is(got, context.Canceled) {
		t.Fatalf("canceled error = %v", got)
	}

	deadline, cancel := context.WithTimeout(context.Background(), 0)
	defer cancel()
	if got := pluginRunError(deadline, plain); got == nil || got.Error() != "plugin timed out after 10m0s" {
		t.Fatalf("deadline error = %v", got)
	}
}

func TestPluginRunErrorWithOutputPreservesBoundedFallbackDiagnostics(t *testing.T) {
	plain := errors.New("process exited with code 2")
	got := pluginRunErrorWithOutput(context.Background(), plain, "  plugin export Run failed with code 1: broken input  \r\n")
	if got == nil || !errors.Is(got, plain) ||
		got.Error() != "process exited with code 2: plugin export Run failed with code 1: broken input" {
		t.Fatalf("diagnostic error = %v", got)
	}

	long := strings.Repeat("x", pluginErrorDetailBytes+1)
	got = pluginRunErrorWithOutput(context.Background(), plain, long)
	if got == nil || !strings.HasSuffix(got.Error(), strings.Repeat("x", pluginErrorDetailBytes)+"...") {
		t.Fatalf("bounded diagnostic error = %v", got)
	}

	deadline, cancel := context.WithTimeout(context.Background(), 0)
	defer cancel()
	got = pluginRunErrorWithOutput(deadline, plain, "must not leak")
	if got == nil || got.Error() != "plugin timed out after 10m0s" {
		t.Fatalf("deadline diagnostic error = %v", got)
	}
}
