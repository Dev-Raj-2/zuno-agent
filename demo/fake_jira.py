#!/usr/bin/env python3
"""A tiny fake Jira with one fictional ticket, for demos and trying Zuno out.

    python3 demo/fake_jira.py               # serves http://127.0.0.1:8766

It answers only GET /rest/api/3/issue/<KEY> and the JQL search. Everything is made up.
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8766

ISSUES = {
    "SHOP-482": {
        "summary": "Discount applied twice on checkout",
        "description": (
            "Customers using promo code WINTER10 see the discount taken off twice in the "
            "order total after changing an item's quantity in the cart.\n\n"
            "Steps:\n1. Add any item to the cart\n2. Apply WINTER10\n"
            "3. Change the quantity from 1 to 2\n\n"
            "Expected: $36.00 (2 x $20.00, 10% off once). Actual: $34.00, and the order shows\n"
            "two WINTER10 discount lines. Started after the Dec 26 release.\n"
            "Totals are computed in app/services/pricing.py."
        ),
        "priority": {"name": "High"}, "status": {"name": "Open"},
        "reporter": {"displayName": "Sam Lee"}, "assignee": None,
        "labels": ["checkout", "pricing"], "components": [{"name": "shoplite-api"}],
        "created": "2026-12-28T10:12:00.000+0000", "updated": "2026-12-28T11:40:00.000+0000",
        "comment": {"comments": [{"author": {"displayName": "Priya N"},
                                  "body": "Reproduced on staging. Only happens after a quantity change."}]},
    },
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 (http.server API)
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        if parts[:4] == ["rest", "api", "3", "issue"] and len(parts) == 5 and parts[4] in ISSUES:
            return self._send(200, {"key": parts[4], "fields": ISSUES[parts[4]]})
        if parts == ["rest", "api", "3", "myself"]:
            return self._send(200, {"displayName": "Demo User"})
        return self._send(404, {"errorMessages": ["Issue does not exist"]})

    def do_POST(self):  # noqa: N802 (http.server API)
        if urlparse(self.path).path == "/rest/api/3/search/jql":
            issues = [{"key": k, "fields": v} for k, v in ISSUES.items()]
            return self._send(200, {"issues": issues})
        return self._send(403, {"errorMessages": ["This demo server is read-only"]})


if __name__ == "__main__":
    print(f"Fake Jira (fictional data) on http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
