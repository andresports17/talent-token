"""Minimal JSON-RPC client over urllib (stdlib only)."""

from __future__ import annotations

import itertools
import json
import urllib.error
import urllib.parse
import urllib.request

_ids = itertools.count(1)


class RpcError(Exception):
    pass


def check_url(url: str) -> None:
    parts = urllib.parse.urlparse(url or "")
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise RpcError(f"RPC URL must start with http:// or https:// (got {url!r})")


def call(url: str, method: str, params: list | None = None, timeout: float = 20.0):
    check_url(url)
    body = json.dumps({"jsonrpc": "2.0", "id": next(_ids), "method": method, "params": params or []}).encode()
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "talent-token-release-check"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        raise RpcError(f"{method}: RPC answered HTTP {e.code}") from None
    except (urllib.error.URLError, OSError) as e:
        raise RpcError(f"{method}: cannot reach RPC ({getattr(e, 'reason', e)})") from None
    try:
        msg = json.loads(raw)
    except ValueError:
        raise RpcError(f"{method}: RPC did not return JSON") from None
    if not isinstance(msg, dict):
        raise RpcError(f"{method}: unexpected RPC reply")
    if msg.get("error"):
        err = msg["error"]
        text = err.get("message", err) if isinstance(err, dict) else err
        raise RpcError(f"{method}: RPC error: {text}")
    if "result" not in msg:
        raise RpcError(f"{method}: RPC reply has no result")
    return msg["result"]


def chain_id(url: str, timeout: float = 20.0) -> int:
    res = call(url, "eth_chainId", [], timeout)
    try:
        return int(res, 16)
    except (TypeError, ValueError):
        raise RpcError(f"eth_chainId: bad value {res!r}") from None
