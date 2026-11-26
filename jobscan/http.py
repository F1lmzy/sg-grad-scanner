from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass, field
from typing import Any

UA = (
    "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 "
    "Firefox/128.0"
)
RETRY_STATUS = {403, 425, 429, 500, 502, 503, 504}


@dataclass
class Response:
    status: int | None
    text: str = ""
    error: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    attempts: int = 1
    url: str = ""

    @property
    def ok(self) -> bool:
        return self.status is not None and 200 <= self.status < 300

    def json(self) -> Any:
        if not self.ok:
            raise ValueError(self.error or f"HTTP {self.status}")
        try:
            return json.loads(self.text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON: {exc}") from exc


class HttpClient:
    """Small stdlib client with deterministic retries and no hidden global state."""

    def __init__(
        self,
        *,
        timeout: float = 30.0,
        retries: int = 2,
        backoff: float = 0.8,
        retry_forbidden: bool = False,
        sleep=time.sleep,
    ) -> None:
        self.timeout = timeout
        self.retries = max(0, retries)
        self.backoff = backoff
        self.retry_forbidden = retry_forbidden
        self._sleep = sleep

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        data: bytes | str | None = None,
        timeout: float | None = None,
        accept: str = "application/json, text/plain, */*",
    ) -> Response:
        hdrs = {
            "User-Agent": UA,
            "Accept": accept,
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "identity",
        }
        if headers:
            hdrs.update(headers)
        body = data
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        if isinstance(body, str):
            body = body.encode("utf-8")

        last = Response(None, error="request was not attempted")
        for attempt in range(self.retries + 1):
            last = self._once(method, url, hdrs, body, timeout or self.timeout)
            last.attempts = attempt + 1
            retryable = last.status in RETRY_STATUS or last.status is None
            if self.retry_forbidden and last.status == 403:
                retryable = True
            if not retryable or attempt >= self.retries:
                break
            delay = self.backoff * (2 ** attempt)
            retry_after = last.headers.get("retry-after", "").strip()
            if retry_after.isdigit():
                delay = max(delay, min(float(retry_after), 30.0))
            self._sleep(delay)
        return last

    def _once(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout: float,
    ) -> Response:
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                raw = response.read()
                encoding = (response.headers.get("Content-Encoding") or "").lower()
                if "gzip" in encoding:
                    raw = gzip.decompress(raw)
                elif "deflate" in encoding:
                    raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                text = raw.decode("utf-8", "replace")
                return Response(
                    status=response.status,
                    text=text,
                    headers={k.lower(): v for k, v in response.headers.items()},
                    url=response.geturl() or url,
                )
        except urllib.error.HTTPError as exc:
            try:
                text = exc.read().decode("utf-8", "replace")
            except Exception:
                text = ""
            return Response(status=exc.code, text=text,
                            error=f"HTTP {exc.code}: {text[:240]}",
                            url=getattr(exc, "url", url) or url)
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            return Response(status=None, error=f"URLError: {reason}", url=url)
        except TimeoutError:
            return Response(status=None, error="timeout", url=url)
        except Exception as exc:  # noqa: BLE001 - adapters must never crash the run
            return Response(status=None, error=f"{type(exc).__name__}: {exc}", url=url)

    def get(self, url: str, **kwargs: Any) -> Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> Response:
        return self.request("POST", url, **kwargs)

    def get_json(self, url: str, **kwargs: Any) -> tuple[Any, str]:
        response = self.get(url, **kwargs)
        if not response.ok:
            return None, response.error or f"HTTP {response.status}"
        try:
            return response.json(), ""
        except ValueError as exc:
            return None, str(exc)

    def post_json(self, url: str, payload: Any, **kwargs: Any) -> tuple[Any, str]:
        response = self.post(url, json_body=payload, **kwargs)
        if not response.ok:
            return None, response.error or f"HTTP {response.status}"
        try:
            return response.json(), ""
        except ValueError as exc:
            return None, str(exc)


def quoted(value: str) -> str:
    return urllib.parse.quote_plus(value)
