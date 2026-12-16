#!/usr/bin/env python3
"""Replace a Canvas course file with a fixed version, keeping its name, folder and links.

Usage:
    python replace_file.py --course ID LOCAL_FILE --file-id OLD_ID [--go] [--check-modules] [--json]
    python replace_file.py --course ID LOCAL_FILE --folder "course files/Readings" [--name "Week 1.pdf"] [--go]

Without --go it only reads Canvas and prints the plan (a dry run). With --go it uploads LOCAL_FILE
into the same folder under the same display name with on_duplicate=overwrite, then verifies:
    - the new file has the same name and folder (Canvas renames to "name-1.pdf" if it did not
      overwrite);
    - the bytes on Canvas match the local file (sha256 of a fresh download);
    - the old file id now resolves to the new file, so links that use the old id keep working;
    - visibility (locked, hidden, lock and unlock dates) is what it was; if not, it is restored.
--check-modules lists module items that still name the old id (read-only), to check by hand.

Needs a Canvas host (--host or CANVAS_HOST) and token (CANVAS_TOKEN or --token-file); the token
is never printed. It refuses to replace a file with one of another type (.pdf with .docx) unless
--allow-type-change, and to create a new file when none of that name exists unless --allow-new.

What it cannot check: links written as other file ids, copies of the file in other courses,
and what students see (open the page in Student View). Ally rescans on its own schedule.

Exit codes: 0 plan printed or replacement verified, 1 a verification failed, 2 usage, input or
Canvas error.
"""
import argparse
import hashlib
import json
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from canvas_client import Canvas, CanvasError, add_auth_args  # noqa: E402

VISIBILITY = ("locked", "hidden", "lock_at", "unlock_at")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def find_target(cv, course, args, local):
    """Return (folder_id, folder_name, display_name, existing file or None, notes)."""
    notes = []
    if args.file_id:
        f = cv.get("/courses/%s/files/%s" % (course, args.file_id))
        folder = cv.get("/folders/%s" % f["folder_id"])
        name = args.name or f["display_name"]
        if args.name and args.name != f["display_name"]:
            notes.append("--name differs from the existing display name; links by name will not follow")
        return f["folder_id"], folder.get("full_name"), name, f, notes
    path = args.folder.strip("/")
    if path.lower().startswith("course files"):
        path = path[len("course files"):].strip("/")
    chain = cv.get_all("/courses/%s/folders/by_path/%s" % (course, urllib.parse.quote(path)))
    if not chain:
        raise CanvasError("folder not found: %s" % args.folder)
    folder = chain[-1]
    name = args.name or local.name
    files = cv.get_all("/folders/%s/files" % folder["id"])
    same = [f for f in files if f.get("display_name") == name]
    if len(same) > 1:
        notes.append("%d files named %r in this folder; the newest is replaced" % (len(same), name))
    same.sort(key=lambda f: f.get("updated_at") or "", reverse=True)
    return folder["id"], folder.get("full_name"), name, (same[0] if same else None), notes


def plan(cv, args):
    local = Path(args.local)
    if not local.is_file():
        raise CanvasError("no such local file: %s" % local)
    data = local.read_bytes()
    folder_id, folder_name, name, old, notes = find_target(cv, args.course, args, local)
    if old is None and not args.allow_new:
        raise CanvasError("no file named %r in %s; nothing to replace (use --allow-new to upload anyway)"
                          % (name, folder_name))
    if Path(name).suffix.lower() != local.suffix.lower() and not args.allow_type_change:
        raise CanvasError("the local file is %s but the Canvas file is %r; a different type is not a "
                          "replacement (use --allow-type-change if intended)" % (local.suffix, name))
    p = {"course": args.course, "local": str(local), "local_size": len(data), "local_sha256": sha256(data),
         "folder_id": folder_id, "folder": folder_name, "name": name, "notes": notes,
         "old": None}
    if old:
        p["old"] = {k: old.get(k) for k in ("id", "display_name", "size", "updated_at", "content-type") + VISIBILITY}
        if old.get("size") == len(data):
            try:
                if sha256(cv.download(old["url"])) == p["local_sha256"]:
                    p["notes"].append("the Canvas file already has exactly these bytes; nothing to do")
                    p["identical"] = True
            except CanvasError as e:
                p["notes"].append("could not compare the current bytes: %s" % e)
    return p


def execute(cv, p, check_modules=False):
    checks = []

    def check(ok, what):
        checks.append({"status": "PASS" if ok else "FAIL", "check": what})

    new = cv.upload(p["course"], p["local"], p["name"], p["folder_id"], on_duplicate="overwrite")
    new = cv.get("/courses/%s/files/%s" % (p["course"], new["id"]))
    p["new"] = {k: new.get(k) for k in ("id", "display_name", "size", "folder_id") + VISIBILITY}
    check(new.get("display_name") == p["name"], "display name kept: %r" % new.get("display_name"))
    check(new.get("folder_id") == p["folder_id"], "same folder (%s)" % new.get("folder_id"))
    remote = cv.download(new["url"])
    check(sha256(remote) == p["local_sha256"], "bytes on Canvas match the local file (%d bytes)" % len(remote))
    old = p.get("old")
    if old:
        restore = {k: old.get(k) for k in VISIBILITY if old.get(k) != new.get(k)}
        if restore:
            cv.request("PUT", "/files/%s" % new["id"], restore)
            again = cv.get("/courses/%s/files/%s" % (p["course"], new["id"]))
            check(all(again.get(k) == v for k, v in restore.items()),
                  "visibility restored: %s" % ", ".join("%s=%s" % kv for kv in restore.items()))
        else:
            check(True, "visibility unchanged (locked=%s, hidden=%s)" % (new.get("locked"), new.get("hidden")))
        if old["id"] == new["id"]:
            check(True, "file id unchanged (%s)" % new["id"])
        else:
            try:
                via_old = cv.get("/courses/%s/files/%s" % (p["course"], old["id"]))
                check(via_old.get("id") == new["id"],
                      "old id %s now resolves to the new file %s" % (old["id"], via_old.get("id")))
            except CanvasError as e:
                check(False, "old id %s no longer resolves (%s); update links that use it" % (old["id"], e))
        if check_modules:
            stale = []
            for m in cv.get_all("/courses/%s/modules" % p["course"], {"include[]": "items"}):
                for it in m.get("items", []):
                    if it.get("type") == "File" and str(it.get("content_id")) == str(old["id"]):
                        stale.append({"module": m.get("name"), "item": it.get("title"), "item_id": it.get("id")})
            p["module_items_with_old_id"] = stale
            checks.append({"status": "WARN" if stale else "PASS",
                           "check": "module items naming the old id: %d (open them in Student View)" % len(stale)})
    p["checks"] = checks
    return all(c["status"] != "FAIL" for c in checks)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("local", help="the fixed file on this computer")
    ap.add_argument("--course", required=True, help="Canvas course id")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--file-id", help="id of the Canvas file to replace")
    g.add_argument("--folder", help='Canvas folder path, e.g. "course files/Readings"')
    ap.add_argument("--name", help="display name on Canvas (default: the existing name, or the local file name)")
    ap.add_argument("--go", action="store_true", help="really upload (default: dry run)")
    ap.add_argument("--check-modules", action="store_true", help="list module items that still name the old id")
    ap.add_argument("--allow-new", action="store_true", help="upload even if no file of that name exists")
    ap.add_argument("--allow-type-change", action="store_true", help="allow a different file extension")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    add_auth_args(ap)
    args = ap.parse_args(argv)
    try:
        cv = Canvas.from_args(args)
        p = plan(cv, args)
        ok = True
        if args.go and not p.get("identical"):
            ok = execute(cv, p, args.check_modules)
        p["mode"] = "done" if args.go else "dry run"
    except (CanvasError, OSError, KeyError, ValueError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(p, indent=2))
    else:
        old = p.get("old")
        print("%s: %s -> %s / %s" % (p["mode"].upper(), p["local"], p["folder"], p["name"]))
        print("  local: %d bytes, sha256 %s" % (p["local_size"], p["local_sha256"][:16]))
        if old:
            print("  replaces file %s (%s bytes, updated %s, locked=%s, hidden=%s)" % (
                old["id"], old["size"], old["updated_at"], old["locked"], old["hidden"]))
        else:
            print("  no existing file of that name: a new file would be created")
        for n in p["notes"]:
            print("  note: %s" % n)
        for c in p.get("checks", []):
            print("  %-4s %s" % (c["status"], c["check"]))
        for s in p.get("module_items_with_old_id", []):
            print("       module %r, item %r (%s)" % (s["module"], s["item"], s["item_id"]))
        if not args.go:
            print("  Nothing was changed. Add --go to upload.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
