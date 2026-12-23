package cli

import (
	"context"
	"fmt"
	"regexp"
	"strings"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/api"
)

var isID = regexp.MustCompile(`^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$`)

func (a *App) projects(ctx context.Context, args []string) error {
	if _, err := a.arguments("projects", args, 0, 0, nil); err != nil {
		return err
	}
	client, err := a.client()
	if err != nil {
		return err
	}
	projects, err := client.Projects(ctx)
	if err != nil {
		return err
	}
	rows := make([][]string, 0, len(projects))
	for _, p := range projects {
		rows = append(rows, []string{slug(p.Name), p.Name, p.ID})
	}
	return a.show(projects, []string{"PROJECT", "NAME", "ID"}, rows)
}

func (a *App) environments(ctx context.Context, args []string) error {
	words, err := a.arguments("environments", args, 0, 1, nil)
	if err != nil {
		return err
	}
	client, err := a.client()
	if err != nil {
		return err
	}
	projects, err := client.Projects(ctx)
	if err != nil {
		return err
	}
	if len(words) == 1 {
		project, err := pick("project", projects, words[0], func(p api.Project) (string, string) { return p.Name, p.ID })
		if err != nil {
			return err
		}
		projects = []api.Project{project}
	}
	all, rows := []api.Environment{}, [][]string{}
	for _, p := range projects {
		environments, err := client.Environments(ctx, p.ID)
		if err != nil {
			return err
		}
		all = append(all, environments...)
		for _, e := range environments {
			rows = append(rows, []string{
				slug(p.Name) + "/" + slug(e.Name), e.Size, stateOf(e), text(e.URL, "-"),
			})
		}
	}
	return a.show(all, []string{"ENVIRONMENT", "SIZE", "LATEST DEPLOYMENT", "ADDRESS"}, rows)
}

func stateOf(e api.Environment) string {
	if e.LatestDeploymentStatus == nil {
		return "none"
	}
	return label(*e.LatestDeploymentStatus)
}

// environment finds what somebody wrote as project/environment, or as the environment alone
// when there is only one project.
func environment(ctx context.Context, client *api.Client, reference string) (api.Environment, error) {
	if isID.MatchString(reference) {
		return client.Environment(ctx, reference)
	}
	projects, err := client.Projects(ctx)
	if err != nil {
		return api.Environment{}, err
	}
	projectName, name, both := strings.Cut(reference, "/")
	if !both {
		if len(projects) != 1 {
			return api.Environment{}, fmt.Errorf("write the project too: PROJECT/%s", reference)
		}
		projectName, name = projects[0].ID, reference
	}
	project, err := pick("project", projects, projectName, func(p api.Project) (string, string) { return p.Name, p.ID })
	if err != nil {
		return api.Environment{}, err
	}
	environments, err := client.Environments(ctx, project.ID)
	if err != nil {
		return api.Environment{}, err
	}
	return pick("environment", environments, name, func(e api.Environment) (string, string) { return e.Name, e.ID })
}

// pick finds a thing by its id or its name, whatever the case and the spaces.
func pick[T any](kind string, all []T, wanted string, of func(T) (name, id string)) (T, error) {
	var found []T
	var names []string
	for _, one := range all {
		name, id := of(one)
		names = append(names, slug(name))
		if id == wanted || slug(name) == slug(wanted) {
			found = append(found, one)
		}
	}
	var none T
	switch len(found) {
	case 1:
		return found[0], nil
	case 0:
		if len(names) == 0 {
			return none, fmt.Errorf("there is no %s %q, and no other", kind, wanted)
		}
		return none, fmt.Errorf("there is no %s %q. There is: %s", kind, wanted, strings.Join(names, ", "))
	default:
		return none, fmt.Errorf("%d things are called %q; use the id of the %s", len(found), wanted, kind)
	}
}

func slug(name string) string { return strings.Join(strings.Fields(strings.ToLower(name)), "-") }
