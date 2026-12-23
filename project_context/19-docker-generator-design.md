# Docker generator ("CloudPilot Containerizer"): design v0.1 (Dec 22, 2026)

Owner decision: generate a Dockerfile when the repo has none, show it in the plan, build it (CodeBuild on AWS, docker build on hosts), offer it back as a PR. This file is the detailed design that batch 1 WS1/WS2 implements.

## 1. What the market does (and what we take)

| Project | How it works | Take |
|---|---|---|
| Railpack (Railway, successor to Nixpacks; Go, open source) | Core analyzes the app and emits a platform-independent JSON **Build Plan**; BuildKit turns the plan into LLB and builds; versions via Mise files (`.tool-versions`, `mise.toml`) and per-language files; Node package manager from `packageManager` in package.json | A JSON BuildPlan as the contract between detection and rendering; mise/asdf version files; granular major.minor.patch versions |
| Nixpacks (Railway, Rust) | Nix packages, generated Dockerfile; now maintenance mode | Lesson: one giant `/nix/store` layer made huge images; avoid opaque layers |
| Cloud Native Buildpacks / Paketo / Heroku CNB (CNCF) | Ordered buildpacks, each with **detect** and **build** phases; builder runs detect for all, then build; SBOM, rebase base layer without rebuild | Provider model: ordered providers with `detect()` + `plan()`; optional providers; SBOM by default |
| `docker init` (Docker) | Scans for package.json / go.mod / requirements.txt, asks short questions (port, start command, build output), writes Dockerfile, .dockerignore, compose.yaml, README.Docker.md | Ask only for unknowns (we already have BLOCKED questions), emit `.dockerignore` + compose + a short README |
| Fly.io `fly launch` + dockerfile-node / dockerfile-rails | Per-framework generators write a real Dockerfile into the repo; re-run with options like `--add ffmpeg`; if a Dockerfile exists it is used as-is; golden-file tests compare generated artifacts | Per-framework knowledge modules; `add_packages` option; respect existing Dockerfiles; golden tests |
| Docker Hardened Images (DHI), Google distroless, Chainguard | Minimal runtime images; DHI free and Apache 2.0 since Dec 2025, 2,000+ images by Apr 2026, Debian/Alpine compatible | Hardened/distroless runtime stage by default where available; official images for build stages |
| Renovate | Pins `image:tag@sha256:digest` and proposes digest/tag updates | Always pin tag + digest; a day-2 job proposes rebuild plans when base digests change |
| hadolint, Trivy/Grype, Syft | Dockerfile lint, CVE scan, SBOM | Validation layers |
| Docker Hub MCP server (official, `mcp/dockerhub`) | MCP tools: search, list/check repository tags, check tag, list Docker Hardened Images | Agent-side discovery; deterministic resolver stays on registry APIs |
| endoflife.date API | Release cycles, latest patch, support/EOL dates per product (`/api/<product>.json`) | Source of truth for "latest supported" runtime versions |

## 2. Architecture

```
analysis report (AppSpec, per service, with evidence)
        │
        ▼
 Providers (ordered: detect → plan)   node · nextjs · static · python · go · java · ruby · php · dotnet · ...
        │  BuildSpec per service (facts + evidence + unknowns)
        ▼
 Version & Image Resolver  ──► runtime_versions (endoflife.date, cached daily)
        │                   └► base_images catalog (allowlist, tag → digest, arch, CVEs; refreshed daily)
        ▼
 BuildPlan (JSON, hashed)  stages · inputs · cache mounts · env · user · port · health · start
        │
        ▼
 Renderer → Dockerfile + .dockerignore (+ compose.yaml for hosts, README) — deterministic, golden-tested
        │
        ▼
 Validation L1–L6  → build (BuildKit/CodeBuild/host) → runtime probe → scan → plan + approval
        │ failure
        ▼
 Repair loop (rules first, grounded LLM second, max 3) → human question
```

Rules: the LLM never picks an image or version freely; it may only fill a missing fact through the GroundingGate (evidence `file:line`). Every image reference in output is from the allowlist and pinned `tag@sha256`.

## 3. Providers and BuildSpec

Each provider implements `detect(report, files) -> Match | None` and `plan(spec) -> BuildPlan`. Order matters (nextjs before node, django before python). Monorepos: run per service path from the analysis (`services[].path`), and per compose service.

`BuildSpec` fields (each with value, status `detected|inferred|default|unknown|conflict`, evidence): language, framework, runtime + version constraint, package manager + lockfile, install command, build command, build output dir, start command, port, health path, workdir, system packages (native deps), env names needed at build time, static vs server, migrations/release command, worker processes (Procfile `worker:`).

Facts already available in the analysis report: languages, frameworks (+version), dependencies (ecosystem, dev_only, manifest_path), entry_points (Procfile, package.json scripts), services (port, start_command, health_endpoint, needs_build, static_site, has_dockerfile), env_vars, data_stores.

Framework knowledge modules (examples): Next.js `output: 'standalone'` (else `next start`), Vite/CRA/Angular → static dist served by unprivileged nginx/Caddy, NestJS `dist/main.js`, Prisma (`prisma generate` at build, openssl in runtime), sharp/bcrypt (build tools), Django (`collectstatic`, `gunicorn <proj>.wsgi`, settings module from `manage.py`), Flask/FastAPI module:app discovery, Celery worker, psycopg/mysqlclient/Pillow system libs, Spring Boot (Maven/Gradle wrapper, layered jar), Go (`CGO_ENABLED=0`, distroless static), Rails (assets precompile, `bin/rails db:prepare` as release command, jemalloc optional), Laravel (php-fpm + Caddy, composer, artisan optimize).

`add_packages` option (fly-style) lets the user or a repair rule add Debian/Alpine packages.

## 4. Version and image resolver

Version order (first hit wins, recorded as evidence): repo pins (`.tool-versions`, `mise.toml`, `.nvmrc`, `.node-version`, package.json `engines`, `packageManager`, `.python-version`, `runtime.txt`, `pyproject` `requires-python`, `go.mod` `go`/`toolchain`, `pom.xml` `java.version`/`maven.compiler.release`, Gradle toolchain, `.ruby-version`, Gemfile `ruby`, `global.json`, composer `php`) → framework minimums → CloudPilot default = newest **supported LTS** cycle from endoflife.date (never an EOL cycle; warn if the repo pins an EOL version and offer the nearest supported one as a question).

`runtime_versions` table: product, cycle, latest patch, lts, support_until, eol, fetched_at (refreshed daily by a worker job; the build path reads the table, never the internet).

`base_images` catalog (allowlist): family (official | dhi | distroless), runtime, cycle, variant (slim, alpine, bookworm, dev/runtime), tag, digest per arch (amd64, arm64), size, CVE counts (Trivy), scanned_at, source registry. Refreshed daily via registry APIs (Docker Hub, dhi.io, gcr.io). Defaults: build stage = official `<runtime>:<cycle>-slim`/`bookworm`; runtime stage = DHI or distroless when the runtime supports it, else official slim; Alpine only when the app has no glibc-only native deps.

## 5. MCP access

- **Docker Hub MCP server** (official): give it to the AI agent (chatbot, repair suggestions, "which image supports X") for discovery and explanation. Its answers are suggestions; the resolver re-checks against the allowlist and pins digests.
- **CloudPilot Runtime MCP** (ours, small): tools `resolve_runtime(product, constraint)`, `list_base_images(runtime, cycle)`, `get_digest(image, tag, arch)`, `check_eol(product, version)`, `lint_dockerfile(text)`, `scan_image(ref)`, `explain_buildplan(plan)`. Backed by the same tables, so agent answers match the deterministic path.
- **CloudPilot public MCP server** (later, distribution): `cloudpilot.analyze_repo`, `cloudpilot.generate_dockerfile`, `cloudpilot.plan_deploy` so developers can use CloudPilot from Claude Code, Cursor or VS Code. Same approval rules; it never deploys without a human approving in CloudPilot.

## 6. Rendering rules (every generated Dockerfile)

`# syntax=docker/dockerfile:1` · multi-stage (deps → build → runtime) · pinned `FROM image:tag@sha256:…` · BuildKit cache mounts for package managers (`--mount=type=cache,target=/root/.npm`, pip, go, gradle, maven, bundler, composer) · lockfile-first copy for layer caching · production deps only in runtime · non-root `USER` with fixed UID 10001 · `WORKDIR /app` · exec-form `CMD`/`ENTRYPOINT`, `PORT` env respected · `EXPOSE` = detected port · OCI labels (`org.opencontainers.image.source`, `revision`, `created`, `cloudpilot.plan-hash`) · optional `HEALTHCHECK` only where the runtime has curl/wget (else rely on the orchestrator) · no secrets in `ARG`/`ENV` (build secrets via `--mount=type=secret`) · `.dockerignore` excludes `.git`, `.env*`, `node_modules`, `__pycache__`, `.venv`, test artefacts, `Dockerfile*` · a header comment: generated by CloudPilot, plan hash, how to regenerate.

## 7. Validation layers

| Layer | What | Blocks when |
|---|---|---|
| L1 static | hadolint-equivalent rules + CloudPilot policy (pinned digests, non-root, no secrets, allowlisted images) | any policy violation |
| L2 consistency | start command target exists (script in package.json, module/file present), EXPOSE = port, build output dir produced by build script, lockfile matches package manager | mismatch |
| L3 build | BuildKit build (CodeBuild / host / CI bench) with time and size budget | build fails |
| L4 runtime probe | run with placeholder env + service containers, port opens ≤ 60 s, health 2xx, graceful stop on SIGTERM ≤ 10 s | no port / crash loop |
| L5 security | Trivy/Grype scan, SBOM (Syft) | critical CVE with an available fix |
| L6 provenance (later) | SLSA provenance attestation, cosign signature | — |

Results are part of the plan the human approves (chips: Passed / Warning / Blocks / Not run).

## 8. Repair loop

Build/run logs → classifier of known failures (missing system lib, wrong runtime version, missing build script, OOM, port mismatch, missing env at build, native module compile) → deterministic fix rule (add package, bump version within supported cycles, change start command candidate) → regenerate → retry (max 3). Then a grounded LLM suggestion (must cite log lines and files) → if still failing, a question to the user. Every attempt and outcome is stored (`dockerfile_generations`), which is also the future training data for CloudPilot-Jocks.

## 9. Existing Dockerfiles

Never overwrite. Lint and validate the client's Dockerfile with the same layers; show findings and an optional improved version as a diff ("leave" by default, "patch" only if the user accepts). Compose files: use their services as the service list.

## 10. Data model (proposal)

`runtime_versions`, `base_images`, `dockerfile_generations` (analysis_id, service, build_spec JSONB, build_plan JSONB, dockerfile sha256, validation results JSONB, build outcome, attempts, created_at). No repository source code stored (AGENTS.md rule 7): only the generated files, hashes and logs excerpts.

## 11. Testing

Golden files per corpus repo (ARG values masked, like dockerfile-rails); unit tests per provider and rule; property tests on the renderer (always pinned, always non-root); `dockerfile-bench` workflow (build + run + probe) over the real-repo corpus with a success-rate trend; baseline comparison against `docker init` and dockerfile-node outputs on the same repos.

## 12. Phases

| Phase | Scope |
|---|---|
| G1 (batch 1) | Providers node, nextjs, static, python (django/flask/fastapi), go, java (maven/gradle), ruby/rails; BuildSpec + BuildPlan + renderer; resolver with endoflife.date cache and a curated catalog of official images pinned by digest; L1 + L2; bench in CI (L3 + L4); questions for unknowns |
| G2 (batch 2) | DHI/distroless runtime stage; L5 scan + SBOM; repair loop; PR back to the client repo; php/laravel, dotnet; compose for hosts; multi-arch |
| G3 (batch 3) | CloudPilot Runtime MCP + Docker Hub MCP in the agent; day-2 digest/tag updates as approval plans; L6 provenance; public CloudPilot MCP server |
