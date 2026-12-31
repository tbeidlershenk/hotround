# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

HotRound estimates PDGA round ratings for casual (non-sanctioned) disc golf rounds by aggregating scraped PDGA
sanctioned tournament data. See `README.md` for the product pitch. Three images share one `src/` tree:
a Flask API that serves the React site, a Discord bot, and a one-shot database updater.

## Commands

All Python entrypoints take a config JSON path as `argv[1]` and must be run from the repo root
(imports are rooted at `src/`, e.g. `from util.database import Database`, so `sys.path[0]` must be `src/`):

```bash
python3 src/server.py config/dev.json    # Flask + React build on $PORT (5001)
python3 src/bot.py config/dev.json       # Discord bot (dev bot token)
python3 src/update.py config/prod.json   # scrape/refresh of courses, events, rounds; `update_year` picks the year
```

Frontend (`cd site`):

```bash
npm start              # CRA dev server (3000) + Flask (5001) concurrently; package.json `proxy` forwards /api/*
npm run build          # react-scripts build -> site/build, which Flask serves as static_folder
npm run watch          # rebuild into site/build on change; alternative to `npm start` for testing prod-ish output
npm test               # jest/RTL; one smoke test in App.test.js
```

The build is warning-free and the test passes — keep it that way; CRA surfaces eslint as build warnings.
`src/setupTests.js` loads jest-dom and stubs `window.matchMedia`, which jsdom lacks and MUI Joy's color-scheme
support requires. `@testing-library/react` is still v13 against React 18.3, so test runs print one
`ReactDOMTestUtils.act is deprecated` warning from inside RTL; that needs an RTL major bump, not a code change.

There is no Python test suite and no Python linter config. `black` and `mypy` live in `requirements-dev.txt`
(unconfigured), together with the Jupyter stack the gitignored notebooks need. `requirements.txt` holds only
what `server.py`, `bot.py` and `update.py` import, and is the only file the Dockerfiles install — keep
dev-only packages out of it so they stay off the production images.

## Dependency pinning

`site/package.json` carries an `overrides` block. It exists because `react-scripts` 5.0.1 (CRA) is
unmaintained and pins vulnerable transitives that will never be patched upstream; each entry forces a patched
version into CRA's tree. Two constraints are load-bearing rather than cosmetic:

- `typescript` is pinned to `^4.9.5`. CRA's eslint stack runs `@typescript-eslint` 5.62, which reads
  `ts.TypeFlags` at load time and crashes on TypeScript 7. Without the pin a fresh resolve fails the build
  with the misleading `Environment key "jest/globals" is unknown`.
- `webpack-dev-server` is deliberately **not** overridden. Its advisories are dev-server-only, and 5.x/6.x
  drop the `onAfterSetupMiddleware` option CRA passes, which breaks `npm start`. `webpack-dev-middleware` is
  overridden to `^7.4.6`, which CRA's dev server does tolerate.

What remains after this is `react-scripts` itself plus the jest 27 / jsdom chain, none of it fixable without
leaving CRA. Rebuild the lockfile with `rm package-lock.json && npm install` (not `npm install` alone) when
changing overrides — npm keeps stale nested copies otherwise — and always re-check `npm run build`,
`npm test` and `npm start` afterwards, since overrides fight CRA's pinned tree.

## Deployment

`docker-compose.yml` here is for local use only: it builds both images and runs them against
`config/prod.json`. Its image names (`tbeidlershenk/web:latest`, `tbeidlershenk/bot:latest`) are **not** the
ones CI publishes, so `docker compose pull` against it fetches nothing useful.

Production is a self-hosted homelab server, "forge", managed from a separate repo at `~/dev/forge`. Nothing in
this repo configures the host; the only coupling is the published image names and the env var names below.

1. A push to `main` here triggers `.github/workflows/main.yml`, which builds `Dockerfile.web`,
   `Dockerfile.bot` and `Dockerfile.update` and pushes `tbeidlershenk/hotround:web`, `:bot` and `:update` to
   Docker Hub. All are multi-arch manifests covering `linux/amd64` and `linux/arm64`.
   No other branch triggers it, so work on a branch never rebuilds images.
   Agents may push directly to `main` here without a PR, once the change is verified to work.
2. Forge runs those images from `ansible/roles/services/files/hotround/compose.yml` in that repo, as
   `hotround-web` (published on `127.0.0.1:3002`, public via Traefik at `hotround.tbeidlershenk.dev`) and
   `hotround-bot`, alongside a `sqlite-web` sidecar that browses the database over the tailnet only.
3. `:web` and `:bot` are floating tags, and forge's apply only runs `docker compose up -d`, which does not
   re-pull a tag already present on the host. A new build therefore reaches prod only on an explicit
   `docker compose pull` and recreate there — pushing to `main` alone does not roll it out.

`:update` is not part of that stack. It runs `src/update.py` once against a *copy* of the database mounted at
`/app/data`, then exits; its DB settings are baked into the image, and `update_year` (default: the year of a month ago)
is the only one worth passing. The run and swap steps live in forge's `docs/human/procedures/update-hotround-db.md`.

In prod the web and bot containers run the Dockerfile `CMD` with **no config path argument**, so `load_config_into_env`
never runs and every value comes from the compose `environment:` block, fed from
`/srv/forge/compose/hotround/.env` (`HOTROUND_BOT_TOKEN`, `HOTROUND_DB_PATH`, `HOTROUND_DB_FILE_NAME`,
`HOTROUND_DB_CONNECTION`, `HOTROUND_WEB_PORT`). The inverted precedence noted under Configuration below does
not apply there, so a flag like `connect_to_discord` can simply be set in that stack's environment. The data volume
mounts at `/app/data`, which is why `db_path` is `data/`.

## Configuration and untracked state

`config/` and `data/` are gitignored and are **not** reconstructible from the repo — they hold real secrets and
the ~360MB SQLite database. `util/configuration.py:load_config_into_env` flattens the chosen JSON file into
`os.environ`; every module afterwards reads `os.getenv(...)`, so there is no config object to pass around.
`config/dev.json` and `config/prod.json` point at separate Discord bot tokens; `config/scripts.json` and
`config/scraper.json` target `data/temp/` for scraping and notebook work.

Note the precedence is the reverse of the usual: `load_config_into_env` assigns unconditionally, so a key
present in the config file **overrides** an environment variable of the same name, and env vars only take
effect for keys the config file omits. This only bites when a config path is actually passed — prod passes
none, so there the environment is the whole configuration.

Both entrypoints hard-fail at startup if `db_path + db_file_name` does not exist on disk. `db_path` is relative
to the working directory and both deployments mount their data directory at `/app/data`, so the DB has to
resolve to `data/pdga_data.db` inside the container. Locally the checked-out DB sits at `data/temp/` and the
repo root instead, so a local run needs `db_path`/`db_connection` pointed there.

Set `connect_to_discord` to false to run the bot without a Discord token: it still opens the database and loads
every extension, then idles until SIGTERM instead of logging in, so the container stays up with no credentials.
The flag defaults to true, and `bot_token` is only a required config key when it is on. `get_bool` rejects
values it does not recognize rather than treating them as false, so a typo cannot silently take the bot offline.

## Architecture

**Data model** (`src/models/`, SQLAlchemy declarative, tables auto-created by `Database.__init__`):
`Courses` → `Events` (one per PDGA tournament) → `Rounds` → one `Layouts` row (1:1) and many `Scores`.
A `Layout` row is a single tournament round's tee/pin configuration, not a reusable course layout.
`Course.get_name()` / `get_location()` parse the scraped `course_text` blob split on `\n\n` — courses have no
separate name or location columns.

**The core abstraction is `AggregateLayout`** (`src/models/layout.py`) — a non-persisted object that merges many
`Round`s judged to be the "same" layout. `aggregate_layouts()` is the heart of the project:

1. `filter_rounds()` drops rounds whose par/distance strings don't parse or don't match `num_holes`.
2. `cluster_rounds()` does scipy hierarchical clustering (`linkage`/`fcluster`, single linkage) over
   `layout.total_distance`.
3. Within each cluster, rounds are grouped by exact par string.
4. Each group becomes an `AggregateLayout` averaging `par_rating` and `stroke_value` across its rounds.

A rating for a score is then `AggregateLayout.score_rating(score) = par_rating - score * stroke_value`.
`par_rating` and `stroke_value` themselves come from the scraper, linearly interpolated from the best and worst
rated players in each scraped round. Layout display names are frequency-ranked tokens from the member layout
names (`tokenize_layout_names` / `get_descriptive_name`) — there is no canonical layout name.

**Web** (`src/server.py`, `site/`): Flask serves `site/build` as its static folder, so the React app must be
built before the server is useful. Endpoints: `/api/status` (uptime monitor), `/api/courses`,
`/api/rating/<course_name>` (the one real endpoint; filters to layouts with `num_rounds >= 5`),
and `/courses.txt` (human-browsable dataset dump, linked from the bot's error embeds).
A new `Database` session is opened and closed per request.

**Bot** (`src/bot.py`, `src/exts/`, `src/discord/`): disnake `InteractionBot` holding one long-lived
`Database`. Each file in `src/exts/` is a `disnake_plugins.Plugin` exporting `setup, teardown` via
`plugin.create_extension_handlers()`, registered explicitly in `bot.main()` — adding a command means adding both
the file and its `load_extension` call. `/ratings` resolves a course (by discgolfscene URL, else naive token
matching in `util/matching.py`), then hands off to `RatingsView`: a `disnake.ui.View` that owns mutable
`course`/`layout`/`score`/`ratings_response` state, which `CourseDropdown` and `LayoutDropdown` mutate through
`self.view` to reach each other. Dropdown lists are truncated to 24 entries plus a "my X is missing" option
because Discord caps selects at 25.

Note `src/discord/` is a local package that shadows the name of the `discord.py` library; the project uses
disnake, so this is only a hazard if `discord.py` is ever added.

**Scraper** (`src/util/scraper.py`): two-source pipeline. discgolfscene.com (locations → courses → events →
PDGA event link) is parsed from HTML with lxml XPath. Rounds come from the JSON API behind PDGA Live
(`live-api/live_results_fetch_*`), which is undocumented. Everything goes through `util/requests.py`, which sleeps
between requests and waits out 429s; discgolfscene.com blocks an IP for up to an hour, so never scrape it in
parallel. Scraping is best-effort by design: nearly every step is wrapped in
a broad `except` that logs and continues, so missing data is expected rather than fatal. `src/update.py` drives
the incremental refresh and skips events that already have round data. `src/util/consts.py` holds a
now-partly-duplicated copy of the XPaths that `scraper.py` defines inline — `scraper.py` is authoritative.

`src/*.ipynb` are gitignored one-off scrape/migration notebooks that operate on `data/temp/`.

## Known dead or divergent code

Treat these as cleanup candidates, not patterns to follow: `src/ui/options.py` (paginated-embed view, imported
by `exts/ratings.py` but never used), `site/src/Status.js` (unused string status enum that diverges from the
integer `status_*` constants), `server.py`'s `status_error_no_layouts` / `status_error_no_rounds` (defined but
never returned; the frontend no longer mirrors them), `util/matching.py:get_similar_course_names` (stub
returning `None`), and `AggregateLayout.num_layouts` / `num_rounds` (both assigned `len(al.layouts)`).
`AggregateLayout` also declares its fields as class-level mutable defaults, so never rely on a bare
`AggregateLayout()` being empty — build them via `from_rounds` or `from_json`.
