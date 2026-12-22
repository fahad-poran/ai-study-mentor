"""Lightweight standard-library HTTPS JSON client."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


def http_json_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any] | None = None,
    timeout: int = 60,
) -> tuple[int, str]:
    """Perform an HTTPS JSON request and return (status_code, body_text)."""
    body_bytes = (
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if payload is not None
        else None
    )
    req_headers = dict(headers)
    if body_bytes is not None:
        req_headers.setdefault("Content-Type", "application/json; charset=utf-8")
    req = urllib.request.Request(
        url, data=body_bytes, headers=req_headers, method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        err_body = err.read().decode("utf-8", errors="replace")
        return err.code, err_body
    except (TimeoutError, urllib.error.URLError) as err:
        return 504, f"Request timeout or connection error: {err}"
