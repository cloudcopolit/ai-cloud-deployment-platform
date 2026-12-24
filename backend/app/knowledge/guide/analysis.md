---
title: The analysis
summary: What is read, what is asked, and where the Dockerfile comes from.
---

## What the analysis reads

It reads the files of one commit: manifests such as `package.json` or `requirements.txt`, Dockerfiles, Compose files, configuration and the code that starts servers or reads variables. Every finding names the file, and usually the line, it comes from. Nothing is executed.

## When it asks a question

Some things are not in the code, for example which of two databases to create. The analysis stops as **Blocked** and shows the question, with the possible answers when there are only a few. Your answer starts it again, and later commits of the same branch use the same answers.

## Repositories without a Dockerfile

CloudPilot writes a Dockerfile by fixed rules for Node.js, Python, Go, Java, Ruby, PHP, .NET, Rust and static sites. The page shows it before anything is built, with the reason for each line. It is not committed to your repository. If you want to change it, add a Dockerfile of your own: yours is always used first.

## Applications of many services

When a repository has a Compose file or Kubernetes manifests, the analysis reads how the containers belong together: up to sixty of them, their order, the names they call each other by, and the stores they need. The files for production come first. When there are several descriptions, a question lets you choose another one.

What only helps developers, such as a mail catcher or a database browser, is left out, and the page says so. PostgreSQL, MySQL and Redis become services that Amazon runs. Kafka, RabbitMQ and other stores run in a container, and their data ends with that container.

## Make the code ready

Some code can start on AWS and still not work there, for example when it looks for its database at `localhost`. **Make the code ready** shows the change for each such finding. Take it as a patch, or as a pull request when CloudPilot may write to the repository. Nothing is merged for you.

## Private dependencies and submodules

Submodules on GitHub or GitLab are fetched when they are public. Files in Git LFS are not fetched; the build gets the small pointer files instead, and the analysis warns about it.
