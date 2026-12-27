"""Job state for the intake service: one SQLite file, and a lock that allows one run at a time.

States: new -> received -> working -> validated -> delivered -> closed, plus held (needs an admin)
and failed. With corrections on, a job that needs them goes working -> waiting (for proposals) ->
review (for a person's yes) -> validated. Every change is committed before the next step starts.
"""
import json
import secrets
import sqlite3
from datetime import datetime, timezone

OPEN = ("new", "received", "working", "waiting", "review", "validated", "delivered")
STATES = OPEN + ("closed", "held", "failed")
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, code TEXT, folder_id TEXT NOT NULL, folder_name TEXT DEFAULT '',
  state TEXT NOT NULL DEFAULT 'new', reason TEXT DEFAULT '', requester TEXT DEFAULT '',
  prepared INTEGER DEFAULT 0, over_limit_ok INTEGER DEFAULT 0, fingerprint TEXT DEFAULT '',
  attempts INTEGER DEFAULT 0, last_error TEXT DEFAULT '', outcome TEXT DEFAULT '{}',
  created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_job_per_folder ON jobs(folder_id)
  WHERE state NOT IN ('closed', 'failed');
CREATE TABLE IF NOT EXISTS files(
  job INTEGER NOT NULL, drive_id TEXT NOT NULL, path TEXT NOT NULL, local TEXT DEFAULT '',
  size INTEGER DEFAULT 0, sha256 TEXT DEFAULT '', handling TEXT NOT NULL, reason TEXT DEFAULT '',
  result TEXT DEFAULT '', PRIMARY KEY(job, drive_id));
CREATE TABLE IF NOT EXISTS fixes(
  job INTEGER NOT NULL, drive_id TEXT NOT NULL, n TEXT NOT NULL, local TEXT DEFAULT '', upload TEXT DEFAULT '',
  sha256 TEXT DEFAULT '', data TEXT DEFAULT '', PRIMARY KEY(job, drive_id));
CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, seen TEXT NOT NULL, note TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS emails(
  job INTEGER NOT NULL, kind TEXT NOT NULL, draft TEXT DEFAULT '', sent TEXT DEFAULT '',
  message TEXT DEFAULT '', thread TEXT DEFAULT '', PRIMARY KEY(job, kind));
CREATE TABLE IF NOT EXISTS uploads(
  job INTEGER NOT NULL, path TEXT NOT NULL, name TEXT NOT NULL, drive_id TEXT NOT NULL,
  folder INTEGER NOT NULL, done INTEGER DEFAULT 0, PRIMARY KEY(job, path));
"""


class Busy(RuntimeError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Lock:
    """Held by an open SQLite transaction, so the system releases it if the process dies."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=0, isolation_level=None)
        try:
            self.db.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            self.db.close()
            raise Busy("another run is in progress") from None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()


class Jobs:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)      # every statement commits
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def copy(self):
        """An in-memory copy for dry runs: they may write to it, and the real state stays as it was."""
        twin = Jobs(":memory:")
        self.db.backup(twin.db)
        return twin

    def rows(self, sql, *args):
        return [dict(r) for r in self.db.execute(sql, args)]

    def transaction(self):
        return _Transaction(self.db)

    # ------------------------------------------------------------------ mail seen
    def seen(self, message_id):
        return bool(self.rows("SELECT 1 FROM messages WHERE id=?", message_id))

    def mark_seen(self, message_id, note):
        self.db.execute("INSERT OR IGNORE INTO messages VALUES(?,?,?)", (message_id, now(), note))

    # ------------------------------------------------------------------ jobs
    def add(self, folder_id):
        with self.transaction():
            cur = self.db.execute("INSERT INTO jobs(folder_id,created,updated) VALUES(?,?,?)",
                                  (folder_id, now(), now()))
            # The random part keeps codes different after the state file is started afresh.
            code = "J%d-%s" % (cur.lastrowid, secrets.token_hex(2))
            self.db.execute("UPDATE jobs SET code=? WHERE id=?", (code, cur.lastrowid))
        return self.get(cur.lastrowid)

    def get(self, job_id):
        return self.rows("SELECT * FROM jobs WHERE id=?", job_id)[0]

    def by_code(self, code):
        found = self.rows("SELECT * FROM jobs WHERE code=?", code)
        return found[0] if found else None

    def in_states(self, *states):
        return self.rows("SELECT * FROM jobs WHERE state IN (%s) ORDER BY id" % ",".join("?" * len(states)), *states)

    def open_for_folder(self, folder_id):
        return self.rows("SELECT * FROM jobs WHERE folder_id=? AND state NOT IN ('closed','failed')", folder_id)

    def last_finished(self, folder_id, before):
        found = self.rows("SELECT * FROM jobs WHERE folder_id=? AND id<? AND state IN ('closed','failed') "
                          "AND reason<>'ignored' "
                          "ORDER BY id DESC LIMIT 1", folder_id, before)
        return found[0] if found else None

    def requester_busy(self, requester, job_id):
        return bool(self.rows("SELECT 1 FROM jobs WHERE requester=? AND id<>? AND "
                              "state IN ('received','working','waiting','review','validated','delivered')", requester, job_id))

    def update(self, job_id, **fields):
        assert fields.get("state", "new") in STATES
        fields["updated"] = now()
        self.db.execute("UPDATE jobs SET %s WHERE id=?" % ",".join("%s=?" % k for k in fields),
                        (*fields.values(), job_id))
        return self.get(job_id)

    # ------------------------------------------------------------------ files
    def set_files(self, job_id, files):
        with self.transaction():
            self.db.execute("DELETE FROM files WHERE job=?", (job_id,))
            self.db.executemany(
                "INSERT INTO files(job,drive_id,path,local,size,sha256,handling,reason) VALUES(?,?,?,?,?,?,?,?)",
                [(job_id, f["id"], f["path"], f.get("local", ""), f.get("size", 0), f.get("sha256", ""),
                  f["handling"], f.get("reason", "")) for f in files])
            self.db.execute("UPDATE jobs SET prepared=1 WHERE id=?", (job_id,))

    def files(self, job_id):
        return self.rows("SELECT * FROM files WHERE job=? ORDER BY path", job_id)

    def set_result(self, job_id, drive_id, result):
        self.db.execute("UPDATE files SET result=? WHERE job=? AND drive_id=?", (json.dumps(result), job_id, drive_id))

    # ------------------------------------------------------------------ corrections
    def set_fixes(self, job_id, rows):
        """rows: dicts with drive_id, n and, once applied, local, upload, sha256 and data."""
        with self.transaction():
            self.db.execute("DELETE FROM fixes WHERE job=?", (job_id,))
            self.db.executemany("INSERT INTO fixes VALUES(?,?,?,?,?,?,?)", [
                (job_id, r["drive_id"], r["n"], r.get("local", ""), r.get("upload", ""), r.get("sha256", ""), json.dumps(r.get("data", {})))
                for r in rows])

    def fixes(self, job_id):
        return [{**r, "data": json.loads(r["data"])} for r in self.rows("SELECT * FROM fixes WHERE job=? ORDER BY n", job_id)]

    # ------------------------------------------------------------------ mail sent
    def email(self, job_id, kind):
        found = self.rows("SELECT * FROM emails WHERE job=? AND kind=?", job_id, kind)
        return found[0] if found else None

    def email_drafted(self, job_id, kind, draft):
        self.db.execute("INSERT OR REPLACE INTO emails(job,kind,draft) VALUES(?,?,?)", (job_id, kind, draft))

    def email_sent(self, job_id, kind, message="", thread=""):
        self.db.execute("INSERT INTO emails(job,kind,sent,message,thread) VALUES(?,?,?,?,?) ON CONFLICT(job,kind) "
                        "DO UPDATE SET sent=excluded.sent,message=excluded.message,thread=excluded.thread",
                        (job_id, kind, now(), message, thread))

    # ------------------------------------------------------------------ uploads
    def uploads(self, job_id):
        return self.rows("SELECT * FROM uploads WHERE job=? ORDER BY rowid", job_id)

    def plan_uploads(self, job_id, rows):
        with self.transaction():
            self.db.executemany("INSERT INTO uploads(job,path,name,drive_id,folder) VALUES(?,?,?,?,?)",
                                [(job_id, *r) for r in rows])

    def upload_done(self, job_id, path):
        self.db.execute("UPDATE uploads SET done=1 WHERE job=? AND path=?", (job_id, path))

    def is_result(self, drive_id):
        return bool(self.rows("SELECT 1 FROM uploads WHERE drive_id=?", drive_id))


class _Transaction:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.execute("BEGIN IMMEDIATE")

    def __exit__(self, kind, *exc):
        self.db.execute("ROLLBACK" if kind else "COMMIT")
