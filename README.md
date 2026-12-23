# Personal Finance App

A household expense tracker for two people, with analytics.

Each member of the household logs their own expenditures against a shared set of categories and payment methods. Everything lands in a PostgreSQL star schema, which is exported to Tableau Cloud and embedded back into the app as a dashboard — so the same data serves both day-to-day entry and month-over-month analysis.

> **Status:** in active development. Shared expenses are currently recorded as a boolean flag; income-proportional splitting between household members is designed but not yet implemented.

## Stack

| Layer | Choice |
| --- | --- |
| Frontend | Streamlit (multipage) |
| API | FastAPI + SQLAlchemy, JWT auth |
| Database | PostgreSQL 15 (dimensional star schema) |
| Analytics | Tableau Cloud, via a `.hyper` extract published by an in-app ETL |
| Runtime | Docker Compose |
| Dependencies | uv for the backend, npm for the web app, Poetry for the legacy Streamlit frontend |

## Running it

Requires Docker and a `.env` file at the repo root (see [Configuration](#configuration)).

```bash
docker compose up --build
```

The backend applies any pending database migrations before it starts serving, so an empty volume builds itself.

| Service | URL |
| --- | --- |
| App (Streamlit) | http://localhost:8501 |
| API docs (Swagger) | http://localhost:8000/docs |
| pgAdmin | http://localhost:5050 |

Both application containers bind-mount their source, so code edits reload without a rebuild. Rebuild only after changing `pyproject.toml` or the lock file (`uv.lock` for the backend, `poetry.lock` for the legacy frontend):

```bash
docker compose build --no-cache backend
```

### Use it from another device on your home network

The stack already listens on all interfaces, so a phone or laptop on the same Wi-Fi can open the app directly.

1. On the machine running Docker, find its IPv4 address:

   ```powershell
   ipconfig
   ```

   Use the `IPv4 Address` of the active Wi-Fi or Ethernet adapter (something like `192.168.0.23`), not the `vEthernet (WSL)` one.

2. On the other device, open `http://<that-ip>:8501`.

3. If it doesn't load, Windows Defender Firewall is probably blocking it. In an **administrator** PowerShell, allow Streamlit's port on private networks only:

   ```powershell
   New-NetFirewallRule -DisplayName "Personal Finance (Streamlit 8501)" -Direction Inbound -Protocol TCP -LocalPort 8501 -Action Allow -Profile Private
   ```

   Make sure your home network is set to *Private* in Windows network settings, or the rule won't apply. Remove it later with `Remove-NetFirewallRule -DisplayName "Personal Finance (Streamlit 8501)"`.

Only port 8501 needs to be reachable. Streamlit calls the API from inside the Compose network (`http://backend:8000`), so the API (8000), pgAdmin (5050) and Postgres don't need firewall rules — leave them closed.

Before you do this, set `ALLOWED_SIGNUP_EMAILS` in `.env` to the household's emails (comma-separated) and restart the backend. Otherwise anyone on your network who opens the page can create an account.

### Forgotten passwords

**Forgot password?** under the login form emails a one-time link (valid for 30 minutes) that opens a "Set a new password" form. Until you configure SMTP (see [Configuration](#configuration)), the email is printed to the backend log instead of sent:

```bash
docker compose logs backend | grep reset_token
```

Without email, set a password directly from the terminal (it prompts twice):

```bash
docker compose exec backend python reset_password.py someone@example.com
```

### Running a service outside Docker

The backend is a uv project; the legacy Streamlit frontend is still a Poetry project.

```bash
docker compose up -d db      # database only

cd backend  && uv sync && uv run alembic upgrade head && uv run uvicorn main:app --reload
cd frontend && poetry install && poetry run streamlit run Home.py
```

### Seeding demo history

To build and test month-over-month views before real history exists, seed a few months of shared and personal expenses, with a settlement squaring up each finished month:

```bash
docker compose exec backend python seed.py                    # 6 months ending this month
docker compose exec backend python seed.py --months 12 --random-seed 7
```

It uses the household configured on Manage Settings (it never creates users), writes through the same code as `POST /expenditures/`, and refuses to write into months that already hold expenses unless you pass `--append`. To start over, `docker compose down -v`. Then press Refresh on Manage Settings to publish it to Tableau.

Note the `alembic upgrade head`: outside Compose nothing runs it for you, and the app no longer creates its own tables. The backend uses flat imports (`import models`), so it must be started from within `backend/`. It also reads `DB_HOST` from `.env` directly, which is set to `db` for the Compose workflow — that name only resolves inside the Compose network, so running the API on the host requires setting `DB_HOST=localhost` first.

## Configuration

All configuration comes from a single `.env` at the repo root. It is gitignored; start from the committed template:

```bash
cp .env.example .env
```

`.env.example` lists every variable with a comment on what it does. The backend reads them through one typed settings object (`backend/config.py`) and **refuses to start if a required one is missing**, naming the variable:

| Variable | Required | Notes |
| --- | --- | --- |
| `DB_USER`, `DB_HOST`, `DB_NAME` | yes | `DB_HOST=db` inside Docker, `localhost` outside |
| `DB_PASSWORD` | no | empty means no password |
| `DB_PORT` | no | default `5432` |
| `SECRET_KEY` | yes | `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | no | default `30` |
| `ALLOWED_SIGNUP_EMAILS` | no | comma-separated emails allowed to sign up; empty = open. Set it before using the app over the LAN |
| `EMAIL_BACKEND` | no | `console` (default: reset emails are printed to the backend log) or `smtp` |
| `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM` | only for `smtp` | for Gmail, `SMTP_PASSWORD` is an [App Password](https://myaccount.google.com/apppasswords) (needs 2-Step Verification) |
| `SMTP_HOST`, `SMTP_PORT` | no | default `smtp.gmail.com`, `587` (STARTTLS) |
| `FRONTEND_BASE_URL` | no | where reset links point; default `http://localhost:8501`. Use the LAN address so links work from a phone |
| `PASSWORD_RESET_EXPIRE_MINUTES` | no | default `30` |
| `TABLEAU_SERVER_URL`, `TABLEAU_SITENAME`, `TABLEAU_TOKEN_NAME`, `TABLEAU_TOKEN_VALUE` | only for Refresh | checked when publishing; the error names whichever are missing |
| `TABLEAU_PROJECT_NAME` | no | default `Finance App 2026`; must match the project your workbook uses |
| `PGADMIN_DEFAULT_EMAIL`, `PGADMIN_DEFAULT_PASSWORD` | for pgAdmin | read by `docker-compose.yml` only |
| `API_URL` | no | where Streamlit reaches the API; Compose sets it |

## Data model

A dimensional star schema, defined in `backend/models.py` — that file is the single source of truth for the schema.

```
                 dim_user            dim_category
                     │                     │
                     └──── fact_expenditures ────┐
                                  │              │
                        dim_payment_method  (transaction_timestamp, price,
                                             nature, installments)
```

Who *bears* each expense lives in `fact_expenditure_split` (one row per person per expense, with the share snapshotted at write time); `fact_settlement` records money moved between the two of you to square up.

Dimensions carry unique constraints on their natural keys, so a category is identified by `(primary_category, sub_category)` and a payment method by `(method_name, institution)`.

Timestamps are stored timezone-aware and converted to `America/Sao_Paulo` at the display and ETL boundaries.

## Analytics pipeline

`POST /refresh` (exposed as **Run ETL Pipeline** on the Manage Settings page) runs `backend/etl/main.py`:

1. **Extract** — join the fact to its dimensions, converting timestamps to local time.
2. **Transform** — `pantab` writes one `.hyper` extract per datasource to `artifacts/`.
3. **Publish** — `tableauserverclient` signs in with a Personal Access Token and overwrites each datasource on Tableau Cloud.

| Datasource | One row per | Use it for |
| --- | --- | --- |
| `expenditures` | expense (full price on the payer) | legacy workbooks |
| `allocations` | person × expense | who bears what, by purchase month |
| `cashflow` | person × expense × installment | what each month actually cost, installments spread over billing months |
| `settlements` | payment between members | squaring up |

The Tableau page then embeds the published dashboard in an iframe.

## Project layout

```
backend/          FastAPI service
  main.py           routes, auth dependency, DB session
  models.py         SQLAlchemy ORM — source of truth for the schema
  schemas.py        Pydantic request/response contracts
  auth.py           bcrypt hashing, JWT minting, reset-token hashing
  email_sender.py   console / SMTP email, for password reset
  reset_password.py CLI: set a user's password without email
  ledger.py         expense + split-row writes, shared by the API and the seed
  seed.py           on-demand demo history for analytics (see below)
  alembic/          migrations — versions/ holds the revision chain
  etl/              Tableau extract + publish
frontend/         Streamlit app
  config.py         API_BASE_URL, from API_URL
  Home.py           login / signup
  common.py         login check, cached API reads, toasts, month pickers
  sections/         the parts the pages are built from (overview, joint, settle, my month, history)
  pages/            Add expense, Our expenses, My expenses, Tableau, Settings
docker-compose.yml
```

## Development

Work happens on branches off `develop` and merges to `main` via pull request.

```
main ← develop ← feature/… | fix/… | chore/…
```

### Schema changes

The database schema is versioned with [Alembic](https://alembic.sqlalchemy.org/). `backend/models.py` remains the source of truth for what the schema *should* be; the revisions in `backend/alembic/versions/` are the record of how it got there. The backend container runs `alembic upgrade head` on startup, so a fresh volume migrates itself.

To change the schema:

```bash
# 1. edit backend/models.py
# 2. generate a revision from the difference
docker compose exec backend alembic revision --autogenerate -m "add whatever"
# 3. READ the generated file in backend/alembic/versions/ before running it
# 4. apply it
docker compose exec backend alembic upgrade head
```

Step 3 is not optional. Autogenerate compares your models to the live database and infers operations from the difference — it cannot tell a rename from a drop-and-add, and it does not know that `default=` in `models.py` is applied by Python rather than by Postgres, so new columns arrive as NULL on existing rows unless the migration backfills them.

The first revision was stamped onto the pre-existing database rather than executed against it, so it has never actually run here. After changing it, verify it still builds a correct database from nothing:

```bash
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE fresh_check;"'
docker compose exec -e DB_NAME=fresh_check backend alembic upgrade head
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" --schema-only --no-owner fresh_check'
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE fresh_check;"'
```

The result must match the schema of the real database.

## License

See [LICENSE](LICENSE).
