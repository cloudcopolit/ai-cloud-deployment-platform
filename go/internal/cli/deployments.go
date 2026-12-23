package cli

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"strings"
	"time"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/api"
)

const shownDeployments = 15

// waiting is how a command behaves after it started something.
type waiting struct {
	not     bool
	approve bool
	timeout time.Duration
}

func (w *waiting) define(flags *flag.FlagSet) {
	flags.BoolVar(&w.not, "no-wait", false, "start it and return at once")
	flags.BoolVar(&w.approve, "approve", false, "approve the plan without asking anybody (the token needs the scope \"approve\")")
	flags.DurationVar(&w.timeout, "timeout", time.Hour, "how long to follow it")
}

func (a *App) deploy(ctx context.Context, args []string) error {
	var commit string
	var wait waiting
	words, err := a.arguments("deploy", args, 1, 1, func(flags *flag.FlagSet) {
		flags.StringVar(&commit, "commit", "", "full SHA of a commit on the environment's branch")
		wait.define(flags)
	})
	if err != nil {
		return err
	}
	client, err := a.clientFor(ctx, words[0])
	if err != nil {
		return err
	}
	place, err := environment(ctx, client, words[0])
	if err != nil {
		return err
	}
	delivery, err := client.Deliver(ctx, place.ID, strings.ToLower(commit))
	if err != nil {
		return err
	}
	a.say("Commit %s of %s goes to %s: %s", short(delivery.CommitSHA), clean(delivery.Branch), clean(place.Name), clean(delivery.CommitMessage))
	if wait.not {
		if a.asJSON {
			return a.printJSON(delivery)
		}
		return nil
	}
	return a.within(ctx, wait.timeout, func(ctx context.Context) error {
		return a.followDelivery(ctx, client, delivery, wait.approve)
	})
}

func (a *App) promote(ctx context.Context, args []string) error {
	var wait waiting
	words, err := a.arguments("promote", args, 2, 2, wait.define)
	if err != nil {
		return err
	}
	client, err := a.clientFor(ctx, words[1])
	if err != nil {
		return err
	}
	from, err := environment(ctx, client, words[0])
	if err != nil {
		return err
	}
	to, err := environment(ctx, client, words[1])
	if err != nil {
		return err
	}
	if from.LiveDeploymentID == nil {
		return fmt.Errorf("nothing runs in %s", from.Name)
	}
	deployment, err := client.Promote(ctx, *from.LiveDeploymentID, to.ID)
	if err != nil {
		return err
	}
	return a.started(ctx, client, deployment, wait)
}

func (a *App) rollback(ctx context.Context, args []string) error {
	var wait waiting
	var target string
	words, err := a.arguments("rollback", args, 1, 1, func(flags *flag.FlagSet) {
		flags.StringVar(&target, "to", "", "id of the deployment to go back to")
		wait.define(flags)
	})
	if err != nil {
		return err
	}
	client, err := a.clientFor(ctx, words[0])
	if err != nil {
		return err
	}
	place, err := environment(ctx, client, words[0])
	if err != nil {
		return err
	}
	deployment, err := client.RollBack(ctx, place.ID, target)
	if err != nil {
		return err
	}
	return a.started(ctx, client, deployment, wait)
}

func (a *App) started(ctx context.Context, client *api.Client, d api.Deployment, wait waiting) error {
	a.say("Commit %s goes to %s.", short(d.CommitSHA), clean(d.Environment.Name))
	a.point(ctx, client, d)
	if wait.not {
		return a.result(d)
	}
	return a.within(ctx, wait.timeout, func(ctx context.Context) error {
		return a.follow(ctx, client, d.ID, wait.approve)
	})
}

func (a *App) deployments(ctx context.Context, args []string) error {
	words, err := a.arguments("deployments", args, 1, 1, nil)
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
	all, err := client.Deployments(ctx, place.ProjectID)
	if err != nil {
		return err
	}
	here, rows := []api.Deployment{}, [][]string{}
	for _, d := range all {
		if d.Environment.ID != place.ID || len(here) == shownDeployments {
			continue
		}
		here = append(here, d)
		rows = append(rows, []string{
			d.ID, d.CreatedAt.Local().Format("2006-01-02 15:04"), d.Kind, short(d.CommitSHA), label(d.Status),
		})
	}
	return a.show(here, []string{"DEPLOYMENT", "STARTED", "KIND", "COMMIT", "STATUS"}, rows)
}

// one reads the deployment a command names.
func (a *App) one(ctx context.Context, name string, args []string, define func(*flag.FlagSet)) (*api.Client, api.Deployment, error) {
	var none api.Deployment
	words, err := a.arguments(name, args, 1, 1, define)
	if err != nil {
		return nil, none, err
	}
	if !isID.MatchString(words[0]) {
		return nil, none, misuse("A deployment is named by its id. See: cloudpilot deployments ENVIRONMENT")
	}
	client, err := a.client()
	if err != nil {
		return nil, none, err
	}
	deployment, err := client.Deployment(ctx, words[0])
	return client, deployment, err
}

func (a *App) status(ctx context.Context, args []string) error {
	client, d, err := a.one(ctx, "status", args, nil)
	if err != nil {
		return err
	}
	if a.asJSON {
		return a.printJSON(d)
	}
	fmt.Fprintf(a.Out, "%s: commit %s in %s, %s\n", d.ID, short(d.CommitSHA), clean(d.Environment.Name), label(d.Status))
	for _, step := range d.Steps {
		if line := stepLine(step); line != "" {
			fmt.Fprintln(a.Out, "  "+line)
		}
	}
	if d.Status == "AWAITING_APPROVAL" {
		a.plan(d)
	}
	if d.URL != nil {
		fmt.Fprintln(a.Out, clean(*d.URL))
	}
	a.point(ctx, client, d)
	return nil
}

func (a *App) watch(ctx context.Context, args []string) error {
	var wait waiting
	client, d, err := a.one(ctx, "watch", args, func(flags *flag.FlagSet) {
		flags.DurationVar(&wait.timeout, "timeout", time.Hour, "how long to follow it")
	})
	if err != nil {
		return err
	}
	return a.within(ctx, wait.timeout, func(ctx context.Context) error {
		return a.follow(ctx, client, d.ID, false)
	})
}

func (a *App) approve(ctx context.Context, args []string) error {
	var sure bool
	var wait waiting
	client, d, err := a.one(ctx, "approve", args, func(flags *flag.FlagSet) {
		flags.BoolVar(&sure, "yes", false, "do not ask")
		flags.BoolVar(&wait.not, "no-wait", false, "start it and return at once")
		flags.DurationVar(&wait.timeout, "timeout", time.Hour, "how long to follow it")
	})
	if err != nil {
		return err
	}
	if d.Status != "AWAITING_APPROVAL" || d.PlanHash == nil {
		return fmt.Errorf("no plan waits here; the deployment is %q", label(d.Status))
	}
	a.plan(d)
	if !sure {
		if !a.Terminal {
			return misuse("Nobody can answer here. Use --yes to approve without a question.")
		}
		fmt.Fprintf(a.Err, "Let this plan change %s? Type yes: ", clean(d.Environment.Name))
		var answer string
		if _, err := fmt.Fscanln(a.In, &answer); err != nil || answer != "yes" {
			return errors.New("not approved; nothing changed")
		}
	}
	if err := a.run(ctx, client, d); err != nil {
		return err
	}
	if wait.not {
		return a.result(d)
	}
	return a.within(ctx, wait.timeout, func(ctx context.Context) error {
		return a.follow(ctx, client, d.ID, false)
	})
}

func (a *App) cancel(ctx context.Context, args []string) error {
	client, d, err := a.one(ctx, "cancel", args, nil)
	if err != nil {
		return err
	}
	if err := client.Cancel(ctx, d.ID); err != nil {
		return err
	}
	a.say("It stops.")
	return nil
}

// run approves the plan that was shown, if nobody has yet, and starts it.
func (a *App) run(ctx context.Context, client *api.Client, d api.Deployment) error {
	if !d.Approved() {
		if err := client.Approve(ctx, d.ID, *d.PlanHash); err != nil {
			return err
		}
	}
	return client.Apply(ctx, d.ID)
}

func (a *App) result(d api.Deployment) error {
	if a.asJSON {
		return a.printJSON(d)
	}
	if d.URL != nil && d.Status == "SUCCESS" {
		fmt.Fprintln(a.Out, clean(*d.URL))
	}
	return nil
}
