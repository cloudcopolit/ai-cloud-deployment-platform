---
title: The command line and pipelines
summary: Deploy from a terminal or from your pipeline.
---

## Install and sign in

Download `cloudpilot` for your system from the releases page and compare it with `checksums.txt`. Make an API token under **Members and access**, then run `cloudpilot login`.

## Everyday commands

```
cloudpilot environments
cloudpilot deploy shop/staging
cloudpilot promote shop/staging shop/production
cloudpilot rollback shop/production
cloudpilot variables shop/staging
cloudpilot logs shop/production --follow
```

`cloudpilot help` lists all of them.

## GitHub Actions without a key

A job on GitHub Actions can deploy without a stored token. Open the environment, then **New code**, and allow the repository and branch under **Pipelines**. The page shows the job to paste into your workflow. GitHub signs who the job is, and CloudPilot gives it a key for this one environment and one hour.

The deployment follows the rules of the environment, as after a push: if they ask for a person's approval, the step waits for it. CloudPilot does not wait for the other checks of the commit, because your workflow decided that already.

## GitLab CI without a key

The same works for a job on GitLab CI. Allow the project and branch under **Pipelines**; the page shows the job for `.gitlab-ci.yml`. GitLab writes what it signed into the variable `CLOUDPILOT_ID_TOKEN`, and the program finds it there. The job checks the program against a sum that you take from `checksums.txt` of the release once.

## In a pipeline

Any other pipeline uses an API token. Add one step after your tests: `cloudpilot deploy shop/production --commit "$COMMIT"`, with the token in `CLOUDPILOT_TOKEN`. The step waits until the release is live. The exit code is 0 when it is, 1 when it was refused or failed, and 3 when it still runs after the time you allowed.

If the environment waits for the checks of a commit, name the ones that count. Otherwise it also waits for the pipeline that is asking.

## A pipeline cannot approve by itself

Unless its token has the right to and you pass `--approve`. An environment that needs two people never accepts an approval by a token of the person who asked, and one that needs a second factor accepts none from a token.
