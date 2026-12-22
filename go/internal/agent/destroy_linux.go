package agent

import (
	"context"
	"errors"
	"fmt"
	"os"
)

// destroy removes everything an environment has on this server, and then looks whether anything
// is left. Backups stay: they are files of the customer.
func (h *Host) destroy(ctx context.Context, app string, finalBackup bool, tell func(StepReport)) Outcome {
	tell(StepReport{Step: "DESTROY", Status: "RUNNING"})
	kept, err := h.remove(ctx, app, finalBackup)
	if err != nil {
		tell(StepReport{Step: "DESTROY", Status: "FAILED", Message: err.Error(), Log: logOf(err)})
		return Outcome{Code: "DESTROY_FAILED", Message: err.Error(), Kept: kept, Remaining: h.leftovers(ctx, app)}
	}
	tell(StepReport{Step: "DESTROY", Status: "SUCCESS"})
	tell(StepReport{Step: "VERIFY_CLEAN", Status: "RUNNING"})
	if left := h.leftovers(ctx, app); len(left) > 0 {
		message := fmt.Sprintf("%d things are still there", len(left))
		tell(StepReport{Step: "VERIFY_CLEAN", Status: "FAILED", Message: message})
		return Outcome{Code: "RESOURCES_REMAIN", Message: message, Remaining: left, Kept: kept}
	}
	tell(StepReport{Step: "VERIFY_CLEAN", Status: "SUCCESS"})
	return Outcome{OK: true, Kept: kept}
}

func (h *Host) remove(ctx context.Context, app string, finalBackup bool) ([]string, error) {
	kept := []string{}
	state, err := h.loadApp(app)
	if err != nil {
		return kept, err
	}
	if finalBackup && state.Engine != "" {
		file, err := h.backup(ctx, app, finalMark)
		if err != nil {
			return kept, fmt.Errorf("the last backup failed, so nothing was removed: %w", err)
		}
		kept = append(kept, file)
	}
	if known, err := h.loadSites(); err != nil {
		return kept, err
	} else if _, open := known.Apps[app]; open {
		if err := h.changeSites(ctx, func(s *sites) { delete(s.Apps, app) }); err != nil {
			return kept, err
		}
	}
	label := "label=" + labelApp + "=" + app
	for _, kind := range []struct{ list, remove []string }{
		{[]string{"ps", "--all", "--quiet", "--filter", label}, []string{"rm", "--force", "--volumes"}},
		{[]string{"volume", "ls", "--quiet", "--filter", label}, []string{"volume", "rm"}},
		{[]string{"network", "ls", "--quiet", "--filter", label}, []string{"network", "rm"}},
		{[]string{"image", "ls", "--quiet", "--filter", label}, []string{"image", "rm", "--force"}},
	} {
		found, err := h.lines(ctx, kind.list...)
		if err == nil && len(found) > 0 {
			_, err = h.docker(ctx, append(kind.remove, unique(found)...)...)
		}
		if err != nil {
			return kept, err
		}
	}
	return kept, errors.Join(os.RemoveAll(h.appFile(app)))
}

func unique(all []string) []string {
	seen := map[string]bool{}
	var once []string
	for _, one := range all {
		if !seen[one] {
			seen[one] = true
			once = append(once, one)
		}
	}
	return once
}

// leftovers names what still belongs to the environment.
func (h *Host) leftovers(ctx context.Context, app string) []string {
	label := "label=" + labelApp + "=" + app
	left := []string{}
	for kind, list := range map[string][]string{
		"container": {"ps", "--all", "--filter", label, "--format", "{{.Names}}"},
		"volume":    {"volume", "ls", "--filter", label, "--format", "{{.Name}}"},
		"network":   {"network", "ls", "--filter", label, "--format", "{{.Name}}"},
	} {
		found, err := h.lines(ctx, list...)
		if err != nil {
			left = append(left, "unknown: "+err.Error())
			continue
		}
		for _, name := range found {
			left = append(left, kind+" "+name)
		}
	}
	return left[:min(len(left), 100)]
}
