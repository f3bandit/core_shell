#!/usr/bin/env python3
"""Coreshell - bring the Edo Tensei forks up to MiSTer-devel's, before the daily profile build reads them.

Every MiSTer-devel repository Coreshell and the rest read (the cores' source, the Distribution database, the SD image's
parts) comes through its Edo Tensei fork, f3bandit/EdoTensei_<repo>, so issues and reports come to f3bandit's repos.
These forks carry nothing of their own: GitHub's "sync fork" (merge-upstream) moves each one's default branch up to
MiSTer-devel's, a fast-forward. The four Edo Tensei repos with commits of their own (Main, Menu, Linux-Kernel,
SD-Installer) merge themselves with their own upstream-sync workflow and aren't listed here.

    python3 tools/edo_sync.py [--list edo_forks.txt]

edo_forks.txt: one fork a line, "<EdoTensei_ repository> <branch>". Needs EDO_SYNC_TOKEN (a token that can write the
forks' contents: the Actions token can only write core_shell). A fork that can't be brought up writes edo_alert.md
(the workflow opens an issue with it).

Copyright (c) 2026 f3bandit. Licensed under the Apache License 2.0 (LICENSE, NOTICE).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OWNER = 'f3bandit'


def forks(path):
    out = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.split('#', 1)[0].strip()
            if line:
                name, branch = line.split()[:2]
                out.append((name, branch))
    return out


def sync(token, name, branch):
    """(ok, what) for one fork: GitHub's merge-upstream on its branch."""
    req = urllib.request.Request('https://api.github.com/repos/%s/%s/merge-upstream' % (OWNER, name),
                                 data=json.dumps({'branch': branch}).encode(), method='POST',
                                 headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                                          'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'coreshell-edo-sync'})
    last = 'retries used up'
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                j = json.loads(r.read() or b'{}')
            kind = j.get('merge_type') or 'none'
            # a fork of ours carries nothing of its own: anything but a fast-forward (or nothing new) means it does
            if kind not in ('fast-forward', 'none'):
                return False, 'merged as "%s", not a fast-forward: the fork has commits of its own' % kind
            return True, 'up to date' if kind == 'none' else 'brought up (%s)' % (j.get('message') or kind)
        except urllib.error.HTTPError as e:
            body = e.read().decode('utf-8', 'replace')[:300]
            if e.code in (500, 502, 503, 504) or (e.code == 403 and 'rate limit' in body.lower()):
                time.sleep(10 * (attempt + 1))
                continue
            return False, 'HTTP %d: %s' % (e.code, body)
        except OSError as e:
            time.sleep(5)
            last = str(e)
    return False, 'no answer from GitHub (%s)' % last


def main(argv):
    path = argv[argv.index('--list') + 1] if '--list' in argv else os.path.join(ROOT, 'edo_forks.txt')
    token = os.environ.get('EDO_SYNC_TOKEN', '')
    todo = forks(path)
    if not token:
        print('::error::EDO_SYNC_TOKEN is not set: the %d Edo Tensei forks were not brought up to MiSTer-devel\'s'
              % len(todo))
        with open(os.path.join(ROOT, 'edo_alert.md'), 'w', encoding='utf-8') as f:
            f.write('# Edo Tensei forks: not synced (no EDO_SYNC_TOKEN)\n\n'
                    'The repository secret EDO_SYNC_TOKEN is missing, so the %d forks in edo_forks.txt stay where '
                    'they were and the profile build reads them as they are.\n' % len(todo))
        return 0
    bad = []
    moved = 0
    for name, branch in todo:
        ok, what = sync(token, name, branch)
        print('%-45s %s' % (name, what))
        if not ok:
            bad.append((name, branch, what))
        elif what != 'up to date':
            moved += 1
        time.sleep(0.5)
    print('Edo Tensei forks: %d, brought up: %d, failed: %d' % (len(todo), moved, len(bad)))
    if bad:
        with open(os.path.join(ROOT, 'edo_alert.md'), 'w', encoding='utf-8') as f:
            f.write('# Edo Tensei forks: %d not brought up to MiSTer-devel\'s\n\n' % len(bad))
            for name, branch, what in bad:
                f.write('- [%s](https://github.com/%s/%s) (`%s`): %s\n' % (name, OWNER, name, branch, what))
            f.write('\nThe profile build read these as they were. Sync them on GitHub ("Sync fork"), or check what '
                    'MiSTer-devel changed (a branch renamed or rewritten).\n')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
