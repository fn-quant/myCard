"""Static file serving for the frontend folder (../web). Standard library only."""

import os
from urllib.parse import unquote

from .util import ApiError, Response, json_response

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
    ".woff2": "font/woff2",
}


def serve_static(web_dir, method, raw_path):
    if method != "GET":
        return json_response(405, {"detail": "허용되지 않는 메서드입니다."})
    if not web_dir or not os.path.isdir(web_dir):
        return json_response(404, {"detail": "찾을 수 없습니다."})

    rel = unquote(raw_path).lstrip("/")
    if "\x00" in rel:
        return json_response(404, {"detail": "찾을 수 없습니다."})
    if rel == "" or rel.endswith("/"):
        rel += "index.html"

    base = os.path.normcase(os.path.realpath(web_dir))
    target = os.path.normcase(os.path.realpath(os.path.join(web_dir, rel.replace("/", os.sep))))
    # Block path traversal: the resolved file must stay inside web_dir.
    if target != base and not target.startswith(base + os.sep):
        return json_response(404, {"detail": "찾을 수 없습니다."})
    if not os.path.isfile(target):
        return json_response(404, {"detail": "찾을 수 없습니다."})

    ext = os.path.splitext(target)[1].lower()
    with open(target, "rb") as f:
        data = f.read()
    return Response(200, data, [
        ("Content-Type", MIME_TYPES.get(ext, "application/octet-stream")),
        ("Cache-Control", "no-cache"),
    ])
