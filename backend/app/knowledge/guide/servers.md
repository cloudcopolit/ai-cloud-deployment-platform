---
title: Connect your own server
summary: The install command, what it puts on the machine, firewall, backups and removal.
---

## What you need

A Linux server with at least 1 GB of memory and root access. Supported operating systems are Ubuntu 22.04, 24.04 or 26.04, Debian 12 or 13, or RHEL, Rocky or AlmaLinux 8, 9 or 10, on an amd64 or arm64 processor. It has to reach the internet over HTTPS. It does not need a public address.

## Install the agent

Open **Servers**, give the server a name and press **Add server**. Run the command it shows on the server. The key in it works once and for 30 minutes. The command installs Docker when it is missing, and a small program, the CloudPilot agent, as a service. Before it installs the agent it checks with `openssl` that CloudPilot signed it; if not, nothing is installed.

## What the agent does

It opens no port. It asks CloudPilot for work every few seconds and does only what is signed for this server, approved by your team, and not done before. A plan describes containers; it cannot contain a command for the server.

When somebody opens **Logs** or **Metrics**, the agent also answers with lines and numbers of the applications CloudPilot runs there. That changes nothing, and it does not read anything else of the server.

## Update the agent

The page of the server says when a newer agent is out. Run `sudo cloudpilot-agent update` on the server. It replaces itself only with a newer version that CloudPilot signed, and your applications go on running.

## Firewall and domains

An environment without a domain answers on a port of its own, without HTTPS. The page shows which port to open. With a domain, open ports 80 and 443 and point the domain to the server: the certificate is made and renewed by itself.

## Backups of the database

The agent saves each database every day, before every release and before the environment is destroyed. The files are in `/var/backups/cloudpilot` on the same machine. Copy them to another place: a broken disk takes both.

## Restore a backup

On the server, run `cloudpilot-agent status` for the name of the environment, then `cloudpilot-agent restore <name> <file>`. What is there now is saved first.

## Remove a server

Remove it in CloudPilot and it loses access at once. Your applications keep running. `cloudpilot-agent uninstall` on the server removes the agent itself.
