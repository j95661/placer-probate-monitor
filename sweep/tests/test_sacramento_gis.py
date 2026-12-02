"""Sacramento public GIS 403 handling."""

from __future__ import annotations

import json

from sweep.sacramento_gis import (
    BROWSER_USER_AGENT,
    day_stops_recorder,
    fetch_public_gis,
    public_gis_headers,
    recorder_health,
)


class _Resp:
    def __init__(self, status: int, body: str) -> None:
        self.status_code = status
        self.text = body
        self._body = body

    def json(self):
        return json.loads(self._body)


class _Session:
    def __init__(self, statuses: list[int]) -> None:
        self._statuses = list(statuses)
        self.headers: list[dict] = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.headers.append(dict(headers or {}))
        status = self._statuses.pop(0)
        if status == 200:
            return _Resp(200, '{"features":[{"attributes":{"APN_DASH":"1"}}]}')
        if status == 401:
            return _Resp(401, "login required")
        return _Resp(status, "<html><title>403 Forbidden</title></html>")


def test_public_gis_uses_browser_header_not_bot_ua():
    headers = public_gis_headers()
    assert headers["User-Agent"] == BROWSER_USER_AGENT
    assert "Mozilla/5.0" in headers["User-Agent"]
    assert "PlacerProbateMonitor" not in headers["User-Agent"]
    assert headers["Referer"].startswith("https://mapservices.gis.saccounty.gov/")
    assert "Authorization" not in headers


def test_403_retries_then_succeeds_without_day_stop():
    slept: list[float] = []
    session = _Session([403, 200])
    result = fetch_public_gis(session, sleeper=slept.append, attempts=3)
    assert result.ok is True
    assert result.attempts == 2
    assert result.day_stop is False
    assert slept == [30.0]
    assert session.headers[0]["User-Agent"] == BROWSER_USER_AGENT
    assert result.payload["features"][0]["attributes"]["APN_DASH"] == "1"


def test_repeated_403_does_not_block_the_sweep():
    slept: list[float] = []
    session = _Session([403, 429, 403])
    result = fetch_public_gis(session, sleeper=slept.append, attempts=3)
    assert result.ok is False
    assert result.status == 403
    assert result.reason == "http_403"
    assert result.attempts == 3
    assert result.day_stop is False
    assert slept == [30.0, 90.0]
    assert day_stops_recorder("sacramento:http_403") is False
    health = recorder_health("sacramento:http_403")
    assert health["state"] == "degraded"
    assert health["impacts_output"] is False
    assert "Recorder stopped" not in health["detail"]


def test_captcha_and_auth_still_stop():
    assert day_stops_recorder("sacramento:captcha") is True
    assert day_stops_recorder("waf_block") is True
    health = recorder_health("sacramento:captcha")
    assert health["state"] == "failed"
    assert health["impacts_output"] is True
    assert health["detail"] == "Recorder stopped: sacramento:captcha"

    session = _Session([401])
    result = fetch_public_gis(session, sleeper=lambda _s: None, attempts=3)
    assert result.ok is False
    assert result.attempts == 1
    assert result.day_stop is True
    assert result.reason == "http_401"


def test_clear_403_resumes_on_the_next_call():
    first = fetch_public_gis(_Session([403, 403, 403]), sleeper=lambda _s: None)
    assert first.day_stop is False
    second = fetch_public_gis(_Session([200]), sleeper=lambda _s: None)
    assert second.ok is True
    assert second.day_stop is False
    assert recorder_health("")["impacts_output"] is False
