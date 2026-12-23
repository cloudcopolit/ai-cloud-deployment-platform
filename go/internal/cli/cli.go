// Package cli is the cloudpilot command: what a person or a pipeline types, and what they see.
//
// Results go to standard output and everything else to standard error, so
// `URL=$(cloudpilot deploy shop/production)` holds an address and nothing more.
package cli

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"strings"
	"text/tabwriter"
	"time"
	"unicode"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/config"
	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/web"
)

// Exit codes a script can rely on.
const (
	done     = 0
	failed   = 1 // refused, or the deployment did not succeed
	misused  = 2 // the command itself is wrong
	timedOut = 3 // still running when the time was up
)

var errTimeUp = errors.New("it is still running; look again with: cloudpilot watch")

// misuse is a mistake in the command line.
type misuse string

func (m misuse) Error() string { return string(m) }

// App holds everything the commands touch outside themselves.
type App struct {
	In       io.Reader
	Out, Err io.Writer
	Env      func(string) string
	File     func() (string, error) // where the account is kept
	Terminal bool                   // a person sits in front of it
	Pause    func(context.Context, time.Duration) error

	version, defaultAPI string
	asJSON              bool
	appURL              *string
}

// New is the program as it runs on a real machine.
func New(version, defaultAPI string) *App {
	info, err := os.Stdin.Stat()
	return &App{
		In: os.Stdin, Out: os.Stdout, Err: os.Stderr,
		Env: os.Getenv, File: config.Path, Pause: web.Sleep,
		Terminal:   err == nil && info.Mode()&os.ModeCharDevice != 0,
		version:    version,
		defaultAPI: defaultAPI,
	}
}

type command struct {
	name, arguments, summary string
	run                      func(*App, context.Context, []string) error
}

func commands() []command {
	return []command{
		{"login", "", "Keep an API token on this machine", (*App).login},
		{"logout", "", "Forget it", (*App).logout},
		{"whoami", "", "Show whose token this is", (*App).whoami},
		{"projects", "", "List projects", (*App).projects},
		{"environments", "[PROJECT]", "List environments and what runs there", (*App).environments},
		{"deploy", "ENVIRONMENT", "Deploy the newest commit, or the one named with --commit", (*App).deploy},
		{"promote", "FROM TO", "Deploy what runs in one environment to another", (*App).promote},
		{"rollback", "ENVIRONMENT", "Go back to the release before, or to --to DEPLOYMENT", (*App).rollback},
		{"deployments", "ENVIRONMENT", "List the latest deployments", (*App).deployments},
		{"status", "DEPLOYMENT", "Show a deployment, its plan and its steps", (*App).status},
		{"watch", "DEPLOYMENT", "Follow a deployment until it ends", (*App).watch},
		{"approve", "DEPLOYMENT", "Approve a plan and start it", (*App).approve},
		{"cancel", "DEPLOYMENT", "Stop a deployment", (*App).cancel},
		{"logs", "ENVIRONMENT", "Show what the application wrote; with --follow also what comes", (*App).logs},
		{"variables", "ENVIRONMENT", "List variables; also: variables set, variables unset", (*App).variables},
	}
}

// Run returns the exit code.
func (a *App) Run(ctx context.Context, args []string) int {
	if len(args) == 0 {
		a.help(a.Err)
		return misused
	}
	switch args[0] {
	case "help", "-h", "--help":
		a.help(a.Out)
		return done
	case "version", "--version":
		fmt.Fprintln(a.Out, a.version)
		return done
	}
	for _, c := range commands() {
		if c.name == args[0] {
			return a.explain(c, c.run(a, ctx, args[1:]))
		}
	}
	fmt.Fprintf(a.Err, "cloudpilot has no command %q. See: cloudpilot help\n", clean(args[0]))
	return misused
}

func (a *App) explain(c command, err error) int {
	var wrong misuse
	switch {
	case err == nil:
		return done
	case errors.Is(err, flag.ErrHelp):
		return done
	case errors.As(err, &wrong):
		fmt.Fprintf(a.Err, "%s\nUsage: cloudpilot %s %s\n", wrong, c.name, c.arguments)
		return misused
	case errors.Is(err, context.Canceled):
		fmt.Fprintln(a.Err, "Stopped looking. What was started goes on.")
		return failed
	}
	fmt.Fprintln(a.Err, clean(err.Error()))
	if errors.Is(err, errTimeUp) {
		return timedOut
	}
	return failed
}

func (a *App) help(to io.Writer) {
	fmt.Fprint(to, "Deploy with CloudPilot from a terminal or a pipeline.\n\nCommands:\n")
	table := tabwriter.NewWriter(to, 0, 0, 2, ' ', 0)
	for _, c := range commands() {
		fmt.Fprintf(table, "  %s %s\t%s\n", c.name, c.arguments, c.summary)
	}
	_ = table.Flush()
	fmt.Fprint(to, `
An ENVIRONMENT is written project/environment, for example shop/production.
A DEPLOYMENT is its id, as "deployments" and "deploy" show it.

Every command takes --json for scripts, and --help.
In a job of GitHub Actions with "id-token: write", deploy, promote and rollback need no
token once an admin allowed the repository to deploy. In any other pipeline, set
CLOUDPILOT_TOKEN. Set CLOUDPILOT_API_URL if CloudPilot does not run at its usual address.

Exit codes: 0 done, 1 refused or failed, 2 wrong command, 3 still running after --timeout.
`)
}

// ───────────────────────── arguments ─────────────────────────

// arguments reads flags in any place, and as many words as the command takes.
func (a *App) arguments(name string, args []string, least, most int, define func(*flag.FlagSet)) ([]string, error) {
	flags := flag.NewFlagSet("cloudpilot "+name, flag.ContinueOnError)
	flags.SetOutput(a.Err)
	flags.BoolVar(&a.asJSON, "json", false, "answer in JSON")
	if define != nil {
		define(flags)
	}
	var words []string
	for {
		if err := flags.Parse(args); err != nil {
			if errors.Is(err, flag.ErrHelp) {
				return nil, err
			}
			return nil, misuse("That did not work.")
		}
		args = flags.Args()
		if len(args) == 0 {
			break
		}
		words, args = append(words, args[0]), args[1:]
	}
	if len(words) < least {
		return nil, misuse("Something is missing.")
	}
	if len(words) > most {
		return nil, misuse(fmt.Sprintf("%q is one word too many.", words[most]))
	}
	return words, nil
}

// ───────────────────────── output ─────────────────────────

// clean takes out control characters: names and commit messages are written by others, and a
// terminal obeys what it is sent.
func clean(text string) string {
	return strings.Map(func(r rune) rune {
		if r == '\n' || r == '\t' {
			return ' '
		}
		if unicode.IsControl(r) || unicode.Is(unicode.Bidi_Control, r) {
			return -1
		}
		return r
	}, text)
}

func (a *App) say(format string, values ...any) {
	fmt.Fprintf(a.Err, format+"\n", values...)
}

func (a *App) printJSON(value any) error {
	encoder := json.NewEncoder(a.Out)
	encoder.SetIndent("", "  ")
	return encoder.Encode(value)
}

// show prints rows, or the same things as JSON.
func (a *App) show(value any, header []string, rows [][]string) error {
	if a.asJSON {
		return a.printJSON(value)
	}
	if len(rows) == 0 {
		a.say("Nothing here yet.")
		return nil
	}
	table := tabwriter.NewWriter(a.Out, 0, 0, 2, ' ', 0)
	fmt.Fprintln(table, strings.Join(header, "\t"))
	for _, row := range rows {
		for i, cell := range row {
			row[i] = clean(cell)
		}
		fmt.Fprintln(table, strings.Join(row, "\t"))
	}
	return table.Flush()
}

func text(value *string, otherwise string) string {
	if value == nil || *value == "" {
		return otherwise
	}
	return *value
}

func short(sha string) string { return sha[:min(7, len(sha))] }
