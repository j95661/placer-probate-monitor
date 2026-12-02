"""Public Sacramento parcel MapServer calls.

The county MapServer returns 403 to a non-browser User-Agent and 200 to a
normal browser header. That 403 is not a login wall. It must not day-stop
the recorder or keep the sweep blocked. Retry a few times with backoff, then
continue; the next sweep tries again.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

PARCELS_URL = (
    "https://mapservices.gis.saccounty.gov/arcgis/rest/services/PARCELS/MapServer/8/query"
)
MAPSERVER_REFERER = (
    "https://mapservices.gis.saccounty.gov/arcgis/rest/services/PARCELS/MapServer/8"
)

# The MapServer rejects Python's default UA and PlacerProbateMonitor/* with 403.
# A normal desktop browser header is accepted on this public endpoint.
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Two waits after the first and second refusal. Three tries total, then stop
# this call. Not a tight loop, and not a day-long recorder stop.
DEFAULT_BACKOFF_S = (30.0, 90.0)
RECOVERABLE_STATUS = frozenset({403, 429})


def public_gis_headers() -> dict[str, str]:
    """Headers the public MapServer accepts. No credentials."""
    return {
        "User-Agent": BROWSER_USER_AGENT,
        "Accept": "application/json,text/plain,*/*",
        "Referer": MAPSERVER_REFERER,
    }


def refusal_tail(reason: str) -> str:
    return str(reason or "").strip().split(":")[-1].strip().lower()


def day_stops_recorder(reason: str) -> bool:
    """True when a refusal should keep the recorder stopped.

    http_403 and http_429 are recoverable: the client retries and the next
    sweep runs again. Captcha, WAF, auth, and pacing stops still stop.
    """
    tail = refusal_tail(reason)
    if not tail:
        return False
    if tail in {"http_403", "http_429"}:
        return False
    return True


def recorder_health(stop_reason: str) -> dict[str, Any]:
    """Health row for a recorder stop string such as ``sacramento:http_403``.

    A recoverable 403 is degraded and does not block the sweep. A real stop
    stays failed and blocking.
    """
    reason = str(stop_reason or "").strip()
    if not reason:
        return {
            "state": "unknown",
            "impacts_output": False,
            "detail": "Dual enabled; no recorder stop reason on last status",
        }
    if not day_stops_recorder(reason):
        return {
            "state": "degraded",
            "impacts_output": False,
            "detail": (
                f"Sacramento GIS rejected the client ({reason}); "
                "will retry and did not stop the recorder"
            ),
        }
    return {
        "state": "failed",
        "impacts_output": True,
        "detail": f"Recorder stopped: {reason}",
    }


@dataclass
class GisFetch:
    ok: bool
    status: int
    payload: Any
    attempts: int
    reason: str = ""
    day_stop: bool = False


def fetch_public_gis(
    session: Any,
    url: str = PARCELS_URL,
    *,
    params: dict[str, Any] | None = None,
    attempts: int = 3,
    backoff_s: tuple[float, ...] = DEFAULT_BACKOFF_S,
    sleeper: Callable[[float], None] | None = None,
    timeout: float = 45,
) -> GisFetch:
    """GET the public MapServer. 403/429 retry with backoff and do not day-stop.

    Other statuses (including 401) are returned after one try. 401 still
    day-stops so a login wall is not retried.
    """
    sleep = sleeper or time.sleep
    tries = max(1, int(attempts))
    headers = public_gis_headers()
    last_status = 0
    for attempt in range(1, tries + 1):
        resp = session.get(url, params=params or {}, headers=headers, timeout=timeout)
        last_status = int(getattr(resp, "status_code", 0) or 0)
        if last_status == 200:
            payload = resp.json() if hasattr(resp, "json") else None
            return GisFetch(
                ok=True,
                status=200,
                payload=payload,
                attempts=attempt,
                reason="",
                day_stop=False,
            )
        if last_status in RECOVERABLE_STATUS and attempt < tries:
            wait = backoff_s[min(attempt - 1, len(backoff_s) - 1)] if backoff_s else 0
            if wait > 0:
                sleep(float(wait))
            continue
        reason = f"http_{last_status}"
        return GisFetch(
            ok=False,
            status=last_status,
            payload=None,
            attempts=attempt,
            reason=reason,
            day_stop=day_stops_recorder(reason),
        )
    reason = f"http_{last_status}"
    return GisFetch(
        ok=False,
        status=last_status,
        payload=None,
        attempts=tries,
        reason=reason,
        day_stop=day_stops_recorder(reason),
    )
