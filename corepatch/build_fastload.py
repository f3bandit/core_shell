#!/usr/bin/env python3
"""build_fastload: the fast file loading patch for one stock core (run on a PC, not the MiSTer).

    build_fastload.py STOCK.rbf [--map fastload/<core>] [--out DIR]

fastload/fastload.v placed and routed into the stock core with the core's map (fastload/<core>/, from core_map:
docs/finding-blocks.md):

    taps.txt       NAME=NODE   what the block reads: CLK50 (the core's 50 MHz global), GO0..15/GO17/GO21 (the outputs
                               of the core's first GPIO synchroniser, gp_outd), ACK (hps_io's acknowledge), the
                               lightweight bridge's write channel (AWVALID, WVALID, WLAST, BREADY, AWID*, WDATA*)
    sinks.txt      NAME=NODE   what it drives: the inputs of the second synchroniser (gp_outr) for data and strobe
                               (D0..15, D17), GPI 25 (ST), the bridge's clock (LWCLK) and answers
    free.txt       NODE        the stock routing into the taken-over inputs, freed for the block
    free_alms.txt  X,Y,ALM     ALMs the stock core leaves empty inside its own logic blocks
    tiles.txt      X,Y         the free logic blocks the block may use
    polarity.txt   FREQ=MHz    the block's clock (50: a board clock; else the core's own clk_sys); STAGE (fastmap);
                   ROUTER, SEED  the nextpnr router and placement seed that route it in time (default router2, then 1);
                   GAP           the least clocks between two words, for a core that can't take them any faster

1. yosys        fastload/fastload.v
2. nextpnr      placed and routed into the stock core (NPNR_BASE_RBF; nextpnr-base.patch), 50 MHz or no patch
3. coreverify   the stock core untouched: every link and setting kept but the nodes taken over on purpose
4. mkpatch      the difference, as DIR/<core>.fastload.cspatch (only for that exact stock file)

Tools as build_patch.py: NEXTPNR, COREVERIFY, BASELINKS (tools/, built against libmistral), yosys on PATH.
Copyright (c) 2026 f3bandit. Licensed under the Apache License 2.0 (LICENSE, NOTICE).
"""
import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NEXTPNR = os.environ.get('NEXTPNR', 'nextpnr-mistral')
COREVERIFY = os.environ.get('COREVERIFY', 'coreverify')
BASELINKS = os.environ.get('BASELINKS', 'baselinks')


def run(cmd, env=None, log=None):
    r = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if log:
        open(log, 'w').write(r.stdout)
    if r.returncode:
        sys.exit('%s failed:\n%s' % (cmd[0], r.stdout[-3000:]))
    return r.stdout


def lines(path):
    return [l.strip() for l in open(path) if l.strip() and not l.startswith('#')]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stock')
    ap.add_argument('--map', help='the core map (default fastload/<core>)')
    ap.add_argument('--out', default='.')
    a = ap.parse_args()
    core = os.path.splitext(os.path.basename(a.stock))[0]
    mp = a.map or os.path.join(HERE, 'fastload', core)
    if not os.path.isdir(mp):
        sys.exit('%s: no map (%s): find the blocks first (core_map docs/finding-blocks.md)' % (core, mp))
    taps, sinks = lines(os.path.join(mp, 'taps.txt')), lines(os.path.join(mp, 'sinks.txt'))
    free = lines(os.path.join(mp, 'free.txt'))
    alms = ';'.join(lines(os.path.join(mp, 'free_alms.txt')))
    tiles = ';'.join(lines(os.path.join(mp, 'tiles.txt')))
    clk = dict(t.split('=', 1) for t in taps)['CLK50']
    pol = {}
    if os.path.exists(os.path.join(mp, 'polarity.txt')):
        pol = dict(l.split('=', 1) for l in lines(os.path.join(mp, 'polarity.txt')))
    if int(pol.get('ACK_INV', '0')) or int(pol.get('DATA_INV', '0')):
        sys.exit('%s: its registers hold the inverse (%s): fastload.v has no such variant yet' % (core, pol))
    freq = float(pol.get('FREQ', '50'))
    work = os.path.join(a.out, 'work', core + '.fastload')
    os.makedirs(work, exist_ok=True)

    js = os.path.join(work, 'fastload.json')
    gap = int(pol.get('GAP', '0'))   # the least clocks from one word to the next (fastload.v)
    run(['yosys', '-q', '-p', 'read_verilog -sv %s; chparam -set GAP %d top; synth_intel_alm -family cyclonev -noclkbuf '
         '-top top; write_json %s' % (os.path.join(HERE, 'fastload', 'fastload.v'), gap, js)])

    blockf = os.path.join(work, 'block.txt')
    open(blockf, 'w').write('')
    env = dict(os.environ, NPNR_BASE_RBF=a.stock, NPNR_SHARE=clk, NPNR_TAPS=','.join(taps),
               NPNR_SINKS=','.join(sinks), NPNR_FREE=','.join(free), NPNR_FREE_ALMS=alms, NPNR_ONLY_TILES=tiles,
               NPNR_BLOCK_FILE=blockf)
    patched = os.path.join(work, core + '.fastload.rbf')
    # router2 first (the SNES patch); router1 when router2 doesn't settle (a fuller core: NeoGeo)
    want = os.environ.get('ROUTER') or pol.get('ROUTER')
    routers = [(want, 1800)] if want else [('router2', 600), ('router1', 1800)]
    seed = ['--seed', pol['SEED']] if pol.get('SEED') else []      # (a placement that meets timing)
    for router, tmo in routers:
        try:
            r = subprocess.run([NEXTPNR, '--device', '5CSEBA6U23I7', '--freq', '%g' % freq, '--router', router]
                               + seed + ['--json', js, '--rbf', patched], env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, timeout=tmo)
            log, ok = r.stdout, r.returncode == 0
        except subprocess.TimeoutExpired as e:
            log, ok = (e.stdout or b'').decode('utf-8', 'replace') if isinstance(e.stdout, bytes) else (e.stdout or ''), False
        open(os.path.join(work, 'nextpnr.%s.log' % router), 'w').write(log)
        if ok:
            print('%s: routed with %s' % (core, router))
            break
    else:
        sys.exit('%s: nextpnr couldn\'t route it:\n%s' % (core, log[-1500:]))
    fmax = re.findall(r'Max frequency for clock .clk.: ([\d.]+) MHz', log)
    print('%s: placed and routed, %s MHz (needs %g)' % (core, fmax[-1] if fmax else '?', freq))
    if not fmax or float(fmax[-1]) < freq:
        sys.exit('  timing too tight, not making a patch')

    taken = [s.split('=', 1)[1] for s in sinks] + free
    v = run([COREVERIFY, a.stock, patched] + taken, env=dict(os.environ, COREVERIFY_FREE_ALMS=alms),
            log=os.path.join(work, 'coreverify.log'))
    print('  ' + v.strip().splitlines()[-2])
    if v.strip().splitlines()[-1] != 'PASS':
        sys.exit('  coreverify: FAIL')

    out = os.path.join(a.out, core + '.fastload.cspatch')
    p = run([sys.executable, os.path.join(HERE, 'mkpatch.py'), a.stock, patched, out,
             '--name', 'fast file loading (bridge)'])
    print('  ' + p.strip())


if __name__ == '__main__':
    main()
