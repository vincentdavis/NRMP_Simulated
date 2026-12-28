# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Development Commands

### Setup and Dependencies
```bash
# Install dependencies using uv
uv sync

# Local configuration: DEBUG defaults to off, and with DEBUG off the app refuses to start without SECRET_KEY and
# DATABASE_URL. For development copy .env.example to .env (it sets DEBUG=True).
cp .env.example .env

# Activate virtual environment (if needed)
source .venv/bin/activate
```

### Django Development
```bash
# Run development server
python manage.py runserver

# Create and apply migrations
python manage.py makemigrations
python manage.py migrate

# Run Django system check
python manage.py check

# Create superuser
python manage.py createsuperuser

# Shell access
python manage.py shell
```

### Frontend Development (Tailwind CSS)
```bash
# Start Tailwind CSS development watcher (run in separate terminal)
python manage.py tailwind start

# Build Tailwind CSS for production
python manage.py tailwind build

# Install Tailwind CSS dependencies (if needed)
python manage.py tailwind install
```

### Code Quality and Testing
CI (`.github/workflows/ci.yml`) runs all of these on every push and pull request; pre-commit
(`uvx pre-commit install`) runs the fast ones before each commit.
```bash
# Run linter and formatter (Ruff)
uv run ruff check .
uv run ruff format .

# Spelling
uv run codespell .

# Type checking (mypy with the django-stubs plugin)
uv run mypy .

# Migrations are up to date
uv run python manage.py makemigrations --check --dry-run

# Run tests (pytest-django + hypothesis; NRMP_Simulated/settings_test.py runs the production configuration
# against an in-memory SQLite database; set NRMP_TEST_DATABASE_URL=postgres://... to use PostgreSQL)
uv run pytest

# Browser tests (Playwright + axe; need the built CSS and `uv run playwright install chromium`)
uv run pytest -m e2e

# Validation report: the match engine against theory and an independent solver on random markets
uv run python manage.py nrmp_validate --markets 500 --misreport-markets 100

# Save the public example runs again (nrmps/example_runs/) after a change of the engine, a preset or a seed; the
# tests fail until they are saved and committed (--check writes nothing)
uv run python manage.py nrmp_examples
```

### Docker Development
```bash
# Build Docker image
docker build -t nrmp-simulated .

# Production-like local stack (PostgreSQL + the image, DEBUG off) at http://localhost:8000
docker compose up --build
```

Deployment (Railway) is described in `docs/DEPLOY.md`.

## Architecture Overview

A Django app that simulates the residency Match (NRMP) between applicants and residency programs, implementing
model 2.1 (`docs/model_spec.md`). The interface says "applicant" and "program".

### Core Domain Models (`nrmps/models.py`)

- **Simulation**: owned by a `User`; `params` holds the draft parameters (JSON of `nrmps.params.SimulationParams`,
  schema v2; `load_params` upgrades older versions; `get_params()` validates). `Simulation.objects.owned_by(user)` for
  access, `.with_run_summary()` for lists; `lock()` takes a row lock inside `transaction.atomic()`. `origin` records
  the preset or parameter file the parameters came from (`nrmps.origins`; runs keep a copy); it is not a parameter.
- **PopulationUpload**: an uploaded CSV for one side (applicants or programs), parsed and stored as npz; runs use it
  instead of generating that side.
- **SimulationRun**: one execution. Frozen parameters with the seed used, the parameter hash, version stamps (model,
  engine, schema, app, git SHA, numpy, Python), population source and digest, per-stage fingerprints, sizes, status,
  progress and the diagnostics (`metrics`). At most one queued or running run per simulation.
- **StageRun**: one stage of a run with its fingerprint, timing and counts (or the error of the stage that failed),
  recorded as the stage finishes, so a running run's page shows how far it has got.
- **RunArtifact**: npz bytes of a run: the population, the per-agent pre-interview results, and the stage decisions
  (`engine.persistence.StageRecord`: every application with its signal, invitation wave, interview, both list ranks,
  and the match).
- **Stage**: the eight pipeline stages, population to match; all are implemented.
- **SavedPreset**: parameters a user saved (without the seed) to start new simulations from.
- **User**: custom user; email unique ignoring case, `email_verified_at` set by signed confirmation links.

Continuous pair-level values (utilities, observed and post-interview views, ranks) are never stored:
`runs.RunData` recomputes them exactly from the stored population, the parameters and the seed. Only decisions are
stored.

### Modules

```
nrmps/
├── models.py             # domain models (above)
├── params.py             # SimulationParams: typed, versioned parameter schema (pydantic), the source of truth
├── params_forms.py       # Django forms and formsets generated from the schema (the parameter editor, sliders)
├── presets.py            # named parameter presets (changes from the defaults); group templates (applicant groups only)
├── origins.py            # where the parameters came from (preset or file) and what changed since; the parameters
│                         #   that differ between two sets (the comparison page uses it too)
├── previews.py           # the live "Resulting Market" panel beside the parameter form; the applicant groups in words
├── engine/               # model 2.1, pure numpy, no Django: rng (streams, Philox), population, utility, rank,
│                         #   metrics, applications, signals, invitations, interviews, rol, match (deferred
│                         #   acceptance), outcomes, validate (checks of every match), pipeline (run_pipeline),
│                         #   persistence (npz, digest, StageRecord)
├── runs.py               # start_run / dispatch_run / execute_run, fingerprints, run_wait (what a queued run
│                         #   waits for), RunData (recomputed pair values, stage rows and totals, CSV rows)
├── validation.py         # the validation report: random markets against theory and an independent solver
├── tasks.py              # django.tasks task that executes a run (immediate backend or django-tasks-db worker)
├── pipeline.py           # stage state machine for the stepper: done, stale (with the reason), running, planned ...
├── quotas.py             # per-account quotas (simulations, runs and pairs per day, verified email)
├── ratelimit.py          # rate limits counted in the database (sign-ups and password resets per IP; confirmation
│                         #   emails, runs and uploads per account)
├── population_csv.py     # CSV format for population upload/download (one module for both directions)
├── views.py              # public pages, simulation list, the simulation page, runs and uploads (HTMX)
├── run_views.py          # a run's tabs (summary, population, before interviews, applications with filters, match,
│                         #   applicant groups), the applicant and program lists, one agent's stages, downloads; the
│                         #   comparison page. RunPages is the run a page shows: a user's run, or a saved example
│                         #   (page functions)
├── tables.py             # the applicant and program lists' search, column filters (from the URL query), sort,
│                         #   column statistics and shading steps, in numpy over RunData's arrays
├── examples.py           # saved example runs, public at /examples/: the registry (preset, seed, texts), saving
│                         #   them as files, loading them without the database, whether they are out of date
├── example_runs/         # the saved runs' files (the format of `nrmp_run --out`), written by `nrmp_examples`
├── example_views.py      # the examples' pages for everyone: a run's pages, read-only, with a download limit
├── charts.py             # chart payloads: the run tabs' charts, one agent's network (static/js/nrmp-charts.js)
├── groups.py             # outcomes by applicant group from the stored decisions: rows, key numbers, the tab's charts
├── compare.py            # two runs side by side (/compare/): what they share (stage fingerprints), key numbers with
│                         #   differences, the parameters that differ, charts with both runs
├── account_views.py      # sign-up, account page, email confirmation, data export, deletion
├── help_views.py         # the /help/ guide pages and the staff-only developer reference
├── guide.py              # renders the guide: Markdown in help_content/, TeX formulas to MathML, shortcodes
├── help_content/         # the guide's pages (Markdown with front matter; {{value}} and [[block]] shortcodes)
├── help_registry.py      # help for actions, table columns, pages and charts (the chart catalog: "?" popovers,
│                         #   Help panels, the guide's chart section)
├── help_search.py        # search of the help (/help/search/): guide sections, glossary, parameters, charts ...
├── seo.py                # search engines: the public pages' titles and descriptions, canonical addresses, link
│                         #   previews, structured data, the sitemap (/sitemap.xml, /robots.txt in views.py)
├── checks.py             # system checks of the help (nrmps.H001-H004)
├── ops_views.py          # staff-only /ops/: runs per day, failures, durations, queue, workers, quota use
├── accounts.py           # confirmation tokens and emails, the personal data export
├── versions.py           # version stamps stored with runs
├── forms.py              # account and simulation forms, the upload form
├── limits.py             # NRMP_MAX_PAIRS size limit
├── exceptions.py         # SimulationError and subclasses: problems shown to the user instead of a 500
├── security.py           # proxy-aware client IP (django-axes, rate limits)
├── middleware.py         # login required: HTMX requests and POSTs come back to the page they were sent from
├── admin.py              # admin registrations (runs and artifacts read-only)
├── management/commands/  # nrmp_run (the engine headless), nrmp_validate (validation report), seed_demo,
│                         #   nrmp_worker (queued runs), nrmp_cleanup, nrmp_examples (save the example runs)
└── templatetags/         # form_tags (field_row, cell), list_tags (sort_th), nav_tags (nav_link), format_tags
                          #   (percent), help_tags (help_icon, page_help), chart_tags (chart_figure), run_tags
                          #   (run_url), seo_tags (jsonld)
templates/nrmps/          # pages; partials/ (pipeline, run panel, population), components/, runs/ (the run's tabs
                          #   extend runs/_layout.html; _table_*.html: the lists' filters and statistics), help/
theme/                    # base template and the Tailwind/daisyUI build (theme/static_src)
static/js/site.js         # toasts, confirmation dialog, busy forms, HTMX errors, sliders, unsaved-changes guard,
                          #   display settings (theme, chart patterns, table shading), autosubmit selects, list editors,
                          #   the result lists' live filters
static/js/nrmp-charts.js  # the chart registry: draws [data-chart] elements (ECharts charts, sigma.js networks) from
                          #   json_script payloads when they come into view; chart tokens, tip(), format.*
static/vendor/            # htmx, Alpine.js, ECharts, sigma.js and graphology by version (`npm run vendor`)
docs/                     # review, plan, status, deployment, model spec
.railway/railway.ts       # the Railway service (docs/DEPLOY.md): only `railway config apply` changes it, never a deploy
```

### Technology Stack

- Django 6.1 (LoginRequiredMiddleware, MAILERS email), SQLite for development, PostgreSQL in production (Railway)
- HTMX + Alpine.js, Tailwind CSS 4 + daisyUI 5 (built by django-tailwind's npm project), Apache ECharts 6 (charts),
  sigma.js 3 + graphology (networks), all vendored; Django's Content Security Policy (report-only for now)
- django-axes (login throttling), WhiteNoise (compressed, hashed static files), Logfire (only with a token)
- Tests: pytest-django, hypothesis, Playwright + axe; ruff, mypy (django-stubs), codespell; GitHub Actions

### Development Guidelines

**Templates**:
- Render form fields with `{% load form_tags %}{% field_row form.field %}` (daisyUI 5 fieldset with help text and
  errors wired to `aria-describedby`); sortable list headers with `{% load list_tags %}{% sort_th key label %}`.
- Tables: wrap every data table in `<div class="table-scroll" tabindex="0" role="region" aria-label="...">` (bounded
  height, sticky header; styles.css); add `table-pin-col-1` or `table-pin-col-2` to the `<table>` to keep the name
  column in view on wide tables, `self-start` on boxes side by side in a grid, and an `{% empty %}` row to lists.
- Use daisyUI 5 class names only; `nrmps/tests/test_css_classes.py` fails on classes missing from the built CSS.
- Help: every table column and action button needs an entry in `nrmps/help_registry.py`; use
  `{% sort_th key label align help="table.column" %}` or `{% help_icon "column" "table.column" %}` in a `<th>`, and
  `{% help_icon "action" key %}` next to a button. New pages add a `PAGES` entry and `{% page_help key %}`. Never put
  a display class (card, flex, block) on an element with the `popover` attribute: it would show while closed.
- Charts: add a payload in `nrmps/charts.py`, an entry in the chart catalog (`help_registry.CHARTS`: the question
  it answers, what it shows, how to read it), and a figure with `{% load chart_tags %}{% chart_figure chart "key"
  "kind" %}`; register new kinds in `static/js/nrmp-charts.js` (ECharts, or `{engine: "sigma"}` for networks). Every
  chart needs a summary sentence (and a table where the numbers matter). Build tooltips with `tip()` (it escapes
  every value; names come from uploaded files) and numbers with `format.*`; take colours from the tokens
  (`--viz-*` in styles.css), never hard-coded.
- Search engines: only the pages in `nrmps/seo.py` (`PAGES`, the guide's pages through `seo_title` and
  `description` in their front matter, and the examples' main pages in `EXAMPLE_PAGES`) are indexed; every other
  page gets `noindex`. A new page that visitors can open needs an entry there, or a place in the not-indexed list of
  `nrmps/tests/test_seo.py`, and its template takes its title from `{{ seo.title }}`.
- A run's pages also show the saved example runs to everyone (`run_views.RunPages`): in their templates, link to
  the run's other pages with `{% load run_tags %}{% run_url "match" %}` (never `{% url 'nrmps:run_...' %}`), and
  put anything that changes the run or leads into the user's simulations inside `{% if not example %}`. A new run
  page needs its `example_...` address and view (`nrmps/example_views.py`), or must not be linked from the shared
  templates.
- Scripts are static files: no inline `<script>` (except with `nonce="{{ csp_nonce }}"`) and no inline event
  handlers (`onchange=`); the Content Security Policy (report-only, enforced from step 5.5) would block them, and
  every browser test fails on a violation.

**Code Style**:
- Line length: 120 characters
- Use double quotes for strings
- Ruff handles formatting automatically
- Docstrings required for all public functions/classes

**Performance Considerations**:
- The engine walks pairs in blocks of `NRMP_BLOCK_PAIRS` with fixed-order arithmetic (model_spec.md §12.7), so a
  block equals the same entries of the full matrix and memory stays bounded; never materialise all pairs in the
  database.
- Runs execute inside the request with `TASK_BACKEND=immediate` (default; limit `NRMP_MAX_PAIRS`) or in a worker
  with `TASK_BACKEND=database` (`manage.py nrmp_worker`; limit `NRMP_MAX_PAIRS_WORKER`). Start runs with
  `runs.start_run` + `runs.dispatch_run` so both work; `run_now` always executes in-process (commands, tests). On
  SQLite the server and the worker share the file: settings make every SQLite transaction IMMEDIATE (waiting up to
  20 s for the write lock) so they queue instead of failing with "database is locked".
- Changing a formula, stream ID or draw recipe changes results: it needs a new `MODEL_VERSION` (model_spec.md §12),
  and the public example runs must be saved again (`manage.py nrmp_examples`; a test fails until they are).

**Security**:
- Everything that sends an email to an address someone typed in needs a rate limit (`ratelimit`).
- Every page requires login unless marked `@login_not_required`; load simulations with `get_owned_simulation()`.
  The public example pages never read the database (a test asserts no query), so they cannot show an account's data.
- Loop over dictionaries whose keys come from users (groups, tiers, attributes, the query) with `{% for key, value in
  things|pairs %}` (format_tags), never `things.items`: Django looks up a key called "items" first.
- Never mark user content safe in templates (a test bans `|safe`); pass data to JavaScript with `json_script`.
- Engine and log messages identify records by id, never by participant names.

### Current Implementation Status

The project is being reworked according to a review and phased plan:

- `docs/PROJECT_REVIEW.md`: findings and the phased plan (Phases 0–8). §0 reconciles the review with this repository.
- `docs/IMPLEMENTATION_STATUS.md`: what has been done so far, step by step, and open owner decisions.
- `docs/review/`: appendices (model spec draft, stage spec, parameters, UX, visualization, help, engineering) and
  `FINDINGS.md`, the register of every finding (IDs such as SIM-1 or ENG-3) with evidence and recommendations.
- `docs/model_spec.md`: the normative model 2.1 specification that the engine implements.
- `docs/VALIDATION.md`: the validation report (`manage.py nrmp_validate`).

The engine implements every stage of the single-applicant Match, from the population to deferred acceptance, and
every run stores its checks (`outcomes.checks`: blocking pairs, capacity, list rules; all 0). New features (replicates,
couples, SOAP, charts) follow the same rules: every random draw comes from its own stream (`engine/rng.py`,
model_spec.md §12.1), pair-level draws use the counter-based Philox generator, and `nrmps/engine/` and
`nrmps/params.py` are type-checked strictly. `TODO.md` and `IDEAS.md` predate the plan; Appendix H of the review says
what happens to each item.
