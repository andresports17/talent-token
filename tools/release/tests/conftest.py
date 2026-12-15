"""Shared fixtures for tools/release tests: sample data and a local mock JSON-RPC server."""

from __future__ import annotations

import copy
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from release_testdata import (  # noqa: E402,F401
    DEPLOYER, FIXTURES, JOURNEY_PASS, OTHER, RELEASE_DIR, REPO_ROOT, VERIFIER, tx_hash,
)


def _load(name):
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def broadcast():
    return copy.deepcopy(_load("broadcast_journey.json"))


@pytest.fixture
def good_manifest():
    return copy.deepcopy(_load("manifest_good.json"))


@pytest.fixture
def minimal_manifest():
    return copy.deepcopy(_load("manifest_minimal.json"))


@pytest.fixture
def write_json(tmp_path):
    def _write(obj, name="m.json"):
        p = tmp_path / name
        p.write_text(obj if isinstance(obj, str) else json.dumps(obj))
        return str(p)
    return _write


class MockChain:
    """State behind the mock RPC. Tests mutate these attributes."""

    def __init__(self):
        self.chain_id = "0x14a34"
        self.code = {JOURNEY_PASS.lower(): "0x6080604052"}
        self.receipts = {tx_hash(n): {"status": "0x1", "contractAddress": JOURNEY_PASS if n == 1 else None}
                         for n in range(1, 6)}
        self.balances = {DEPLOYER.lower(): hex(10 ** 16)}
        self.error_methods: dict[str, str] = {}
        self.http_status = 200
        self.raw_reply: bytes | None = None
        self.calls: list[tuple[str, list]] = []

    def handle(self, method, params):
        self.calls.append((method, params))
        if method in self.error_methods:
            return {"error": {"code": -32000, "message": self.error_methods[method]}}
        if method == "eth_chainId":
            return {"result": self.chain_id}
        if method == "eth_getCode":
            return {"result": self.code.get(params[0].lower(), "0x")}
        if method == "eth_getTransactionReceipt":
            return {"result": self.receipts.get(params[0].lower())}
        if method == "eth_getBalance":
            return {"result": self.balances.get(params[0].lower(), "0x0")}
        return {"error": {"code": -32601, "message": "method not found"}}


@pytest.fixture
def rpc():
    chain = MockChain()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if chain.http_status != 200:
                self.send_response(chain.http_status)
                self.end_headers()
                return
            if chain.raw_reply is not None:
                payload = chain.raw_reply
            else:
                reply = {"jsonrpc": "2.0", "id": body["id"]}
                reply.update(chain.handle(body["method"], body.get("params", [])))
                payload = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    chain.url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield chain
    finally:
        server.shutdown()
        server.server_close()
