"""Gmail and Drive calls for the intake service (standard library only).

Not run directly. `runner.py sign-in` signs in once with a "Desktop app" OAuth client; the token
is then refreshed as needed. The token goes only to Google's API hosts, is never printed and is
never written anywhere but the token file.

Nothing here replaces, moves or deletes a Drive file: the only Drive writes are `create_folder`
and `create_file`, both under an id reserved beforehand, so repeating one cannot make a copy.
A message is sent by creating a draft and then sending that draft. The draft is gone once it is
sent, so after a crash `draft_exists` tells whether the message left.
"""
import base64
import hashlib
import http.server
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from email.utils import getaddresses
from pathlib import Path

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
DRIVE = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
API_HOSTS = ("gmail.googleapis.com", "www.googleapis.com")
SCOPES = ("https://www.googleapis.com/auth/gmail.readonly",      # find notifications
          "https://www.googleapis.com/auth/gmail.compose",       # drafts, and sending them
          "https://www.googleapis.com/auth/drive")               # folders that others shared
FOLDER = "application/vnd.google-apps.folder"
FILE_ID = re.compile(r"^[A-Za-z0-9_-]{10,200}$")


class GoogleError(RuntimeError):
    """A refused or failed call. `transient` means the same call may work later."""

    def __init__(self, what, status=0, reason="", transient=False):
        super().__init__("%s: %s%s" % (what, ("HTTP %d " % status) if status else "", reason))
        self.status, self.reason, self.transient = status, reason, transient


class SignInError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(_NoRedirect())


# ---------------------------------------------------------------------- sign-in
def _client(client_file):
    try:
        data = json.loads(Path(client_file).read_text(encoding="utf-8-sig"))
    except OSError:
        raise SignInError("no OAuth client file at %s" % client_file) from None
    except ValueError:
        raise SignInError("the OAuth client file is not JSON") from None
    if "installed" not in data:
        raise SignInError('the OAuth client is not of type "Desktop app"')
    return data["installed"]


def _token_call(form):
    req = urllib.request.Request(TOKEN_URL, urllib.parse.urlencode(form).encode(), method="POST")
    try:
        with _opener.open(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            code = json.loads(e.read(2000)).get("error", "")
        except ValueError:
            code = ""
        if e.code >= 500 or e.code == 429:
            raise GoogleError("sign-in service", e.code, code, transient=True) from None
        raise SignInError("Google refused the sign-in (%s); run `runner.py sign-in` again" % (code or e.code)) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise GoogleError("sign-in service", 0, type(e).__name__, transient=True) from None


def _save_token(token_file, token):
    path = Path(token_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(token, f)
    os.replace(tmp, path)


def sign_in(client_file, token_file, account, open_browser=True, wait=300):
    """Opens Google's consent page; the person signs in and approves there. Loopback, PKCE."""
    client = _client(client_file)
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    answer = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            ours = secrets.compare_digest(q.get("state", ""), state)
            if ours:
                answer.update(q)
            self.send_response(200 if ours else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Done. You can close this tab." if ours else b"Not found.")

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 1
    redirect = "http://127.0.0.1:%d" % server.server_port
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(SCOPES), "state": state, "code_challenge": challenge,
        "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent",
        "login_hint": account})
    print("Sign in as the service's account in the browser window. If none opens, use this address:\n%s" % url)
    if open_browser:
        webbrowser.open(url)
    end = time.monotonic() + wait
    try:
        while not answer and time.monotonic() < end:
            server.handle_request()
    finally:
        server.server_close()
    if not answer:
        raise SignInError("nobody signed in within %d seconds" % wait)
    if "code" not in answer:
        raise SignInError("the sign-in was not approved (%s)" % answer.get("error", "no reason given"))
    token = _token_call({"client_id": client["client_id"], "client_secret": client.get("client_secret", ""),
                         "code": answer["code"], "code_verifier": verifier,
                         "grant_type": "authorization_code", "redirect_uri": redirect})
    missing = set(SCOPES) - set(token.get("scope", "").split())
    if missing:
        raise SignInError("some permissions were left unticked: %s" % ", ".join(s.rsplit("/", 1)[1] for s in sorted(missing)))
    if not token.get("refresh_token"):
        raise SignInError("Google sent no refresh token; try again")
    google = Google(client_file, token_file, token=token)
    who = google.whoami()
    if who != account:
        raise SignInError("signed in as another account than the config's; nothing was saved")
    _save_token(token_file, {"refresh_token": token["refresh_token"], "account": who})
    return who


# ---------------------------------------------------------------------- the client
class Google:
    def __init__(self, client_file, token_file, token=None):
        self._client = _client(client_file)
        if token is None:
            try:
                token = json.loads(Path(token_file).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise SignInError("not signed in yet: run `runner.py sign-in`") from None
        self._refresh = token.get("refresh_token", "")
        self._access = token.get("access_token", "")
        self._until = time.time() + int(token.get("expires_in", 0)) - 120

    def __repr__(self):
        return "Google()"

    def _bearer(self):
        if not self._access or time.time() > self._until:
            t = _token_call({"client_id": self._client["client_id"],
                             "client_secret": self._client.get("client_secret", ""),
                             "refresh_token": self._refresh, "grant_type": "refresh_token"})
            self._access, self._until = t["access_token"], time.time() + int(t.get("expires_in", 3600)) - 120
        return "Bearer " + self._access

    def _open(self, what, method, url, body=None, headers=None):
        """An open response. GETs are retried here; writes are left to the caller's next run."""
        if urllib.parse.urlsplit(url).hostname not in API_HOSTS or not url.startswith("https://"):
            raise GoogleError(what, 0, "refusing to send the token to another host")
        for attempt in range(4 if method == "GET" else 1):
            if attempt:
                time.sleep(2 ** attempt)
            h = {"Authorization": self._bearer(), "User-Agent": "accessibility-intake"}
            h.update(headers or {})
            try:
                return _opener.open(urllib.request.Request(url, body, h, method=method), timeout=120)
            except urllib.error.HTTPError as e:
                error = self._error(what, e)
                if e.code == 401:
                    self._access = ""       # ask for a fresh token next time
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                error = GoogleError(what, 0, type(e).__name__, transient=True)
            if not error.transient:
                break
        raise error

    @staticmethod
    def _error(what, e):
        reason = ""
        try:
            err = json.loads(e.read(4000)).get("error", {})
            reason = (err.get("errors") or [{}])[0].get("reason") or err.get("status") or ""
        except (ValueError, AttributeError, OSError):
            pass
        transient = e.code in (401, 408, 429) or e.code >= 500 or "ateLimitExceeded" in reason
        return GoogleError(what, e.code, reason, transient)

    def _json(self, what, method, url, params=None, payload=None):
        if params:
            url += "?" + urllib.parse.urlencode(params)
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {"Content-Type": "application/json; charset=utf-8"} if body else {}
        try:
            with self._open(what, method, url, body, headers) as r:
                data = r.read()
        except (TimeoutError, ConnectionError) as e:
            raise GoogleError(what, 0, type(e).__name__, transient=True) from None
        return json.loads(data) if data else {}

    # ------------------------------------------------------------------ Gmail
    def whoami(self):
        return self._json("mailbox", "GET", GMAIL + "/profile")["emailAddress"].lower()

    def find_messages(self, query):
        out, params = [], {"q": query, "maxResults": 100}
        while True:
            page = self._json("mail search", "GET", GMAIL + "/messages", params)
            out += [m["id"] for m in page.get("messages", [])]
            if not page.get("nextPageToken"):
                return out
            params["pageToken"] = page["nextPageToken"]

    def read_message(self, message_id):
        """{"headers": {lower-case name: value}, "text": all text parts, joined}."""
        m = self._json("mail", "GET", "%s/messages/%s" % (GMAIL, urllib.parse.quote(message_id, safe="")),
                       {"format": "full"})
        texts, parts = [], [m.get("payload", {})]
        while parts:
            p = parts.pop()
            parts += p.get("parts", [])
            data = p.get("body", {}).get("data")
            if data and p.get("mimeType", "").startswith("text/"):
                texts.append(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace"))
        return {"headers": {h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])},
                "text": "\n".join(texts)}

    def send_as_addresses(self):
        """Addresses this mailbox may send from."""
        found = self._json("send-as list", "GET", GMAIL + "/settings/sendAs").get("sendAs", [])
        return [a["sendAsEmail"].lower() for a in found
                if a.get("isPrimary") or a.get("verificationStatus", "accepted") == "accepted"]

    def create_draft(self, message):
        assert len(getaddresses([message["To"]])) >= 1
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        return self._json("draft", "POST", GMAIL + "/drafts", payload={"message": {"raw": raw}})["id"]

    def draft_exists(self, draft_id):
        try:
            self._json("draft", "GET", "%s/drafts/%s" % (GMAIL, urllib.parse.quote(draft_id, safe="")),
                       {"format": "minimal"})
            return True
        except GoogleError as e:
            if e.status == 404:
                return False
            raise

    def send_draft(self, draft_id):
        sent = self._json("send", "POST", GMAIL + "/drafts/send", payload={"id": draft_id})
        return {"id": sent.get("id", ""), "thread": sent.get("threadId", "")}

    # ------------------------------------------------------------------ Drive
    FIELDS = ("id,name,mimeType,size,md5Checksum,modifiedTime,trashed,driveId,ownedByMe,webViewLink,"
              "owners(emailAddress),sharingUser(emailAddress),capabilities(canAddChildren,canListChildren)")

    def get_file(self, file_id, fields=None):
        if not FILE_ID.match(file_id):
            raise GoogleError("folder", 0, "not a Drive id")
        return self._json("folder", "GET", "%s/files/%s" % (DRIVE, file_id),
                          {"fields": fields or self.FIELDS, "supportsAllDrives": "true"})

    def shared_with(self, file_id):
        """{address: role} of everyone the file is shared with. Needs Editor on the file."""
        out, params = {}, {"fields": "nextPageToken,permissions(type,role,emailAddress)",
                           "supportsAllDrives": "true", "pageSize": 100}
        while True:
            page = self._json("sharing", "GET", "%s/files/%s/permissions" % (DRIVE, file_id), params)
            for p in page.get("permissions", []):
                if p.get("emailAddress"):
                    out[p["emailAddress"].lower()] = p.get("role", "")
            if not page.get("nextPageToken"):
                return out
            params["pageToken"] = page["nextPageToken"]

    def list_folder(self, folder_id):
        if not FILE_ID.match(folder_id):
            raise GoogleError("folder", 0, "not a Drive id")
        return self.search("'%s' in parents and trashed = false" % folder_id)

    def search(self, query):
        out, params = [], {"q": query, "pageSize": 1000, "supportsAllDrives": "true",
                           "includeItemsFromAllDrives": "true",
                           "fields": "nextPageToken,files(id,name,mimeType,size,md5Checksum,modifiedTime,ownedByMe)"}
        while True:
            page = self._json("folder list", "GET", DRIVE + "/files", params)
            out += page.get("files", [])
            if not page.get("nextPageToken"):
                return out
            params["pageToken"] = page["nextPageToken"]

    def download(self, file_id, target, limit, export=None):
        """Writes the file (or its export) to `target`; stops above `limit` bytes. Returns (size, sha256, md5)."""
        url = "%s/files/%s" % (DRIVE, file_id)
        url += "/export?" + urllib.parse.urlencode({"mimeType": export}) if export else "?alt=media&supportsAllDrives=true"
        size, sha, md5 = 0, hashlib.sha256(), hashlib.md5()
        try:
            with self._open("download", "GET", url) as r, open(target, "wb") as f:
                while chunk := r.read(1 << 18):
                    size += len(chunk)
                    if size > limit:
                        raise GoogleError("download", 0, "tooLarge")
                    sha.update(chunk)
                    md5.update(chunk)
                    f.write(chunk)
        except (TimeoutError, ConnectionError) as e:
            raise GoogleError("download", 0, type(e).__name__, transient=True) from None
        return size, sha.hexdigest(), md5.hexdigest()

    def reserve_ids(self, count):
        return self._json("reserve ids", "GET", DRIVE + "/files/generateIds",
                          {"count": count, "space": "drive"})["ids"]

    def create_folder(self, reserved_id, name, parent):
        try:
            self._json("new folder", "POST", DRIVE + "/files?supportsAllDrives=true",
                       payload={"id": reserved_id, "name": name, "mimeType": FOLDER, "parents": [parent]})
        except GoogleError as e:
            if e.status != 409:             # 409: an earlier try already made it
                raise

    def create_file(self, reserved_id, name, parent, path, mime):
        data = Path(path).read_bytes()
        meta = json.dumps({"id": reserved_id, "name": name, "parents": [parent], "mimeType": mime}).encode()
        try:
            with self._open("upload", "POST", UPLOAD + "?uploadType=resumable&supportsAllDrives=true", meta,
                            {"Content-Type": "application/json; charset=utf-8", "X-Upload-Content-Type": mime,
                             "X-Upload-Content-Length": str(len(data))}) as r:
                session = r.headers["Location"]
            with self._open("upload", "PUT", session, data, {"Content-Type": mime}):
                pass
        except GoogleError as e:
            if e.status != 409:
                raise
