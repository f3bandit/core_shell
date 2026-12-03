"""Coreshell - which of a core's options MiSTer's menu shows, hides or greys out.

A core marks menu lines H<b>/h<b> (hidden while its menu mask bit b is 1 / 0) and D<b>/d<b> (disabled, the
same way). The mask is the core's own, read by Main from the running core (UIO_GET_OSDMASK, 16 bits): a debug
switch (NeoGeo's bit 3 is "debug menu off", so its FM / ADPCM / PSG lines stay hidden), or a setting (NeoGeo's
bit 2 is "not MVS": the MVS-only lines go while it's set to AES). Main's menu.cpp weighs the flags so
(menu_conf_state); this does the same, so a frontend's menu shows what MiSTer's would.

The mask isn't in the core's file: it's known only while the core runs. Phosphor's Main and corehost tell each
line's state (their API's "confstr": '.' shown, 'h' hidden, 'd' disabled), and the mask bits are read back from
those states. Kept per profile on this MiSTer, so the menu matches outside a game as well, by the core as it
was last seen running; the profile's osd_mask (the mask the core starts with, noted by tools/dump_confstr.py) is
the next best. A bit known from none of them weighs nothing: the line is shown, as before.

Copyright (c) 2026 f3bandit. Licensed under the Apache License 2.0 (LICENSE, NOTICE).
"""

import json
import os
import socket
import time

from .confstr import parse_bits

MAIN_SOCKS = ('/tmp/phosphor-main.sock', '/tmp/corehost.sock')   # the running Main's API


def flag_bit(flag):
    """'H3' -> 3, 'hC' -> 12: the bit as Main's user_io_hd_mask reads it (the status bit letters)."""
    b = parse_bits(flag[1:2])
    return b[0] if b else None


def line_flags(line):
    """The H/h/D/d prefixes of a config string line, as Main's menu takes them off ("DIP" is a line)."""
    flags = []
    p = line or ''
    while p[:1] in ('H', 'h', 'D', 'd') and len(p) > 2 and p[:3] != 'DIP':
        flags.append(p[:2])
        p = p[2:]
    return flags


def state(flags, mask):
    """'h' hidden, 'd' disabled, '.' shown, as Main's menu_conf_state, by the bits known in mask ({bit: 0|1});
    a flag whose bit isn't known weighs nothing."""
    h = d = 0
    for f in flags or ():
        b = flag_bit(f)
        if b is None or b not in mask:
            continue
        on = 1 if mask[b] else 0
        if f[0] == 'H':
            h |= on
        elif f[0] == 'h':
            h |= on ^ 1
        elif f[0] == 'D':
            d |= on
        elif f[0] == 'd':
            d |= on ^ 1
    return 'h' if h else 'd' if d else '.'


def mask_from_states(lines, states):
    """{bit: 0|1} read back from a running core's config string lines and each one's state as Main weighs it.

    A line with one flag tells its bit; a line shown and enabled tells every bit it names (none of its flags
    hides or disables it). A bit two lines disagree on is left out."""
    out, bad = {}, set()

    def note(b, v):
        if b is None or b in bad:
            return
        if b in out and out[b] != v:
            bad.add(b)
            out.pop(b, None)
            return
        out[b] = v

    for n, line in enumerate(lines or ()):
        if n < 2 or n >= len(states or ''):
            continue                     # (items 0 and 1 are the name and the core-wide field, not menu lines)
        s = states[n]
        fl = line_flags(line)
        if not fl:
            continue
        if s == '.':
            for f in fl:
                note(flag_bit(f), 0 if f[0] in 'HD' else 1)
        elif len(fl) == 1:
            f = fl[0]
            if f[0] in 'Hh':
                note(flag_bit(f), (1 if s == 'h' else 0) ^ (f[0] == 'h'))
            elif s != 'h':               # (a hidden line says nothing of its D flag)
                note(flag_bit(f), (1 if s == 'd' else 0) ^ (f[0] == 'd'))
    return out


def ask_main(timeout=1.0):
    """{'core', 'lines', 'state'} of the core running now, from the running Main's API; None while the menu
    runs or no Main answers (a stock Main has no API)."""
    for path in MAIN_SOCKS:
        if not os.path.exists(path):
            continue
        s = socket.socket(socket.AF_UNIX)
        try:
            s.settimeout(timeout)
            s.connect(path)
            f = s.makefile('rw')
            f.write('confstr\n')
            f.flush()
            a = json.loads(f.readline() or '{}')
        except (OSError, ValueError):
            continue
        finally:
            s.close()
        if a.get('ok') and isinstance(a.get('lines'), list) and isinstance(a.get('state'), str):
            return a
        return None
    return None


def running_mask(prof, answer=None):
    """The mask of this profile's core while it runs ({bit: 0|1}), else None (another core, the menu)."""
    a = answer if answer is not None else ask_main()
    if not a:
        return None
    name = (a['lines'][0] if a['lines'] else '') or ''
    if name.strip().lower() != (prof.get('core_name') or '').strip().lower():
        return None
    return mask_from_states(a['lines'], a['state'])


def _store(paths):
    return os.path.join(paths.home, 'osd_masks.json')


def _load(paths):
    try:
        with open(_store(paths)) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def remember(paths, pid, mask):
    """Keeps the mask a core was last seen running with (the menu outside a game follows it)."""
    if not mask:
        return
    d = _load(paths)
    d[pid] = {'mask': {str(k): v for k, v in sorted(mask.items())}, 'seen': time.strftime('%Y-%m-%dT%H:%M:%S')}
    tmp = _store(paths) + '.tmp'
    try:
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        with open(tmp, 'w') as f:
            json.dump(d, f, indent=1, sort_keys=True)
        os.replace(tmp, _store(paths))
    except OSError:
        pass


def known(paths, pid, prof):
    """The mask to weigh this profile's menu by: as the core was last seen running here, else as it starts
    (the profile's osd_mask), else nothing known ({})."""
    seen = (_load(paths).get(pid) or {}).get('mask')
    m = seen if isinstance(seen, dict) else prof.get('osd_mask') or {}
    out = {}
    for k, v in m.items():
        try:
            out[int(k)] = 1 if v else 0
        except (TypeError, ValueError):
            pass
    return out


def mask_for(paths, pid, prof, answer=None):
    """The mask for the menu now: the running core's (kept as last seen), else known()."""
    live = running_mask(prof, answer)
    if live:
        remember(paths, pid, live)
        return live
    return known(paths, pid, prof)
