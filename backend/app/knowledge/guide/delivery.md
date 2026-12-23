---
title: Deploy on every push
summary: Which branch an environment follows, what it waits for, and what may go live by itself.
---

## Follow a branch

Under **New code** an environment can follow a branch. A new commit is analyzed and becomes a deployment in the design you approved. This is off until you turn it on. The environment needs one successful deployment first.

## Wait for your own tests

CloudPilot does not run your tests; your repository does, with GitHub Actions, GitLab CI or another tool that reports there. The environment can wait for all checks of the commit or for the ones you name. When one fails, nothing is deployed. After two hours of waiting it gives up.

## What may go live without a look

- **I approve every plan**: new code is built and planned by itself, and waits for a person.
- **New versions go live by themselves**: a plan that changes only the version. Anything else waits.
- **Everything within the rules goes live by itself**: also changes of size or settings within the budget. What removes something waits.

The permission is given by an admin or owner and ends when that person no longer is one.

## When a release does not answer

The environment can go back to the release before by itself. This is a setting as well.

## Status on GitHub or GitLab

Each delivery appears as a deployment on the repository's page there, with a link to CloudPilot. The GitHub App needs the right to write deployments for this. At GitLab, the member who connected it has to allow it: **Members and access**, then **Allow more or less, or renew it**.

## A copy for each pull request

Under **New code**, an admin can turn on copies for pull requests, which GitLab calls merge requests. Each open one then gets a small environment of its own, with an empty database, so that people can try the change before it is merged. GitHub and GitLab show its address on it.

- It is made from one environment: the same place, the same design, the same people may open it, the plain variables of today. Its settings and variables are changed there, never in the copy.
- It is as small as possible and has a budget. On AWS a copy costs one to two dollars a day, and its first release takes a while, because AWS makes a database and a network for it. On your own server it costs nothing and shares the memory.
- A push brings it up to date. It goes away, with everything in it, when the pull request is closed, or some days after the last push. **Keep it longer** gives it those days again.

Whoever turns this on approves the plans of the copies in advance, as long as they keep the rules and the budget. That ends when this person is no longer an admin.

## Pull requests, secrets and strangers

A pull request from a fork never gets a copy: its code is a stranger's. A copy gets no secret values unless an admin allows it, because everybody who can push to a branch could read them with code. To decide for each pull request, name a label: only pull requests with it get a copy.
