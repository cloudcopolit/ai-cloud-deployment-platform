---
title: Use CloudPilot from Claude, Cursor or another assistant
summary: Let an assistant you already use look at your environments and suggest changes, without giving it a password or the right to approve.
---

## What an assistant can do here

An assistant that speaks MCP, the Model Context Protocol, can use CloudPilot as a tool. You ask it "why is staging slow?" or "is production too large?" where you already work, and it looks.

It can list your environments, read their settings, deployments, alerts, metrics and advice, and search this guide. If you allow it, it can also suggest a change: it saves the new size and makes a plan. **It cannot approve a plan, destroy anything, or read the value of a variable.** The plan waits on its page here, with its price, until a person decides.

## Connect Claude Code

Run this in a terminal. The address stands on the page of your team, under **Assistant**, ready to copy.

```
claude mcp add --transport http cloudpilot https://your-cloudpilot-address/mcp
```

Then type `/mcp` in Claude Code and choose **cloudpilot**. Your browser opens, you see what asks and what for, and you allow it. There is no key to copy.

## Connect Claude, Cursor or another app

Add a connector, or an MCP server, in the settings of the app and give it the address from the page of your team, under **Assistant**. Choose HTTP if it asks for the kind. When it connects, the page **Let … into CloudPilot?** opens in your browser.

Look at two lines on that page before you allow anything:

- **Who it is.** Some apps have a page about themselves, and then its address stands there. Others only say their name, which proves nothing.
- **Where its key goes.** Either an address on the internet, or a program on your computer. If you did not start this yourself a moment ago, do not allow it.

## Decide what it may see

An app acts for the person who connected it, in one team, and never sees more than that person. Restricted environments stay restricted. Lines of logs are closed until an admin allows, in the settings of the environment, that a language model reads them. That is the same switch as for our own assistant.

What an app reads goes to the company behind it. CloudPilot does not choose that company and has no contract with it: you do.

Members can connect apps only after an admin or owner allowed it, on the page of the team under **Assistant**. It is off at the beginning. Switching it off again stops every app that a member connected.

## End a connection

The page of the team lists every connected app, who connected it and since when. **Disconnect…** takes effect at once. A connection also ends when nobody used it for 30 days, a year after it was made, and when the person leaves the team.

The activity log names the app next to the person for everything it changed.

## Connect without a browser

A program that runs by itself can use a token instead. Make one under **Tokens** and send it as `Authorization: Bearer` to the same address. With the right to deploy it can make plans; no tool here approves one, whatever the token may do elsewhere.
