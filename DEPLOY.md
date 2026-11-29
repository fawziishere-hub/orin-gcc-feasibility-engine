# Deploying to Vercel

This app is a normal Django project; Vercel can host it with two constraints worth knowing first:

| Assumption | On Vercel | What this project does |
|---|---|---|
| A writable local disk | Read-only, per-invocation | Postgres (Neon) via `DATABASE_URL`. Settings refuse to boot on Vercel without it rather than silently lose data |
| Long-running background workers | Not supported | None needed. Requirements are re-scored synchronously on edit; the pool is small |
| `collectstatic` at build time | No build step runs it | `WHITENOISE_USE_FINDERS = True`, so CSS/JS ships inside `sourcing/static` and is served directly |

---

## 1. Create the Neon database

1. Sign up at <https://neon.tech> → **New Project** (pick the region closest to your Vercel region).
2. Dashboard → **Connect** gives you two connection strings:

| Use | String | Note |
|---|---|---|
| App runtime → `DATABASE_URL` in Vercel | host contains **`-pooler`** | PgBouncer, safe for many short-lived lambdas |
| Migrations, run from your machine | host **without** `-pooler` | direct connection; DDL over a transaction pooler can misbehave |

```
postgresql://user:password@ep-xxx-pooler.eu-west-2.aws.neon.tech/neondb?sslmode=require
```

Copy them now — Neon shows the password once. Settings merge `sslmode=require` into `OPTIONS` and
set `CONN_MAX_AGE=0` plus `DISABLE_SERVER_SIDE_CURSORS=True`, which is what makes a transaction
pooler safe for Django.

## 2. Set environment variables in Vercel

Project → Settings → Environment Variables (Production + Preview):

| Variable | Value |
|---|---|
| `DATABASE_URL` | the **pooled** Postgres URL |
| `DJANGO_SECRET_KEY` | long random string |
| `DJANGO_DEBUG` | `0` |
| `PYTHON_VERSION` | `3.12` |

`ALLOWED_HOSTS` and CSRF origins are filled from `VERCEL_URL` automatically; add
`CSRF_TRUSTED_ORIGINS` only if you attach a custom domain.

## 3. Apply migrations and seed (once, from your machine)

The build never touches your database. Use the **direct** (non-pooled) URL here:

```bash
# Windows
set DATABASE_URL=postgresql://...@ep-xxx.eu-west-2.aws.neon.tech/neondb?sslmode=require
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py seed_demo

# macOS / Linux
DATABASE_URL="postgresql://...direct..." .venv/bin/python manage.py migrate
DATABASE_URL="postgresql://...direct..." .venv/bin/python manage.py seed_demo
```

`seed_demo` refuses to overwrite existing roles/candidates unless you pass `--force`. On an empty
database it creates three roles and 15 deduped people, then prints the top matches.

If migrations fail with a connection error, your IP is likely blocked by a Neon allow-list rule, or
you pasted the pooled host by mistake.

## 4. Deploy

```bash
npx vercel        # first run: links the project, previews
npx vercel --prod # production
```

## 5. Smoke test

```bash
curl https://<your-app>.vercel.app/health
# {"status": "ok", "service": "orin-sourcing", "engine": "deterministic",
#  "llm_configured": false, "database_engine": "django.db.backends.postgresql",
#  "roles": 3, "candidates": 15, "matches": 45}
```

`database_engine` must read `postgresql`. If it says `sqlite`, `DATABASE_URL` never reached the
deployment and the site is running on a read-only throwaway file.

Then open `/` and work through a role: edit a weight, add a candidate, shortlist someone.

---

## Known limits on this platform

- **Cold starts** — first request after idle pays ~1–3s of import time, plus Neon wake-up after its
  ~5-minute idle suspension. `curl /health` right before a demo.
- **No auth** — this workspace is single-team by design right now. Do not put real candidate data
  behind a public Vercel URL without adding authentication and tenant scoping.
- **`maxDuration: 60`** — a JD parse or a pool rescore is fast at demo scale, but a 10k-candidate
  pool would need background work again (Celery/Cloud Tasks).
- **Sessions** — stored in Postgres; anonymous visits write rows. Fine for a demo.
- **Admin** — `static/admin` is served by WhiteNoise finders, so `/admin/` is styled without a
  collectstatic step.
