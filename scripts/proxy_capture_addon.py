"""mitmproxy add-on for dynamic checks (iOS app on an Apple-silicon Mac, or an Android emulator): one JSON line per request/response
-> $CAPTURE_OUT (default ./data/proxy/capture.jsonl; keep it gitignored, it holds device ids and IPs).
Fields: t (UTC epoch s), method, url, status, location (redirect target), ctype, bytes, ua, referer, sec_fetch (dest/mode),
x_requested_with. TLS handshake failures (pinned SDKs) are logged as {"tls_fail": host}.
Run (Mac app, one process only): mitmdump --mode 'local:<process name>' -s proxy_capture_addon.py -w data/proxy/raw.flows
Run (Android emulator):          mitmdump --listen-port 8080 -s proxy_capture_addon.py -w data/proxy/raw.flows   (see references/dynamic_checks.md)
Self-check: python3 proxy_capture_addon.py  (needs mitmproxy importable)"""
import json, os, time
from mitmproxy import http, tls

OUT = os.environ.get("CAPTURE_OUT", os.path.join("data", "proxy", "capture.jsonl"))
os.makedirs(os.path.dirname(OUT), exist_ok=True)


def _w(rec):
    with open(OUT, "a") as f:
        f.write(json.dumps(rec) + "\n")


def response(flow: http.HTTPFlow):
    q, r = flow.request, flow.response
    _w({"t": round(q.timestamp_start, 3), "method": q.method, "url": q.pretty_url, "status": r.status_code if r else None,
        "location": r.headers.get("location") if r else None, "ctype": r.headers.get("content-type") if r else None,
        "bytes": len(r.raw_content or b"") if r else None, "ua": q.headers.get("user-agent"), "referer": q.headers.get("referer"),
        "sec_fetch": "/".join(filter(None, [q.headers.get("sec-fetch-dest"), q.headers.get("sec-fetch-mode")])) or None,
        "x_requested_with": q.headers.get("x-requested-with")})


def tls_failed_client(data: tls.TlsData):
    _w({"t": round(time.time(), 3), "tls_fail": data.context.server.sni or str(data.context.server.address)})


if __name__ == "__main__":  # self-check: the record writer round-trips
    OUT = "/tmp/proxy_addon_selftest.jsonl"
    _w({"t": 1, "url": "https://x.test/a"})
    assert json.loads(open(OUT).read().splitlines()[-1])["url"] == "https://x.test/a"
    os.remove(OUT); print("selftest ok")
