package cli

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"slices"
	"time"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/api"
)

const (
	serverPause = time.Second     // between two looks whether a server has answered
	followPause = 3 * time.Second // between two looks for new lines
)

func (a *App) logs(ctx context.Context, args []string) error {
	var wanted api.LogsRequest
	var since time.Duration
	var follow bool
	words, err := a.arguments("logs", args, 1, 1, func(flags *flag.FlagSet) {
		flags.StringVar(&wanted.Service, "service", "", "only this service")
		flags.StringVar(&wanted.Search, "search", "", "only lines that contain this text")
		flags.DurationVar(&since, "since", time.Hour, "how far back, for example 15m or 24h")
		flags.IntVar(&wanted.Limit, "limit", 200, "how many lines, 500 at most")
		flags.BoolVar(&follow, "follow", false, "go on with new lines until you stop it")
	})
	if err != nil {
		return err
	}
	if since <= 0 {
		return misuse("--since has to be a time like 15m or 24h")
	}
	client, err := a.client()
	if err != nil {
		return err
	}
	place, err := environment(ctx, client, words[0])
	if err != nil {
		return err
	}
	from := time.Now().Add(-since)
	wanted.Since = &from
	var shown []api.LogLine // with the time of the last line: the next look starts at that time
	for first := true; ; first = false {
		found, err := a.readLogs(ctx, client, place.ID, wanted)
		if err != nil {
			if follow && errors.Is(err, context.Canceled) {
				return nil // that is how following ends
			}
			return err
		}
		if found.More && first {
			a.say("There are more lines; these are the newest. Narrow it with --since, --service or --search.")
		}
		fresh := slices.DeleteFunc(slices.Clone(found.Lines), func(line api.LogLine) bool { return slices.Contains(shown, line) })
		if err := a.printLines(fresh); err != nil {
			return err
		}
		if !follow {
			if len(fresh) == 0 && !a.asJSON {
				a.say("Nothing was written in this time.")
			}
			return nil
		}
		if len(found.Lines) > 0 {
			last := found.Lines[len(found.Lines)-1].At
			wanted.Since = &last
			shown = slices.DeleteFunc(found.Lines, func(line api.LogLine) bool { return line.At.Before(last) })
		}
		if err := a.Pause(ctx, followPause); err != nil {
			return nil
		}
	}
}

func (a *App) readLogs(ctx context.Context, client *api.Client, environment string, wanted api.LogsRequest) (*api.Logs, error) {
	found, err := client.Logs(ctx, environment, wanted)
	for err == nil && found.State == "WAITING" && found.ID != nil {
		if err = a.Pause(ctx, serverPause); err == nil {
			found, err = client.Collect(ctx, *found.ID)
		}
	}
	if err != nil {
		return nil, err
	}
	if found.Logs == nil {
		return nil, errors.New(text(found.Message, "There was no answer."))
	}
	return found.Logs, nil
}

// printLines writes one line for a line, as text or as JSON, so that other programs can read them.
func (a *App) printLines(lines []api.LogLine) error {
	for _, line := range lines {
		if a.asJSON {
			if err := json.NewEncoder(a.Out).Encode(line); err != nil {
				return err
			}
			continue
		}
		_, err := fmt.Fprintf(a.Out, "%s %s %s\n", line.At.Local().Format("2006-01-02 15:04:05"), clean(line.Service), clean(line.Text))
		if err != nil {
			return err
		}
	}
	return nil
}
