---
title: Connect an AWS account
summary: What the one stack creates, what CloudPilot may do with it, and how to disconnect.
---

## How to connect

Open **AWS accounts**, enter the 12-digit account id, and open the link to AWS. Press **Create stack** there. CloudPilot notices when it is ready. You need the right to create IAM roles in that account; you never paste a key.

## What the stack creates

- A role that only CloudPilot can use, and only together with an External ID that belongs to this connection.
- A permissions boundary that limits what the role, and every role it creates, can do.
- Buckets for the state of the infrastructure, for sources during a build, and for static sites.
- A build project that builds your images inside your account.

The stack costs next to nothing by itself: you pay for the few files in the buckets and for the minutes of builds.

## What CloudPilot may do

It uses the role for one job at a time, with keys that end by themselves. Its name is in your CloudTrail for every call. It touches only resources that carry CloudPilot's tags.

## Base images from Docker Hub

Docker Hub limits downloads by address, and builds at AWS share addresses. If a Dockerfile of your own starts with `FROM node:24` and the build fails with **too many requests**, write `FROM public.ecr.aws/docker/library/node:24` instead: the same image from the registry of AWS. Dockerfiles that CloudPilot writes do this already.

## Disconnect

Destroy your environments first, then delete the stack in AWS CloudFormation. CloudPilot has no access from that moment. The buckets stay, so that nothing is lost by accident; empty and delete them yourself.
