"""Typer CLI: `weather get`, `weather air`, `weather history`, `weather trends`."""

from __future__ import annotations

import os
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from . import analyze
from .cache import Cache
from .client import ApiError, OpenMeteoClient, aqi_category, describe_weather_code
from .db import METRICS, HistoryStore

app = typer.Typer(help="Gather and analyze weather + air-quality data.")
console = Console()


def _data_dir() -> Path:
    override = os.environ.get("WEATHER_INSIGHTS_HOME")
    if override:
        return Path(override)
    return Path.home() / ".weather-insights"


def _client() -> OpenMeteoClient:
    return OpenMeteoClient(cache=Cache(_data_dir() / "cache.db"))


def _store() -> HistoryStore:
    return HistoryStore(_data_dir() / "history.db")


def _fail(message: str) -> None:
    console.print(f"[red]error:[/red] {message}")
    raise typer.Exit(code=1)


def _snapshot(client: OpenMeteoClient, store: HistoryStore, city_label: str,
              current: dict, air: dict) -> None:
    """Record one history row combining weather + air readings."""
    store.record(
        city_label,
        temperature_c=current.get("temperature_2m"),
        humidity_pct=current.get("relative_humidity_2m"),
        wind_kmh=current.get("wind_speed_10m"),
        us_aqi=air.get("us_aqi"),
        pm2_5=air.get("pm2_5"),
        pm10=air.get("pm10"),
    )


@app.command()
def get(
    city: str = typer.Argument(..., help="City name, e.g. 'Salt Lake City'"),
    days: int = typer.Option(5, min=1, max=16, help="Forecast days"),
):
    """Current conditions and a daily forecast."""
    client = _client()
    try:
        loc = client.geocode(city)
        fc = client.forecast(loc, days=days)
        air = client.air_quality(loc)
    except ApiError as exc:
        _fail(str(exc))

    cur = fc["current"]
    air_cur = air["current"]
    _snapshot(client, _store(), loc.label, cur, air_cur)

    console.print(
        f"\n[bold]{loc.label}[/bold]  "
        f"{cur['temperature_2m']}°C (feels {cur['apparent_temperature']}°C)  "
        f"{describe_weather_code(cur['weather_code'])}  "
        f"humidity {cur['relative_humidity_2m']}%  "
        f"wind {cur['wind_speed_10m']} km/h\n"
    )

    table = Table(title=f"{days}-day forecast")
    table.add_column("Date")
    table.add_column("Conditions")
    table.add_column("Low °C", justify="right")
    table.add_column("High °C", justify="right")
    table.add_column("Precip %", justify="right")
    table.add_column("Max wind km/h", justify="right")

    daily = fc["daily"]
    for i, date in enumerate(daily["time"]):
        table.add_row(
            date,
            describe_weather_code(daily["weather_code"][i]),
            str(daily["temperature_2m_min"][i]),
            str(daily["temperature_2m_max"][i]),
            str(daily["precipitation_probability_max"][i]),
            str(daily["wind_speed_10m_max"][i]),
        )
    console.print(table)


@app.command()
def air(city: str = typer.Argument(..., help="City name")):
    """Current air quality (US AQI, PM2.5, PM10, ozone)."""
    client = _client()
    try:
        loc = client.geocode(city)
        data = client.air_quality(loc)
        fc = client.forecast(loc, days=1)
    except ApiError as exc:
        _fail(str(exc))

    cur = data["current"]
    _snapshot(client, _store(), loc.label, fc["current"], cur)

    aqi = cur["us_aqi"]
    console.print(f"\n[bold]{loc.label}[/bold]")
    console.print(f"US AQI: [bold]{aqi}[/bold] ({aqi_category(aqi)})")
    console.print(f"PM2.5: {cur['pm2_5']} µg/m³   PM10: {cur['pm10']} µg/m³   "
                  f"Ozone: {cur['ozone']} µg/m³\n")


@app.command()
def history(
    city: str = typer.Argument(..., help="City label, e.g. 'Denver, United States'"),
    limit: int = typer.Option(20, help="Max rows"),
):
    """Recorded snapshots for a city, newest first."""
    store = _store()
    rows = store.history(city, limit=limit)
    if not rows:
        known = store.cities()
        hint = f" Known cities: {', '.join(known)}" if known else ""
        _fail(f"no history for {city!r}.{hint}")

    table = Table(title=f"History — {city}")
    table.add_column("Taken at (UTC)")
    for metric in METRICS:
        table.add_column(metric, justify="right")
    for row in rows:
        table.add_row(
            row["taken_at"][:19],
            *("" if row[m] is None else str(row[m]) for m in METRICS),
        )
    console.print(table)


@app.command()
def trends(
    city: str = typer.Argument(..., help="City label, e.g. 'Denver, United States'"),
    metric: str = typer.Option("temperature_c", help=f"One of: {', '.join(METRICS)}"),
):
    """Trend analysis with a sparkline over recorded snapshots."""
    if metric not in METRICS:
        _fail(f"unknown metric {metric!r}. Choose from: {', '.join(METRICS)}")
    store = _store()
    values = store.series(city, metric)
    if len(values) < 2:
        _fail(f"need at least 2 snapshots of {metric!r} for {city!r} "
              f"(have {len(values)}). Run `weather get` a few times.")

    stats = analyze.summarize(values)
    direction = analyze.trend_direction(values)
    console.print(f"\n[bold]{city}[/bold] — {metric}")
    console.print(analyze.sparkline(values))
    console.print(
        f"latest {stats['latest']}  min {stats['min']}  max {stats['max']}  "
        f"mean {stats['mean']}  trend: [bold]{direction}[/bold]  "
        f"({stats['count']} snapshots)\n"
    )


if __name__ == "__main__":
    app()
