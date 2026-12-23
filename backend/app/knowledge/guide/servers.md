---
title: Connect your own server
summary: The install command, what it puts on the machine, firewall, backups and removal.
---

## What you need

A Linux server with at least 1 GB of memory and root access. Supported operating systems are Ubuntu 22.04, 24.04 or 26.04, Debian 12 or 13, or RHEL, Rocky or AlmaLinux 8, 9 or 10, on an amd64 or arm64 processor. It has to reach the internet over HTTPS. It does not need a public address.

## Install the agent

Open **Servers**, give the server a name and press **Add server**. Run the command it shows on the server. The key in it works once and for 30 minutes. The command installs Docker when it is missing, and a small program, the CloudPilot agent, as a service. Before it installs the agent it checks with `openssl` that CloudPilot signed it; if not, nothing is installed.

## What the agent does

It opens no port, except on the main server of an application on several servers. It asks CloudPilot for work every few seconds and does only what is signed for this server, approved by your team, and not done before. A plan describes containers; it cannot contain a command for the server.

When somebody opens **Logs** or **Metrics**, the agent also answers with lines and numbers of the applications CloudPilot runs there. That changes nothing, and it does not read anything else of the server.

## Update the agent

The page of the server says when a newer agent is out. Run `sudo cloudpilot-agent update` on the server. It replaces itself only with a newer version that CloudPilot signed, and your applications go on running.

## Firewall and domains

An environment without a domain answers on a port of its own, without HTTPS. The page shows which port to open. With a domain, open ports 80 and 443 and point the domain to the server: the certificate is made and renewed by itself.

## One application on several servers

When one server is too small, or when a new version should not depend on one machine alone, open the environment, then **Size and access**, and choose up to four **More servers**. They count from the next deployment on, with one approval for all of them.

- The first server stays the main one. It has the address, the database, the cache, the backups and the workers. The others run copies of what answers visitors. The number of copies is spread over all of them, at least one on each.
- The main server builds the version once and gives it to the others. Visitors move to it only when it answers on every server; if it fails on one, everybody keeps the version before.
- The others call the main server on one port, which the page and the plan name. Open it for them in the firewall in front of the main server. The connection is encrypted, and only the servers in the plan are let in. If your servers have a private network, enter the address there under **Servers**, **Address for your other servers**.
- When one of the others is off, visitors go to the rest. When the main server is off, the application is off. If you need more than that, run it on AWS.

All of them need the same kind of processor, and an agent that is up to date. If you remove a server from CloudPilot, deploy again, so that the main server no longer lets it in.

## More copies when it is busy

Under **Size and access**, turn on **Start more copies when they are busy** and choose the most. When the copies use most of their processor for two minutes, the agent starts another one, as long as the server has memory for it. After ten quiet minutes they stop again, one by one. It is off until you turn it on, and nobody has to approve each copy: you approve the most with the plan.

## Backups of the database

The agent saves each database every day, before every release and before the environment is destroyed. The files are in `/var/backups/cloudpilot` on the same machine. Copy them to another place: a broken disk takes both.

## Restore a backup

On the server, run `cloudpilot-agent status` for the name of the environment, then `cloudpilot-agent restore <name> <file>`. What is there now is saved first.

## Remove a server

Remove it in CloudPilot and it loses access at once. Your applications keep running. `cloudpilot-agent uninstall` on the server removes the agent itself.
