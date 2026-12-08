package main

import (
	"context"
	"errors"
	"fmt"
	"time"
)

const pluginRunTimeout = 10 * time.Minute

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
