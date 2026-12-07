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


class ArcadeFastload(Fastload):
    """An arcade game: its .mra's core patched into ARCADE/cores, an unchanged copy of the .mra in ARCADE."""
    def setUp(self):
        super().setUp()
        d = self.tmp.name
        os.makedirs(os.path.join(d, '_Arcade', 'cores'))
        os.makedirs(os.path.join(d, '_Arcade', '_alternatives', '_Foo'))
        self.core = os.path.join(d, '_Arcade', 'cores', 'TEST_20260101.rbf')
        with open(self.core, 'wb') as f:
            f.write(b'stock core')
        open(os.path.join(d, '_Arcade', 'cores', 'TESTER_20990101.rbf'), 'wb').close()   # another core's prefix
        self.mra = os.path.join(d, '_Arcade', '_alternatives', '_Foo', 'Test Game (World).mra')
        with open(self.mra, 'w') as f:
            f.write('<misterromdescription><name>Test Game</name><setname>testg</setname><rbf>test</rbf>'
                    '<rom index="0" zip="testg.zip"><part name="a.bin"/></rom></misterromdescription>\n')
        self.arcade = os.path.join(d, 'tmp', '_Arcade')
        self.p2 = mock.patch.object(cp, 'ARCADE', self.arcade)
        self.p2.start()

    def tearDown(self):
        self.p2.stop()
        super().tearDown()

    def test_mra_core(self):
        self.assertEqual(cp.mra_core(self.mra), (self.core, 'testg'))
        open(os.path.join(self.tmp.name, '_Arcade', 'cores', 'TEST_20260201.rbf'), 'wb').close()
        self.assertTrue(cp.mra_core(self.mra)[0].endswith('TEST_20260201.rbf'))   # (the last by name, as Main)

    def test_fast_main(self):
        copy = cp.arcade_fastload(self.paths, self.mra, running=self.fast)
        self.assertEqual(copy, os.path.join(self.arcade, 'Test Game (World).mra'))
        self.assertEqual(open(copy).read(), open(self.mra).read())
        patched = os.path.join(self.arcade, 'cores', 'TEST_20260101.rbf')
        self.assertEqual(open(patched).read(), 'patched')
        self.assertEqual(open(self.ok).read().strip(), os.path.realpath(patched))
        self.assertEqual(cp.mra_core(copy)[0], patched)                   # Main finds the patched core from the copy
        self.assertEqual(open(self.core, 'rb').read(), b'stock core')

    def test_rom_folders(self):
        # no games/mame: Main looks for the ROMs in <arcade root>/mame, so the copy's root links to the real one's
        mame = os.path.join(self.tmp.name, '_Arcade', 'mame')
        os.makedirs(mame)
        os.makedirs(os.path.join(self.arcade, 'cores'))
        open(os.path.join(self.arcade, 'cores', 'jtold.rbf'), 'wb').close()          # the last game's core
        copy = cp.arcade_fastload(self.paths, self.mra, running=self.fast)
        self.assertEqual(cp.arcade_root(copy), self.arcade)
        self.assertEqual(os.path.realpath(os.path.join(self.arcade, 'mame')), os.path.realpath(mame))
        self.assertTrue(os.path.islink(os.path.join(self.arcade, '_alternatives')))
        self.assertFalse(os.path.islink(os.path.join(self.arcade, 'cores')))
        self.assertEqual(os.listdir(os.path.join(self.arcade, 'cores')), ['TEST_20260101.rbf'])
        cp.arcade_fastload(self.paths, self.mra, running=self.fast)                 # again: the same, no errors
        self.assertEqual(sorted(os.listdir(self.arcade)), ['Test Game (World).mra', '_alternatives', 'cores', 'mame'])

    def test_stock_main(self):
        cp.arcade_fastload(self.paths, self.mra, running=self.fast)
        self.assertIsNone(cp.arcade_fastload(self.paths, self.mra, running=self.stock))
        self.assertFalse(os.path.exists(self.ok))

    def test_turned_off(self):
        with open(os.path.join(self.tmp.name, cp.SETTINGS), 'w') as f:
            f.write('{"fast_load": false}')
        self.assertIsNone(cp.arcade_fastload(self.paths, self.mra, running=self.fast))

    def test_no_patch_for_that_core(self):
        with open(self.core, 'wb') as f:
            f.write(b'another build')
        self.assertIsNone(cp.arcade_fastload(self.paths, self.mra, running=self.fast))
