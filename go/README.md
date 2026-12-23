# Programs for other people's machines

Written in Go with the standard library only: one file to download, nothing to install next to it, and nothing from third parties to update ([ADR-054](../project_context/12-decisions-adr.md)).

| Program | Runs | Does |
|---|---|---|
| `cloudpilot` | on a laptop, in a pipeline | deploys, promotes, goes back, approves and sets variables through CloudPilot's API |
| `cloudpilot-agent` | on a customer's own Linux server, as a service | asks CloudPilot for approved work and turns a signed plan into containers ([ADR-055](../project_context/12-decisions-adr.md)) |

## The `cloudpilot` command

Download the archive for your system from the repository's releases, compare it with `checksums.txt`, and put the program on your `PATH`. `gh attestation verify <archive> --repo cloudcopolit/ai-cloud-deployment-platform` shows that it was built by this repository's workflow.

Create an API token in CloudPilot under **Members and access → API tokens**, then:

```sh
cloudpilot login --api https://<address of CloudPilot's API>
cloudpilot environments
cloudpilot deploy shop/staging
cloudpilot promote shop/staging shop/production
cloudpilot help
```

The token is kept in your configuration folder, readable only by you, and is sent to that one address only.

### In a pipeline

Your tests stay where they are. After them, one step brings the tested commit into an environment and waits for the result:

```yaml
deploy:
  needs: [test]
  runs-on: ubuntu-latest
  steps:
    - run: cloudpilot deploy shop/production --commit "$GITHUB_SHA"
      env:
        CLOUDPILOT_API_URL: https://<address of CloudPilot's API>
        CLOUDPILOT_TOKEN: ${{ secrets.CLOUDPILOT_TOKEN }}
```

- The plan still needs an approval, from a person or from the rule of the environment. The step waits for it, up to `--timeout` (one hour).
- `--approve` lets the pipeline approve by itself. The token needs the scope `approve` for that, and two people can be required per environment, which no token gets around.
- If the environment waits for the checks of a commit, name them in its rule for new code (for example `test`). Otherwise CloudPilot would wait for the job that waits for CloudPilot.
- Exit codes: `0` live, `1` refused or failed, `2` wrong command, `3` still running when the time was up. The address of the application is the only thing on standard output; `--json` prints the whole deployment instead.

## The agent

CloudPilot shows the command that installs it, under **Servers**. On the server, `cloudpilot-agent help` lists what a person can do there: `status`, `backup`, `restore`, `update` and `uninstall`.

The list of each release, `checksums.txt`, is signed. The installer and `update` check it; so can you, with the public key that stands in the installer: `openssl dgst -sha384 -verify key.pem -signature checksums.txt.sig checksums.txt`. The key will also stand here once there is a first release.

| Where | What |
|---|---|
| `/etc/cloudpilot/agent.json` | who this server is: its two private keys, readable by root only |
| `/opt/cloudpilot/apps/<environment>` | the Compose files of the last releases and the password of the database, readable by root only |
| `/opt/cloudpilot/proxy` | the configuration of the one web proxy |
| `/var/backups/cloudpilot/<environment>` | daily backups of the database, the ones before each release, and the last one before destroying |

It opens no port. It calls CloudPilot over HTTPS every few seconds, signs each call, and does only what is signed by CloudPilot for this server, still valid, not done before, and has the fingerprint somebody approved. A plan describes containers; it has no field for a command of the server, a folder to mount or a port of a service.

## Working on it

```sh
cd go && go vet ./... && go test ./...
sudo env "PATH=$PATH" go test -tags docker ./internal/agent   # the whole way, with a real Docker
sh ../e2e/cli.sh <program> http://localhost:8000    # against a running API in development mode
```

`internal/api/testdata/outline.json` lists the routes and fields of the API. `scripts/dev/api-types.sh` writes it, and the tests fail when this code asks for something the API does not have.
