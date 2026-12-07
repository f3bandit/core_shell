"""Core patches at launch (a stock core with logic added, corepatch/): two kinds, nothing else.

- Super MemCard (<core>.memcard.<n>.cspatch): the PSX core reaching the real card in the front port while a USB pad
  plays. Used when a launch needs it (below).
- Fast file loading (<core>.fastload.cspatch, f3bandit, Dec 2026): Main sends the core its files (ROMs) through the
  HPS lightweight bridge instead of the GPIO handshake, ~3x faster (an 8 MB SNES game: 6.2 s -> 1.9 s); the core's
  own loader gets the same words the same way, nothing else in it changes. Used for every launch of that exact stock
  core when the Main that runs it has the fast path (Phosphor's Main, corehost: "/tmp/fastload.ok" in the binary);
  /tmp/fastload.ok then names the patched file, and Main only uses the bridge for that core, and only after it
  answers. "fast_load": false in coreshell/settings/coreshell.json turns it off. A launch that needs the Super MemCard
  patch gets that one (a core runs one patch at a time).

No core is ever patched for the front port's controller: controllers are USB (or Bluetooth) in Main, the frontend and
every core, as stock (the front-port pad patch was dropped, Nov 2026).

A patch (coreshell/patches/*.cspatch) is made on a PC for one exact stock core file and holds only the added
logic. At launch, if one matches the installed stock core's MD5, bin/corepatch writes the patched core to
/tmp/coreshell/cores/<the stock file name> (once; kept while it matches) and the MGL's <rbf> points there:
Main's loader takes <rbf> relative to the SD card's root and picks the newest file with that name, so
../../tmp/coreshell/cores/NES finds NES_20260823.rbf there. No patch, or anything wrong: the stock core, as always.

With the patch the PSX core's own options mean what they say (f3bandit, Nov 27 2026): SNAC MemCard "Real" is the
memory cards in the front ports under any Pad type (a USB NeGcon, DualShock... from Main, the card from the front port);
a Pad set to Off keeps that port's virtual card; Pad = SNAC-portN (the front port's own controller), SNAC MemCard
"Virtual" and multitap are stock. So the patched core is used for a launch whenever the core will run with SNAC MemCard
= Real and a Pad that is neither SNAC-portN nor Off (its .CFG with what Coreshell sets over it): nothing extra is set,
the user picks the Pad type and SNAC MemCard in the core's menu as usual. Also on for every launch with
"memcard_patch": true in coreshell/settings/coreshell.json (off by default).

Before Nov 27 2026 SuperCard was a Pad1 / Pad2 choice ("USB pad + front-port card", settings keys
'Super MemCard/SuperCard' and '... port 2'), digital pads only: migrate_supercard() turns those picks into SNAC MemCard
= Real with the Pad they had (SNAC-portN -> Dualshock).

Copyright (c) 2026 f3bandit. Licensed under the Apache License 2.0 (LICENSE, NOTICE).
"""
import glob
import hashlib
import json
import os
import subprocess

EXE = 'coreshell/bin/corepatch'
PATCHES = 'coreshell/patches'
OUT = '/tmp/coreshell/cores'
SETTINGS = 'coreshell/settings/coreshell.json'

_md5_cache = {}      # path -> ((size, mtime), md5)
_index = {}          # (dir mtime, kind) -> {stock md5: (patch path, result md5)}
KINDS = {'memcard': '*.memcard.*cspatch', 'fastload': '*.fastload.cspatch'}
FASTLOAD_OK = '/tmp/fastload.ok'     # the patched core's file, for Main (phosphor-main/corehost user_io.cpp)


MEMCARD_KEY = 'SNAC MemCard'
# a Pad's front-port value (the front port's own controller): with it, or Off, that port is stock
PORTS = {'Pad1': 'SNAC-port1', 'Pad2': 'SNAC-port2'}
# the old SuperCard picks (a Pad choice before Nov 27 2026), migrated by migrate_supercard()
OLD_KEYS = {'Super MemCard/SuperCard': 'Pad1', 'Super MemCard/SuperCard port 2': 'Pad2'}


def settings(paths):
    try:
        with open(os.path.join(paths.root, SETTINGS)) as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    return {'memcard_patch': bool(s.get('memcard_patch', False)), 'fast_load': bool(s.get('fast_load', True))}


def md5_of(path):
    st = os.stat(path)
    key = (st.st_size, st.st_mtime)
    c = _md5_cache.get(path)
    if c and c[0] == key:
        return c[1]
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    _md5_cache[path] = (key, h.hexdigest())
    return _md5_cache[path][1]


def index(paths, kind='memcard'):
    """{stock md5: (patch file, result md5)} for one kind of patch (KINDS: nothing else is patched)"""
    d = os.path.join(paths.root, PATCHES)
    try:
        stamp = (os.stat(d).st_mtime, kind)
    except OSError:
        return {}
    if stamp in _index:
        return _index[stamp]
    out = {}
    for p in glob.glob(os.path.join(d, KINDS[kind])):
        try:
            with open(p, 'rb') as f:
                head = f.read(40)
        except OSError:
            continue
        if len(head) == 40 and head[:8] == b'CSPATCH1':
            out[head[8:24].hex()] = (p, head[24:40].hex())
    for k in [k for k in _index if k[1] == kind]:
        del _index[k]
    _index[stamp] = out
    return out


def available(paths, rbf_file, kind='memcard'):
    """A patch of this kind for this exact stock core is here, and the tool to apply it."""
    if not rbf_file or not os.access(os.path.join(paths.root, EXE), os.X_OK):
        return False
    try:
        return md5_of(rbf_file) in index(paths, kind)
    except OSError:
        return False


def fastload(paths, rbf_file):
    """Fast file loading for a launch of this stock core: a patch for it is here and it's not turned off (the
    launcher also checks the Main that runs it has the fast path)."""
    return settings(paths)['fast_load'] and available(paths, rbf_file, 'fastload')


def fastload_note(path):
    """/tmp/fastload.ok: the patched core's file for this launch (Main sends it its files through the bridge), or
    gone (every other launch)."""
    try:
        if path:
            with open(FASTLOAD_OK, 'w') as f:
                f.write(os.path.realpath(path) + '\n')
        elif os.path.exists(FASTLOAD_OK):
            os.remove(FASTLOAD_OK)
    except OSError:
        pass


def needed(values):
    """The core will run with SNAC MemCard = Real and a Pad that isn't the front port's controller or Off: the
    patched core (values: the options as the core will have them; a Pad not there is the core's default, Dualshock)."""
    if values.get(MEMCARD_KEY) != 'Real':
        return False
    return any(values.get(pad, 'Dualshock') not in (front, 'Off') for pad, front in PORTS.items())


def migrate_supercard(vals, below=None):
    """A settings layer with the old SuperCard picks -> SNAC MemCard = Real with the Pad they had (SNAC-portN ->
    Dualshock). below: the layers under it, merged (a game's "Off" under a system "On" keeps the game's card
    virtual). Returns the new layer, or None when there was nothing to migrate."""
    if not any(k in vals for k in OLD_KEYS):
        return None
    out = {k: v for k, v in vals.items() if k not in OLD_KEYS}
    on = [pad for k, pad in sorted(OLD_KEYS.items(), key=lambda kv: kv[1]) if vals.get(k) == 'On']
    if on:
        out[MEMCARD_KEY] = 'Real'
        for pad in on:
            if out.get(pad, (below or {}).get(pad)) == PORTS[pad]:
                out[pad] = 'Dualshock'
    elif any((below or {}).get(k) == 'On' for k in OLD_KEYS) and MEMCARD_KEY not in out:
        out[MEMCARD_KEY] = 'Virtual'
    return out


def decorate_menu(items, paths, rbf_file):
    """SNAC MemCard's note says what "Real" does with the patch (unchanged when there's no patch for the installed
    core)."""
    if not available(paths, rbf_file):
        return items
    for it in items:
        if it['key'] == MEMCARD_KEY:
            it['note'] = ('Real: the memory cards in the front ports, with any controller type from USB (a Pad set to '
                          'Off keeps its virtual card). The PSX core is patched for it at launch.')
    return items


def patched_rbf(paths, prof, rbf_file, log=None, on=False, kind='memcard'):
    """The <rbf> for a launch of prof's stock rbf_file with its patch applied, or None (no patch / turned off /
    anything failed: the stock core). on: the launch needs it (memcard: needed(); fastload: fastload() and the
    Main). The patched file is <OUT>/<the stock file name>, the <rbf> its path from the SD card's root."""
    log = log or (lambda m: None)
    if not rbf_file or not (on or (kind == 'memcard' and settings(paths)['memcard_patch'])):
        return None
    exe = os.path.join(paths.root, EXE)
    if not os.access(exe, os.X_OK):
        return None
    try:
        hit = index(paths, kind).get(md5_of(rbf_file))
    except OSError:
        return None
    if not hit:
        return None
    patch, result = hit
    prefix = os.path.basename(prof['rbf'])
    if not _patch_to(exe, patch, result, rbf_file, OUT, prefix, log):
        return None
    log('core patch: %s' % os.path.basename(patch))
    return os.path.join(os.path.relpath(OUT, paths.root), prefix)


def _patch_to(exe, patch, result, rbf_file, outdir, prefix, log):
    """The patched copy of rbf_file at <outdir>/<its name> (made unless it's there with the result's md5), the only
    file starting with prefix there (Main takes the last by name). True when it's there."""
    out = os.path.join(outdir, os.path.basename(rbf_file))
    try:
        os.makedirs(outdir, exist_ok=True)
        for old in glob.glob(os.path.join(outdir, prefix + '*.rbf')):   # only this core in the loader's way
            if old != out:
                os.remove(old)
        if not (os.path.exists(out) and md5_of(out) == result):
            r = subprocess.run([exe, patch, rbf_file, out], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               timeout=30)
            if r.returncode:
                log('core patch %s: %s' % (os.path.basename(patch), r.stdout.decode('utf-8', 'replace').strip()))
                return False
    except (OSError, subprocess.SubprocessError) as e:
        log('core patch %s: %s' % (os.path.basename(patch), e))
        return False
    return True


# Arcade games (.mra): Main finds the core by the <rbf> name in <arcade root>/cores, the arcade root being the .mra's
# path up to its first "/_" folder (mra_loader.cpp set_arcade_root / get_rbf), and the ROMs in games/mame, or with no
# games/mame folder in <arcade root>/mame (and a zip named /x/y.zip in <that root>/x). So a fast-load patched arcade
# core goes into ARCADE/cores, an unchanged copy of the .mra into ARCADE, and the real arcade root's other folders
# (mame, hbmame...) are linked into ARCADE: Main loads that copy, the patched core and the same ROMs.
ARCADE = '/tmp/coreshell/_Arcade'


def arcade_root(mra):
    """Main's arcade root for this .mra: its path up to the end of its first "/_" folder, or None (Main then uses
    the SD card's root)."""
    i = mra.find('/_')
    j = mra.find('/', i + 1) if i >= 0 else -1
    return mra[:j] if j >= 0 else None


def mra_core(mra):
    """(the core file a .mra loads, as Main finds it, or None; its <setname> or ''): Main's get_rbf for arcade:
    <root>/cores/Arcade-<rbf> or <rbf>, followed by '.' or '_', the last by name."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.parse(mra).getroot()
    except (ET.ParseError, OSError):
        return None, ''
    name = (root.findtext('rbf') or '').strip()
    setname = (root.findtext('setname') or '').strip()
    top = arcade_root(mra)
    if not name or not top:
        return None, setname
    cores = os.path.join(top, 'cores')
    best = ''
    try:
        files = os.listdir(cores)
    except OSError:
        return None, setname
    for f in files:
        if not f.lower().endswith('.rbf'):
            continue
        for want in ('arcade-' + name.lower(), name.lower()):
            if f.lower().startswith(want) and f[len(want):len(want) + 1] in ('.', '_') and f > best:
                best = f
    return (os.path.join(cores, best) if best else None), setname


def arcade_fastload(paths, mra, log=None, running=None):
    copy = _arcade_fastload(paths, mra, log, running)
    if not copy:
        fastload_note(None)
    return copy


def _arcade_fastload(paths, mra, log=None, running=None):
    """The .mra to load for a fast-load launch of this arcade game (ARCADE/<its name>, its core patched in
    ARCADE/cores), or None: the stock .mra (no patch for its exact core, turned off, a Main without the fast path,
    anything failed). Writes /tmp/fastload.ok either way (fastload_note)."""
    from .launcher import fastload_main, ini_main
    log = log or (lambda m: None)
    rbf_file, setname = mra_core(mra)
    try:
        if not rbf_file or not fastload(paths, rbf_file):
            return None
        rbf_name = os.path.splitext(os.path.basename(rbf_file))[0]
        names = [n for n in (setname, rbf_name.split('_')[0]) if n]
        if not fastload_main(paths, ini_main(paths, names), running):
            return None
        exe = os.path.join(paths.root, EXE)
        patch, result = index(paths, 'fastload')[md5_of(rbf_file)]
        cores = os.path.join(ARCADE, 'cores')
        for old in glob.glob(os.path.join(cores, '*.rbf')):     # only this game's core where Main looks
            if os.path.basename(old) != os.path.basename(rbf_file):
                os.remove(old)
        if not _patch_to(exe, patch, result, rbf_file, cores, rbf_name.split('_')[0], log):
            return None
        for old in os.listdir(ARCADE):                          # the last game's .mra copy and links
            if old.lower().endswith('.mra') or os.path.islink(os.path.join(ARCADE, old)):
                os.remove(os.path.join(ARCADE, old))
        top = arcade_root(mra)
        for d in sorted(os.listdir(top)):                       # its ROM folders where Main looks without games/mame
            if d != 'cores' and os.path.isdir(os.path.join(top, d)) and not os.path.lexists(os.path.join(ARCADE, d)):
                os.symlink(os.path.join(top, d), os.path.join(ARCADE, d))
        copy = os.path.join(ARCADE, os.path.basename(mra))
        with open(mra, 'rb') as a, open(copy, 'wb') as b:
            b.write(a.read())
        log('core patch: %s' % os.path.basename(patch))
        fastload_note(os.path.join(cores, os.path.basename(rbf_file)))
        return copy
    except (OSError, KeyError) as e:
        log('fast load: %s' % e)
        return None
