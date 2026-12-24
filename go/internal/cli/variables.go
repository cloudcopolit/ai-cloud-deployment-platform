package cli

import (
	"context"
	"errors"
	"flag"
	"strings"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/api"
)

func (a *App) variables(ctx context.Context, args []string) error {
	if len(args) > 0 {
		switch args[0] {
		case "set":
			return a.setVariables(ctx, args[1:])
		case "unset":
			return a.unsetVariables(ctx, args[1:])
		}
	}
	words, err := a.arguments("variables", args, 1, 1, nil)
	if err != nil {
		return err
	}
	client, err := a.client()
	if err != nil {
		return err
	}
	place, err := environment(ctx, client, words[0])
	if err != nil {
		return err
	}
	found, err := client.Variables(ctx, place.ID)
	if err != nil {
		return err
	}
	return a.showVariables(found)
}

func (a *App) setVariables(ctx context.Context, args []string) error {
	var secret string
	words, err := a.arguments("variables set", args, 1, 200, func(flags *flag.FlagSet) {
		flags.StringVar(&secret, "secret", "", "name of a secret; its value is read from standard input")
	})
	if err != nil {
		return err
	}
	var values []api.NewVariable
	for _, word := range words[1:] {
		name, value, ok := strings.Cut(word, "=")
		if !ok {
			return misuse("Write NAME=value. For a secret use --secret NAME, so its value stays out of the shell's history.")
		}
		values = append(values, api.NewVariable{Name: name, Kind: "plain", Value: &value})
	}
	if secret != "" {
		if strings.Contains(secret, "=") {
			return misuse("Give only the name of the secret; its value is read from standard input.")
		}
		if a.Terminal {
			a.say("Value of %s (it is not shown):", clean(secret))
		}
		value, err := a.secret(ctx)
		if err != nil {
			return err
		}
		values = append(values, api.NewVariable{Name: secret, Kind: "secret", Value: &value})
	}
	if len(values) == 0 {
		return misuse("Name at least one variable.")
	}
	return a.changeVariables(ctx, words[0], values, nil)
}

func (a *App) unsetVariables(ctx context.Context, args []string) error {
	words, err := a.arguments("variables unset", args, 2, 200, nil)
	if err != nil {
		return err
	}
	return a.changeVariables(ctx, words[0], nil, words[1:])
}

func (a *App) changeVariables(ctx context.Context, reference string, set []api.NewVariable, remove []string) error {
	client, err := a.client()
	if err != nil {
		return err
	}
	place, err := environment(ctx, client, reference)
	if err != nil {
		return err
	}
	now, err := client.ChangeVariables(ctx, place.ID, set, remove)
	if err != nil {
		return err
	}
	return a.showVariables(now)
}

func (a *App) showVariables(found api.Variables) error {
	rows := make([][]string, 0, len(found.Variables))
	for _, v := range found.Variables {
		value := text(v.Value, "")
		if v.Kind == "secret" {
			value = "(secret)"
		}
		rows = append(rows, []string{v.Name, value})
	}
	err := a.show(found, []string{"NAME", "VALUE"}, rows)
	if len(found.Missing) > 0 {
		a.say("The code also reads: %s", clean(strings.Join(found.Missing, ", ")))
	}
	if found.Pending {
		a.say("What runs was started with older values. Deploy to use these.")
	}
	return errors.Join(err)
}
