package cli

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"time"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/api"
)

const (
	soon  = 2 * time.Second // while things move
	later = 10 * time.Second
)

// The same words as on CloudPilot's pages.
var steps = map[string]string{
	"SOURCE":       "Fetch the source",
	"BUILD":        "Build the application",
	"PLAN":         "Plan the changes",
	"POLICY_CHECK": "Check the rules and the price",
	"APPROVAL":     "Approval of this exact plan",
	"APPLY":        "Change the infrastructure",
	"RELEASE":      "Run the release command",
	"ROLLOUT":      "Replace the running version",
	"HEALTH_CHECK": "Open the application",
	"DESTROY":      "Destroy",
	"VERIFY_CLEAN": "Prove that nothing is left",
}

// label turns AWAITING_APPROVAL into "awaiting approval".
func label(status string) string { return strings.ToLower(strings.ReplaceAll(status, "_", " ")) }

func stepLine(step api.Step) string {
	title, known := steps[step.Type]
	if !known {
		title = label(step.Type)
	}
	took := ""
	if step.StartedAt != nil && step.CompletedAt != nil {
		if d := step.CompletedAt.Sub(*step.StartedAt).Round(time.Second); d > 0 {
			took = " (" + d.String() + ")"
		}
	}
	switch step.Status {
	case "SUCCESS":
		return "done     " + title + took
	case "RUNNING":
		return "running  " + title
	case "FAILED":
		return "failed   " + title + took + ": " + clean(text(step.ErrorMessage, "no reason given"))
	default: // not started, skipped, waiting for a person
		return ""
	}
}

// within gives a command some time, and tells its end from a person's Ctrl-C.
func (a *App) within(ctx context.Context, limit time.Duration, work func(context.Context) error) error {
	timed, stop := context.WithTimeoutCause(ctx, limit, errTimeUp)
	defer stop()
	err := work(timed)
	if err != nil && ctx.Err() == nil && errors.Is(context.Cause(timed), errTimeUp) {
		return errTimeUp
	}
	return err
}

// followDelivery shows a commit's way to its deployment, and that deployment.
func (a *App) followDelivery(ctx context.Context, client *api.Client, d api.Delivery, approve bool) error {
	said := ""
	followed := false
	for {
		if line := deliveryLine(d); line != said && line != "" {
			said = line
			a.say("%s", line)
		}
		if d.Terminal {
			break
		}
		if d.DeploymentID != nil && !followed {
			followed = true
			deployment, err := client.Deployment(ctx, *d.DeploymentID)
			if err != nil {
				return err
			}
			a.point(ctx, client, deployment)
			// its end is told below: the delivery may go back to the release before
			if err := a.follow(ctx, client, *d.DeploymentID, approve); err != nil && !errors.As(err, new(notLive)) {
				return err
			}
		} else if err := a.Pause(ctx, soon); err != nil {
			return err
		}
		var err error
		if d, err = client.Delivery(ctx, d.ID); err != nil {
			return err
		}
	}
	if d.Status != "SUCCESS" {
		return errors.New(text(d.Reason, "the commit is not live"))
	}
	return nil
}

func deliveryLine(d api.Delivery) string {
	switch d.Status {
	case "CHECKING":
		var open []string
		for _, check := range d.Checks {
			if check.State == "pending" {
				open = append(open, clean(check.Name))
			}
		}
		if len(open) == 0 {
			return "Looking at the checks of this commit"
		}
		return "Waiting for the checks of this commit: " + strings.Join(open, ", ") +
			"\n  (is this program running inside one of them? Then name the checks to wait for in the environment's rule for new code)"
	case "ANALYZING":
		return "Reading the code"
	case "UNDOING":
		return "Going back to the release before"
	default:
		return ""
	}
}

// notLive is the end of a deployment that did not work out.
type notLive string

func (n notLive) Error() string { return string(n) }

// follow prints every step of a deployment once, until it ends.
func (a *App) follow(ctx context.Context, client *api.Client, id string, approve bool) error {
	said := map[string]bool{}
	asked := false
	for {
		d, err := client.Deployment(ctx, id)
		if err != nil {
			return err
		}
		for _, step := range d.Steps {
			if line := stepLine(step); line != "" && !said[line] {
				said[line] = true
				a.say("  %s", line)
			}
		}
		if d.Terminal {
			return a.ended(d)
		}
		pause := soon
		if d.Status == "AWAITING_APPROVAL" && d.PlanHash != nil {
			if !asked {
				asked = true
				a.plan(d)
			}
			switch {
			case d.Approved() || approve:
				if err := a.run(ctx, client, d); err != nil && !a.movedOn(ctx, client, d) {
					return err
				}
			case !said["wait"]:
				said["wait"] = true
				a.say("It waits for somebody to approve this plan.")
				a.say("  cloudpilot approve %s", d.ID)
				pause = later
			default:
				pause = later
			}
		}
		if err := a.Pause(ctx, pause); err != nil {
			return err
		}
	}
}

// movedOn: somebody else approved or started the same plan a moment earlier.
func (a *App) movedOn(ctx context.Context, client *api.Client, before api.Deployment) bool {
	now, err := client.Deployment(ctx, before.ID)
	return err == nil && (now.Status != before.Status || now.Approved() != before.Approved())
}

func (a *App) ended(d api.Deployment) error {
	if d.Status == "SUCCESS" || d.Status == "DESTROYED" {
		a.say("Done.")
		return a.result(d)
	}
	if a.asJSON {
		if err := a.printJSON(d); err != nil {
			return err
		}
	}
	return notLive(fmt.Sprintf("The deployment is %s: %s", label(d.Status), text(d.ErrorMessage, "no reason given")))
}

// plan shows what somebody is asked to approve. What is replaced or deleted is always named.
func (a *App) plan(d api.Deployment) {
	if d.Plan == nil {
		return
	}
	a.say("The plan: %d to delete, %d to replace, %d to change, %d to add.", d.Plan.Destroy, d.Plan.Replace, d.Plan.Change, d.Plan.Add)
	for _, r := range d.Plan.Resources {
		if r.Action != "create" && r.Action != "update" {
			a.say("  %s %s", clean(r.Action), clean(r.Address))
		}
	}
	if d.Cost != nil {
		a.say("  About $%.2f a month (%+.2f).", d.Cost.MonthlyTotal, d.Cost.MonthlyChange)
	}
	a.say("  Fingerprint: %s", text(d.PlanHash, "none"))
}

// point says where the same deployment is in the browser.
func (a *App) point(ctx context.Context, client *api.Client, d api.Deployment) {
	if a.appURL == nil {
		address, err := client.AppURL(ctx)
		if err != nil {
			address = ""
		}
		a.appURL = &address
	}
	if *a.appURL != "" {
		a.say("See %s/projects/%s/deployments/%s", clean(*a.appURL), d.ProjectID, d.ID)
	}
}
