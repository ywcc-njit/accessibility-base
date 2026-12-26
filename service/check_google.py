#!/usr/bin/env python3
"""Tests the intake design's assumptions about Google, one at a time, on a real group and folder.

Usage:
    python check_google.py --config FILE [--folder ID]              read only
    python check_google.py --config FILE --folder ID --mail-to ADDRESS --go
                                       also adds a test subfolder and sends test e-mails

Before running it: share a folder of invented materials with the group, as Editor, with "Notify
people" on, from an account other than the signed-in one. Without --folder, the newest folder
named in mail to the group is used.

Reports pass, fail or not tested for each assumption:
    sign-in          the token works and belongs to the configured account; both APIs are on
    notification     mail about the share reached the mailbox through the group, with a folder link
    open             the account can open and list the folder
    editor           the account may add to it
    who-shared       Drive names the person who shared it, or its owner
    sharing-list     the folder's sharing list shows the group
    listed           "Shared with me" lists the folder for a member of the group
    subfolder        a dated subfolder can be added, and nothing else in the folder changes (--go)
    send-as-group    mail sent as the group keeps the group as its sender (--go)
    reply-to         mail sent as the account carries Reply-To set to the group (--go)

It never deletes: the test subfolder stays until its owner removes it. Addresses are shortened in
the output and ids are left out. Whether the sharer is outside the group is yours to say.

Exit codes: 0 no fail, 1 at least one fail, 2 usage, settings or sign-in error.
"""
import argparse
import json
import sys
from datetime import date
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
from google_client import FOLDER, Google, GoogleError, SignInError  # noqa: E402
from runner import RESULTS, folder_ids  # noqa: E402

PASS, FAIL, SKIP = "pass", "fail", "not tested"


def short(address):
    """j***@example.edu"""
    name, _, domain = address.partition("@")
    return "%s***@%s" % (name[:1], domain) if domain else "-"


def snapshot(google, folder):
    return sorted((f["id"], f["name"], f.get("md5Checksum", ""), f.get("modifiedTime", "")) for f in google.list_folder(folder))


def run_checks(cfg, google, folder=None, mail_to=None, go=False, today=None):
    """[(assumption, result, detail)], in the order of the module's docstring."""
    out = []

    def record(name, test):
        try:
            result, detail = test()
        except GoogleError as e:
            result, detail = FAIL, str(e)
        out.append((name, result, detail))
        return result == PASS

    def signed_in():
        who = google.whoami()
        google.search("name = 'intake-check' and trashed = false")
        return (PASS, "Gmail and Drive answer as the configured account") if who == cfg.account else (
            FAIL, "signed in as another account than the config's")

    found = {}

    def notification():
        group = cfg.group
        for message_id in google.find_messages("{list:%s to:%s cc:%s} newer_than:%dd" % (group, group, group, cfg.days)):
            m = google.read_message(message_id)
            ids = folder_ids(m["text"])
            if ids and (folder is None or folder in ids):
                found["id"] = folder or ids[0]
                sender = parseaddr(m["headers"].get("from", ""))[1]
                return PASS, "from %s, %s" % (sender if sender.endswith("@google.com") else short(sender),
                                              "through the group" if "list-id" in m["headers"] else "not marked as group mail")
        return FAIL, "no mail to the group in %d days names %s" % (cfg.days, "this folder" if folder else "a folder")

    if not record("sign-in", signed_in):
        return out + [(n, SKIP, "sign-in failed") for n in ("notification", "open", "editor", "who-shared", "sharing-list",
                                                            "listed", "subfolder", "send-as-group", "reply-to")]
    record("notification", notification)
    folder = folder or found.get("id")
    top = {}

    def opens():
        top.update(google.get_file(folder))
        if top.get("mimeType") != FOLDER:
            return FAIL, "that id is not a folder"
        return PASS, "%d entries" % len(google.list_folder(folder))

    def editor():
        return (PASS, "may add files") if top["capabilities"].get("canAddChildren") else (FAIL, "shared as Viewer or Commenter")

    def who_shared():
        sharer = (top.get("sharingUser") or {}).get("emailAddress", "")
        owner = next((o.get("emailAddress", "") for o in top.get("owners", [])), "")
        note = "sharer %s, owner %s" % (short(sharer), short(owner))
        if top.get("ownedByMe"):
            return SKIP, note + "; the signed-in account owns the folder, so this says nothing"
        return (PASS if sharer or owner else FAIL), note

    def sharing_list():
        roles = google.shared_with(folder)
        return (PASS, "the group is %s" % roles[cfg.group]) if cfg.group in roles else (FAIL, "the group is not in the list")

    def listed():
        if top.get("ownedByMe"):
            return SKIP, "the signed-in account owns the folder"
        hits = google.search("sharedWithMe = true and mimeType = '%s' and trashed = false" % FOLDER)
        return (PASS, "listed") if folder in [f["id"] for f in hits] else (FAIL, "not listed")

    def subfolder():
        before = snapshot(google, folder)
        new = google.reserve_ids(1)[0]
        google.create_folder(new, "%s (%s, test)" % (RESULTS, today or date.today().isoformat()), folder)
        google.create_folder(new, "a repeat with the same id", folder)
        after = snapshot(google, folder)
        added = [f for f in after if f not in before]
        ok = len(added) == 1 and added[0][0] == new and all(f in after for f in before)
        return (PASS, "added once, also when repeated; the rest is unchanged") if ok else (FAIL, "the folder is not as expected")

    def mail(sender, reply_to, subject):
        m = EmailMessage()
        m["To"], m["From"], m["Subject"] = mail_to, sender, subject
        if reply_to:
            m["Reply-To"] = reply_to
        m.set_content("A test of the accessibility intake service. Nothing to do.\n")
        sent = google.send_draft(google.create_draft(m))
        return google.read_message(sent["id"])["headers"]

    def as_group():
        if cfg.group not in google.send_as_addresses():
            return FAIL, 'the group is not in Gmail\'s "Send mail as" list'
        if not (go and mail_to):
            return SKIP, "the address is set up; sending needs --mail-to and --go"
        sender = parseaddr(mail(cfg.group, None, "Intake test: sent as the group").get("from", ""))[1].lower()
        return (PASS, "the sender is the group") if sender == cfg.group else (FAIL, "Gmail changed the sender")

    def reply_to():
        h = mail(cfg.account, cfg.group, "Intake test: Reply-To set to the group")
        ok = parseaddr(h.get("reply-to", ""))[1].lower() == cfg.group
        return (PASS, "Reply-To is the group") if ok else (FAIL, "Reply-To was lost")

    if folder and record("open", opens):
        record("editor", editor)
        record("who-shared", who_shared)
        record("sharing-list", sharing_list)
        record("listed", listed)
        record("subfolder", subfolder) if go else out.append(("subfolder", SKIP, "needs --go"))
    else:
        why = "the folder did not open" if folder else "no folder: give --folder"
        out += [(n, SKIP, why) for n in ("editor", "who-shared", "sharing-list", "listed", "subfolder")]
        if not folder:
            out.insert(2, ("open", SKIP, why))
    record("send-as-group", as_group)
    record("reply-to", reply_to) if go and mail_to else out.append(("reply-to", SKIP, "needs --mail-to and --go"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    config.add_config_arg(ap)
    ap.add_argument("--folder", help="id of the shared test folder")
    ap.add_argument("--mail-to", help="where to send the two test e-mails")
    ap.add_argument("--go", action="store_true", help="also add the test subfolder and send the test e-mails")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args(argv)
    try:
        cfg = config.load(args.config)
        if args.mail_to and not config.ADDRESS.match(args.mail_to):
            ap.error("--mail-to is not an e-mail address")
        results = run_checks(cfg, Google(cfg.client_file, cfg.token_file), args.folder, args.mail_to, args.go)
    except (config.ConfigError, SignInError, GoogleError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps([dict(zip(("assumption", "result", "detail"), r)) for r in results], indent=2))
    else:
        for name, result, detail in results:
            print("%-11s %-14s %s" % (result.upper(), name, detail))
    return 1 if any(r[1] == FAIL for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
