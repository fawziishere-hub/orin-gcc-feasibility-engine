# Orin — placement workspace for Cercli

Orin is Cercli's AI sourcing agent. This is the workspace it runs inside: a recruiter picks a
role, Orin reads the job description into weighted requirements, and every candidate in the
talent pool is ranked against them **with the evidence attached**.

```
Role → parsed requirements → ranked shortlist → per-requirement evidence → shortlist
```

The product is built around the role, because that is the unit a recruiter actually works in.
Costing and visa routing live in the compliance team's world; sourcing lives in this one.

---

## What the screens do

| Screen | Job |
|---|---|
| **Roles** | Every open req, its pipeline at a glance, and the three strongest people against it |
| **Role workspace** | The requirements rail (editable, weighted) beside the ranked shortlist. Change a weight and the order recomputes **live**, without a page reload |
| **Candidate evidence** | One person against one role: every requirement marked MET / PARTIAL / MISS / UNKNOWN, with the quoted reason and the points earned |
| **Compare** | Two to four people read side by side against the same requirements, with the strongest cell per row highlighted |
| **Shortlist brief** | A client-ready, printable document: each shortlisted person, why they fit, and what to verify |
| **Talent pool** | Everyone sourced, deduped across sources, with their best-matching role |
| **Pool insights** | Supply-side analytics: skill coverage, mobility, and where the pool is thin against open roles' must-haves |

---

## The design rule: parsers read, code computes

| Layer | Owns |
|---|---|
| `services/jd_parser.py` | Turning a JD into requirement candidates: skills, years, languages, domain, salary band, must vs nice |
| `services/candidate_parser.py` | Reading a pasted profile: name, title, location, years, skills, salary, authorisation, relocation |
| `services/normalize.py` | The canonical vocabularies — skill synonyms, languages, cities, domains, illustrative FX rates |
| `services/scoring.py` | **Every score.** Pure functions, no database, no model calls, fully unit-tested |
| `services/ingest.py` | The single path: parse → dedupe/merge → persist → score against open roles |
| `views.py` / `templates/` | Recruiter UI + the JSON API the UI talks to |

A language model can help *read* messy text, but it can never write a score, a weight, or a
blocker. Parsing is deterministic today; the parser functions are the seam where an LLM extractor
can be added later, and its output would pass through the same normalisation and validation.

### How a score is made

Each requirement has a weight (1–5) and a must-have flag. Must-haves count double.

| Status | Credit | Meaning |
|---|---|---|
| MET | 1.00 | Evidence found |
| PARTIAL | 0.50 | Related or adjacent evidence (e.g. open to relocation, skill only mentioned) |
| UNKNOWN | 0.25 | Our data is silent — verify, don't assume absence |
| MISS | 0.00 | Evidence contradicts the requirement |

`score = round(100 × earned ÷ possible)`.

A missed **must-have** is a *blocker*: it is listed by name and caps the score at 65, so a blocked
candidate can never outrank a clean match of the same shape. Verdicts: **Strong** (≥80, no
blockers), **Promising** (≥60), **Stretch** (≥35), **Weak**.

Salary comparison converts both sides to monthly USD through fixed illustrative rates, and treats
a below-band expectation as a level check rather than a rejection.

### Dedupe

Profiles are merged on, in order: LinkedIn slug → email → exact name with no conflicting
identifier. Every merged variant is kept and shown on the candidate page, so a recruiter can see
that the same person arrived from LinkedIn and a referral.

---

## Run it

```bash
python -m venv .venv && .venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py seed_demo          # three roles, seventeen profile pastes → fifteen people, scored for real
python manage.py runserver
```

Open <http://127.0.0.1:8000/>. `seed_demo --force` rebuilds the demo from scratch. `/health` reports
database and pool state.

### Configuration

`.env` is optional and git-ignored; every setting has a working default.

| Key | Default | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | dev value | Django secret |
| `DJANGO_DEBUG` | `1` | `0` in production enables WhiteNoise |
| `DATABASE_URL` | SQLite | Postgres/Neon in production |
| `DEEPINFRA_API_KEY` | unset | Reserved for an LLM extractor; not used by scoring |

### Tests

```bash
pytest        # 39 tests: parsers, scoring maths, dedupe, ingest, endpoints, CSRF
```

---

## JSON API

The UI is server-rendered; these endpoints back its interactions and are usable on their own.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/preview-jd` | Parse a JD without saving — the "what Orin understood" preview |
| `POST` | `/api/roles` | Create a role from a JD; scores the whole pool |
| `POST` | `/api/roles/<id>/candidates` | Paste one or many `---`-separated profiles into a role |
| `POST` | `/api/candidates` | Add to the pool; scores against every open role |
| `POST` | `/api/roles/<id>/rescore` | Recompute every match for the role |
| `PATCH` | `/api/requirements/<id>` | Change weight or must-have; returns the re-ranked shortlist + stats so the UI updates without a reload |
| `POST` | `/api/roles/<id>/requirements` | Add a manual requirement |
| `POST` | `/api/matches/<id>/stage` | `RANKED`, `SHORTLISTED`, `DISMISSED` |
| `GET` | `/health` | Engine + database status |

---

## Caveats

- **Parsing is heuristic.** It handles the common profile/JD shapes well and degrades to UNKNOWN
  rather than guessing. Requirements are editable, which is the designed correction path.
- **FX rates are illustrative** and live in one dict in `normalize.py`.
- **Name-only dedupe** can merge two different people who share a name. LinkedIn or email should
  always be captured when available.
- **No authentication or tenant scoping yet** — this is a single-team workspace, not multi-tenant.
- Weights are defaults from the JD's structure, not legal or market truth. A recruiter owns them.

Deploying to Vercel? See **[DEPLOY.md](DEPLOY.md)**.
