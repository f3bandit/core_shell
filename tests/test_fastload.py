"""Fast file loading (corepatches.py): the patched core for every launch of that exact stock core, only when the Main
that runs it has the fast path; /tmp/fastload.ok names the patched file, and is gone after any other launch."""
import hashlib
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from coreshell import corepatches as cp   # noqa: E402
from coreshell import launcher as ln      # noqa: E402
from coreshell import profile as pf       # noqa: E402
from test_coreshell import SAMPLE         # noqa: E402

PATCHER = '''#!/bin/sh
# stands in for bin/corepatch: PATCH STOCK OUT
printf 'patched' > "$3"
'''


class Fastload(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.paths = ln.Paths(d)
        self.p = pf.build(SAMPLE, 'test', 'Test', '_Console/TEST', source={'rbf': 'TEST_20260101.rbf'})
        os.makedirs(os.path.join(d, '_Console'))
        self.rbf = os.path.join(d, '_Console', 'TEST_20260101.rbf')
        with open(self.rbf, 'wb') as f:
            f.write(b'stock core')
        self.rom = os.path.join(d, 'games', 'TEST', 'Game.sfc')
        os.makedirs(os.path.dirname(self.rom))
        open(self.rom, 'wb').close()
        self.fifo = os.path.join(d, 'fifo')
        # the corepatch tool and a fastload patch for this exact stock core
        exe = os.path.join(d, cp.EXE)
        os.makedirs(os.path.dirname(exe))
        with open(exe, 'w') as f:
            f.write(PATCHER)
        os.chmod(exe, 0o755)
        os.makedirs(os.path.join(d, cp.PATCHES))
        with open(os.path.join(d, cp.PATCHES, 'TEST_20260101.fastload.cspatch'), 'wb') as f:
            f.write(b'CSPATCH1' + hashlib.md5(b'stock core').digest() + hashlib.md5(b'patched').digest())
        os.makedirs(os.path.join(d, 'coreshell', 'settings'), exist_ok=True)
        # Mains: Phosphor's with the fast path, a stock one without
        self.fast = os.path.join(d, 'phosphor', 'bin', 'MiSTer_phosphor')
        os.makedirs(os.path.dirname(self.fast))
        with open(self.fast, 'wb') as f:
            f.write(b'\0Coreshell handoff: status\0/tmp/fastload.ok\0')
        self.stock = os.path.join(d, 'MiSTer')
        with open(self.stock, 'wb') as f:
            f.write(b'\0junk\0')
        self.out = os.path.join(d, 'tmpcores')
        self.ok = os.path.join(d, 'fastload.ok')
        cp._index.clear()
        cp._md5_cache.clear()
        self.patches = [mock.patch.object(cp, 'OUT', self.out), mock.patch.object(cp, 'FASTLOAD_OK', self.ok)]
        for x in self.patches:
            x.start()

    def tearDown(self):
        for x in self.patches:
            x.stop()
        self.tmp.cleanup()

    def launch(self, running):
        return ln.launch(self.paths, self.p, self.rom, system_vals={}, game_vals={}, fifo=self.fifo, running=running)

    def test_main_with_the_fast_path(self):
        p = self.launch(self.fast)
        self.assertTrue(p['fastload'] and p['core_patch'])
        rel = os.path.join(os.path.relpath(self.out, self.tmp.name), 'TEST')
        self.assertIn('<rbf>%s</rbf>' % rel, p['mgl'])
        self.assertEqual(open(self.ok).read().strip(), os.path.realpath(os.path.join(self.out, 'TEST_20260101.rbf')))
        self.assertEqual(open(os.path.join(self.out, 'TEST_20260101.rbf')).read(), 'patched')
        self.assertEqual(open(self.rbf, 'rb').read(), b'stock core')          # (the stock file never changes)

    def test_stock_main_gets_the_stock_core(self):
        self.launch(self.fast)
        p = self.launch(self.stock)
        self.assertFalse(p['fastload'] or p['core_patch'])
        self.assertIn('<rbf>_Console/TEST</rbf>', p['mgl'])
        self.assertFalse(os.path.exists(self.ok))                             # (the last launch's note gone)

    def test_turned_off(self):
        with open(os.path.join(self.tmp.name, cp.SETTINGS), 'w') as f:
            f.write('{"fast_load": false}')
        p = self.launch(self.fast)
        self.assertFalse(p['fastload'])
        self.assertIn('<rbf>_Console/TEST</rbf>', p['mgl'])
        self.assertFalse(os.path.exists(self.ok))

    def test_other_stock_build(self):
        with open(self.rbf, 'wb') as f:
            f.write(b'another build')
        p = self.launch(self.fast)
        self.assertFalse(p['fastload'])
        self.assertIn('<rbf>_Console/TEST</rbf>', p['mgl'])

    def test_patch_fails(self):
        with open(os.path.join(self.tmp.name, cp.EXE), 'w') as f:
            f.write('#!/bin/sh\necho no >&2; exit 1\n')
        p = self.launch(self.fast)
        self.assertFalse(p['fastload'] or p['core_patch'])                   # the stock core, as always
        self.assertFalse(os.path.exists(self.ok))


if __name__ == '__main__':
    unittest.main()
