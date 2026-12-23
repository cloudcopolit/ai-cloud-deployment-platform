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

Production starts protected. The others are off until somebody turns them on. Only an owner can turn off a protection or the rule of two people.

## Destroy an environment

**Destroy** deletes everything the environment has, completely, and proves that nothing is left. Production keeps a last snapshot of the database if its settings say so. Destroying needs the name of the environment typed out.
