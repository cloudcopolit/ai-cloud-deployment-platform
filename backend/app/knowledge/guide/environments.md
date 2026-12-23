---
title: Environments
summary: Sizes, access, protection, and who may do what in each.
---

## What an environment is

One running copy of your application with its own address, database, variables and price. A project can have several, for example `staging` and `production`. Creating one costs nothing until you deploy to it.

## Sizes

- **Development**: one copy, a small database without backups.
- **Staging**: like development, and a backup of one day.
- **Production**: two copies in two data centres, a database with a standby, seven days of backups, and a last snapshot before it is destroyed.

Every value can be changed under **Size and access**. A change takes effect with the next deployment, after its plan was approved.

## Who can open the application

A new environment is private: only the addresses you list can open it. Choose **Everyone on the internet** when it should be public.

## Protected and restricted environments

- **Protected**: it cannot be destroyed until an owner lifts the protection.
- **Restricted**: only admins, owners and people with a role in this environment see its variables, logs and details.
- **Two people**: whoever asks for a deployment cannot approve it.
- **A second factor**: only somebody who signed in through GitHub or GitLab with two-factor authentication can approve or destroy. Tokens cannot. If the page of a plan says that yours is missing, turn it on there, sign out here and sign in again.

Production starts protected. The others are off until somebody turns them on. Only an owner can turn off a protection, the rule of two people or the second factor.

## Destroy an environment

**Destroy** deletes everything the environment has, completely, and proves that nothing is left. Production keeps a last snapshot of the database if its settings say so. Destroying needs the name of the environment typed out.

## Working hours

An environment on AWS that nobody needs at night or on free days can sleep then. Under **Size and access**, choose the days and times. Outside of them its copies and, if you want, its database are stopped. The data stays, and nobody can open the application. This counts at once, without a deployment, and is off until an admin turns it on.

You save what AWS takes by the hour: the copies, their addresses and the machine of the database. The load balancer, storage and a cache cost the same all the time. The page shows what a month costs less.

In the morning the database starts first, which takes several minutes. Whoever works late presses **Start it for 3 hours**. A deployment starts a sleeping environment by itself and keeps it on for two hours. Alerts are quiet while it sleeps.

An environment on your own server does not sleep: the server costs the same anyway.
