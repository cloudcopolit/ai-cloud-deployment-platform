---
title: Variables and secrets
summary: Where values are kept, which ones CloudPilot sets, and when a change takes effect.
---

## Variables and secrets

A variable is a plain setting and can be read again. A secret cannot: its value goes to AWS Secrets Manager in your account, or is sealed so that only your server can open it. CloudPilot keeps the name.

## Variables CloudPilot sets

- `PORT`: where your service has to listen.
- `APP_URL`: the address of the environment.
- `DATABASE_URL`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`: with a database.
- `REDIS_URL`, `REDIS_HOST`, `REDIS_PORT`: with a cache.
- With several services, each finds the others by a variable such as `API_URL`.

You cannot set these yourself.

## When your code uses another name

Write the name CloudPilot uses between two braces, and the real value is put there when the application starts:

- `POSTGRES_SERVER` = `{{DB_HOST}}`
- `SPRING_DATASOURCE_URL` = `jdbc:postgresql://{{DB_HOST}}:{{DB_PORT}}/{{DB_NAME}}`
- `POSTGRES_PASSWORD` = `{{DB_PASSWORD}}`
- `NEXTAUTH_URL` = `{{APP_URL}}`, `DJANGO_ALLOWED_HOSTS` = `{{APP_HOST}}`

`{{DB_PASSWORD}}` and `{{DATABASE_URL}}` have to be the whole value, because they go from Secrets Manager to your application without passing through anything else. This works in your AWS account; on your own server, write the value itself.

## Which variables are asked for

Those your code reads and has no value of its own for. Names with a default in the code are listed below the table, and you may leave them alone. For names whose meaning is clear, CloudPilot offers the value, or makes up a long random secret that nobody gets to see.

## When a change takes effect

With the next deployment. A release keeps the values it was made with, so going back to an earlier release brings its values back too. The page says when the running release still has older values.

## Values that are built into a site

Names that start with `NEXT_PUBLIC_`, `VITE_` or `REACT_APP_` are written into the files a browser downloads. Everybody can read them. Never put a secret there.
