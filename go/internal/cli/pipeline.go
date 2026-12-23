package cli

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"time"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/api"
	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/web"
)

// pipelineKey is what a job of GitHub Actions or GitLab CI gets instead of a stored token: the host
// signs which repository and branch it is, for this CloudPilot only, and an admin allowed those to
// deploy to the environment. The key stays in memory and lives for an hour. It is "" anywhere else.
func (a *App) pipelineKey(ctx context.Context, address, environment string) (string, error) {
	base, err := web.Address(address)
	if err != nil {
		return "", err
	}
	// GitLab writes what it signed into the variable that the job names under id_tokens
	signed := a.Env("CLOUDPILOT_ID_TOKEN")
	if a.Env("GITHUB_ACTIONS") == "true" {
		if signed, err = a.saidByGitHub(ctx, base); err != nil {
			return "", err
		}
	}
	if signed == "" {
		return "", nil
	}
	client, err := api.New(base, "", a.version)
	if err != nil {
		return "", err
	}
	return client.SignInPipeline(ctx, signed, environment)
}

func (a *App) saidByGitHub(ctx context.Context, base string) (string, error) {
	ask, proof := a.Env("ACTIONS_ID_TOKEN_REQUEST_URL"), a.Env("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
	if ask == "" || proof == "" {
		return "", errors.New(`this job cannot say who it is. Give it "permissions: id-token: write", or set CLOUDPILOT_TOKEN`)
	}
	return askGitHub(ctx, ask, proof, base)
}

func askGitHub(ctx context.Context, ask, proof, audience string) (string, error) {
	at, err := url.Parse(ask)
	if err != nil {
		return "", errors.New("GitHub's address for this job makes no sense")
	}
	if _, err := web.Address(at.Scheme + "://" + at.Host); err != nil {
		return "", err
	}
	query := at.Query()
	query.Set("audience", audience)
	at.RawQuery = query.Encode()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, at.String(), nil)
	if err != nil {
		return "", err
	}
	req.Header.Set("Authorization", "Bearer "+proof)
	res, err := web.Client(30 * time.Second).Do(req)
	if err != nil {
		return "", errors.New("GitHub did not say who this job is")
	}
	defer res.Body.Close()
	var answer struct{ Value string }
	raw, err := io.ReadAll(io.LimitReader(res.Body, 64<<10))
	if err != nil || res.StatusCode != http.StatusOK || json.Unmarshal(raw, &answer) != nil || answer.Value == "" {
		return "", fmt.Errorf("GitHub did not say who this job is (HTTP %d)", res.StatusCode)
	}
	return answer.Value, nil
}
