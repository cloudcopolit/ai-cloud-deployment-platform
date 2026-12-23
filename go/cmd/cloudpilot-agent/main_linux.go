// Command cloudpilot-agent connects a customer's own server to CloudPilot.
package main

import (
	"context"
	"flag"
	"fmt"
	"io"
	"log/slog"
	"os"
	"os/signal"
	"strings"
	"syscall"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/agent"
	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/bridge"
)

// set by the release build: which version this is, and the key the next one has to be signed with
var version, releaseKey = "dev", ""

const help = `cloudpilot-agent connects this server to CloudPilot. It calls CloudPilot; nothing connects to it.

  status                    what runs here, and when databases were saved
  backup ENVIRONMENT        save the database now
  restore ENVIRONMENT FILE  put a backup back (what is there now is saved first)
  update                    put the newest agent in place; applications go on running
  uninstall                 take the agent away; applications go on running
  join --api ADDRESS        connect, with the one-time key on standard input
  run                       what the service starts
  version
`

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	err := run(ctx, os.Args[1:])
	stop()
	if err != nil {
		fmt.Fprintln(os.Stderr, "cloudpilot-agent:", err)
		os.Exit(1)
	}
}

func run(ctx context.Context, args []string) error {
	if len(args) == 0 || args[0] == "help" || args[0] == "--help" {
		fmt.Print(help)
		return nil
	}
	if args[0] == "version" {
		fmt.Println(version)
		return nil
	}
	if args[0] == "bridge" && len(args) == 1 { // in a container of its own, with one folder
		return bridge.Run(ctx, "/bridge", slog.New(slog.NewTextHandler(os.Stderr, nil)))
	}
	if os.Geteuid() != 0 {
		return fmt.Errorf("run this as root")
	}
	host := agent.NewHost()
	switch command, rest := args[0], args[1:]; {
	case command == "join":
		return join(ctx, host, rest)
	case command == "run" && len(rest) == 0:
		id, err := host.Identity()
		if err != nil {
			return err
		}
		a := agent.New(host, id, version, slog.New(slog.NewTextHandler(os.Stderr, nil)))
		go a.Watch(ctx)
		return a.Run(ctx)
	case command == "status" && len(rest) == 0:
		return host.Status(ctx, os.Stdout)
	case command == "update" && len(rest) == 0:
		return host.Update(ctx, releaseKey, version, os.Stdout)
	case command == "uninstall" && len(rest) == 0:
		return host.Uninstall(ctx, os.Stdout)
	case command == "backup" && len(rest) == 1:
		return host.Backup(ctx, rest[0], os.Stdout)
	case command == "restore" && len(rest) == 2:
		return host.Restore(ctx, rest[0], rest[1], os.Stdout)
	}
	fmt.Fprint(os.Stderr, help)
	return fmt.Errorf("that is not a command")
}

func join(ctx context.Context, host *agent.Host, args []string) error {
	flags := flag.NewFlagSet("join", flag.ContinueOnError)
	api := flags.String("api", "", "address of CloudPilot's API")
	if err := flags.Parse(args); err != nil {
		return err
	}
	token, err := io.ReadAll(io.LimitReader(os.Stdin, 200))
	if err != nil {
		return err
	}
	return host.Join(ctx, *api, strings.TrimSpace(string(token)), version, os.Stdout)
}
