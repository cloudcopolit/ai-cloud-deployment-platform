---
title: Deploy on every push
summary: Which branch an environment follows, what it waits for, and what may go live by itself.
---

## Follow a branch

Under **New code** an environment can follow a branch. A new commit is analyzed and becomes a deployment in the design you approved. This is off until you turn it on. The environment needs one successful deployment first.

## Wait for your own tests

CloudPilot does not run your tests; your repository does, with GitHub Actions or another tool that reports to GitHub. The environment can wait for all checks of the commit or for the ones you name. When one fails, nothing is deployed. After two hours of waiting it gives up.

## What may go live without a look

- **I approve every plan**: new code is built and planned by itself, and waits for a person.
- **New versions go live by themselves**: a plan that changes only the version. Anything else waits.
- **Everything within the rules goes live by itself**: also changes of size or settings within the budget. What removes something waits.

The permission is given by an admin or owner and ends when that person no longer is one.

## When a release does not answer

The environment can go back to the release before by itself. This is a setting as well.

## Status on GitHub

Each delivery appears as a deployment on the repository's page on GitHub, with a link to CloudPilot. The GitHub App needs the right to write deployments for this.
