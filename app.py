#!/usr/bin/env python3
# Created by https://t.me/TribhujBhai
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from guild_service import GuildNotFound, GuildService, UpstreamError

service = GuildService()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send_json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)

        if path == "/":
            self._send_json(200, {
                "status": "success",
                "api": "Guild Information API",
                "endpoint": "GET /guild?id={guild_id}",
                "example": "/guild?id=3108525374",
                "example_with_region": "/guild?id=3108525374&region=IND",
                "parameters": {
                    "id": "Guild ID (required)",
                    "region": "Optional. IND, BD, PK, SG, ID, ME, CIS, TH, EU, "
                              "US, SAC, LK, VN, BR, NA, TW, NP. "
                              "Primary account region is IND; without region "
                              "it auto-searches IND -> BD -> BR.",
                },
                "developer": {
                    "name": "@SABBIR_XYZ10",
                    "telegram": "https://t.me/dev_xyz1",
                },
            })
            return

        if path != "/guild":
            self._send_json(404, {"status": "error", "error": "Not found. Use /guild?id={guild_id}"})
            return

        raw_id = (query.get("id") or query.get("guild_id") or [""])[0].strip()
        if not raw_id.isdigit() or int(raw_id) <= 0:
            self._send_json(400, {"status": "error",
                                  "error": "Invalid guild ID. Example: /guild?id=3108525374"})
            return

        region = (query.get("region") or [None])[0]
        try:
            result = service.lookup_guild(int(raw_id), region)
            self._send_json(200, result)
        except GuildNotFound as e:
            self._send_json(404, {"status": "error", "error": str(e)})
        except ValueError as e:
            self._send_json(400, {"status": "error", "error": str(e)})
        except UpstreamError as e:
            self._send_json(502, {"status": "error", "error": str(e)})
        except Exception:
            self._send_json(502, {"status": "error",
                                  "error": "Guild lookup failed. Please try again."})

    do_HEAD = do_GET


handler = Handler

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()