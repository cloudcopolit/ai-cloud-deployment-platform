# Deploy with CloudPilot

A step for GitHub Actions. It brings the commit of the run to one environment and waits until the release is live.

1. In CloudPilot, open the environment, then **New code**, and allow this repository and branch under **Pipelines**.
2. Add a job after your tests:

```yaml
deploy:
  needs: test
  runs-on: ubuntu-latest
  permissions:
    id-token: write # GitHub signs who this job is; no key is stored
    contents: read
  steps:
    - uses: cloudcopolit/ai-cloud-deployment-platform/actions/deploy@<commit>
      with:
        environment: shop/production
        version: 0.1.0
```

Name a full commit instead of a branch or tag after the `@`.

| Input | Meaning |
|---|---|
| `environment` | `project/environment`, as the page of the environment shows it |
| `version` | version of the `cloudpilot` program |
| `api-url` | address of the API, when it is not the usual one |
| `commit` | another commit of the environment's branch |
| `timeout` | how long to follow it; one hour unless you say otherwise |

Whether a person has to approve the plan is decided by the environment, not by the pipeline. The step fails when the plan is refused or the release does not work, and ends with exit code 3 when time runs out while it still goes on.
