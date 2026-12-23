# 18 · UI/UX and frontend guide (Dec 22, 2026)

> Direction, tokens, typefaces, libraries and components are decided in [34](34-frontend-design.md) since; where the two differ, 34 counts. What is still valid here: search engines, performance goals, and the ideas for pages that do not exist yet.

Goal: a CloudPilot interface that builds trust (evidence, plans, approvals), feels fast in Chrome, ranks in Google, and has room for every planned feature (AWS + on-prem hosts, Dockerfiles, env/secrets, logs, chatbot, billing, teams, Arabic). Improve the current design, do not rebuild for its own sake.

## 1. Sources studied

Patterns below come from studying comparable deployment products' interfaces, the competitors listed here, and Google's web guidance.


- Competitors: Railway (project canvas, architecture view minimap since Jan 2026, scan-repo-then-pick services/databases, agents view), Vercel (deployment page with streaming build logs, instant rollback, ⌘K), Flightcontrol (AWS cost per project/environment/service), Qovery (agents in production), Render.
- Google: Core Web Vitals "good" at p75: LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1. Next.js App Router metadata files: `sitemap.ts`, `robots.ts`, `opengraph-image.*`, `icon.*`, Metadata API with `metadataBase`.

## 2. Current CloudPilot frontend (baseline)

Next.js 16 App Router, React 19, shadcn (14 ui components: alert, avatar, badge, button, card, checkbox, dialog, dropdown-menu, input, label, popover, separator, skeleton, sonner), radix-ui, react-hook-form + zod, axios, next-themes, lucide-react, Rajdhani via `next/font/google`. Polling via `lib/use-poll.ts`. Hand-written zod response schemas (`lib/api/schemas.ts`). No robots/sitemap/OG/JSON-LD. No tabs/select/tooltip/table/command components. Vitest 53 tests, Playwright + axe.

## 3. Patterns to adopt

1. **Workbench per project/environment** with tabs in the URL: `/projects/:p/:env/workbench/:tab`, tabs `analysis | spec | plan | files | checks | approve | deploy | activity`. Durable state: closing the tab and returning shows the same job.
2. **Field status chips, never color-only**: shape + symbol + text. CloudPilot vocabulary for AppSpec fields: `detected` (solid ✓), `inferred` (dashed ~), `confirmed` (solid ✓), `default` (filled), `unknown` (dotted ?), `conflict` (filled ! signal). Severity chips: `Blocks` (filled !), `Warning` (dashed ~), `Note` (quiet i). Policy check chips: Passed ✓ / Warning ~ / Blocks ! / Not run ?. Environment chips: production gets a heavier outline + sr-only "(production)".
3. **Evidence on demand** for every detected value: `file:line`, detector, confidence (already in the analysis report).
4. **Question cards** replace raw BLOCKED messages: the question, options, a recommended value, why, and "answer → re-run". Includes the new choices for committed secrets.
5. **Files tab with Monaco** (`@monaco-editor/react`, built-in `DiffEditor`): generated Dockerfile, `.dockerignore`, compose (hosts), OpenTofu plan summary, side-by-side or inline diff. Lazy-load only on that route; a bundle check fails the build if Monaco reaches the initial bundle.
6. **Real data states everywhere**: loading skeleton rows (aria-busy, static under reduced motion), empty state with next action, error state showing method + path + status + problem detail + request id (CloudPilot already returns `correlation_id`), 403 "You don't have access", and "Backend endpoint not available" for planned features instead of fake data.
7. **Disabled actions explain themselves**: "Approve plan" disabled with the visible reason (e.g. "2 blocking checks, 1 unanswered question"). Approvals show the plan hash they were given on; if the plan changed: "approved on <old hash>, current plan <new hash>".
8. **Live progress from a job stream** (SSE) instead of polling, with the same durable result. Needs an ADR (ADR-016 chose polling); keep polling as fallback.
9. **Theme system**: brands × modes. CloudPilot brands: `cloudpilot` (navy #0B1022 / blue #2F6BFF / teal #19D3C5), `mono` (black/white calm, for focus), `paper` (always light, for print/export). Modes System/Light/Dark via CSS `light-dark()` tokens + `<meta name="color-scheme">`, pre-paint script to avoid flash, `theme-color` meta follows the page background, `font-size-adjust: from-font` against layout shift.
10. **Security in UI**: secrets shown only as references (`secret://cloudpilot/<project>/<env>/NAME`, ARN), never values; repo text and model output rendered as text, never HTML.

## 4. Libraries (adopt in this order)

| Library | Use | Note |
|---|---|---|
| @tanstack/react-query | every API call, cache, refetch, job status | replaces `use-poll` + ad-hoc axios state |
| openapi-typescript + openapi-fetch | types generated from FastAPI `/openapi.json`; CI fails if stale | replaces hand-written response schemas; keep zod for forms |
| shadcn additions: tabs, select, tooltip, sheet, command, table, alert-dialog, scroll-area, progress, breadcrumb, sidebar | missing primitives | via shadcn CLI |
| cmdk (shadcn `command`) | ⌘K palette: jump to project/deployment/host, run "New analysis", "Approve plan" | |
| @tanstack/react-table | deployments, audit log, hosts, members, resources | only where sort/filter/paging is real |
| @monaco-editor/react | Files tab + diff | lazy |
| @xyflow/react (React Flow) | architecture canvas for AWS plans and host topology (Railway-style) | lazy, batch 2 |
| Recharts (or visx) | costs, metrics | batch 3 with monitoring |
| @fontsource-variable/geist + geist-mono (or Inter + JetBrains Mono) | UI + code fonts, self-hosted | keep Rajdhani for the brand wordmark/headings only, self-hosted |
| IBM Plex Sans Arabic or Noto Kufi Arabic | Arabic UI | with RTL |
| next-intl | en/ar, RTL | logical CSS properties (`ms-*`, `me-*`, `start/end`) |
| eslint-plugin-jsx-a11y, msw | a11y lint, API mocks in tests only | |
| web-vitals | send LCP/INP/CLS from real users to the backend | |

Ask the owner before adding each new dependency.

## 5. Competitor practices to bring in

- **Scan, then pick** (Railway): after analysis, a dialog lists detected services and data stores with checkboxes; the user picks what to deploy.
- **Architecture canvas / minimap** (Railway): the plan as a graph (ALB → services → RDS/Redis; or host → Caddy → containers), clickable nodes open config, cost and risks.
- **Deployment page** (Vercel): timeline of steps (source → build → plan → approve → apply → verify), streaming build/apply logs, live URL, instant rollback button, previous deployments list.
- **Cost everywhere** (Flightcontrol): monthly estimate per environment and per component before approval, delta vs current.
- **Agents view** (Railway/Qovery): CloudPilot already has `/agents`; extend with every agent run, what it read, what it proposed, tokens/cost.
- **Environment variables UX**: table with name, plain/secret toggle, source (detected in code / added), required badge, bulk paste `.env`, secrets masked and write-only.

## 6. SEO and Chrome performance

Split the product into two surfaces in the same Next.js app:
- **Public site** (indexed): landing, pricing, features (AWS, on-prem), compare pages (vs Flightcontrol/Porter/Railway), docs, blog, Arabic versions. Server-rendered/static, Metadata API per page (`metadataBase`, title template, description, canonical, `alternates.languages` en/ar with hreflang, Open Graph + Twitter), `app/sitemap.ts`, `app/robots.ts` (disallow `/dashboard`, `/projects`, `/aws`, `/agents`, API), dynamic `opengraph-image.tsx` with the brand, JSON-LD (`Organization`, `SoftwareApplication` with offers, `FAQPage`), `manifest.ts`, icons.
- **App** (not indexed): `robots: { index: false }` on the dashboard layout.

Performance budget (CI-enforced): LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1 at p75; initial JS per marketing route ≤ 150 KB gzip, per app route ≤ 250 KB; Monaco/React Flow/Recharts never in initial bundles; images via `next/image` with sizes; fonts self-hosted with `font-display: swap` + size-adjust; skeletons with fixed dimensions; no layout shift from late-loading chips; respect `prefers-reduced-motion`. Tools: Lighthouse CI on preview builds, `web-vitals` field data, Chrome DevTools performance traces with CPU throttling.

Accessibility: WCAG 2.2 AA, axe in Playwright (already), jsx-a11y, visible focus (`:focus-visible` 2px signal outline), form outlines ≥ 3:1 contrast, every icon button labeled, heading outline correct (state cards adapt h2/h3).

## 7. Information architecture (future-proof)

Sidebar: Dashboard · Projects · Targets (AWS accounts, Servers) · Agents · Activity/Audit · Billing · Team · Settings. ⌘K everywhere. Project → environments → workbench tabs. Targets page lists AWS accounts and on-prem/VPS hosts together (status, agent version, last seen, facts). Placeholders for logs/metrics/chatbot render the "Backend endpoint not available" state until built, with no fake data.

## 8. Rollout

| When | UI work |
|---|---|
| Batch 1 | TanStack Query; generated API types; tabs/select/tooltip/table/command primitives; status/severity chips; question cards; Files tab with Monaco (Dockerfile); env vars & secrets table; deploy timeline with build logs; self-hosted fonts; SEO basics (metadata, sitemap, robots, OG, JSON-LD, noindex app); bundle budget check |
| Batch 2 | Theme brands × modes with `light-dark()`; ⌘K palette; architecture canvas (React Flow); scan-then-pick dialog; Targets page with hosts; SSE job stream; Arabic + RTL; Lighthouse CI |
| Batch 3 | Billing (Paymob) pages, team invites/roles, logs/metrics with charts, chatbot panel, cost dashboard, public site pages (pricing, compare, docs, blog) |
