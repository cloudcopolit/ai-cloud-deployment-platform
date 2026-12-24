---
title: The design
summary: Requirements, parts, ways to run it, and how to change the design.
---

## Why each part is there

**What it has to do** lists every requirement with its origin: your code, an answer you gave, the load you described, or a rule of ours. Next to it are the parts that answer it. A requirement that nothing answers and a part that nothing asks for are shown as warnings.

## Ways to run it

The page compares what CloudPilot can deploy today: a small size at AWS, the production size at AWS, and your own server. Each gets points for price, staying up, keeping data, work for you, and room to grow. Change what matters to you and the order changes. You choose the place and the size again for each environment.

## Changing a design

Under **Change it** you add or leave out parts, or say in words what should be different. A changed design is a new version; the versions before stay as they were. A design with parts CloudPilot cannot deploy says so and cannot be deployed.

## Taking it with you

**Terraform code** holds the infrastructure of this design as files you can read: network, services, data, addresses and secrets, with plain values. Look at them on the page or download the folder. It describes the same resources that CloudPilot makes, and works with OpenTofu, the open continuation of Terraform. Each deployment has its own copy, so leaving CloudPilot does not mean rebuilding your infrastructure.

A design with parts that CloudPilot cannot deploy has a summary there instead.
