"""The frontend stops Coreshell reading updated cores (B on its card): the core being read goes, the menu comes back.
A stop for a game's launch leaves the core to the launch."""
import os, subprocess, sys, tempfile, threading, time, unittest
from coreshell import launcher as ln, server as sv


class Stop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.paths = ln.Paths(self.tmp.name)
        self.fifo = os.path.join(self.tmp.name, 'fifo')
        self.corename = os.path.join(self.tmp.name, 'CORENAME')
        self.cs = sv.Coreshell(self.paths, fifo=self.fifo)
        self.cs.refresher.corename = self.corename

    def tearDown(self):
        p = self.cs.refresher.proc
        if p and p.poll() is None:
            p.kill()
        self.tmp.cleanup()

    def reading(self, core):
        with open(self.corename, 'w') as f:
            f.write(core)
        self.cs.refresher.proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])

    def stop(self):
        return self.cs.handle({'v': sv.API, 'cmd': 'refresh', 'cancel': True})

    def test_menu_back(self):
        self.reading('MTX512')
        self.assertTrue(self.stop()['ok'])
        self.assertEqual(open(self.fifo).read(), 'load_core menu.rbf\n')
        self.assertIsNotNone(self.cs.refresher.proc is None or self.cs.refresher.proc.poll())

    def test_already_in_menu(self):
        self.reading('MENU')
        self.stop()
        self.assertFalse(os.path.exists(self.fifo))          # (nothing sent: the menu is up)

    def test_nothing_running(self):
        with open(self.corename, 'w') as f:
            f.write('MTX512')
        self.stop()
        self.assertFalse(os.path.exists(self.fifo))          # (no dumper stopped: a core the user chose stays)

    def test_launch_waits_for_the_dumpers_menu(self):
        # a game launched the moment the dumper sent Main back to the menu: Main loads the menu first (CORENAME
        # changes a moment later); the launch goes after that, or Main's menu load would take the game's place
        self.reading('NEMESIS')
        def menu_comes_back():
            time.sleep(0.8)
            with open(self.corename, 'w') as f:
                f.write('MENU')
        threading.Thread(target=menu_comes_back).start()
        t = time.time()
        self.assertTrue(self.cs.refresher.cancel())
        took = time.time() - t
        self.assertEqual(open(self.corename).read(), 'MENU')
        self.assertGreaterEqual(took, 0.8 + 2.0 - 0.3)      # (after the change, 2 s quiet)
        self.assertLess(took, 6)

    def test_launch_with_nothing_read_goes_at_once(self):
        with open(self.corename, 'w') as f:
            f.write('MENU')
        t = time.time()
        self.assertFalse(self.cs.refresher.cancel())
        self.assertLess(time.time() - t, 0.2)


if __name__ == '__main__':
    unittest.main()
