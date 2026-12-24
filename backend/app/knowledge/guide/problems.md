---
title: When something goes wrong
summary: What each error means and what to do about it.
---

## Is something wrong with CloudPilot itself?

The [status page](/status) says how each part of CloudPilot is doing, what we are working on and what is planned. While something goes on, a line on top of every page says so. Your applications do not depend on it: they run in your AWS account or on your server, and go on when CloudPilot does not answer.

## REPOSITORY_NOT_FOUND: GitHub or GitLab does not show the repository

It was renamed, deleted, or it is private and CloudPilot has no access. At GitHub, install the CloudPilot GitHub App on it. At GitLab, connect an account that may read it. If it has a new name, connect it again.

## HOST_UNAUTHORIZED: GitHub or GitLab refused CloudPilot

At GitHub, the App was removed or lost a permission. Open its settings there and give the repository back. At GitLab, the connection ended: it was disconnected here or there, or the member who connected it left the team. Whoever may read the project connects GitLab under Members and access, and then reads the repository again on its page.

## HOST_RATE_LIMITED: too many requests to GitHub or GitLab

Both allow only so many requests in a time. At GitHub, all public repositories without our App share a small allowance: try again in an hour, or install the App. At GitLab, wait a few minutes.

## REPOSITORY_TOO_LARGE: the repository has too many files

Analysis reads up to a limit. Remove generated files or dependencies from the repository, such as `node_modules` or build output.

## REQUIRED_INFO_MISSING: a question is open

The analysis needs an answer only you have. Open it and answer the question; it then goes on.

## UNSUPPORTED_STACK: CloudPilot cannot deploy this yet

The analysis found something it has no tested way to run. The page names it. Adding a Dockerfile of your own is often enough.

## JOB_TIMEOUT, WORKER_LOST, STAGE_TIMEOUT: the analysis stopped

It took too long, or the process that ran it was replaced. Start it again. If it happens twice with the same commit, tell support its id.

## JOB_CANCELLED: the analysis was cancelled

Somebody stopped it. Start it again if you still need it.

## INTERNAL_ERROR, PERSISTENCE_FAILED, SCHEMA_VALIDATION_FAILED: a mistake of ours

Nothing was changed in your account. Try again, and tell support the id of the analysis if it stays.

## LLM_TIMEOUT, LLM_UNAVAILABLE, LLM_INVALID_OUTPUT: no answer from the language model

Rules do the analysis; a model only helps with unclear cases. Start it again later, or answer the open question yourself.

## AWS_DISCOVERY_FAILED: CloudPilot could not look into the account

Check under **AWS accounts** whether the connection is still active.

## SOURCE_UNAVAILABLE, SOURCE_FETCH_FAILED: the source could not be fetched

GitHub or GitLab did not give the commit. The branch was perhaps rewritten or the access ended. Check that the commit still exists, then deploy again.

## SOURCE_UPLOAD_FAILED: the source did not reach your account

The address for the upload is valid for an hour. Deploy again.

## SOURCE_REFUSED: the archive was not safe to use

It is larger than the limit, or holds links that lead out of the repository. The message says which file.

## BUILD_FAILED: the image was not built

The end of the build's output is in the step. Usual reasons: a dependency that needs a system package, a lock file that does not fit the manifest, or a file that is not in the repository. Build the same commit on your own machine with `docker build .` to compare. **Too many requests** means the limit of Docker Hub: see [base images](aws.md#base-images-from-docker-hub).

## RESULT_MISSING: the build left nothing behind

It ended without an image. Deploy again; if it stays, tell support.

## SECRET_VERSION_GONE: the values of that release are gone

AWS deletes old versions of a secret after a while. Deploy the version you want as a new release, with today's values.

## PLAN_FAILED: the plan could not be made

The step shows OpenTofu's message. Often a quota of the AWS account is reached, or something with the same name exists already. After you changed that, deploy again.

## POLICY_VIOLATION: the plan breaks a rule

The page lists the rule. Change the settings of the environment, for example the budget or the size, and deploy again. On your own server it is usually too little memory, a port that another program uses, or a system that is not supported.

## APPROVAL_INVALID: the approval does not count any more

It ended, or the plan is not the one that was approved. Deploy again and approve the new plan.

## PLAN_HASH_MISMATCH: the stored plan is another one

Nothing was applied. This should not happen: somebody changed the file in the bucket. Look into CloudTrail, then deploy again.

## ENVIRONMENT_ASLEEP: it was outside of its working hours

A release starts an environment that sleeps, and waits up to 25 minutes for its database. This time the database did not start. Nothing was changed. Look at it in the RDS console of your account: a backup or maintenance may still run. Then deploy again.

## APPLY_FAILED: AWS refused a change

The step shows the message of AWS. Some resources can exist already. Deploy again to continue from there, or destroy the environment. Common reasons are quotas and a type of machine that the region does not have.

## RELEASE_COMMAND_FAILED: the command before the release failed

Usually a database migration. Its output is in the step. The old release keeps running. Fix the migration, push, and deploy again.

## ROLLOUT_FAILED, RELEASE_NOT_HEALTHY: the new release never answered

The old one is serving again. Look at the output of the container in the step. Usual reasons: the service listens on another port than `PORT`, listens on `localhost` only, needs a variable that is not set, or takes longer to start than the check waits.

## EDGE_TIMEOUT: CloudFront needs very long

The new files or settings are ready, but CloudFront did not bring them to all its places within 20 minutes. It goes on by itself, and some visitors see the release before until then. Look at the state of the distribution in the CloudFront console. When it says **Deployed**, everybody has the new release.

## HEALTH_CHECK_FAILED: it runs, and does not answer from outside

At AWS, open the address yourself; the health path may need a sign-in or may answer with an error. On your own server, open the port in the firewall of the machine and of its provider, and check that the domain leads to the server.

## RUNNER_LOST, RUNNER_ERROR, WORKER_ERROR: the process that deployed stopped

The page says whether something had been changed already. If not, deploy again. If so, deploy again to continue, or destroy the environment.

## ACCOUNT_NOT_ACTIVE: the AWS account is not connected

The stack was deleted or the role changed. Open **AWS accounts** and [connect it again](aws.md#how-to-connect).

## DESTROY_FAILED, RESOURCES_REMAIN: something is still there

The page lists what. Destroy again: some resources need another minute. A resource that somebody created by hand inside the environment has to be deleted by hand.

## SERVER_UNKNOWN, SERVER_DID_NOT_ANSWER: the server is silent

On the server, look at `systemctl status cloudpilot-agent` and `journalctl -u cloudpilot-agent`. It needs HTTPS to the internet and a clock that is right to a few minutes. Applications go on running meanwhile. When it is back, deploy again.

## ORDER_REFUSED: the server did not accept the order

The order was too old, was done before, or is not what somebody approved. Deploy again. If it stays, update the agent by running the install command again.

## PREPARE_FAILED, SERVER_FAILED, SERVER_STEP_FAILED: the server could not finish

The message says what Docker answered. Often the disk is full: `docker system df` shows what uses it.

## OTHER_SERVER_FAILED: one of several servers did not take part

An application on several servers gets a new version everywhere or nowhere. The message names the server and what it said. If it **does not call CloudPilot**, see whether it is on; if it will not come back, take it out under **Size and access**, **More servers**, and deploy again. If it **does not reach the main server**, open the port the page names in the firewall in front of the main server. Visitors stayed with the version before.

## SECRET_UNREADABLE: the server cannot open a secret

It was sealed for another key, for example before the server was set up again. Enter the value again and deploy.

## SUPERSEDED: a newer deployment took its place

Nothing is wrong. An environment changes one deployment at a time, and the newest wins.

## CANCELLED, REJECTED: somebody stopped it

The audit log says who and why.
