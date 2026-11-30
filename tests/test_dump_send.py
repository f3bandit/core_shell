"""tools/dump_confstr.py send(): Main starts again with a new FIFO after it loads a core; a command sent meanwhile
must reach the new one, not wait for good on the old one nobody reads."""
import os, sys, tempfile, threading, time, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import dump_confstr as dc  # noqa: E402


class Send(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fifo = os.path.join(self.tmp.name, 'MiSTer_cmd')
        os.mkfifo(self.fifo + '_main')           # the old Main's FIFO: nobody reads it any more
        self.was = dc.FIFO
        dc.FIFO = self.fifo

    def tearDown(self):
        dc.FIFO = self.was
        self.tmp.cleanup()

    def test_send_reaches_mains_new_fifo(self):
        got = []

        def new_main():
            time.sleep(0.6)
            os.unlink(self.fifo + '_main')
            os.mkfifo(self.fifo + '_main')       # the new Main's, put at _main by Coreshell
            fd = os.open(self.fifo + '_main', os.O_RDONLY | os.O_NONBLOCK)
            end = time.time() + 5
            while time.time() < end and not got:
                try:
                    d = os.read(fd, 100)
                    if d:
                        got.append(d)
                except BlockingIOError:
                    pass
                time.sleep(0.05)
            os.close(fd)
        t = threading.Thread(target=new_main)
        t.start()
        start = time.time()
        dc.send('load_core /media/fat/menu.rbf', timeout=5)
        t.join()
        self.assertEqual(got, [b'load_core /media/fat/menu.rbf\n'])
        self.assertLess(time.time() - start, 4)

    def test_send_gives_up_when_no_main_reads(self):
        start = time.time()
        with self.assertRaises(OSError):
            dc.send('load_core x', timeout=1.5)
        self.assertLess(time.time() - start, 5)


if __name__ == '__main__':
    unittest.main()
