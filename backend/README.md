# CloudPilot

AI-assisted cloud architecture design and deployment platform for small development teams and startups.

The API, the worker and the deploy runner. What the product does is in the [root README](../README.md); how the parts divide the work and which of them may reach AWS or the internet is in [project_context/09](../project_context/09-devops-and-deployment.md).

## Tech stack

| Part | Technology |
|---|---|
| Language / framework | Python 3.12, FastAPI |
| Database | PostgreSQL 16 |
| ORM / migrations | SQLAlchemy 2.0, Alembic |
| Validation / settings | Pydantic, pydantic-settings |
| Authentication | GitHub OAuth for sign-in, PyJWT for tokens |
| HTTP client | httpx |
| Tests and quality | pytest, Ruff (lint and format), mypy |
| Local services | Docker Compose |
| Frontend (separate team) | Next.js |

---

## Folder structure

See [project_context/03](../project_context/03-backend-architecture.md). One rule: **routers handle HTTP only, services hold business logic, models describe tables, schemas define API input and output.**

## Prerequisites

- Python 3.12
- Docker and Docker Compose
- A GitHub account (to create an OAuth App)

---

## Setup

All commands run from the `backend/` folder.

### 1. Virtual environment and packages

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt   # or requirements.txt to run the API only
```

### 2. Start PostgreSQL

```bash
docker compose -f db.yml up -d
docker ps                          # should show cloudpilot-db
```

Local development credentials (do not use these in production): user `cloudpilot`, password `cloudpilot`, database `cloudpilot`, port `5432`.

### 3. Create a GitHub OAuth App

GitHub → Settings → Developer settings → OAuth Apps → New OAuth App:

- Homepage URL: `http://localhost:8000`
- Authorization callback URL: `http://localhost:8000/auth/github/callback`

Copy the Client ID and generate a Client Secret.

### 4. Configure environment variables

Copy the example file and fill in the real values:

```bash
cp .env.example .env
```

| Variable | Example | Purpose |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://cloudpilot:cloudpilot@localhost:5432/cloudpilot` | Database connection |
| `ENVIRONMENT` | `development` | Enables `dev-login`; non-development makes cookies `Secure` |
| `JWT_SECRET_KEY` | (generated, see below) | Signs JWTs |
| `GITHUB_CLIENT_ID` | from GitHub | OAuth |
| `GITHUB_CLIENT_SECRET` | from GitHub | OAuth |
| `FRONTEND_URL` | `http://localhost:3000` | CORS allowed origin and post-login redirect |

Generate a JWT secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`.env` is ignored by git. Only `.env.example` (with fake values) is committed.

### 5. Create the tables

The migrations are in `alembic/versions/`. Apply them:

```bash
alembic upgrade head
```

When you change a model, generate a new migration and review it before committing:

```bash
alembic revision --autogenerate -m "describe the change"
```

Check that `upgrade()` and `downgrade()` contain the expected operations (not only `pass`). New revisions are automatically fixed and formatted by Ruff (hooks in `alembic.ini`, which need `requirements-dev.txt`). The test suite fails if a model change has no migration.

### 6. Seed the database

```bash
python -m app.db.seed
```

The script is idempotent: running it again does not create duplicates. It creates:

- Reference data: `FREE` and `STANDARD` plans
- Development data: users Alice (OWNER, github id `1001`), Bob (ADMIN, `1002`), Carol (MEMBER, `1003`), a team "Acme Startup" with a Free subscription, a project "Demo Shop", a repository, the `main` deployment branch, and three commits

### 7. Run the API

```bash
uvicorn app.main:app --reload
```

- API: http://localhost:8000
- Interactive docs (Swagger): http://localhost:8000/docs

---

## Endpoints

Every endpoint, written from the code: [api-endpoints.md](../project_context/generated/api-endpoints.md). Rules: [project_context/05](../project_context/05-api-specification.md).

### Authentication flow

```
Browser → GET /auth/github/login
        ← redirect to GitHub (random "state" saved in an HttpOnly cookie)
GitHub  → redirects to /auth/github/callback?code=...&state=...
Backend → checks state, exchanges the code, fetches the GitHub profile,
          creates or updates the user, sets the "access_token" cookie,
          redirects to {FRONTEND_URL}/dashboard
```

- The JWT contains only the user id (`sub`) and timestamps. Team roles are checked from the database on each request, because roles can change while a token is still valid.
- The GitHub OAuth token is used once and is **not stored**.
- Signing in does not grant repository access. Private repositories need the GitHub App.

### Quick test without GitHub

1. Open http://localhost:8000/docs
2. Call `POST /auth/dev-login` with `{"github_user_id": "1001"}`
3. Call `GET /auth/me`. You should see Alice.

The cookie is set automatically. In Swagger you can also paste the returned `access_token` into **Authorize**.

---

## For the frontend team (Next.js)

- API base URL: `http://localhost:8000`
- Login: a normal link (full page navigation, not `fetch`) to `http://localhost:8000/auth/github/login`
- After login the user lands on `{FRONTEND_URL}/dashboard`; after a failed login on `{FRONTEND_URL}/login?error=github_failed`
- All API calls must use `credentials: "include"` so the browser sends the cookie
- A `401` from `/auth/me` means "not logged in"
- Use `localhost` everywhere. Do not mix `localhost` and `127.0.0.1`, because cookies are tied to the host name
- `FRONTEND_URL` must match the frontend origin exactly (protocol, host, port, no trailing slash), otherwise the browser reports a CORS error

```tsx
const API = process.env.NEXT_PUBLIC_API_URL; // http://localhost:8000

export const login = () => { window.location.href = `${API}/auth/github/login`; };

export async function getMe() {
  const res = await fetch(`${API}/auth/me`, { credentials: "include" });
  return res.status === 401 ? null : res.json();
}

export async function logout() {
  await fetch(`${API}/auth/logout`, { method: "POST", credentials: "include" });
}
```

In server components, forward the `access_token` cookie manually when calling the API.

---

## Running the tests

Tests use a separate PostgreSQL database so development data is never touched. `tests/conftest.py` overrides every setting (your `.env` is ignored), connects to `TEST_DATABASE_URL` (default `postgresql+psycopg://cloudpilot:cloudpilot@localhost:5432/cloudpilot_test`), refuses any database whose name does not end in `_test`, migrates it with Alembic, and rolls back each test's changes.

```bash
# one time
docker exec -it cloudpilot-db psql -U cloudpilot -c "CREATE DATABASE cloudpilot_test;"

# run
pytest --cov                      # all tests with coverage (CI requires >= 90%)
pytest tests/test_security.py     # fast tests, no database needed
pytest -k callback                # only tests with "callback" in the name
```

The suite covers JWT creation and rejection (tampered, expired, wrong secret, `alg: none`, missing claims), the GitHub OAuth client against a mocked GitHub API, user creation and profile refresh on login, the GitHub callback flow with a fake GitHub client (state checks, failures), cookie behavior, `dev-login`, logout, CORS, the seed script's idempotency, and the migrations (single head, downgrade/upgrade round trip, and no model changes without a migration).

## Lint and type checks

```bash
ruff check .            # lint rules are shared with the AI layer in ../ruff.toml
ruff format --check .   # `ruff format .` to fix
mypy                    # settings in pyproject.toml
```

CI runs these and the tests on every pull request (`Backend lint and types` and `Backend tests`; see the [root README](../README.md#continuous-integration)).

---

## Database

Tables and columns: [database-schema.md](../project_context/generated/database-schema.md). Rules: [project_context/04](../project_context/04-database-design.md).

## Common problems

| Symptom | Cause / fix |
|---|---|
| `ValidationError ... Field required` at startup | A variable is missing in `.env`, or uvicorn was started outside `backend/` |
| `connection refused` | Docker is not running. Run `docker compose -f db.yml up -d` |
| Alembic generates an empty migration (`pass`) | `alembic/env.py` is missing `import app.models` or `target_metadata = Base.metadata`, or `models/__init__.py` does not import every model |
| `ModuleNotFoundError: No module named 'jwt'` | Install `pyjwt` (not `jwt`) |
| `400` or redirect to `/login?error=github_failed` after approving on GitHub | State cookie lost (mixed `localhost` and `127.0.0.1`), wrong client secret, or the callback URL in the GitHub app differs from `GITHUB_REDIRECT_URI` |
| CORS error in the browser | `FRONTEND_URL` does not match the frontend origin exactly. Restart uvicorn after changing `.env` |
| `/auth/me` is always 401 from the frontend | Missing `credentials: "include"` |
| Cookie not stored | `ENVIRONMENT` is not `development`, so the cookie is `Secure` and rejected over plain `http` |

---

## Security notes

- Never commit `.env`, secrets, or tokens. Never log them.
- `dev-login` exists only for development and is disabled when `ENVIRONMENT` is not `development`.
- The JWT is stored in an HttpOnly cookie, so JavaScript (and XSS) cannot read it. `SameSite=Lax` gives basic CSRF protection, and state-changing requests from an unexpected `Origin` are refused.
- In production the frontend and API must share a parent domain (for example `app.example.com` and `api.example.com`) so the cookie is not treated as third-party.
- There is no refresh token yet. Tokens expire after 30 minutes and the user signs in again.
