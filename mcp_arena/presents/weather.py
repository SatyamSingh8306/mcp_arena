"""Weather MCP server — current conditions and forecasts via Open-Meteo.

Open-Meteo needs no API key, so this preset works out of the box:
resolve a city name, then read current weather or a multi-day forecast.
"""
from typing import Any, Dict, List, Literal, Optional

import httpx

from mcp_arena.mcp.server import BaseMCPServer

# Open-Meteo weather codes (WMO interpretation) -> short label.
WEATHER_CODES: Dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
    56: "Light freezing drizzle", 57: "Dense freezing drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    66: "Light freezing rain", 67: "Heavy freezing rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
    85: "Slight snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
}


class WeatherMCPServer(BaseMCPServer):
    """MCP server for weather by city name, via Open-Meteo (no key needed)."""

    _REQUIRED_EXTRAS = {"httpx": "weather"}

    def __init__(
        self,
        geocoding_url: str = "https://geocoding-api.open-meteo.com/v1",
        weather_url: str = "https://api.open-meteo.com/v1",
        timeout: float = 30.0,
        host: str = "127.0.0.1",
        port: int = 8000,
        transport: Literal["stdio", "sse", "streamable-http"] = "stdio",
        debug: bool = False,
        auto_register_tools: bool = True,
        **base_kwargs,
    ):
        self.geocoding_url = geocoding_url.rstrip("/")
        self.weather_url = weather_url.rstrip("/")
        self.timeout = timeout

        super().__init__(
            name="Weather MCP Server",
            description="Current weather and forecasts for any city, via Open-Meteo.",
            host=host,
            port=port,
            transport=transport,
            debug=debug,
            auto_register_tools=auto_register_tools,
            **base_kwargs,
        )

    def _get(self, url: str, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            response = httpx.get(url, params=params, timeout=self.timeout)
            response.raise_for_status()
            body = response.json()
            return body if isinstance(body, dict) else {"raw": body}
        except httpx.HTTPStatusError as exc:
            return {"error": f"Open-Meteo API returned {exc.response.status_code}: {exc.response.text}"}
        except (httpx.HTTPError, ValueError) as exc:
            return {"error": f"Open-Meteo request failed: {exc}"}

    def _resolve_city(self, city: str) -> Dict[str, Any]:
        """Resolve a city name to its first geocoding match, or an error dict."""
        payload = self._get(
            f"{self.geocoding_url}/search", {"name": city, "count": 1, "language": "en"}
        )
        if payload.get("error"):
            return payload
        results = payload.get("results") or []
        if not results:
            return {"error": f"No place found for '{city}'. Try a different name."}
        return results[0] if isinstance(results[0], dict) else {"error": f"No place found for '{city}'."}

    def _forecast(self, place: Dict[str, Any], days: int) -> Dict[str, Any]:
        return self._get(
            f"{self.weather_url}/forecast",
            {
                "latitude": place.get("latitude"),
                "longitude": place.get("longitude"),
                "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "auto",
                "forecast_days": days,
            },
        )

    @staticmethod
    def _label(city_payload: Dict[str, Any]) -> str:
        name = city_payload.get("name", "?")
        country = city_payload.get("country", "")
        return f"{name}, {country}" if country else str(name)

    def _register_tools(self) -> None:
        @self.mcp_server.tool()
        def search_cities(name: str, limit: int = 5) -> Any:
            """Search for places matching a name (geocoding autocomplete)."""
            limit = max(1, min(limit, 10))
            return self._get(
                f"{self.geocoding_url}/search",
                {"name": name, "count": limit, "language": "en"},
            )

        @self.mcp_server.tool()
        def get_current_weather(city: str) -> str:
            """Get current weather for a city name (e.g. "London", "New York")."""
            place = self._resolve_city(city)
            if place.get("error"):
                return f"Weather error: {place['error']}"
            payload = self._forecast(place, days=1)
            if payload.get("error"):
                return f"Weather error: {payload['error']}"
            current = payload.get("current") or {}
            code = current.get("weather_code")
            condition = WEATHER_CODES.get(code, f"code {code}")
            return (
                f"Current weather in {self._label(place)}: {condition}, "
                f"{current.get('temperature_2m')}C (humidity {current.get('relative_humidity_2m')}%, "
                f"wind {current.get('wind_speed_10m')} km/h) at {current.get('time', 'unknown time')}."
            )

        @self.mcp_server.tool()
        def get_forecast(city: str, days: int = 5) -> str:
            """Get a daily forecast for a city (days clamped to 1-16)."""
            days = max(1, min(days, 16))
            place = self._resolve_city(city)
            if place.get("error"):
                return f"Weather error: {place['error']}"
            payload = self._forecast(place, days=days)
            if payload.get("error"):
                return f"Weather error: {payload['error']}"
            daily = payload.get("daily") or {}
            lines = [f"Forecast for {self._label(place)}:"]
            dates: List[str] = daily.get("time") or []
            for index, date in enumerate(dates):
                code = (daily.get("weather_code") or [None] * len(dates))[index]
                high = (daily.get("temperature_2m_max") or [None] * len(dates))[index]
                low = (daily.get("temperature_2m_min") or [None] * len(dates))[index]
                rain = (daily.get("precipitation_probability_max") or [None] * len(dates))[index]
                lines.append(
                    f"- {date}: {WEATHER_CODES.get(code, code)}, {low}..{high}C, "
                    f"rain {rain if rain is not None else '?'}%"
                )
            return "\n".join(lines)
