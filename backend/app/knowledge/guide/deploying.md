---
title: Deploy, promote and go back
summary: What happens from the plan to the running release, and how to undo it.
---

## The plan and its approval

A deployment first builds the image and makes a plan: every resource that is added, changed or removed, and the monthly price. The approval counts for exactly this plan. If anything differs when it is applied, nothing is applied. An approval is valid for 24 hours.

## Rules a plan has to pass

CloudPilot checks each plan before you see it: nothing open to the internet that should not be, encryption, no rights that are too wide, no database removed by accident, and the monthly budget. A plan that breaks a rule cannot be approved. The page says which rule and how to change the environment.

## Releases without a gap

The new release starts next to the old one. Visitors reach it when it answers its health check. If it does not, the old one keeps serving.

## The health check

CloudPilot asks for the path your code offers, for example `/health`, or for `/` when it found none. An answer from 200 to 399 is healthy. Keep the check light: it should not call other systems.

## Commands before a release

Database migrations run once with the new image before the new release starts. If the command fails, the release stops and the old one keeps running.

## Promote

**Promote** moves what runs in one environment to another, for example from staging to production: the same commit, the same design and, where possible, the very same image, with the variables of the other environment. It makes a plan that has to be approved there.

## Go back

**Go back…** on the page of an environment brings an earlier release with its image and its values. The database keeps its data and its structure, so go back before a migration removed something the old code needs, or restore a backup.

## Cancel

A deployment can be cancelled until it starts to change something.
