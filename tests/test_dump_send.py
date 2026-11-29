"""tools/dump_confstr.py send(): Main starts again with a new FIFO after it loads a core; a command sent meanwhile
must reach the new one, not wait for good on the old one nobody reads."""

import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import dump_confstr as dc  # noqa: E402


def test_send_reaches_mains_new_fifo(tmp_path, monkeypatch):
    fifo = str(tmp_path / 'MiSTer_cmd')
    os.mkfifo(fifo + '_main')                    # the old Main's FIFO: nobody reads it any more
    monkeypatch.setattr(dc, 'FIFO', fifo)
    got = []

    def new_main():
        time.sleep(0.6)
        os.unlink(fifo + '_main')
        os.mkfifo(fifo + '_main')                # the new Main's, put at _main by Coreshell
        fd = os.open(fifo + '_main', os.O_RDONLY | os.O_NONBLOCK)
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
    assert got == [b'load_core /media/fat/menu.rbf\n']
    assert time.time() - start < 4


def test_send_gives_up_when_no_main_reads(tmp_path, monkeypatch):
    fifo = str(tmp_path / 'MiSTer_cmd')
    os.mkfifo(fifo + '_main')
    monkeypatch.setattr(dc, 'FIFO', fifo)
    start = time.time()
    with pytest.raises(OSError):
        dc.send('load_core x', timeout=1.5)
    assert time.time() - start < 5
