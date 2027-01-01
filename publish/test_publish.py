#!/usr/bin/env python3
"""Unit tests for publish/build.py and publish/publish_cws.py (stdlib only, offline mock HTTP)."""

import http.server
import json
import os
import pathlib
import sys
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

PUBLISH_DIR = pathlib.Path(__file__).resolve().parent
if str(PUBLISH_DIR) not in sys.path:
    sys.path.insert(0, str(PUBLISH_DIR))

import build
import publish_cws


class MockStoreServer:
    """Thread-backed local HTTP server recording requests and returning scripted responses."""

    def __init__(self, handler_fn):
        self.requests: list[dict] = []
        server_ref = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                rec = {
                    "method": self.command,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body,
                }
                server_ref.requests.append(rec)
                status, resp_headers, resp_body = handler_fn(rec)
                self.send_response(status)
                for k, v in (resp_headers or {}).items():
                    self.send_header(k, v)
                raw = (
                    resp_body
                    if isinstance(resp_body, bytes)
                    else json.dumps(resp_body).encode("utf-8")
                )
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self._handle()

            def do_POST(self):
                self._handle()

            def log_message(self, _fmt, *_args):
                pass

        self._httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_exc):
        self._httpd.shutdown()
        self._httpd.server_close()


class TestBuild(unittest.TestCase):
    def test_validate_repo_manifest_passes(self):
        version, errors = build.validate()
        self.assertEqual(errors, [])
        self.assertTrue(version)

    def test_validate_rejects_version_mismatch(self):
        _version, errors = build.validate(expected_version="9.9.9")
        self.assertTrue(any("9.9.9" in err for err in errors))

    def test_build_zip_packages_manifest_and_assets(self):
        version, errors = build.validate()
        self.assertEqual(errors, [])
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = build.build_zip(pathlib.Path(tmp), version)
            self.assertTrue(zip_path.is_file())
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("manifest.json", names)
                self.assertIn("infinibot.js", names)
                self.assertIn("icons/icon16.png", names)
                self.assertIn("icons/icon48.png", names)
                self.assertIn("icons/icon128.png", names)
                self.assertFalse(any(n.startswith(("publish/", ".git", ".github/")) for n in names))


class TestChromePublisher(unittest.TestCase):
    def test_access_token_upload_poll_and_publish(self):
        poll_count = {"n": 0}

        def handler(req):
            self.assertEqual(req["headers"].get("authorization"), "Bearer tok-oidc-123")
            if req["path"].endswith(":upload"):
                self.assertEqual(req["headers"].get("content-type"), "application/zip")
                return 200, {"Content-Type": "application/json"}, {"uploadState": "IN_PROGRESS"}
            if req["path"].endswith(":fetchStatus"):
                poll_count["n"] += 1
                state = "IN_PROGRESS" if poll_count["n"] == 1 else "SUCCEEDED"
                return 200, {"Content-Type": "application/json"}, {"lastAsyncUploadState": state}
            if req["path"].endswith(":publish"):
                return 200, {"Content-Type": "application/json"}, {"state": "PENDING_REVIEW"}
            return 404, {}, {"error": "unexpected"}

        with tempfile.TemporaryDirectory() as tmp:
            zf = pathlib.Path(tmp) / "infinibot.zip"
            zf.write_bytes(b"PK\x03\x04test")
            with MockStoreServer(handler) as srv:
                with (
                    mock.patch.object(publish_cws, "CWS_API_BASE", f"{srv.base_url}/v2"),
                    mock.patch.object(publish_cws, "CWS_UPLOAD_BASE", f"{srv.base_url}/upload/v2"),
                    mock.patch.object(publish_cws.time, "sleep", return_value=None),
                    mock.patch.dict(os.environ, {"CHROME_ACCESS_TOKEN": "tok-oidc-123"}, clear=True),
                ):
                    rc = publish_cws.main(["--zip", str(zf), "--publish"])
            self.assertEqual(rc, 0)
            self.assertEqual(poll_count["n"], 2)
            self.assertTrue(
                any(publish_cws.DEFAULT_EXTENSION_ID in r["path"] for r in srv.requests)
            )
            self.assertTrue(
                any(publish_cws.DEFAULT_PUBLISHER_ID in r["path"] for r in srv.requests)
            )

    def test_check_only_prints_status(self):
        def handler(req):
            self.assertEqual(req["method"], "GET")
            self.assertTrue(req["path"].endswith(":fetchStatus"))
            return 200, {"Content-Type": "application/json"}, {"itemId": publish_cws.DEFAULT_EXTENSION_ID}

        with MockStoreServer(handler) as srv:
            with (
                mock.patch.object(publish_cws, "CWS_API_BASE", f"{srv.base_url}/v2"),
                mock.patch.dict(os.environ, {"CHROME_ACCESS_TOKEN": "tok-check"}, clear=True),
            ):
                rc = publish_cws.main(["--check-only"])
        self.assertEqual(rc, 0)

    def test_missing_credentials_returns_2(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            rc = publish_cws.main(["--check-only"])
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
