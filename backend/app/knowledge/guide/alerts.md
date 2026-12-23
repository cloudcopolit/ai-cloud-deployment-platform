---
title: Alerts and messages
summary: What CloudPilot watches, when it speaks up, and how your team hears of it.
---

## Turn alerts on

Nothing is watched before you ask for it. Open the environment, then **Alerts**, and choose what to look at. Each environment has its own choice, so production can be watched and a test copy left alone.

## Is the application up

CloudPilot opens the application from outside once a minute, as a visitor would. Three failures in a row are an alert; once it answered twice, the alert is over. This counts as soon as you save it, needs no release and costs nothing. For an environment that only listed addresses may open, CloudPilot's own address is on the list; the plan shows it.

## Processor, memory, storage and errors

On AWS these are CloudWatch alarms in your own account. They come with the next release, so you see them in the plan. AWS takes $0.10 a month for each number watched, and the price of the plan includes it. On your own server the agent compares the numbers once a minute and tells CloudPilot only when something is over a limit; that costs nothing.

You can change the limits for processor, memory and errors.

## What is wrong now, and what was

The page of the environment shows open alerts first, and the ones that are over for 180 days, with how long each lasted. The overview shows every environment that needs a look.

## Tell somebody

Open **Members and access**, then **Notifications**. A message can go to your own e-mail address, to a Slack channel or to a webhook. Choose what it is about: alerts, plans that wait for approval, deployments that did not work, or deployments that worked; for all projects or for one. **Send a test** shows whether it arrives.

Everybody can turn on e-mail to themselves. Admins and owners connect Slack and webhooks. Whoever leaves the team gets nothing more.

## Check that a webhook comes from CloudPilot

You see the key of a webhook once, when you make it. Every request has a header `X-CloudPilot-Signature: t=1766476800,v1=5f1c…`. Compute HMAC-SHA256 with your key over the number after `t=`, a dot and the body as it arrived, and compare the result with `v1`. Refuse a request whose number is older than five minutes: somebody may have copied it.

A message that is not accepted is sent again four times within three quarters of an hour. The page of the channel shows the last error.
