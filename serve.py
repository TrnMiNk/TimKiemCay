"""Serve the local CBIR demo."""
import argparse
import base64
from collections import defaultdict
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from time import perf_counter
from urllib.parse import parse_qs, urlsplit

import cv2

from catalog import ROOT, load_entries, rank_families, split_entries, top_hits
from features import encode_png, extract, fingerprint, prepare
from sqlserver import connect, fetch_png

MAX_UPLOAD = 12 * 1024 * 1024


class DemoServer(ThreadingHTTPServer):
    def __init__(self, address, gallery_only=False):
        with closing(connect()) as db:
            self.entries = load_entries(db)
        if gallery_only:
            _, self.entries = split_entries(self.entries)
        if len(self.entries) < 6:
            raise ValueError("Cần ít nhất 6 ảnh đã lập chỉ mục để demo.")
        self.species_count = len({entry.species for entry in self.entries})
        self.image_ids = {entry.image_id for entry in self.entries}
        self.entries_by_family = defaultdict(list)
        for entry in self.entries:
            if entry.family:
                self.entries_by_family[entry.family].append(entry)
        super().__init__(address, DemoHandler)


class DemoHandler(BaseHTTPRequestHandler):
    def send_content(self, body, kind, status=200):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, payload, status=200):
        self.send_content(json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/":
            return self.send_content((ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/status":
            families = [{"name": name, "images": len(entries)}
                        for name, entries in sorted(self.server.entries_by_family.items())]
            return self.send_json({"images": len(self.server.entries), "species": self.server.species_count,
                                   "families": families})
        if path.startswith("/image/"):
            identifier = path.removeprefix("/image/")
            if identifier.isascii() and identifier.isdecimal() and len(identifier) <= 18:
                image_id = int(identifier)
                if image_id in self.server.image_ids:
                    import pyodbc
                    try:
                        with closing(connect()) as db:
                            png = fetch_png(db, image_id)
                    except pyodbc.Error:
                        return self.send_json({"error": "Không đọc được ảnh từ SQL Server."}, 503)
                    if png is not None:
                        return self.send_content(png, "image/png")
        self.send_json({"error": "Không tìm thấy tài nguyên."}, 404)

    def do_POST(self):
        url = urlsplit(self.path)
        if url.path != "/search":
            return self.send_json({"error": "Không tìm thấy tài nguyên."}, 404)
        try:
            params = parse_qs(url.query)
            family = params.get("family", [""])[0]
            automatic = params.get("mode", [""])[0] == "auto" and not family
            if family and family not in self.server.entries_by_family:
                raise ValueError("Họ cây đã chọn không có trong tập tra cứu.")
            candidates = self.server.entries_by_family[family] if family else self.server.entries
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_UPLOAD:
                raise ValueError("Hãy chọn tệp PNG/JPEG tối đa 12 MiB.")
            raw = self.rfile.read(length)
            if not (raw.startswith(b"\x89PNG\r\n\x1a\n") or raw.startswith(b"\xff\xd8\xff")):
                raise ValueError("Hãy chọn một ảnh PNG hoặc JPEG.")
            started = perf_counter()
            canvas = prepare(raw)
            feature = extract(canvas)
            digest = fingerprint(canvas)
            suggestions = []
            if automatic:
                ranked = top_hits(feature, candidates, digest, limit=len(candidates))
                suggestions = rank_families(ranked)[:3]
                family = suggestions[0][0] if suggestions else ""
                hits = [hit for hit in ranked if hit["family"] == family][:5] if family else ranked[:5]
            else:
                hits = top_hits(feature, candidates, digest)
            elapsed = (perf_counter() - started) * 1000
            return self.send_json({"features": feature.values(), "hits": hits, "ms": elapsed,
                                   "family": family or None, "candidate_count": len(candidates),
                                   "family_mode": "auto" if automatic else "manual" if family else "all",
                                   "family_suggestions": [name for name, _ in suggestions],
                                   "query": base64.b64encode(encode_png(canvas)).decode("ascii")})
        except (ValueError, cv2.error) as error:
            return self.send_json({"error": str(error)}, 400)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--gallery-only", action="store_true",
                        help="Dùng tập tra cứu đã tách để tái lập ví dụ trong báo cáo")
    args = parser.parse_args()
    with DemoServer(("127.0.0.1", args.port), args.gallery_only) as server:
        print(f"Demo: http://127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
