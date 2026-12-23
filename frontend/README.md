## Tech stack

| Part            | Technology                                       |
| --------------- | ------------------------------------------------ |
| Framework       | Next.js 16 (App Router, Turbopack)               |
| Language        | TypeScript (strict)                              |
| Styling         | Tailwind CSS v4                                  |
| Components      | shadcn/ui on Radix in `src/components/ui`, ours in `src/components/app` |
| Icons           | Lucide                                           |
| Validation      | Zod                                              |
| HTTP client     | `fetch`, answers checked with Zod against the API's own types |
| Auth            | A session of the FastAPI backend, named by a cookie |
| Package manager | pnpm                                             |

Not used: `next-auth`, tokens in `localStorage`, refresh tokens.

---

## Prerequisites

- Node.js 24 LTS (the version CI uses, from `.nvmrc`; Next.js 16 requires at least 20.9)
- pnpm (`npm i -g pnpm`); it switches to the version pinned in `package.json` (`packageManager`, currently 12.29.0)
- Backend running at `http://localhost:8000` (only for `pnpm dev`; lint, tests, and `pnpm build` do not need it)

---

## Environment

Copy `.env.example` to `.env.local`:

```bash
cp .env.example .env.local
```

| Variable              | Example                 | Purpose                                 |
| --------------------- | ----------------------- | --------------------------------------- |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Used in the browser (sign-in link, requests); inlined at build time |
| `API_INTERNAL_URL` (optional) | `http://backend:8000` | Used by server-side code (session lookup) when the API has a different internal address, e.g. in Docker; defaults to `NEXT_PUBLIC_API_URL` |

To run the whole stack in Docker instead, see [docs/environments.md](../docs/environments.md).

> Use `localhost` everywhere, never `127.0.0.1`. Cookies are host-bound.

---

## How to run

```bash
pnpm install
pnpm dev
```

Open http://localhost:3000.

Make sure the backend is running in a separate terminal (see backend README).

---

## Where things are

| Folder | What is in it |
|---|---|
| `src/app` | Pages. `(dashboard)` needs somebody who is signed in, `(design)` is the component book |
| `src/components/app` | One component for each job: fields, tables, times, money, people, confirmations. The rules are in [34](../project_context/34-frontend-design.md) |
| `src/components/{deployments,architecture,observe,guide,public}` | Parts that know something of the product |
| `src/lib` | Requests, sessions, texts, rules without a page; tests stand beside them |
| `ops/` | The operations console: an application of its own with the same components |
| `e2e/` | Browser tests, run by `scripts/e2e.sh` |

Look at every component in all its states: `DESIGN_PREVIEW=true pnpm build && DESIGN_PREVIEW=true pnpm start`, then `/design/components`.

---

## Signing in

1. Somebody opens a page. Without a session the page sends them to `/login?next=…`.
2. "Continue with GitHub" goes to the API, GitHub, and back to the page they wanted.
3. The API sets the HttpOnly cookie. Pages ask it who that is (`/auth/me`).
4. If a session ends on an open page, a dialog asks again there. What was typed stays, and what was asked is asked once more.

An API that does not answer signs nobody out. How and why: [ADR-065](../project_context/12-decisions-adr.md).

---

## Scripts

| Command          | Purpose                                                       |
| ---------------- | ------------------------------------------------------------- |
| `pnpm dev`       | Dev server (Turbopack)                                        |
| `pnpm build`     | Production build                                              |
| `pnpm start`     | Run production build                                          |
| `pnpm lint`      | ESLint                                                        |
| `pnpm typecheck` | Generate Next.js route/env types, then `tsc --noEmit`         |
| `pnpm test`      | Vitest unit tests (`src/**/*.test.ts`)                        |

CI (`Frontend checks`) runs `pnpm install --frozen-lockfile`, `lint`, `typecheck`, `test`, and `build` on every pull request. If you change dependencies, commit the updated `pnpm-lock.yaml`.

No formatter is configured. The style: single quotes, no semicolons, no trailing commas, lines of up to 130 letters.

Add a shadcn component:

```bash
pnpm dlx shadcn@latest add <component>
```

---

## Notes

- Every page is drawn for each request, because only scripts with the nonce of that answer run. Do not turn on `cacheComponents`: a page prepared in advance has no nonce.
- The `access_token` cookie is HttpOnly — JavaScript cannot read it. Get user data via `/auth/me`.
- A session ends after an hour without activity and after twelve in any case. Requests of a page that refreshes itself carry `X-Background` and do not prolong it.
