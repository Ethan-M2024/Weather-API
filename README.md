# weather-insights 🌤️

A command-line tool that gathers, caches, and analyzes weather and air-quality data from the [Open-Meteo](https://open-meteo.com/) REST APIs — no API key required.

[![CI](https://github.com/ethanmuhlestein/weather-insights/actions/workflows/ci.yml/badge.svg)](https://github.com/ethanmuhlestein/weather-insights/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

```
$ weather get "Salt Lake City"

Salt Lake City, United States  24.1°C (feels 23.2°C)  Clear sky  humidity 31%  wind 9.4 km/h

                          5-day forecast
┏━━━━━━━━━━━━┳━━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━┓
┃ Date       ┃ Conditions    ┃ Low °C ┃ High °C ┃ Precip % ┃ Max wind km/h ┃
┡━━━━━━━━━━━━╇━━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━┩
│ 2026-06-11 │ Clear sky     │   14.2 │    29.8 │        0 │          15.5 │
│ 2026-06-12 │ Partly cloudy │   15.1 │    31.2 │       10 │          18.3 │
│ ...        │               │        │         │          │               │
└────────────┴───────────────┴────────┴─────────┴──────────┴───────────────┘
```

## What it demonstrates

This project is a working example of consuming third-party REST APIs the way production code has to:

- **Multiple API integration** — three Open-Meteo endpoints (geocoding, forecast, air quality) composed behind one client.
- **Resilient HTTP** — request timeouts, exponential-backoff retries on 5xx and connection errors, and correct handling of `429 Too Many Requests`. Client errors (4xx) fail fast instead of retrying.
- **Response caching** — a SQLite-backed TTL cache keyed on URL + parameters, so repeat lookups don't re-hit the API.
- **Data persistence** — every lookup is snapshotted to a local SQLite history store with a parameterized, injection-safe query layer.
- **Analysis** — dependency-free statistics: min/max/mean summaries, least-squares trend detection, and unicode sparkline rendering.
- **Testing** — 35+ unit tests with mocked HTTP (no network needed), covering retries, rate limits, cache expiry, and SQL edge cases. CI runs on Python 3.10–3.12.

## Architecture

```
┌─────────┐     ┌──────────────────┐     ┌─────────────────────┐
│  cli.py │ ──▶ │    client.py     │ ──▶ │  Open-Meteo APIs    │
│  typer  │     │ retry · backoff  │     │ geocoding/forecast/ │
│  + rich │     │ rate-limit aware │     │ air-quality         │
└────┬────┘     └────────┬─────────┘     └─────────────────────┘
     │                   │
     │                   ▼
     │          ┌──────────────────┐
     │          │     cache.py     │   SQLite TTL cache
     │          └──────────────────┘   (skip repeat API calls)
     ▼
┌──────────────────┐     ┌──────────────────┐
│      db.py       │ ──▶ │    analyze.py    │
│ snapshot history │     │ stats · trends · │
│     (SQLite)     │     │    sparklines    │
└──────────────────┘     └──────────────────┘
```

| Module | Responsibility |
|---|---|
| `client.py` | HTTP transport: sessions, timeouts, retries, backoff, caching hooks |
| `cache.py` | Persistent TTL cache for raw API responses |
| `db.py` | Snapshot history store and metric time-series queries |
| `analyze.py` | Pure-Python summaries, trend slope/direction, sparklines |
| `cli.py` | User-facing commands and rich terminal output |

## Installation

Requires Python 3.10+.

```bash
git clone https://github.com/ethanmuhlestein/weather-insights.git
cd weather-insights
pip install -e .
```

No API key or configuration needed — Open-Meteo is free for non-commercial use.

## Usage

```bash
# Current conditions + daily forecast (records a snapshot)
weather get "Denver" --days 7

# Current air quality: US AQI, PM2.5, PM10, ozone
weather air "Tokyo"

# Snapshots recorded so far for a city
weather history "Denver, United States"

# Trend analysis with a sparkline (run `get` a few times first)
weather trends "Denver, United States" --metric temperature_c
```

Example trend output:

```
Denver, United States — temperature_c
▁▂▄▆█▇█
latest 31.2  min 22.4  max 31.5  mean 27.81  trend: rising  (7 snapshots)
```

Available trend metrics: `temperature_c`, `humidity_pct`, `wind_kmh`, `us_aqi`, `pm2_5`, `pm10`.

Data is stored under `~/.weather-insights/` (override with the `WEATHER_INSIGHTS_HOME` environment variable).

## Running the tests

```bash
pip install -e ".[dev]"
pytest --cov=weather_insights
```

All tests run offline — HTTP is mocked at the session level, so the suite exercises retry, rate-limit, and caching behavior deterministically.

## Design decisions

- **Open-Meteo over OpenWeatherMap** — keyless access means anyone can clone and run this immediately, and the geocoding + weather + air-quality trio shows multi-endpoint composition.
- **SQLite over flat files** — gives real queries (per-city series, newest-first history) and demonstrates parameterized SQL; metric names are validated against an allowlist before interpolation.
- **No pandas/numpy** — the analysis math is small enough that stdlib `statistics` keeps the dependency tree light and the logic transparent.
- **Injectable session + cache** — the client takes its `requests.Session` and `Cache` as constructor arguments, which is what makes the offline test suite possible.

## Roadmap

- [ ] `weather watch` — scheduled polling to build history automatically
- [ ] JSON/CSV export for downstream analysis
- [ ] Historical weather backfill via the Open-Meteo archive API
- [ ] Threshold alerts (e.g. notify when AQI exceeds 100)

## License

[MIT](LICENSE)
