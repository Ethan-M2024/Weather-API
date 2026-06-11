"""SQLite history store.

Every successful lookup is recorded as a snapshot so the `history` and
`trends` commands can analyze how conditions change over time.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    city           TEXT NOT NULL,
    taken_at       TEXT NOT NULL,
    temperature_c  REAL,
    humidity_pct   REAL,
    wind_kmh       REAL,
    us_aqi         REAL,
    pm2_5          REAL,
    pm10           REAL
);
CREATE INDEX IF NOT EXISTS idx_snapshots_city ON snapshots (city, taken_at);
"""

METRICS = ("temperature_c", "humidity_pct", "wind_kmh", "us_aqi", "pm2_5", "pm10")


class HistoryStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def record(self, city: str, **metrics) -> None:
        """Insert a snapshot. Unknown metric names are rejected."""
        bad = set(metrics) - set(METRICS)
        if bad:
            raise ValueError(f"unknown metrics: {sorted(bad)}")
        cols = ["city", "taken_at", *metrics.keys()]
        vals = [city, datetime.now(timezone.utc).isoformat(), *metrics.values()]
        placeholders = ", ".join("?" for _ in vals)
        self._conn.execute(
            f"INSERT INTO snapshots ({', '.join(cols)}) VALUES ({placeholders})", vals
        )
        self._conn.commit()

    def history(self, city: str, limit: int = 20) -> list[dict]:
        """Most recent snapshots for a city, newest first."""
        rows = self._conn.execute(
            """SELECT taken_at, temperature_c, humidity_pct, wind_kmh,
                      us_aqi, pm2_5, pm10
               FROM snapshots WHERE city = ?
               ORDER BY taken_at DESC LIMIT ?""",
            (city, limit),
        ).fetchall()
        cols = ("taken_at", *METRICS)
        return [dict(zip(cols, row)) for row in rows]

    def series(self, city: str, metric: str) -> list[float]:
        """Chronological values of one metric for a city (nulls skipped)."""
        if metric not in METRICS:
            raise ValueError(f"unknown metric: {metric!r}")
        rows = self._conn.execute(
            f"""SELECT {metric} FROM snapshots
                WHERE city = ? AND {metric} IS NOT NULL
                ORDER BY taken_at ASC""",
            (city,),
        ).fetchall()
        return [row[0] for row in rows]

    def cities(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT city FROM snapshots ORDER BY city"
        ).fetchall()
        return [row[0] for row in rows]

    def close(self) -> None:
        self._conn.close()
