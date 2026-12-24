package api

import (
	"context"
	"net/http"
	"slices"
	"time"
)

// The fields of the API this program shows. Everything else in an answer is ignored, so an
// older program keeps working with a newer API.

type User struct {
	ID    string  `json:"id"`
	Name  *string `json:"name"`
	Email *string `json:"email"`
}

type Project struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

type Environment struct {
	ID                     string   `json:"id"`
	ProjectID              string   `json:"project_id"`
	Name                   string   `json:"name"`
	Size                   string   `json:"size"`
	URL                    *string  `json:"url"`
	LiveDeploymentID       *string  `json:"live_deployment_id"`
	LatestDeploymentID     *string  `json:"latest_deployment_id"`
	LatestDeploymentStatus *string  `json:"latest_deployment_status"`
	Permissions            []string `json:"permissions"`
}

type Check struct {
	Name  string `json:"name"`
	State string `json:"state"`
}

// PipelineSignedIn is a key for one environment and one hour.
type PipelineSignedIn struct {
	Token string `json:"token"`
}

type Delivery struct {
	ID            string  `json:"id"`
	Status        string  `json:"status"`
	Terminal      bool    `json:"terminal"`
	Reason        *string `json:"reason"`
	Branch        string  `json:"branch"`
	CommitSHA     string  `json:"commit_sha"`
	CommitMessage string  `json:"commit_message"`
	Checks        []Check `json:"checks"`
	DeploymentID  *string `json:"deployment_id"`
}

type Step struct {
	Type         string     `json:"step_type"`
	Status       string     `json:"status"`
	StartedAt    *time.Time `json:"started_at"`
	CompletedAt  *time.Time `json:"completed_at"`
	ErrorMessage *string    `json:"error_message"`
}

type PlannedResource struct {
	Address string `json:"address"`
	Action  string `json:"action"`
}

type Deployment struct {
	ID          string `json:"id"`
	ProjectID   string `json:"project_id"`
	Environment struct {
		ID   string `json:"id"`
		Name string `json:"name"`
	} `json:"environment"`
	Status       string    `json:"status"`
	Terminal     bool      `json:"terminal"`
	Kind         string    `json:"kind"`
	CommitSHA    string    `json:"commit_sha"`
	CreatedAt    time.Time `json:"created_at"`
	ErrorMessage *string   `json:"error_message"`
	PlanHash     *string   `json:"plan_hash"`
	Plan         *struct {
		Add       int               `json:"add"`
		Change    int               `json:"change"`
		Replace   int               `json:"replace"`
		Destroy   int               `json:"destroy"`
		Resources []PlannedResource `json:"resources"`
	} `json:"plan_summary"`
	Cost *struct {
		MonthlyTotal  float64 `json:"monthly_total"`
		MonthlyChange float64 `json:"monthly_change"`
	} `json:"cost_estimate"`
	Approval *struct {
		Status string `json:"status"`
	} `json:"approval"`
	URL         *string  `json:"url"`
	Steps       []Step   `json:"steps"`
	Permissions []string `json:"permissions"`
}

// Approved says whether a person let this plan run and nobody started it yet.
func (d *Deployment) Approved() bool { return d.Approval != nil && d.Approval.Status == "APPROVED" }

// May says whether the token has this permission here.
func (d *Deployment) May(permission string) bool { return slices.Contains(d.Permissions, permission) }

type Variable struct {
	Name  string  `json:"name"`
	Kind  string  `json:"kind"`
	Value *string `json:"plain_value"`
}

type Variables struct {
	Variables []Variable `json:"variables"`
	Missing   []string   `json:"missing"`
	Pending   bool       `json:"pending"`
}

type NewVariable struct {
	Name  string  `json:"name"`
	Kind  string  `json:"kind"`
	Value *string `json:"value"`
}

// LogLine is one line an application wrote.
type LogLine struct {
	At      time.Time `json:"at"`
	Service string    `json:"service"`
	Copy    string    `json:"copy_id"`
	Text    string    `json:"text"`
}

type Logs struct {
	Lines []LogLine `json:"lines"`
	More  bool      `json:"more"`
}

// Reading is what an application said. A server is asked with its next call: until then the
// answer is WAITING and is collected under its ID.
type Reading struct {
	State   string  `json:"state"`
	ID      *string `json:"id"`
	Logs    *Logs   `json:"logs"`
	Message *string `json:"message"`
}

// LogsRequest says which lines. What is empty is left to CloudPilot.
type LogsRequest struct {
	Service string     `json:"service,omitempty"`
	Since   *time.Time `json:"since,omitempty"`
	Search  string     `json:"search,omitempty"`
	Limit   int        `json:"limit,omitempty"`
}

func read[T any](ctx context.Context, c *Client, path string) (T, error) {
	var out T
	err := c.Do(ctx, http.MethodGet, path, nil, &out)
	return out, err
}

func send[T any](ctx context.Context, c *Client, method, path string, body any) (T, error) {
	var out T
	err := c.Do(ctx, method, path, body, &out)
	return out, err
}

func (c *Client) Me(ctx context.Context) (User, error) { return read[User](ctx, c, "/auth/me") }

// AppURL is where people open CloudPilot in a browser.
func (c *Client) AppURL(ctx context.Context) (string, error) {
	meta, err := read[struct {
		AppURL string `json:"app_url"`
	}](ctx, c, "/meta")
	return meta.AppURL, err
}

func (c *Client) Projects(ctx context.Context) ([]Project, error) {
	return read[[]Project](ctx, c, "/projects")
}

func (c *Client) Environments(ctx context.Context, project string) ([]Environment, error) {
	return read[[]Environment](ctx, c, "/projects/"+project+"/environments")
}

func (c *Client) Environment(ctx context.Context, id string) (Environment, error) {
	return read[Environment](ctx, c, "/environments/"+id)
}

func (c *Client) Deployments(ctx context.Context, project string) ([]Deployment, error) {
	return read[[]Deployment](ctx, c, "/projects/"+project+"/deployments")
}

func (c *Client) Deployment(ctx context.Context, id string) (Deployment, error) {
	return read[Deployment](ctx, c, "/deployments/"+id)
}

func (c *Client) Delivery(ctx context.Context, id string) (Delivery, error) {
	return read[Delivery](ctx, c, "/deliveries/"+id)
}

// SignInPipeline gives a job of GitHub Actions a key for one environment. The proof is GitHub's
// signature, so the client needs no token yet.
func (c *Client) SignInPipeline(ctx context.Context, signed, environment string) (string, error) {
	got, err := send[PipelineSignedIn](ctx, c, http.MethodPost, "/pipelines/sign-in",
		map[string]string{"token": signed, "environment": environment})
	return got.Token, err
}

// Deliver brings a commit into an environment; an empty commit means the newest one.
func (c *Client) Deliver(ctx context.Context, environment, commit string) (Delivery, error) {
	body := map[string]string{}
	if commit != "" {
		body["commit_sha"] = commit
	}
	return send[Delivery](ctx, c, http.MethodPost, "/environments/"+environment+"/deliveries", body)
}

func (c *Client) Promote(ctx context.Context, deployment, environment string) (Deployment, error) {
	body := map[string]string{"environment_id": environment}
	return send[Deployment](ctx, c, http.MethodPost, "/deployments/"+deployment+"/promote", body)
}

// RollBack goes back to an earlier deployment; an empty target means the one before.
func (c *Client) RollBack(ctx context.Context, environment, target string) (Deployment, error) {
	body := map[string]string{}
	if target != "" {
		body["target_deployment_id"] = target
	}
	return send[Deployment](ctx, c, http.MethodPost, "/environments/"+environment+"/rollback", body)
}

// Approve lets exactly the plan with this hash change the account.
func (c *Client) Approve(ctx context.Context, deployment, planHash string) error {
	decision := map[string]string{"decision": "APPROVED", "plan_hash": planHash}
	return c.Do(ctx, http.MethodPost, "/deployments/"+deployment+"/approve", decision, nil)
}

// Apply starts an approved plan.
func (c *Client) Apply(ctx context.Context, deployment string) error {
	return c.Do(ctx, http.MethodPost, "/deployments/"+deployment+"/apply", nil, nil)
}

func (c *Client) Cancel(ctx context.Context, deployment string) error {
	return c.Do(ctx, http.MethodPost, "/deployments/"+deployment+"/cancel", nil, nil)
}

func (c *Client) Variables(ctx context.Context, environment string) (Variables, error) {
	return read[Variables](ctx, c, "/environments/"+environment+"/variables")
}

func (c *Client) ChangeVariables(ctx context.Context, environment string, set []NewVariable, remove []string) (Variables, error) {
	body := map[string]any{"set": append([]NewVariable{}, set...), "remove": append([]string{}, remove...)}
	return send[Variables](ctx, c, http.MethodPut, "/environments/"+environment+"/variables", body)
}

func (c *Client) Logs(ctx context.Context, environment string, wanted LogsRequest) (Reading, error) {
	return send[Reading](ctx, c, http.MethodPost, "/environments/"+environment+"/logs", wanted)
}

// Collect reads the answer of a server, once it is there.
func (c *Client) Collect(ctx context.Context, reading string) (Reading, error) {
	return read[Reading](ctx, c, "/readings/"+reading)
}
