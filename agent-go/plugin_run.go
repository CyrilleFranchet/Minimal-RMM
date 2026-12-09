package main

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"time"
)

const (
	pluginRunTimeout       = 10 * time.Minute
	pluginErrorDetailBytes = 4096
)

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
