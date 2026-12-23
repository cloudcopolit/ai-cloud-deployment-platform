---
title: Getting started
summary: From a repository on GitHub to a running application, step by step.
---

## What CloudPilot does

CloudPilot reads a repository on GitHub, works out what it needs to run, shows a design with its price, and deploys it after somebody of your team approved the exact plan. The application runs in your own AWS account or on your own server, not at CloudPilot.

## The first deployment

1. Create a project and connect a repository. Public repositories work at once; private ones need the CloudPilot GitHub App on that repository.
2. Choose a commit and press **Analyze this commit**. If something cannot be known from the code, the analysis asks.
3. Press **Propose architecture**. The page shows every part, why it is there and what it costs.
4. Connect a place to run it: [an AWS account](aws.md) or [a server of your own](servers.md).
5. Press **Deploy this architecture** and create an environment, for example `staging`.
6. Read the plan and approve it. Nothing changes before that.

## What it costs

You pay AWS or the owner of your server directly. Every design and every plan shows the monthly estimate from AWS list prices, line by line. An environment also has a monthly budget: a plan above it cannot be approved until somebody raises the budget.

## What CloudPilot never does

- It does not run your code to analyze it. It reads text.
- It does not store your source code. A deployment fetches the approved commit from GitHub when it needs it.
- It does not keep the values of your secrets, and it cannot show them again.
- It does not change anything in your account or on your server without an approved plan.
