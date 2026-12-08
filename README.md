# Simple Artifacts

Build an interactive BI dashboard as a small **Vite + React + TypeScript app**, then publish it as a read-only share link. The authoring interface is a CLI: Claude, Codex, a LibreChat tool wrapper, or a developer can use exactly the same commands. No agent-specific integration is required.

## First dashboard (local)

You need Docker Compose v2, Python 3.10+ (3.12 recommended), Node.js 22.12+ with npm, and `uv` or `pipx`. From this repository, in a Bash shell:

```bash
python3 scripts/local_env.py                # generates .env, never overwrites it
uv tool install .                          # or: pipx install .
docker compose up --build -d --wait
export ARTIFACT_TOKEN="$(sed -n 's/^ARTIFACT_TOKEN=//p' .env)"
artifact new sales
cd sales
artifact preview                           # sample data; Ctrl-C when finished
artifact publish --json                    # returns share_url and manage_url
```

Open `share_url` in a browser without signing in. The starter groups seeded sales by region and lets viewers filter the chart. The public view contains no owner controls. To refresh immediately, open `manage_url` and enter the owner token, or run `artifact refresh`. The default schedule is **every 60 minutes**, even with no viewers. An open browser tab sees the new snapshot on reload.

Local links point to **localhost**, so they only work on that machine. To share outside your machine, deploy the server behind HTTPS and set `PUBLIC_BASE_URL` to its reachable URL. On the authoring machine set `ARTIFACT_SERVER` to that URL and supply `ARTIFACT_TOKEN` privately. `artifact preview` and `artifact new` do not need any server credentials. Only the server talks to SQL and S3.

## Agent contract

`artifact --help` lists commands; every command accepts `--help`. Run `new` from a parent directory; run other commands from the generated project. `--json` after a command emits a single JSON result on stdout; build output goes to stderr and operational errors exit nonzero.

| Command | What it does |
|---|---|
| `artifact new <slug>` | Creates a starter without overwriting an existing directory |
| `artifact preview` | Installs missing dependencies and launches Vite with `sample.json` |
| `artifact publish --json` | Type-checks, builds one HTML file, uploads it and executes SQL; preserves an existing link |
| `artifact status --json` | Returns links, last refresh, next due time and last refresh error |
| `artifact refresh --json` | Runs the deployed queries and replaces the snapshot on success |
| `artifact revoke --json` | Invalidates the share link; republishing does not reactivate it |
| `artifact share --json` | Returns the active link or creates a fresh one after revocation |

Generated projects include `AGENTS.md`. Edit `src/main.tsx` and CSS for the UI. Each `queries/<name>.sql` returns one dataset; keep `sample.json` representative of the same shape. Keep all assets inline: published dashboards run under a sandbox policy, with inline JS/CSS but no API calls, remote fonts or CDNs. `artifact.json` specifies `slug` and `refresh_minutes` (integer, `0` disables scheduling). Publish again after changes. A scheduling interval is measured from the last completed attempt, not a wall-clock cron expression.

```json
{"refreshed_at":"2026-01-01T00:00:00Z","datasets":{"sales":[{"region":"North","revenue":3400}]}}
```

For a LibreChat adapter, run commands in a dedicated project workspace, pass credentials via the environment, and parse the JSON. Do **not** ship the token as a tool argument, bundle it in JS, or expose it to chat users. The MVP trusts authors, including their build scripts; a tool wrapper for untrusted users needs separate isolation and authorization.

## Server configuration

The Python service uses Flask/Waitress, SQLAlchemy and boto3. Compose defaults to two separate SQLite databases (catalog and demo data source) plus a private MinIO bucket. Named volumes persist data across `docker compose down`; `down -v` deletes it. MinIO is not exposed on the host. Compose binds the API to loopback and retries server startup if MinIO is not ready yet.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Writable catalog for links, query definitions, due times and the active snapshot pointer. SQLite or `postgresql+psycopg://…` |
| `SOURCE_DATABASE_URL` | BI source. Read-only SQLite URI (default demo) or PostgreSQL URL for a **SELECT-only, least-privilege role**. Configure a single source per deployment. |
| `S3_ENDPOINT_URL`, `S3_BUCKET` | S3-compatible endpoint and private bucket. For AWS S3 outside Compose omit the endpoint. |
| `AWS_DEFAULT_REGION`, `S3_ADDRESSING_STYLE` | Region and optional `path`/`virtual`/`auto` addressing |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Object storage credentials. Outside Compose boto3 also supports its standard credential chain. |
| `CREATE_BUCKET` | `1` bootstraps a local MinIO bucket; use `0` and a pre-created private bucket for other deployments. |
| `ARTIFACT_TOKEN`, `PUBLIC_BASE_URL` | Strong owner bearer token and canonical viewer-facing URL. Set `ARTIFACT_SERVER` on CLI clients. |

Set overrides in `.env` or the deployment environment. For an existing SQLite source, mount its directory read-only and set e.g. `SOURCE_DATABASE_URL=sqlite:///file:/sources/report.db?mode=ro&uri=true`. Only a bundled demo database is seeded. For a non-Compose deployment install `server/requirements.txt` with Python 3.12 and start `python -m server` with the variables above; `PORT` defaults to 8000. Use TLS and private service networking when deploying remotely. Do not log bearer tokens or public share paths.

**Snapshot semantics and limits:** publish validates queries against the actual source, writes a private immutable S3 object containing app + data, then changes the catalog pointer. Readers never run SQL. Failed updates do not replace the active object. The scheduler checks persisted due times every ten seconds and catches up after restart. Run **one server process/replica**; writes and refreshes are serialized. Each dashboard supports up to ten queries, 10,000 rows per query, approximately 4 MB of JSON data in total, and 3 MB of bundled HTML. SQL dates and decimals are serialized as strings. Use trusted queries, unique column aliases, aggregation, and database-side resource limits.

One owner token controls all dashboards. Links are unlisted bearer links: anyone with one can read **the whole snapshot**, not just visible chart values. Revocation stops future requests, not copies already downloaded. Superseded objects are retained in the private bucket; for a long-lived deployment, garbage-collect only keys not referenced by the catalog. Back up the catalog and bucket together.

## Verification

```bash
# From this repo with Python 3.12 in a virtual environment:
pip install -r server/requirements.txt pytest 'moto[s3]>=5,<6'
python -m pytest -q

# Against the running Compose demo, with the CLI installed and ARTIFACT_TOKEN set:
bash scripts/smoke.sh
```

The service tests cover auth, publish, manual/scheduled refresh, retention after failure, read-only SQL, and share-link revocation. The smoke test builds the generated app and checks its actual HTTP snapshot, then revokes its link.
