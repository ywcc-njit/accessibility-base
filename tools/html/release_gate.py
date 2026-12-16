"""release_gate.py: refuse a release until every HTML file has a passing, current check report.

Usage:
    python release_gate.py --report qa/audit.json [--report qa/keyboard.json]
                           [--keyboard slides/deck.html ...] [--manifest release.json] FILE...

What it checks, for each FILE:
  - an audit.cjs report (from `node audit.cjs --out ...`) names this file and passed;
  - for files given with --keyboard (decks, pages with widgets), a keyboard.cjs report too;
  - each report is current: the SHA-256 of the file, and of every local stylesheet, script
    and image the page loaded, still matches what was checked. Any edit after the check
    makes the report stale and blocks the release until the check is run again.
With --manifest it writes a record of the files, their hashes and the reports used.

What it cannot check: anything the reports do not cover (alt text quality, screen-reader
behaviour, PDFs). Exit 0 means "the automated checks ran on these exact bytes and passed",
not "accessible". Publish only after exit 0, and only with the instructor's approval.

Exit codes: 0 release may proceed, 1 blocked, 2 usage or input error.
"""
import argparse
import datetime
import hashlib
import json
import os
import sys


class UsageError(Exception):
    pass


def sha256(path):
    try:
        with open(path, 'rb') as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except OSError:
        return None


def norm(path):
    return os.path.normcase(os.path.abspath(path))


def load_reports(paths):
    entries = []
    for report in paths:
        try:
            with open(report, encoding='utf-8') as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError) as error:
            raise UsageError(f'cannot read report {report}: {error}')
        tool = data.get('tool')
        if tool not in ('audit.cjs', 'keyboard.cjs'):
            raise UsageError(f'{report} is not an audit.cjs or keyboard.cjs report (write one with --out)')
        for entry in data.get('files', []):
            if entry.get('path'):
                entries.append({'tool': tool, 'report': report, 'reportSha256': sha256(report),
                                'generatedAt': data.get('generatedAt', ''),
                                'engine': data.get('axeVersion') or data.get('browser'), **entry})
    return entries


def judge(path, tool, entries):
    """Return (problems, entry) for the newest report of `tool` about `path`."""
    matches = [e for e in entries if e['tool'] == tool and norm(e['path']) == norm(path)]
    if not matches:
        return [f'no {tool} report names this file'], None
    entry = max(matches, key=lambda e: e['generatedAt'])
    problems = []
    if entry.get('sha256') != sha256(path):
        problems.append(f'{tool} report is stale: the file changed after the check ({entry["report"]})')
    for resource in entry.get('resources', []):
        if sha256(resource['path']) != resource['sha256']:
            problems.append(f'{tool} report is stale: {resource["path"]} changed after the check')
    if entry.get('error'):
        problems.append(f'{tool} could not finish: {entry["error"]}')
    elif not entry.get('pass'):
        ids = sorted({i.get('id', '?') for i in entry.get('issues', [])})
        problems.append(f'{tool} found issues: {", ".join(ids)} ({entry["report"]})')
    return problems, entry


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog='Run audit.cjs and keyboard.cjs with --out first; then list every file to be released.')
    parser.add_argument('files', nargs='+', metavar='FILE', help='HTML files to be released')
    parser.add_argument('--report', action='append', default=[], help='JSON report from audit.cjs or keyboard.cjs (repeatable)')
    parser.add_argument('--keyboard', action='append', default=[], metavar='FILE', help='this file also needs a passing keyboard.cjs report (repeatable)')
    parser.add_argument('--manifest', help='write a release record (files, hashes, reports) to this JSON file when the gate passes')
    parser.add_argument('--json', action='store_true', help='print the result as JSON')
    args = parser.parse_args(argv)
    try:
        if not args.report:
            raise UsageError('give at least one --report')
        for path in args.files + args.keyboard:
            if not os.path.isfile(path):
                raise UsageError(f'no such file: {path}')
        unknown = [k for k in args.keyboard if norm(k) not in {norm(f) for f in args.files}]
        if unknown:
            raise UsageError(f'--keyboard files must also be listed as FILE: {", ".join(unknown)}')
        entries = load_reports(args.report)
    except UsageError as error:
        print(f'error: {error}', file=sys.stderr)
        return 2

    keyboard = {norm(k) for k in args.keyboard}
    results = []
    for path in args.files:
        tools = ['audit.cjs'] + (['keyboard.cjs'] if norm(path) in keyboard else [])
        problems, used = [], []
        for tool in tools:
            found, entry = judge(path, tool, entries)
            problems += found
            if entry:
                used.append({'tool': tool, 'report': entry['report'], 'reportSha256': entry['reportSha256'],
                             'checkedAt': entry['generatedAt'], 'engine': entry['engine'],
                             'needsReview': entry.get('needsReview') or {}})
        results.append({'path': path, 'sha256': sha256(path), 'ok': not problems, 'problems': problems, 'checks': used})

    passed = all(r['ok'] for r in results)
    if args.json:
        print(json.dumps({'pass': passed, 'files': results}, indent=2))
    else:
        for r in results:
            print(f"{'OK     ' if r['ok'] else 'BLOCKED'}  {r['path']}")
            for problem in r['problems']:
                print(f'         {problem}')
            review = {k: v for c in r['checks'] for k, v in c['needsReview'].items()}
            if r['ok'] and review:
                print('         needs review by hand: ' + ', '.join(f'{k} {v}' for k, v in sorted(review.items())))
        print('Release may proceed (automated checks only).' if passed else
              'Release blocked: fix the issues, re-run the checks with --out, and run the gate again.')
    if passed and args.manifest:
        record = {
            'createdAt': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
            'files': results,
            'statement': 'Automated checks (axe-core rules, reflow, keyboard operation) passed on these exact files. '
                         'This is not a WCAG conformance claim; see the register for manual checks.',
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.manifest)), exist_ok=True)
        with open(args.manifest, 'w', encoding='utf-8') as handle:
            json.dump(record, handle, indent=2)
            handle.write('\n')
        print(f'Wrote {args.manifest}')
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
