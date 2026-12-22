// Command cloudpilot deploys with CloudPilot from a terminal or a pipeline.
package main

import (
	"context"
	"os"
	"os/signal"
	"syscall"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/cli"
)

// Set by the release build.
var (
	version    = "dev"
	defaultAPI = ""
)

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	app := cli.New(version, defaultAPI)
	code := app.Run(ctx, os.Args[1:])
	stop()
	os.Exit(code)
}
