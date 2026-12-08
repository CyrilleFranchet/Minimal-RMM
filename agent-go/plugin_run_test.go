package main

import (
	"context"
	"errors"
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
