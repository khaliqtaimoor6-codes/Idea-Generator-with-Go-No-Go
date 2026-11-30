# M4 Scout agents

Scouts fetch public idea sources through M5 Tool Layer (`POST /fetch`).
Three sources: Hacker News Firebase API, GitHub REST API, Reddit JSON.
Each source is fetched independently; one failing does not block the others.

## Endpoints

- `GET /health` — `{"status": "ok"}`
- `GET /ready` — `{"status": "ready", "stub_mode": true}`
- `POST /scout` — run one or more sources, return fetched items per source

## Sources

| Source | Endpoint |
|---|---|
| hackernews | https://hacker-news.firebaseio.com/v0/topstories.json |
| github | https://api.github.com/search/repositories |
| reddit | https://www.reddit.com/r/entrepreneur/hot.json |

## Config

All configuration comes from environment variables:

- `STUB_MODE` (default `true`)
- `SERVICE_NAME` (default `scouts`)
- `SERVICE_VERSION` (default `0.1.0`)
- `TOOLS_URL` (default `http://tools:8000`) — M5 Tool Layer base URL

## CI

Added to the `docker-build` matrix and `test` job in
`.github/workflows/pr-checks.yml`.

## k8s

Runs as a CronJob (scheduled) and on demand (triggered via `POST /scout`).
