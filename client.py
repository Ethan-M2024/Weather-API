"""HTTP client for the Open-Meteo family of APIs.

Open-Meteo is free for non-commercial use and requires no API key,
which keeps this project runnable by anyone who clones it. The client
handles the production concerns an API consumer is expected to handle:
timeouts, retries with exponential backoff, rate-limit (429) responses,
and response caching.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass

import requests

from .cache import Cache

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

# WMO weather interpretation codes -> human description
WEATHER_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    66: "Freezing rain", 67: "Heavy freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Light showers", 81: "Showers", 82: "Violent showers",
    85: "Snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm w/ hail", 99: "Severe thunderstorm",
}


class ApiError(RuntimeError):
    """Raised when the upstream API fails after all retries."""


class LocationNotFound(ApiError):
    """Raised when geocoding returns no match for a city name."""


@dataclass(frozen=True)
class Location:
    name: str
    country: str
    latitude: float
    longitude: float
    timezone: str

    @property
    def label(self) -> str:
        return f"{self.name}, {self.country}"


class OpenMeteoClient:
    """Client for geocoding, forecast, and air-quality endpoints."""

    def __init__(
        self,
        session: requests.Session | None = None,
        cache: Cache | None = None,
        cache_ttl: int = 600,
        timeout: float = 10.0,
        max_retries: int = 3,
        backoff_base: float = 0.5,
    ) -> None:
        self.session = session or requests.Session()
        self.cache = cache
        self.cache_ttl = cache_ttl
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base

    # ------------------------------------------------------------------
    # Transport
    # ------------------------------------------------------------------
    def _cache_key(self, url: str, params: dict) -> str:
        raw = url + json.dumps(params, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()

    def _get(self, url: str, params: dict) -> dict:
        """GET with caching, retries, and backoff. Retries 429 and 5xx."""
        key = self._cache_key(url, params)
        if self.cache is not None:
            cached = self.cache.get(key)
            if cached is not None:
                return cached

        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_error = ApiError(f"HTTP {resp.status_code} from {url}")
                elif resp.status_code >= 400:
                    # client errors won't heal on retry; fail immediately
                    raise ApiError(f"HTTP {resp.status_code} from {url}")
                else:
                    data = resp.json()
                    if self.cache is not None:
                        self.cache.set(key, data, self.cache_ttl)
                    return data
            except requests.RequestException as exc:
                last_error = exc
            if attempt < self.max_retries - 1:
                time.sleep(self.backoff_base * 2**attempt)
        raise ApiError(f"request failed after {self.max_retries} attempts: {last_error}")

    # ------------------------------------------------------------------
    # Endpoints
    # ------------------------------------------------------------------
    def geocode(self, city: str) -> Location:
        """Resolve a city name to coordinates via the geocoding API."""
        data = self._get(GEOCODING_URL, {"name": city, "count": 1})
        results = data.get("results") or []
        if not results:
            raise LocationNotFound(f"no location found for {city!r}")
        top = results[0]
        return Location(
            name=top["name"],
            country=top.get("country", ""),
            latitude=top["latitude"],
            longitude=top["longitude"],
            timezone=top.get("timezone", "auto"),
        )

    def forecast(self, location: Location, days: int = 5) -> dict:
        """Current conditions plus a daily forecast."""
        return self._get(
            FORECAST_URL,
            {
                "latitude": location.latitude,
                "longitude": location.longitude,
                "current": (
                    "temperature_2m,relative_humidity_2m,apparent_temperature,"
                    "weather_code,wind_speed_10m"
                ),
                "daily": (
                    "weather_code,temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max,wind_speed_10m_max"
                ),
                "forecast_days": days,
                "timezone": location.timezone,
            },
        )

    def air_quality(self, location: Location) -> dict:
        """Current air-quality readings (US AQI, PM2.5, PM10, ozone)."""
        return self._get(
            AIR_QUALITY_URL,
            {
                "latitude": location.latitude,
                "longitude": location.longitude,
                "current": "us_aqi,pm2_5,pm10,ozone",
                "timezone": location.timezone,
            },
        )


def describe_weather_code(code: int) -> str:
    return WEATHER_CODES.get(code, f"Unknown ({code})")


def aqi_category(aqi: float) -> str:
    """US EPA AQI bands."""
    if aqi <= 50:
        return "Good"
    if aqi <= 100:
        return "Moderate"
    if aqi <= 150:
        return "Unhealthy for sensitive groups"
    if aqi <= 200:
        return "Unhealthy"
    if aqi <= 300:
        return "Very unhealthy"
    return "Hazardous"
