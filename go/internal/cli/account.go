package cli

import (
	"bufio"
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"strings"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/api"
	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/config"
)

const (
	tokenPrefix = "cpt_"
	mostSecret  = 16_384 // as the API
)

// account is the token to use and where: the environment first, then what login kept.
func (a *App) account() (config.Account, error) {
	path, err := a.File()
	if err != nil {
		return config.Account{}, err
	}
	kept, err := config.Load(path)
	if err != nil {
		return kept, fmt.Errorf("cannot read %s: %w", path, err)
	}
	used := config.Account{API: a.Env("CLOUDPILOT_API_URL"), Token: a.Env("CLOUDPILOT_TOKEN")}
	if used.API == "" {
		used.API = kept.API
	}
	if used.API == "" {
		used.API = a.defaultAPI
	}
	if used.Token == "" && used.API == kept.API { // a token stays with its own address
		used.Token = kept.Token
	}
	return used, nil
}

// client is ready to call the API, or says how to sign in.
func (a *App) client() (*api.Client, error) { return a.clientFor(context.Background(), "") }

// clientFor is client for a change of one environment. In a job of GitHub Actions it needs no
// token: GitHub signs who the job is, and CloudPilot answers with a key for that environment.
func (a *App) clientFor(ctx context.Context, environment string) (*api.Client, error) {
	account, err := a.account()
	if err != nil {
		return nil, err
	}
	if account.API == "" {
		return nil, errors.New("where is CloudPilot? Use: cloudpilot login --api ADDRESS, or set CLOUDPILOT_API_URL")
	}
	if account.Token == "" && environment != "" {
		if account.Token, err = a.pipelineKey(ctx, account.API, environment); err != nil {
			return nil, err
		}
	}
	if account.Token == "" {
		return nil, errors.New("not signed in. Use: cloudpilot login, or set CLOUDPILOT_TOKEN")
	}
	client, err := api.New(account.API, account.Token, a.version)
	if err == nil {
		client.Pause = a.Pause
	}
	return client, err
}

func (a *App) login(ctx context.Context, args []string) error {
	account, err := a.account()
	if err != nil {
		return err
	}
	if _, err := a.arguments("login", args, 0, 0, func(flags *flag.FlagSet) {
		flags.StringVar(&account.API, "api", account.API, "address of CloudPilot's API")
	}); err != nil {
		return err
	}
	if account.API == "" {
		return misuse("Name the address of the API with --api.")
	}
	account.API = strings.TrimRight(account.API, "/")
	if a.Terminal {
		a.say("Create a token in CloudPilot under \"Members and access\", tab \"API tokens\".")
		fmt.Fprint(a.Err, "Token: ")
	}
	typed, err := a.secret(ctx)
	if err != nil {
		return err
	}
	account.Token = strings.TrimSpace(typed)
	if !strings.HasPrefix(account.Token, tokenPrefix) {
		return errors.New("that is not a CloudPilot token; they start with " + tokenPrefix)
	}
	client, err := api.New(account.API, account.Token, a.version)
	if err != nil {
		return err
	}
	client.Pause = a.Pause
	me, err := client.Me(ctx)
	if err != nil {
		return err
	}
	path, err := a.File()
	if err != nil {
		return err
	}
	if err := config.Save(path, account); err != nil {
		return err
	}
	a.say("Signed in as %s. The token is in %s, readable only by you.", clean(nameOf(me)), path)
	return nil
}

func (a *App) logout(_ context.Context, args []string) error {
	if _, err := a.arguments("logout", args, 0, 0, nil); err != nil {
		return err
	}
	path, err := a.File()
	if err != nil {
		return err
	}
	if err := config.Remove(path); err != nil {
		return err
	}
	a.say("Forgotten on this machine. The token itself works until you revoke it in CloudPilot.")
	return nil
}

func (a *App) whoami(ctx context.Context, args []string) error {
	if _, err := a.arguments("whoami", args, 0, 0, nil); err != nil {
		return err
	}
	client, err := a.client()
	if err != nil {
		return err
	}
	me, err := client.Me(ctx)
	if err != nil {
		return err
	}
	if a.asJSON {
		return a.printJSON(me)
	}
	fmt.Fprintln(a.Out, clean(nameOf(me)))
	return nil
}

func nameOf(user api.User) string { return text(user.Name, text(user.Email, user.ID)) }

// secret reads a line somebody types, without showing it, or everything that is piped in: a key
// has many lines. The arguments of a program are visible to every other program and stay in the
// shell's history, so secrets never come from there.
func (a *App) secret(ctx context.Context) (string, error) {
	if a.Terminal {
		if quiet("-echo") {
			defer func() {
				quiet("echo")
				a.say("")
			}()
		}
	}
	read := make(chan string, 1)
	go func() {
		var got string
		if a.Terminal {
			got, _ = bufio.NewReader(a.In).ReadString('\n')
		} else {
			all, _ := io.ReadAll(io.LimitReader(a.In, mostSecret+1))
			got = string(all)
		}
		read <- strings.TrimSuffix(strings.TrimSuffix(got, "\n"), "\r")
	}()
	select {
	case <-ctx.Done():
		return "", ctx.Err()
	case got := <-read:
		if got == "" {
			return "", errors.New("nothing came in")
		}
		if len(got) > mostSecret {
			return "", errors.New("that is too long for a secret")
		}
		return got, nil
	}
}

// quiet switches what the terminal shows of the typing. Windows has no stty: there it shows.
func quiet(mode string) bool {
	stty := exec.Command("stty", mode)
	stty.Stdin = os.Stdin
	return stty.Run() == nil
}
