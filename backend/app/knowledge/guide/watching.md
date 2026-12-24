---
title: Logs and metrics
summary: What the application says and how it is doing, read from where it runs.
---

## Read the logs

Open the environment and choose **Logs**. The page shows what the services write to their standard output and standard error. Choose a time, one service or a text that a line has to contain; capital letters do not matter on a server and do matter on AWS. **Follow new lines** asks again every few seconds. Lines with words such as error or exception are marked.

On AWS the load balancer asks every service every few seconds whether it is well, and most applications write a line about each time. The page leaves these lines out; **Show health checks** brings them back. When the health check asks for `/`, its lines look like those of a visitor and stay, unless the application also writes down who asked.

An application that writes to a file instead shows nothing here. Let it write to standard output: every framework has a setting for that.

## Logs in a terminal

`cloudpilot logs shop/production` prints the lines of the last hour. `--follow` goes on with new ones, `--search`, `--service` and `--since 24h` narrow it, and `--json` writes one JSON object for each line.

## Read the metrics

**Metrics** shows visitors, processor, memory, the database and the cache as lines over time. Point at one chart and all of them show the same moment, so you see what happened together. A gap in a line means that nothing was measured. The table below holds the same numbers.

## Find out whether the size fits

**Does the size fit?** stands on top of **Size and access**. It looks at the numbers of the last week and says what is too small, what is much too large, and whether an environment runs for nobody. It needs numbers of at least three days. Each suggestion names the numbers it comes from and what a month would cost.

**Make the plan** changes the settings and makes a plan. Nothing that runs changes before somebody approves it. The suggestions come from fixed rules: something gets smaller only if the smaller size still holds twice the highest load of the week, and a production database never. If you know that a busy time comes, trust yourself more than the last week.

## Where logs and metrics are kept

In your AWS account or on your server, and only there. CloudPilot reads them when somebody looks and keeps no copy. On AWS the logs stay for as many days as the environment's settings say. On a server, Docker keeps the newest 100 MB of each container and the agent keeps eight days of numbers.

## Who can read logs

Everybody in the team who can see the environment. In a restricted environment only people with a role there can, and the activity log notes who read them.

## The role does not allow CloudPilot to read this

Your AWS account was connected before CloudPilot could show logs and metrics. Open **AWS accounts**, download the current template and update the CloudPilot stack with it. Nothing that runs changes.

## The server does not answer

A server is asked the next time it calls CloudPilot, so an answer takes a few seconds. When none comes, look under **Servers** whether it is online.
