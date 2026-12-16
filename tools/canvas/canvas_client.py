"""Minimal Canvas REST client shared by the tools in this folder (standard library only).

Host: --host or CANVAS_HOST (for example canvas.example.edu or https://canvas.example.edu).
Token: CANVAS_TOKEN, or --token-file (a file holding the token, optionally as NAME=token).
The token is sent only to the Canvas host, never printed, and removed from error messages.
"""
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path


class CanvasError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def add_auth_args(ap):
    ap.add_argument("--host", help="Canvas host (default: CANVAS_HOST)")
    ap.add_argument("--token-file", help="file holding the API token (default: CANVAS_TOKEN)")


def normalize_host(host):
    host = (host or "").strip()
    if not host:
        raise CanvasError("no Canvas host: give --host or set CANVAS_HOST")
    if "://" not in host:
        host = "https://" + host
    parts = urllib.parse.urlsplit(host)
    if parts.scheme != "https" or not parts.hostname:
        raise CanvasError("the Canvas host must be an https address")
    return parts.hostname


def load_token(token_file=None, environ=None):
    environ = os.environ if environ is None else environ
    if token_file:
        raw = Path(token_file).read_text(encoding="utf-8-sig").strip()
        first = raw.splitlines()[0].strip() if raw else ""
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*=", first):      # NAME=token
            first = first.split("=", 1)[1]
        token = first.strip().strip('"\'')
    else:
        token = (environ.get("CANVAS_TOKEN") or "").strip()
    if not token:
        raise CanvasError("no Canvas token: set CANVAS_TOKEN or give --token-file")
    return token


class Canvas:
    def __init__(self, host, token, timeout=60):
        self.host = normalize_host(host)
        self._token = token
        self.root = "https://%s/api/v1" % self.host
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    @classmethod
    def from_args(cls, args):
        return cls(getattr(args, "host", None) or os.environ.get("CANVAS_HOST"),
                   load_token(getattr(args, "token_file", None)))

    def __repr__(self):
        return "Canvas(%s)" % self.host

    # ------------------------------------------------------------------ helpers
    def _redact(self, text):
        text = text.replace(self._token, "[token]") if self._token else text
        return re.sub(r"(verifier|access_token|token)=[^&\s\"']+", r"\1=[hidden]", text)

    def _url(self, path, params=None):
        url = path if path.startswith("https://") else self.root + path
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
        return url

    def _send(self, method, url, body=None, headers=None, auth=True):
        h = {"Accept": "application/json"}
        h.update(headers or {})
        if auth:
            if urllib.parse.urlsplit(url).hostname != self.host:
                raise CanvasError("refusing to send the token to another host")
            h["Authorization"] = "Bearer " + self._token
        last = None
        for attempt in range(5):
            req = urllib.request.Request(url, data=body, method=method, headers=h)
            try:
                with self._opener.open(req, timeout=self.timeout) as r:
                    return r.status, dict(r.headers), r.read()
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 303, 307, 308):
                    return e.code, dict(e.headers), b""
                if e.code in (429, 502, 503, 504) and method in ("GET", "PUT") and attempt < 4:
                    time.sleep(2 ** attempt)
                    last = e
                    continue
                detail = e.read(600).decode("utf-8", "replace")
                path = urllib.parse.urlsplit(url).path
                raise CanvasError(self._redact("%s %s: HTTP %d %s" % (method, path, e.code, detail))) from None
            except urllib.error.URLError as e:
                raise CanvasError(self._redact("%s %s: %s" % (method, urllib.parse.urlsplit(url).path, e.reason))) from None
        raise CanvasError("%s: gave up after retries (%s)" % (method, last))

    # ------------------------------------------------------------------ API
    def request(self, method, path, payload=None, params=None):
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json; charset=utf-8"} if body is not None else {}
        status, hdrs, data = self._send(method, self._url(path, params), body, headers)
        text = data.decode("utf-8-sig").strip()
        if text.startswith("while(1);"):
            text = text[len("while(1);"):]
        return json.loads(text) if text else {}

    def get(self, path, params=None):
        return self.request("GET", path, params=params)

    def get_all(self, path, params=None):
        params = dict(params or {})
        params.setdefault("per_page", 100)
        url, out = self._url(path, params), []
        while url:
            status, hdrs, data = self._send("GET", url)
            page = json.loads(data.decode("utf-8-sig") or "[]")
            if not isinstance(page, list):
                raise CanvasError("expected a list from %s" % urllib.parse.urlsplit(url).path)
            out.extend(page)
            link = hdrs.get("Link") or hdrs.get("link") or ""
            m = re.search(r'<([^>]+)>;\s*rel="next"', link)
            url = m.group(1) if m else None
        return out

    def download(self, url, max_redirects=6):
        """File bytes. Follows redirects by hand; the token goes only to the Canvas host."""
        for _ in range(max_redirects):
            if urllib.parse.urlsplit(url).scheme != "https":
                raise CanvasError("refusing a non-https download")
            on_canvas = urllib.parse.urlsplit(url).hostname == self.host
            status, hdrs, data = self._send("GET", url, auth=on_canvas)
            if status in (301, 302, 303, 307, 308):
                url = urllib.parse.urljoin(url, hdrs.get("Location") or hdrs.get("location"))
                continue
            return data
        raise CanvasError("too many redirects while downloading a file")

    def upload(self, course_id, local, name, folder_id, on_duplicate="overwrite"):
        """Canvas's three-step upload into a course folder. Returns the new file object."""
        content = Path(local).read_bytes()
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        step1 = self.request("POST", "/courses/%s/files" % course_id, {
            "name": name, "size": len(content), "content_type": ctype,
            "parent_folder_id": folder_id, "on_duplicate": on_duplicate})
        boundary = uuid.uuid4().hex
        body = bytearray()
        for k, v in step1["upload_params"].items():
            body += ('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (boundary, k, v)).encode()
        body += ('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\nContent-Type: %s\r\n\r\n'
                 % (boundary, name, ctype)).encode()
        body += content + ("\r\n--%s--\r\n" % boundary).encode()
        upload_url = step1["upload_url"]
        status, hdrs, data = self._send("POST", upload_url, bytes(body),
                                        {"Content-Type": "multipart/form-data; boundary=" + boundary},
                                        auth=urllib.parse.urlsplit(upload_url).hostname == self.host)
        if status in (301, 302, 303, 307, 308):
            loc = urllib.parse.urljoin(upload_url, hdrs.get("Location") or hdrs.get("location"))
            return self.request("GET", loc)
        info = json.loads(data.decode("utf-8") or "{}")
        if "id" not in info and info.get("location"):
            return self.request("GET", info["location"])
        return info
