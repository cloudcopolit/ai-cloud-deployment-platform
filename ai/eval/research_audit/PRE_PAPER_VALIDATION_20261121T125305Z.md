# CloudPilot — Pre-paper audit and validation
Date: Sat Nov 21 12:53:05 PM UTC 2026
Directory: /media/bakhom/New Volume/grad_draft/ai-cloud-deployment-platform/ai


## 1. Git and repository state

 M src/cloudpilot_ai/analysis/ambiguity.py
 M src/cloudpilot_ai/analysis/assemble.py
 M src/cloudpilot_ai/llm/gateway.py
 M src/cloudpilot_ai/llm/providers.py
 M tests/test_llm.py
 M ../backend/app/core/config.py
 M ../backend/app/integrations/llm.py
 M ../docker-compose.yml
?? ../ai.zip
?? ai_review_dump.txt
?? cloudpilot_batch1_audit.zip
?? cloudpilot_batch1_audit/
?? cloudpilot_batch1_changes/
?? eval/benchmark_clones/
?? eval/benchmark_v2/
?? eval/benchmark_v3/
?? eval/diagnose_candidates.py
?? eval/diagnostics_candidates_20261118_162540/
?? eval/diagnostics_candidates_20261118_163654/
?? eval/diagnostics_candidates_20261118_164542/
?? eval/recover_benchmarks.py
?? eval/research_audit/
?? eval/results/eval-20261118.json
?? eval/results_corrected_baseline/
?? eval/results_post_dotnet_fix_20261118/
?? eval/results_v2_pilot/
?? eval/results_v2_rescue_candidate_v3/
?? eval/results_verified/
?? eval/retry_failed_benchmarks.py
?? eval/run_v2_pilot.py
?? eval/selective_eval.py
?? eval/v2_candidate_details.txt
?? eval/v2_candidate_evidence.txt
?? eval/v2_final_evidence_review.txt
?? inspect_cloudpilot_zip.py
?? src/cloudpilot_ai.egg-info/
?? tests/test_phase1_regressions.py
?? tests/test_selective_eval.py
?? tools/
?? ../ai_latest.zip
?? ../cloudpilot_claude_handoff_20261118_224633.zip
?? ../cloudpilot_claude_handoff_20261118_224633/
?? ../cloudpilot_phase1_phase2_context.txt
?? ../cloudpilot_phase1_phase2_latest_status.txt
?? ../cloudpilot_project.zip
?? ../cloudpilot_recovery_bundle.txt
?? ../eval/
phase1-validation-fixes
684736aeedbf2daa9bf875447a3f50ffca9d6e55
684736a fix analysis: filter LLM ambiguity candidates


## 2. Research artifacts inventory

eval/benchmark_clones/brocoders_nestjs-boilerplate/.all-contributorsrc
eval/benchmark_clones/brocoders_nestjs-boilerplate/CHANGELOG.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/CLAUDE.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/CODE_OF_CONDUCT.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/commitlint.config.js
eval/benchmark_clones/brocoders_nestjs-boilerplate/docker-compose.document.ci.yaml
eval/benchmark_clones/brocoders_nestjs-boilerplate/docker-compose.document.test.yaml
eval/benchmark_clones/brocoders_nestjs-boilerplate/docker-compose.document.yaml
eval/benchmark_clones/brocoders_nestjs-boilerplate/docker-compose.generators-relational.test.yaml
eval/benchmark_clones/brocoders_nestjs-boilerplate/docker-compose.relational.ci.yaml
eval/benchmark_clones/brocoders_nestjs-boilerplate/docker-compose.relational.test.yaml
eval/benchmark_clones/brocoders_nestjs-boilerplate/docker-compose.yaml
eval/benchmark_clones/brocoders_nestjs-boilerplate/Dockerfile
eval/benchmark_clones/brocoders_nestjs-boilerplate/.dockerignore
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/architecture.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/auth.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/automatic-update-dependencies.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/benchmarking.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/cli.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/database.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/file-uploading.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/installing-and-running.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/introduction.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/readme.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/serialization.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/tests.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/docs/translations.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/document.Dockerfile
eval/benchmark_clones/brocoders_nestjs-boilerplate/document.e2e.Dockerfile
eval/benchmark_clones/brocoders_nestjs-boilerplate/document.test.Dockerfile
eval/benchmark_clones/brocoders_nestjs-boilerplate/env-example-document
eval/benchmark_clones/brocoders_nestjs-boilerplate/env-example-relational
eval/benchmark_clones/brocoders_nestjs-boilerplate/eslint.config.mjs
eval/benchmark_clones/brocoders_nestjs-boilerplate/.git/config
eval/benchmark_clones/brocoders_nestjs-boilerplate/.git/description
eval/benchmark_clones/brocoders_nestjs-boilerplate/.git/HEAD
eval/benchmark_clones/brocoders_nestjs-boilerplate/.gitignore
eval/benchmark_clones/brocoders_nestjs-boilerplate/.git/index
eval/benchmark_clones/brocoders_nestjs-boilerplate/.git/packed-refs
eval/benchmark_clones/brocoders_nestjs-boilerplate/.husky/commit-msg
eval/benchmark_clones/brocoders_nestjs-boilerplate/.husky/pre-commit
eval/benchmark_clones/brocoders_nestjs-boilerplate/.hygen.js
eval/benchmark_clones/brocoders_nestjs-boilerplate/.install-scripts/index.ts
eval/benchmark_clones/brocoders_nestjs-boilerplate/LICENSE
eval/benchmark_clones/brocoders_nestjs-boilerplate/maildev.Dockerfile
eval/benchmark_clones/brocoders_nestjs-boilerplate/nest-cli.json
eval/benchmark_clones/brocoders_nestjs-boilerplate/.nvmrc
eval/benchmark_clones/brocoders_nestjs-boilerplate/package.json
eval/benchmark_clones/brocoders_nestjs-boilerplate/package-lock.json
eval/benchmark_clones/brocoders_nestjs-boilerplate/.prettierrc
eval/benchmark_clones/brocoders_nestjs-boilerplate/Procfile
eval/benchmark_clones/brocoders_nestjs-boilerplate/README.md
eval/benchmark_clones/brocoders_nestjs-boilerplate/relational.e2e.Dockerfile
eval/benchmark_clones/brocoders_nestjs-boilerplate/relational.test.Dockerfile
eval/benchmark_clones/brocoders_nestjs-boilerplate/renovate.json
eval/benchmark_clones/brocoders_nestjs-boilerplate/src/app.module.ts
eval/benchmark_clones/brocoders_nestjs-boilerplate/src/main.ts
eval/benchmark_clones/brocoders_nestjs-boilerplate/startup.document.ci.sh
eval/benchmark_clones/brocoders_nestjs-boilerplate/startup.document.dev.sh
eval/benchmark_clones/brocoders_nestjs-boilerplate/startup.document.test.sh
eval/benchmark_clones/brocoders_nestjs-boilerplate/startup.relational.ci.sh
eval/benchmark_clones/brocoders_nestjs-boilerplate/startup.relational.dev.sh
eval/benchmark_clones/brocoders_nestjs-boilerplate/startup.relational.test.sh
eval/benchmark_clones/brocoders_nestjs-boilerplate/test/jest-e2e.json
eval/benchmark_clones/brocoders_nestjs-boilerplate/tsconfig.build.json
eval/benchmark_clones/brocoders_nestjs-boilerplate/tsconfig.json
eval/benchmark_clones/brocoders_nestjs-boilerplate/.vscode/extensions.json
eval/benchmark_clones/brocoders_nestjs-boilerplate/.vscode/settings.json
eval/benchmark_clones/brocoders_nestjs-boilerplate/wait-for-it.sh
eval/benchmark_clones/Delivery-Plus0_delivery-plus/assets/icon.png
eval/benchmark_clones/Delivery-Plus0_delivery-plus/assets/logo_nest.png
eval/benchmark_clones/Delivery-Plus0_delivery-plus/assets/logo.png
eval/benchmark_clones/Delivery-Plus0_delivery-plus/CLAUDE.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/clients/kit-manifest.json
eval/benchmark_clones/Delivery-Plus0_delivery-plus/clients/README.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/CODE_OF_CONDUCT.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.coderabbit.yaml
eval/benchmark_clones/Delivery-Plus0_delivery-plus/CONTRIBUTING.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docker-compose.base.yml
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docker-compose.dev.yml
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docker-compose.e2e.yml
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docker-compose.prod.yml
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docker-compose.test.yml
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docker-compose.yml
eval/benchmark_clones/Delivery-Plus0_delivery-plus/Dockerfile
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.dockerignore
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docs/api-testing.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docs/architecture.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docs/deployment.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docs/e2e.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docs/project-structure.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docs/README.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/docs/services.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.env.example
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.eslintrc.json
eval/benchmark_clones/Delivery-Plus0_delivery-plus/gateway-main.txt
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.gitattributes
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.git/config
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.git/description
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.git/FETCH_HEAD
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.git/HEAD
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.github/CODEOWNERS
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.github/dependabot.yml
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.github/PULL_REQUEST_TEMPLATE.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.gitignore
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.git/index
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.git/packed-refs
eval/benchmark_clones/Delivery-Plus0_delivery-plus/LICENSE
eval/benchmark_clones/Delivery-Plus0_delivery-plus/package.json
eval/benchmark_clones/Delivery-Plus0_delivery-plus/package-lock.json
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.prettierrc
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/00-INDEX.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/01-project-overview.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/02-system-architecture.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/03-service-map.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/04-database-design.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/05-event-driven-design.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/06-api-gateway.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/07-auth-and-security.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/08-docker-and-infra.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/09-shared-package.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/10-conventions-and-patterns.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/11-testing-strategy.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/12-environment-and-setup.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/13-known-issues-and-gotchas.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/14-glossary.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/15-media-and-storage.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/.project-context/16-current-state.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/README.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/scripts/bootstrap-admin.ts
eval/benchmark_clones/Delivery-Plus0_delivery-plus/scripts/e2e.ts
eval/benchmark_clones/Delivery-Plus0_delivery-plus/scripts/generate-public-openapi.ts
eval/benchmark_clones/Delivery-Plus0_delivery-plus/scripts/kafka-dlq.ts
eval/benchmark_clones/Delivery-Plus0_delivery-plus/scripts/seed-demo.ts
eval/benchmark_clones/Delivery-Plus0_delivery-plus/scripts/seed-e2e.ts
eval/benchmark_clones/Delivery-Plus0_delivery-plus/scripts/seed.ts
eval/benchmark_clones/Delivery-Plus0_delivery-plus/scripts/typeorm-migration-runner.js
eval/benchmark_clones/Delivery-Plus0_delivery-plus/scripts/validate-public-openapi.ts
eval/benchmark_clones/Delivery-Plus0_delivery-plus/SECURITY.md
eval/benchmark_clones/Delivery-Plus0_delivery-plus/setup-gateway.ps1
eval/benchmark_clones/Delivery-Plus0_delivery-plus/shared/jest.config.js
eval/benchmark_clones/Delivery-Plus0_delivery-plus/shared/package.json
eval/benchmark_clones/Delivery-Plus0_delivery-plus/shared/tsconfig.json
eval/benchmark_clones/Delivery-Plus0_delivery-plus/start-e2e.ps1
eval/benchmark_clones/Delivery-Plus0_delivery-plus/start-e2e.sh
eval/benchmark_clones/Delivery-Plus0_delivery-plus/tsconfig.base.json
eval/benchmark_clones/dockersamples_example-voting-app/architecture.excalidraw.png
eval/benchmark_clones/dockersamples_example-voting-app/docker-compose.images.yml
eval/benchmark_clones/dockersamples_example-voting-app/docker-compose.yml
eval/benchmark_clones/dockersamples_example-voting-app/docker-stack.yml
eval/benchmark_clones/dockersamples_example-voting-app/.gitattributes
eval/benchmark_clones/dockersamples_example-voting-app/.git/config
eval/benchmark_clones/dockersamples_example-voting-app/.git/description
eval/benchmark_clones/dockersamples_example-voting-app/.git/HEAD
eval/benchmark_clones/dockersamples_example-voting-app/.github/dependabot.yml
eval/benchmark_clones/dockersamples_example-voting-app/.github/ISSUE_TEMPLATE
eval/benchmark_clones/dockersamples_example-voting-app/.gitignore
eval/benchmark_clones/dockersamples_example-voting-app/.git/index
eval/benchmark_clones/dockersamples_example-voting-app/.git/packed-refs
eval/benchmark_clones/dockersamples_example-voting-app/healthchecks/postgres.sh
eval/benchmark_clones/dockersamples_example-voting-app/healthchecks/redis.sh
eval/benchmark_clones/dockersamples_example-voting-app/k8s-specifications/db-deployment.yaml
eval/benchmark_clones/dockersamples_example-voting-app/k8s-specifications/db-service.yaml
eval/benchmark_clones/dockersamples_example-voting-app/k8s-specifications/redis-deployment.yaml
eval/benchmark_clones/dockersamples_example-voting-app/k8s-specifications/redis-service.yaml
eval/benchmark_clones/dockersamples_example-voting-app/k8s-specifications/result-deployment.yaml
eval/benchmark_clones/dockersamples_example-voting-app/k8s-specifications/result-service.yaml
eval/benchmark_clones/dockersamples_example-voting-app/k8s-specifications/vote-deployment.yaml
eval/benchmark_clones/dockersamples_example-voting-app/k8s-specifications/vote-service.yaml
eval/benchmark_clones/dockersamples_example-voting-app/k8s-specifications/worker-deployment.yaml
eval/benchmark_clones/dockersamples_example-voting-app/LICENSE
eval/benchmark_clones/dockersamples_example-voting-app/MAINTAINERS
eval/benchmark_clones/dockersamples_example-voting-app/README.md
eval/benchmark_clones/dockersamples_example-voting-app/result/docker-compose.test.yml
eval/benchmark_clones/dockersamples_example-voting-app/result/Dockerfile
eval/benchmark_clones/dockersamples_example-voting-app/result/.dockerignore
eval/benchmark_clones/dockersamples_example-voting-app/result/package.json
eval/benchmark_clones/dockersamples_example-voting-app/result/package-lock.json
eval/benchmark_clones/dockersamples_example-voting-app/result/server.js
eval/benchmark_clones/dockersamples_example-voting-app/seed-data/Dockerfile
eval/benchmark_clones/dockersamples_example-voting-app/seed-data/generate-votes.sh
eval/benchmark_clones/dockersamples_example-voting-app/seed-data/make-data.py
eval/benchmark_clones/dockersamples_example-voting-app/vote/app.py
eval/benchmark_clones/dockersamples_example-voting-app/vote/Dockerfile
eval/benchmark_clones/dockersamples_example-voting-app/vote/requirements.txt
eval/benchmark_clones/dockersamples_example-voting-app/.vscode/launch.json
eval/benchmark_clones/dockersamples_example-voting-app/worker/Dockerfile
eval/benchmark_clones/dockersamples_example-voting-app/worker/Program.cs
eval/benchmark_clones/dockersamples_example-voting-app/worker/Worker.csproj
eval/benchmark_clones/expressjs_express/.editorconfig
eval/benchmark_clones/expressjs_express/.eslintignore
eval/benchmark_clones/expressjs_express/.eslintrc.yml
eval/benchmark_clones/expressjs_express/examples/README.md
eval/benchmark_clones/expressjs_express/.git/config
eval/benchmark_clones/expressjs_express/.git/description
eval/benchmark_clones/expressjs_express/.git/HEAD
eval/benchmark_clones/expressjs_express/.github/dependabot.yml
eval/benchmark_clones/expressjs_express/.gitignore
eval/benchmark_clones/expressjs_express/.git/index
eval/benchmark_clones/expressjs_express/.git/packed-refs
eval/benchmark_clones/expressjs_express/History.md
eval/benchmark_clones/expressjs_express/index.js
eval/benchmark_clones/expressjs_express/lib/application.js
eval/benchmark_clones/expressjs_express/lib/express.js
eval/benchmark_clones/expressjs_express/lib/request.js
eval/benchmark_clones/expressjs_express/lib/response.js
eval/benchmark_clones/expressjs_express/lib/utils.js
eval/benchmark_clones/expressjs_express/lib/view.js
eval/benchmark_clones/expressjs_express/LICENSE
eval/benchmark_clones/expressjs_express/.npmrc
eval/benchmark_clones/expressjs_express/package.json
eval/benchmark_clones/expressjs_express/Readme.md
eval/benchmark_clones/expressjs_express/test/app.all.js
eval/benchmark_clones/expressjs_express/test/app.engine.js
eval/benchmark_clones/expressjs_express/test/app.head.js
eval/benchmark_clones/expressjs_express/test/app.js
eval/benchmark_clones/expressjs_express/test/app.listen.js
eval/benchmark_clones/expressjs_express/test/app.locals.js
eval/benchmark_clones/expressjs_express/test/app.options.js
eval/benchmark_clones/expressjs_express/test/app.param.js
eval/benchmark_clones/expressjs_express/test/app.render.js
eval/benchmark_clones/expressjs_express/test/app.request.js
eval/benchmark_clones/expressjs_express/test/app.response.js
eval/benchmark_clones/expressjs_express/test/app.route.js
eval/benchmark_clones/expressjs_express/test/app.router.js
eval/benchmark_clones/expressjs_express/test/app.routes.error.js
eval/benchmark_clones/expressjs_express/test/app.use.js
eval/benchmark_clones/expressjs_express/test/config.js
eval/benchmark_clones/expressjs_express/test/exports.js
eval/benchmark_clones/expressjs_express/test/express.json.js
eval/benchmark_clones/expressjs_express/test/express.raw.js
eval/benchmark_clones/expressjs_express/test/express.static.js
eval/benchmark_clones/expressjs_express/test/express.text.js
eval/benchmark_clones/expressjs_express/test/express.urlencoded.js
eval/benchmark_clones/expressjs_express/test/middleware.basic.js
eval/benchmark_clones/expressjs_express/test/regression.js
eval/benchmark_clones/expressjs_express/test/req.acceptsCharsets.js
eval/benchmark_clones/expressjs_express/test/req.acceptsEncodings.js
eval/benchmark_clones/expressjs_express/test/req.accepts.js
eval/benchmark_clones/expressjs_express/test/req.acceptsLanguages.js
eval/benchmark_clones/expressjs_express/test/req.baseUrl.js
eval/benchmark_clones/expressjs_express/test/req.fresh.js
eval/benchmark_clones/expressjs_express/test/req.get.js
eval/benchmark_clones/expressjs_express/test/req.host.js
eval/benchmark_clones/expressjs_express/test/req.hostname.js
eval/benchmark_clones/expressjs_express/test/req.ip.js
eval/benchmark_clones/expressjs_express/test/req.ips.js
eval/benchmark_clones/expressjs_express/test/req.is.js
eval/benchmark_clones/expressjs_express/test/req.path.js
eval/benchmark_clones/expressjs_express/test/req.protocol.js
eval/benchmark_clones/expressjs_express/test/req.query.js
eval/benchmark_clones/expressjs_express/test/req.range.js
eval/benchmark_clones/expressjs_express/test/req.route.js
eval/benchmark_clones/expressjs_express/test/req.secure.js
eval/benchmark_clones/expressjs_express/test/req.signedCookies.js
eval/benchmark_clones/expressjs_express/test/req.stale.js
eval/benchmark_clones/expressjs_express/test/req.subdomains.js
eval/benchmark_clones/expressjs_express/test/req.xhr.js
eval/benchmark_clones/expressjs_express/test/res.append.js
eval/benchmark_clones/expressjs_express/test/res.attachment.js
eval/benchmark_clones/expressjs_express/test/res.clearCookie.js
eval/benchmark_clones/expressjs_express/test/res.cookie.js
eval/benchmark_clones/expressjs_express/test/res.download.js
eval/benchmark_clones/expressjs_express/test/res.format.js
eval/benchmark_clones/expressjs_express/test/res.get.js
eval/benchmark_clones/expressjs_express/test/res.json.js
eval/benchmark_clones/expressjs_express/test/res.jsonp.js
eval/benchmark_clones/expressjs_express/test/res.links.js
eval/benchmark_clones/expressjs_express/test/res.locals.js
eval/benchmark_clones/expressjs_express/test/res.location.js
eval/benchmark_clones/expressjs_express/test/res.redirect.js
eval/benchmark_clones/expressjs_express/test/res.render.js
eval/benchmark_clones/expressjs_express/test/res.sendFile.js
eval/benchmark_clones/expressjs_express/test/res.send.js
eval/benchmark_clones/expressjs_express/test/res.sendStatus.js
eval/benchmark_clones/expressjs_express/test/res.set.js
eval/benchmark_clones/expressjs_express/test/res.status.js
eval/benchmark_clones/expressjs_express/test/res.type.js
eval/benchmark_clones/expressjs_express/test/res.vary.js
eval/benchmark_clones/expressjs_express/test/Route.js
eval/benchmark_clones/expressjs_express/test/Router.js
eval/benchmark_clones/expressjs_express/test/utils.js
eval/benchmark_clones/expressjs_express/test/view.js
eval/benchmark_clones/fastapi_full-stack-fastapi-template/backend/alembic.ini
eval/benchmark_clones/fastapi_full-stack-fastapi-template/backend/Dockerfile
eval/benchmark_clones/fastapi_full-stack-fastapi-template/backend/.dockerignore
eval/benchmark_clones/fastapi_full-stack-fastapi-template/backend/.gitignore
eval/benchmark_clones/fastapi_full-stack-fastapi-template/backend/pyproject.toml
eval/benchmark_clones/fastapi_full-stack-fastapi-template/backend/README.md
eval/benchmark_clones/fastapi_full-stack-fastapi-template/bun.lock
eval/benchmark_clones/fastapi_full-stack-fastapi-template/compose.deploy.yml
eval/benchmark_clones/fastapi_full-stack-fastapi-template/compose.override.yml
eval/benchmark_clones/fastapi_full-stack-fastapi-template/compose.yml
eval/benchmark_clones/fastapi_full-stack-fastapi-template/CONTRIBUTING.md
eval/benchmark_clones/fastapi_full-stack-fastapi-template/deployment-docker-compose.md
eval/benchmark_clones/fastapi_full-stack-fastapi-template/deployment.md
eval/benchmark_clones/fastapi_full-stack-fastapi-template/development.md
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.dockerignore
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.env
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.fastapicloudignore
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/biome.json
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/components.json
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/Dockerfile.playwright
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/.dockerignore
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/.env
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/.gitignore
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/index.html
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/openapi-ts.config.ts
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/package.json
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/playwright.config.ts
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/README.md
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/tsconfig.build.json
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/tsconfig.json
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/tsconfig.node.json
eval/benchmark_clones/fastapi_full-stack-fastapi-template/frontend/vite.config.ts
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.gitattributes
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.git/config
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.git/description
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.git/HEAD
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.github/dependabot.yml
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.github/latest-changes.yml
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.github/pr-push.yml
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.github/pr-submit.yml
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.gitignore
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.git/index
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.git/packed-refs
eval/benchmark_clones/fastapi_full-stack-fastapi-template/hooks/post_gen_project.py
eval/benchmark_clones/fastapi_full-stack-fastapi-template/img/dashboard-dark.png
eval/benchmark_clones/fastapi_full-stack-fastapi-template/img/dashboard-items.png
eval/benchmark_clones/fastapi_full-stack-fastapi-template/img/dashboard.png
eval/benchmark_clones/fastapi_full-stack-fastapi-template/img/docs.png
eval/benchmark_clones/fastapi_full-stack-fastapi-template/img/github-social-preview.png
eval/benchmark_clones/fastapi_full-stack-fastapi-template/img/github-social-preview.svg
eval/benchmark_clones/fastapi_full-stack-fastapi-template/img/login.png
eval/benchmark_clones/fastapi_full-stack-fastapi-template/img/mailpit.png
eval/benchmark_clones/fastapi_full-stack-fastapi-template/img/react-email.png
eval/benchmark_clones/fastapi_full-stack-fastapi-template/LICENSE
eval/benchmark_clones/fastapi_full-stack-fastapi-template/package.json
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.pre-commit-config.yaml
eval/benchmark_clones/fastapi_full-stack-fastapi-template/pyproject.toml
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.python-version
eval/benchmark_clones/fastapi_full-stack-fastapi-template/README.md
eval/benchmark_clones/fastapi_full-stack-fastapi-template/release-notes.md
eval/benchmark_clones/fastapi_full-stack-fastapi-template/scripts/add_latest_release_date.py
eval/benchmark_clones/fastapi_full-stack-fastapi-template/scripts/generate-client.sh
eval/benchmark_clones/fastapi_full-stack-fastapi-template/scripts/prepare_release.py
eval/benchmark_clones/fastapi_full-stack-fastapi-template/scripts/test-local.sh
eval/benchmark_clones/fastapi_full-stack-fastapi-template/scripts/test.sh
eval/benchmark_clones/fastapi_full-stack-fastapi-template/uv.lock
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.vscode/extensions.json
eval/benchmark_clones/fastapi_full-stack-fastapi-template/.vscode/launch.json
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/cloudbuild.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.deploystack/deploystack.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.deploystack/test
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.deploystack/test.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/docs/adding-new-microservice.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/docs/cloudshell-tutorial.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/docs/deploystack.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/docs/development-guide.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/docs/product-requirements.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/docs/purpose.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.editorconfig
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.gitattributes
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.git/config
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.git/description
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.git/HEAD
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.github/auto-approve.yml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.github/CODE_OF_CONDUCT.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.github/CODEOWNERS
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.github/CONTRIBUTING.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.github/header-checker-lint.yml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.github/pull_request_template.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.github/renovate.json5
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.github/SECURITY.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.github/snippet-bot.yml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.gitignore
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.git/index
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/.git/packed-refs
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/helm-chart/Chart.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/helm-chart/README.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/helm-chart/values.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/istio-manifests/allow-egress-googleapis.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/istio-manifests/frontend-gateway.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/istio-manifests/frontend.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/adservice.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/cartservice.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/checkoutservice.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/currencyservice.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/emailservice.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/frontend.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/kustomization.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/loadgenerator.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/paymentservice.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/productcatalogservice.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/README.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/recommendationservice.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kubernetes-manifests/shippingservice.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kustomize/kustomization.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/kustomize/README.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/LICENSE
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/protos/demo.proto
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/README.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/release/istio-manifests.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/release/kubernetes-manifests.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/skaffold.yaml
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/terraform/main.tf
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/terraform/memorystore.tf
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/terraform/output.tf
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/terraform/providers.tf
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/terraform/README.md
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/terraform/terraform.tfvars
eval/benchmark_clones/GoogleCloudPlatform_microservices-demo/terraform/variables.tf
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/AGENTS.md
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/api/Conduit.postman_collection.json
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/api/run-api-tests.sh
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/articles/doc.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/articles/models.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/articles/routers.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/articles/serializers.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/articles/unit_test.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/articles/validators.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/BACKEND_INSTRUCTIONS.md
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/common/database.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/common/test_helpers.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/common/unit_test.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/common/utils.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/data/.gitkeep
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/doc.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/.env.example
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/FRONTEND_INSTRUCTIONS.md
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/.git/config
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/.git/description
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/.git/HEAD
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/.github/SETUP.md
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/.gitignore
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/.git/index
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/.git/packed-refs
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/.golangci.yml
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/go.mod
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/go.sum
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/hello.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/LICENSE
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/logo.png
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/MOBILE_INSTRUCTIONS.md
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/readme.md
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/scripts/coverage.sh
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/scripts/gofmt.sh
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/scripts/run-api-tests.sh
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/users/doc.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/users/middlewares.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/users/models.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/users/routers.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/users/serializers.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/users/unit_test.go
eval/benchmark_clones/gothinkster_golang-gin-realworld-example-app/users/validators.go
eval/benchmark_clones/heroku_nodejs-getting-started/app.json
eval/benchmark_clones/heroku_nodejs-getting-started/CODE_OF_CONDUCT.md
eval/benchmark_clones/heroku_nodejs-getting-started/.env
eval/benchmark_clones/heroku_nodejs-getting-started/.git/config
eval/benchmark_clones/heroku_nodejs-getting-started/.git/description
eval/benchmark_clones/heroku_nodejs-getting-started/.git/HEAD
eval/benchmark_clones/heroku_nodejs-getting-started/.github/CODEOWNERS
eval/benchmark_clones/heroku_nodejs-getting-started/.github/dependabot.yml
eval/benchmark_clones/heroku_nodejs-getting-started/.gitignore
eval/benchmark_clones/heroku_nodejs-getting-started/.git/index
eval/benchmark_clones/heroku_nodejs-getting-started/.git/packed-refs
eval/benchmark_clones/heroku_nodejs-getting-started/index.js
eval/benchmark_clones/heroku_nodejs-getting-started/LICENSE
eval/benchmark_clones/heroku_nodejs-getting-started/package.json
eval/benchmark_clones/heroku_nodejs-getting-started/package-lock.json
eval/benchmark_clones/heroku_nodejs-getting-started/Procfile
eval/benchmark_clones/heroku_nodejs-getting-started/public/lang-logo.png
eval/benchmark_clones/heroku_nodejs-getting-started/public/node.svg
eval/benchmark_clones/heroku_nodejs-getting-started/README.md
eval/benchmark_clones/heroku_nodejs-getting-started/SECURITY.md
eval/benchmark_clones/heroku_nodejs-getting-started/test.js
eval/benchmark_clones/heroku_python-getting-started/app.json
eval/benchmark_clones/heroku_python-getting-started/CODE_OF_CONDUCT.md
eval/benchmark_clones/heroku_python-getting-started/.env
eval/benchmark_clones/heroku_python-getting-started/gettingstarted/asgi.py
eval/benchmark_clones/heroku_python-getting-started/gettingstarted/__init__.py
eval/benchmark_clones/heroku_python-getting-started/gettingstarted/settings.py
eval/benchmark_clones/heroku_python-getting-started/gettingstarted/urls.py
eval/benchmark_clones/heroku_python-getting-started/gettingstarted/wsgi.py
eval/benchmark_clones/heroku_python-getting-started/.git/config
eval/benchmark_clones/heroku_python-getting-started/.git/description
eval/benchmark_clones/heroku_python-getting-started/.git/HEAD
eval/benchmark_clones/heroku_python-getting-started/.github/CODEOWNERS
eval/benchmark_clones/heroku_python-getting-started/.github/dependabot.yml
eval/benchmark_clones/heroku_python-getting-started/.github/PULL_REQUEST_TEMPLATE.MD
eval/benchmark_clones/heroku_python-getting-started/.gitignore
eval/benchmark_clones/heroku_python-getting-started/.git/index
eval/benchmark_clones/heroku_python-getting-started/.git/packed-refs
eval/benchmark_clones/heroku_python-getting-started/gunicorn.conf.py
eval/benchmark_clones/heroku_python-getting-started/hello/admin.py
eval/benchmark_clones/heroku_python-getting-started/hello/apps.py
eval/benchmark_clones/heroku_python-getting-started/hello/__init__.py
eval/benchmark_clones/heroku_python-getting-started/hello/models.py
eval/benchmark_clones/heroku_python-getting-started/hello/tests.py
eval/benchmark_clones/heroku_python-getting-started/hello/views.py
eval/benchmark_clones/heroku_python-getting-started/LICENSE
eval/benchmark_clones/heroku_python-getting-started/manage.py
eval/benchmark_clones/heroku_python-getting-started/Procfile
eval/benchmark_clones/heroku_python-getting-started/Procfile.windows
eval/benchmark_clones/heroku_python-getting-started/project.toml
eval/benchmark_clones/heroku_python-getting-started/.python-version
eval/benchmark_clones/heroku_python-getting-started/README.md
eval/benchmark_clones/heroku_python-getting-started/requirements.txt
eval/benchmark_clones/heroku_python-getting-started/SECURITY.md
eval/benchmark_clones/mdn_beginner-html-site/CODE_OF_CONDUCT.md
eval/benchmark_clones/mdn_beginner-html-site/CONTRIBUTING.md
eval/benchmark_clones/mdn_beginner-html-site/.editorconfig
eval/benchmark_clones/mdn_beginner-html-site/Firefox-icon.png
eval/benchmark_clones/mdn_beginner-html-site/.git/config
eval/benchmark_clones/mdn_beginner-html-site/.git/description
eval/benchmark_clones/mdn_beginner-html-site/.git/HEAD
eval/benchmark_clones/mdn_beginner-html-site/.github/CODEOWNERS
eval/benchmark_clones/mdn_beginner-html-site/.github/dependabot.yml
eval/benchmark_clones/mdn_beginner-html-site/.github/labels.json
eval/benchmark_clones/mdn_beginner-html-site/.git/index
eval/benchmark_clones/mdn_beginner-html-site/.git/packed-refs
eval/benchmark_clones/mdn_beginner-html-site/images/firefox-icon.png
eval/benchmark_clones/mdn_beginner-html-site/index.html
eval/benchmark_clones/mdn_beginner-html-site/LICENSE
eval/benchmark_clones/mdn_beginner-html-site/prettierrc.json
eval/benchmark_clones/mdn_beginner-html-site/README.md
eval/benchmark_clones/mdn_beginner-html-site/REVIEWING.md
eval/benchmark_clones/mdn_beginner-html-site/SECURITY.md
eval/benchmark_clones/mdn_todo-react/CODE_OF_CONDUCT.md
eval/benchmark_clones/mdn_todo-react/CONTRIBUTING.md
eval/benchmark_clones/mdn_todo-react/.editorconfig
eval/benchmark_clones/mdn_todo-react/.eslintrc.cjs
eval/benchmark_clones/mdn_todo-react/.git/config
eval/benchmark_clones/mdn_todo-react/.git/description
eval/benchmark_clones/mdn_todo-react/.git/HEAD
eval/benchmark_clones/mdn_todo-react/.github/CODEOWNERS
eval/benchmark_clones/mdn_todo-react/.github/PULL_REQUEST_TEMPLATE.md
eval/benchmark_clones/mdn_todo-react/.gitignore
eval/benchmark_clones/mdn_todo-react/.git/index
eval/benchmark_clones/mdn_todo-react/.git/packed-refs
eval/benchmark_clones/mdn_todo-react/index.html
eval/benchmark_clones/mdn_todo-react/LICENSE
eval/benchmark_clones/mdn_todo-react/.nvmrc
eval/benchmark_clones/mdn_todo-react/package.json
eval/benchmark_clones/mdn_todo-react/public/vite.svg
eval/benchmark_clones/mdn_todo-react/README.md
eval/benchmark_clones/mdn_todo-react/REVIEWING.md
eval/benchmark_clones/mdn_todo-react/SECURITY.md
eval/benchmark_clones/mdn_todo-react/src/App.jsx
eval/benchmark_clones/mdn_todo-react/src/index.css
eval/benchmark_clones/mdn_todo-react/src/main.jsx
eval/benchmark_clones/mdn_todo-react/vite.config.js
eval/benchmark_clones/mdn_todo-react/yarn.lock
eval/benchmark_clones/pallets_flask/CHANGES.rst
eval/benchmark_clones/pallets_flask/.devcontainer/devcontainer.json
eval/benchmark_clones/pallets_flask/.devcontainer/on-create-command.sh
eval/benchmark_clones/pallets_flask/docs/api.rst
eval/benchmark_clones/pallets_flask/docs/appcontext.rst
eval/benchmark_clones/pallets_flask/docs/async-await.rst
eval/benchmark_clones/pallets_flask/docs/blueprints.rst
eval/benchmark_clones/pallets_flask/docs/changes.rst
eval/benchmark_clones/pallets_flask/docs/cli.rst
eval/benchmark_clones/pallets_flask/docs/config.rst
eval/benchmark_clones/pallets_flask/docs/conf.py
eval/benchmark_clones/pallets_flask/docs/contributing.rst
eval/benchmark_clones/pallets_flask/docs/debugging.rst
eval/benchmark_clones/pallets_flask/docs/design.rst
eval/benchmark_clones/pallets_flask/docs/errorhandling.rst
eval/benchmark_clones/pallets_flask/docs/extensiondev.rst
eval/benchmark_clones/pallets_flask/docs/extensions.rst
eval/benchmark_clones/pallets_flask/docs/gevent.rst
eval/benchmark_clones/pallets_flask/docs/index.rst
eval/benchmark_clones/pallets_flask/docs/installation.rst
eval/benchmark_clones/pallets_flask/docs/license.rst
eval/benchmark_clones/pallets_flask/docs/lifecycle.rst
eval/benchmark_clones/pallets_flask/docs/logging.rst
eval/benchmark_clones/pallets_flask/docs/make.bat
eval/benchmark_clones/pallets_flask/docs/Makefile
eval/benchmark_clones/pallets_flask/docs/quickstart.rst
eval/benchmark_clones/pallets_flask/docs/reqcontext.rst
eval/benchmark_clones/pallets_flask/docs/server.rst
eval/benchmark_clones/pallets_flask/docs/shell.rst
eval/benchmark_clones/pallets_flask/docs/signals.rst
eval/benchmark_clones/pallets_flask/docs/templating.rst
eval/benchmark_clones/pallets_flask/docs/testing.rst
eval/benchmark_clones/pallets_flask/docs/views.rst
eval/benchmark_clones/pallets_flask/docs/web-security.rst
eval/benchmark_clones/pallets_flask/.editorconfig
eval/benchmark_clones/pallets_flask/.git/config
eval/benchmark_clones/pallets_flask/.git/description
eval/benchmark_clones/pallets_flask/.git/HEAD
eval/benchmark_clones/pallets_flask/.github/pull_request_template.md
eval/benchmark_clones/pallets_flask/.gitignore
eval/benchmark_clones/pallets_flask/.git/index
eval/benchmark_clones/pallets_flask/.git/packed-refs
eval/benchmark_clones/pallets_flask/LICENSE.txt
eval/benchmark_clones/pallets_flask/.pre-commit-config.yaml
eval/benchmark_clones/pallets_flask/pyproject.toml
eval/benchmark_clones/pallets_flask/README.md
eval/benchmark_clones/pallets_flask/.readthedocs.yaml
eval/benchmark_clones/pallets_flask/tests/conftest.py
eval/benchmark_clones/pallets_flask/tests/test_appctx.py
eval/benchmark_clones/pallets_flask/tests/test_async.py
eval/benchmark_clones/pallets_flask/tests/test_basic.py
eval/benchmark_clones/pallets_flask/tests/test_blueprints.py
eval/benchmark_clones/pallets_flask/tests/test_cli.py
eval/benchmark_clones/pallets_flask/tests/test_config.py
eval/benchmark_clones/pallets_flask/tests/test_converters.py
eval/benchmark_clones/pallets_flask/tests/test_helpers.py
eval/benchmark_clones/pallets_flask/tests/test_instance_config.py
eval/benchmark_clones/pallets_flask/tests/test_json.py
eval/benchmark_clones/pallets_flask/tests/test_json_tag.py
eval/benchmark_clones/pallets_flask/tests/test_logging.py
eval/benchmark_clones/pallets_flask/tests/test_regression.py
eval/benchmark_clones/pallets_flask/tests/test_reqctx.py
eval/benchmark_clones/pallets_flask/tests/test_request.py
eval/benchmark_clones/pallets_flask/tests/test_session_interface.py
eval/benchmark_clones/pallets_flask/tests/test_signals.py
eval/benchmark_clones/pallets_flask/tests/test_subclassing.py
eval/benchmark_clones/pallets_flask/tests/test_templating.py
eval/benchmark_clones/pallets_flask/tests/test_testing.py
eval/benchmark_clones/pallets_flask/tests/test_user_error_handler.py
eval/benchmark_clones/pallets_flask/tests/test_views.py
eval/benchmark_clones/pallets_flask/uv.lock
eval/benchmark_clones/recovery_report.txt
eval/benchmark_clones/spring-projects_spring-petclinic/build.gradle
eval/benchmark_clones/spring-projects_spring-petclinic/.devcontainer/devcontainer.json
eval/benchmark_clones/spring-projects_spring-petclinic/.devcontainer/Dockerfile
eval/benchmark_clones/spring-projects_spring-petclinic/docker-compose.yml
eval/benchmark_clones/spring-projects_spring-petclinic/.editorconfig
eval/benchmark_clones/spring-projects_spring-petclinic/.gitattributes
eval/benchmark_clones/spring-projects_spring-petclinic/.git/config
eval/benchmark_clones/spring-projects_spring-petclinic/.git/description
eval/benchmark_clones/spring-projects_spring-petclinic/.git/HEAD
eval/benchmark_clones/spring-projects_spring-petclinic/.github/dco.yml
eval/benchmark_clones/spring-projects_spring-petclinic/.gitignore
eval/benchmark_clones/spring-projects_spring-petclinic/.git/index
eval/benchmark_clones/spring-projects_spring-petclinic/.git/packed-refs
eval/benchmark_clones/spring-projects_spring-petclinic/.gitpod.yml
eval/benchmark_clones/spring-projects_spring-petclinic/gradlew
eval/benchmark_clones/spring-projects_spring-petclinic/gradlew.bat
eval/benchmark_clones/spring-projects_spring-petclinic/k8s/db.yml
eval/benchmark_clones/spring-projects_spring-petclinic/k8s/petclinic.yml
eval/benchmark_clones/spring-projects_spring-petclinic/LICENSE.txt
eval/benchmark_clones/spring-projects_spring-petclinic/mvnw
eval/benchmark_clones/spring-projects_spring-petclinic/mvnw.cmd
eval/benchmark_clones/spring-projects_spring-petclinic/pom.xml
eval/benchmark_clones/spring-projects_spring-petclinic/README.md
eval/benchmark_clones/spring-projects_spring-petclinic/settings.gradle
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/docker-compose.yml
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/.git/config
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/.git/description
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/.git/HEAD
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/.gitignore
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/.git/index
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/.git/packed-refs
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/LICENSE
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/project/.coveragerc
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/project/Dockerfile
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/project/Dockerfile.prod
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/project/.dockerignore
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/project/entrypoint.sh
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/project/pyproject.toml
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/project/requirements-dev.txt
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/project/requirements.txt
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/project/setup.cfg
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/README.md
eval/benchmark_clones/testdrivenio_fastapi-tdd-docker/release.sh
eval/benchmark_clones/vercel_commerce/app/error.tsx
eval/benchmark_clones/vercel_commerce/app/favicon.ico
eval/benchmark_clones/vercel_commerce/app/globals.css
eval/benchmark_clones/vercel_commerce/app/layout.tsx
eval/benchmark_clones/vercel_commerce/app/opengraph-image.tsx
eval/benchmark_clones/vercel_commerce/app/page.tsx
eval/benchmark_clones/vercel_commerce/app/robots.ts
eval/benchmark_clones/vercel_commerce/app/sitemap.ts
eval/benchmark_clones/vercel_commerce/components/carousel.tsx
eval/benchmark_clones/vercel_commerce/components/label.tsx
eval/benchmark_clones/vercel_commerce/components/loading-dots.tsx
eval/benchmark_clones/vercel_commerce/components/logo-square.tsx
eval/benchmark_clones/vercel_commerce/components/opengraph-image.tsx
eval/benchmark_clones/vercel_commerce/components/price.tsx
eval/benchmark_clones/vercel_commerce/components/prose.tsx
eval/benchmark_clones/vercel_commerce/components/welcome-toast.tsx
eval/benchmark_clones/vercel_commerce/.env.example
eval/benchmark_clones/vercel_commerce/fonts/Inter-Bold.ttf
eval/benchmark_clones/vercel_commerce/.git/config
eval/benchmark_clones/vercel_commerce/.git/description
eval/benchmark_clones/vercel_commerce/.git/HEAD
eval/benchmark_clones/vercel_commerce/.gitignore
eval/benchmark_clones/vercel_commerce/.git/index
eval/benchmark_clones/vercel_commerce/.git/packed-refs
eval/benchmark_clones/vercel_commerce/lib/constants.ts
eval/benchmark_clones/vercel_commerce/lib/type-guards.ts
eval/benchmark_clones/vercel_commerce/lib/utils.ts
eval/benchmark_clones/vercel_commerce/license.md
eval/benchmark_clones/vercel_commerce/next.config.ts
eval/benchmark_clones/vercel_commerce/package.json
eval/benchmark_clones/vercel_commerce/pnpm-lock.yaml
eval/benchmark_clones/vercel_commerce/postcss.config.mjs
eval/benchmark_clones/vercel_commerce/README.md
eval/benchmark_clones/vercel_commerce/tsconfig.json
eval/benchmark_clones/vercel_commerce/.vscode/launch.json
eval/benchmark_clones/vercel_commerce/.vscode/settings.json
eval/benchmark_v2/adjudication_proposal_v3.json
eval/benchmark_v2/ANNOTATION_PROTOCOL_v2.md
eval/benchmark_v2/annotation_schema_v2.json
eval/benchmark_v2/annotations_real_draft_v2.json
eval/benchmark_v2/annotations_real_draft_v2.pre_freeze_backup.json
eval/benchmark_v2/annotations_real_rescue_candidate_v3.json
eval/benchmark_v2/annotations_real_reviewed_v2.json
eval/benchmark_v2/benchmark_v1_commits.json
eval/benchmark_v2/benchmark_v2_freeze_manifest.json
eval/benchmark_v2/candidate_register_draft_v2.json
eval/benchmark_v2/draft_validation_report_v2.json
eval/benchmark_v2/HUMAN_REVIEW_BATCH_REPORT.md
eval/benchmark_v2/human_review_decisions_v2.json
eval/benchmark_v3/cases_template.jsonl
eval/benchmark_v3/inventory_v2.py
eval/benchmark_v3/README.md
eval/benchmark_v3/schema_v3.json
eval/benchmark_v3/v2_inventory.csv
eval/benchmark_v3/v2_inventory.json
eval/benchmark_v3/validate_benchmark_v3.py
eval/diagnose_candidates.py
eval/diagnostics_candidates_20261118_162540/candidate_evidence.json
eval/diagnostics_candidates_20261118_162540/candidate_inventory.csv
eval/diagnostics_candidates_20261118_162540/diagnostic_summary.json
eval/diagnostics_candidates_20261118_163654/candidate_evidence.json
eval/diagnostics_candidates_20261118_163654/candidate_inventory.csv
eval/diagnostics_candidates_20261118_163654/diagnostic_summary.json
eval/diagnostics_candidates_20261118_164542/candidate_evidence.json
eval/diagnostics_candidates_20261118_164542/candidate_inventory.csv
eval/diagnostics_candidates_20261118_164542/diagnostic_summary.json
eval/labels.yaml
eval/__pycache__/run_eval.cpython-312.pyc
eval/__pycache__/selective_eval.cpython-312.pyc
eval/recover_benchmarks.py
eval/research_audit/audit_project.py
eval/research_audit/BATCH1_LABEL_AUDIT.md
eval/research_audit/PRE_PAPER_VALIDATION_20261121T125305Z.md
eval/research_audit/project_audit.json
eval/research_audit/README_BATCH1.md
eval/results_corrected_baseline/eval-20261118.json
eval/results/eval-20261025.json
eval/results/eval-20261118.json
eval/results_post_dotnet_fix_20261118/eval-20261118.json
eval/results_v2_pilot/20261119T104319Z/deterministic.json
eval/results_v2_pilot/20261119T104319Z/groq_selective.json
eval/results_v2_pilot/20261119T104319Z/summary.json
eval/results_v2_pilot/20261119T105308Z/deterministic.json
eval/results_v2_pilot/20261119T105308Z/groq_selective.json
eval/results_v2_pilot/20261119T105308Z/summary.json
eval/results_v2_pilot/20261119T110403Z/deterministic.json
eval/results_v2_pilot/20261119T110403Z/groq_selective.json
eval/results_v2_pilot/20261119T110403Z/summary.json
eval/results_v2_pilot/20261119T111050Z/deterministic.json
eval/results_v2_pilot/20261119T111050Z/groq_selective.json
eval/results_v2_pilot/20261119T111050Z/summary.json
eval/results_v2_pilot/20261119T111743Z/deterministic.json
eval/results_v2_pilot/20261119T113101Z/deterministic.json
eval/results_v2_pilot/20261119T113101Z/groq_selective.json
eval/results_v2_pilot/20261119T113101Z/summary.json
eval/results_v2_rescue_candidate_v3/analysis_from_existing_pilot/selective_eval_input.jsonl
eval/results_v2_rescue_candidate_v3/analysis_from_existing_pilot/selective_eval_summary.json
eval/results_verified/20261118T194916Z/eval-20261118.json
eval/retry_failed_benchmarks.py
eval/run_eval.py
eval/run_v2_pilot.py
eval/selective_eval.py
eval/v2_candidate_details.txt
eval/v2_candidate_evidence.txt
eval/v2_final_evidence_review.txt


## 3. Benchmark V1/V2/V3 status

FOUND: eval/benchmark_v3/README.md
FOUND: eval/benchmark_v3/schema_v3.json
FOUND: eval/benchmark_v3/cases_template.jsonl
FOUND: eval/benchmark_v3/validate_benchmark_v3.py
FOUND: eval/benchmark_v3/v2_inventory.json
FOUND: eval/research_audit/BATCH1_LABEL_AUDIT.md
MISSING: eval/research_audit/MASTER_EXECUTION_LOG.md


## 4. V3 benchmark validation

usage: validate_benchmark_v3.py [-h] [--report REPORT] jsonl
validate_benchmark_v3.py: error: the following arguments are required: jsonl


## 5. Existing research audit

Audited 15 V1 repos; pinned HEAD matches: 15
V2 review status counts: {'draft_pending_human_review': 18}
Audit JSON: /media/bakhom/New Volume/grad_draft/ai-cloud-deployment-platform/ai/eval/research_audit/project_audit.json


## 6. Evaluator tests

./tests/test_analysis_golden.py
./tests/test_architecture.py
./tests/test_contracts.py
./tests/test_eval_scoring.py
./tests/test_llm.py
./tests/test_orchestrator.py
./tests/test_phase1_regressions.py
./tests/test_selective_eval.py
BLOCKED: pytest is not installed in the active environment.


## 7. Python syntax validation

  File "./eval/benchmark_clones/fastapi_full-stack-fastapi-template/backend/app/api/deps.py", line 36
    except InvalidTokenError, ValidationError:
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
SyntaxError: multiple exception types must be parenthesized
SYNTAX ERROR: ./eval/benchmark_clones/fastapi_full-stack-fastapi-template/backend/app/api/deps.py


## 8. V2 pilot artifacts

### eval/results_v2_pilot/20261119T104319Z/summary.json
{
    "created_at_utc": "20261119T104319Z",
    "benchmark_file": "ai/eval/benchmark_v2/annotations_real_reviewed_v2.json",
    "benchmark_case_count": 18,
    "unique_repository_count": 6,
    "frozen_commits_verified": true,
    "arms": {
        "deterministic": {
            "case_count": 18,
            "service_detection": {
                "found": 17,
                "total": 18,
                "rate": 0.9444444444444444
            },
            "service_type": {
                "correct": 0,
                "total": 17,
                "accuracy": 0.0
            },
            "port": {
                "correct": 12,
                "total": 14,
                "accuracy": 0.8571428571428571
            }
        },
        "groq_selective": {
            "case_count": 18,
            "service_detection": {
                "found": 17,
                "total": 18,
                "rate": 0.9444444444444444
            },
            "service_type": {
                "correct": 0,
                "total": 17,
                "accuracy": 0.0
            },
            "port": {
                "correct": 12,
                "total": 14,
                "accuracy": 0.8571428571428571
            }
        }
    },
    "interpretation": "V2 is primarily an accepted-deterministic preservation benchmark. All cases have should_call_llm=false; this is not an LLM rescue benchmark."
}
### eval/results_v2_pilot/20261119T105308Z/summary.json
{
    "created_at_utc": "20261119T105308Z",
    "benchmark_file": "ai/eval/benchmark_v2/annotations_real_reviewed_v2.json",
    "benchmark_case_count": 18,
    "unique_repository_count": 6,
    "frozen_commits_verified": true,
    "arms": {
        "deterministic": {
            "case_count": 18,
            "service_detection": {
                "found": 17,
                "total": 18,
                "rate": 0.9444444444444444
            },
            "service_type": {
                "correct": 16,
                "total": 17,
                "accuracy": 0.9411764705882353
            },
            "port": {
                "correct": 12,
                "total": 14,
                "accuracy": 0.8571428571428571
            }
        },
        "groq_selective": {
            "case_count": 18,
            "service_detection": {
                "found": 17,
                "total": 18,
                "rate": 0.9444444444444444
            },
            "service_type": {
                "correct": 16,
                "total": 17,
                "accuracy": 0.9411764705882353
            },
            "port": {
                "correct": 12,
                "total": 14,
                "accuracy": 0.8571428571428571
            }
        }
    },
    "interpretation": "V2 is primarily an accepted-deterministic preservation benchmark. All cases have should_call_llm=false; this is not an LLM rescue benchmark."
}
### eval/results_v2_pilot/20261119T110403Z/summary.json
{
    "created_at_utc": "20261119T110403Z",
    "benchmark_file": "ai/eval/benchmark_v2/annotations_real_reviewed_v2.json",
    "benchmark_case_count": 18,
    "unique_repository_count": 6,
    "frozen_commits_verified": true,
    "arms": {
        "deterministic": {
            "case_count": 18,
            "service_detection": {
                "found": 17,
                "total": 18,
                "rate": 0.9444444444444444
            },
            "service_type": {
                "correct": 16,
                "total": 17,
                "accuracy": 0.9411764705882353
            },
            "port": {
                "correct": 12,
                "total": 14,
                "accuracy": 0.8571428571428571
            }
        },
        "groq_selective": {
            "case_count": 18,
            "service_detection": {
                "found": 17,
                "total": 18,
                "rate": 0.9444444444444444
            },
            "service_type": {
                "correct": 16,
                "total": 17,
                "accuracy": 0.9411764705882353
            },
            "port": {
                "correct": 12,
                "total": 14,
                "accuracy": 0.8571428571428571
            }
        }
    },
    "interpretation": "V2 is primarily an accepted-deterministic preservation benchmark. All cases have should_call_llm=false; this is not an LLM rescue benchmark."
}
### eval/results_v2_pilot/20261119T111050Z/summary.json
{
    "created_at_utc": "20261119T111050Z",
    "benchmark_file": "ai/eval/benchmark_v2/annotations_real_reviewed_v2.json",
    "benchmark_case_count": 18,
    "unique_repository_count": 6,
    "frozen_commits_verified": true,
    "arms": {
        "deterministic": {
            "case_count": 18,
            "service_detection": {
                "found": 17,
                "total": 18,
                "rate": 0.9444444444444444
            },
            "service_type": {
                "correct": 16,
                "total": 17,
                "accuracy": 0.9411764705882353
            },
            "port": {
                "correct": 12,
                "total": 14,
                "accuracy": 0.8571428571428571
            }
        },
        "groq_selective": {
            "case_count": 18,
            "service_detection": {
                "found": 17,
                "total": 18,
                "rate": 0.9444444444444444
            },
            "service_type": {
                "correct": 16,
                "total": 17,
                "accuracy": 0.9411764705882353
            },
            "port": {
                "correct": 12,
                "total": 14,
                "accuracy": 0.8571428571428571
            }
        }
    },
    "interpretation": "V2 is primarily an accepted-deterministic preservation benchmark. All cases have should_call_llm=false; this is not an LLM rescue benchmark."
}
### eval/results_v2_pilot/20261119T113101Z/summary.json
{
    "created_at_utc": "20261119T113101Z",
    "benchmark_file": "ai/eval/benchmark_v2/annotations_real_reviewed_v2.json",
    "benchmark_case_count": 18,
    "unique_repository_count": 6,
    "frozen_commits_verified": true,
    "arms": {
        "deterministic": {
            "case_count": 18,
            "service_detection": {
                "found": 17,
                "total": 18,
                "rate": 0.9444444444444444
            },
            "service_type": {
                "correct": 16,
                "total": 17,
                "accuracy": 0.9411764705882353
            },
            "port": {
                "correct": 12,
                "total": 14,
                "accuracy": 0.8571428571428571
            }
        },
        "groq_selective": {
            "case_count": 18,
            "service_detection": {
                "found": 17,
                "total": 18,
                "rate": 0.9444444444444444
            },
            "service_type": {
                "correct": 17,
                "total": 17,
                "accuracy": 1.0
            },
            "port": {
                "correct": 12,
                "total": 14,
                "accuracy": 0.8571428571428571
            }
        }
    },
    "interpretation": "V2 is primarily an accepted-deterministic preservation benchmark. All cases have should_call_llm=false; this is not an LLM rescue benchmark."
}


## 9. V3 case readiness

V3 case count:
0


## 10. Paper readiness checks

./eval/research_audit/PRE_PAPER_VALIDATION_20261121T125305Z.md


## 11. Outstanding-work indicators

V3 cases:
0
Review and annotation files:
Experiment artifacts:
eval/diagnostics_candidates_20261118_162540/diagnostic_summary.json
eval/diagnostics_candidates_20261118_163654/diagnostic_summary.json
eval/diagnostics_candidates_20261118_164542/diagnostic_summary.json
eval/results_v2_pilot/20261119T104319Z/summary.json
eval/results_v2_pilot/20261119T105308Z/summary.json
eval/results_v2_pilot/20261119T110403Z/summary.json
eval/results_v2_pilot/20261119T111050Z/summary.json
eval/results_v2_pilot/20261119T113101Z/summary.json
eval/results_v2_rescue_candidate_v3/analysis_from_existing_pilot/selective_eval_summary.json


## 12. Completion status

Audit and validation commands finished.
This report does not establish that annotations are correct or that experiments are complete.
Human adjudication, held-out benchmark readiness, and actual experimental execution must be checked separately.
REPORT: eval/research_audit/PRE_PAPER_VALIDATION_20261121T125305Z.md
