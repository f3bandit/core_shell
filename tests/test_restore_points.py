"""bin/restore-points (ported from Phosphor's update-guard): save, list, rollback and undo on a fake SD card.

Run on /dev/shm: restore points refuse a folder on the root file system (not a mounted drive), as on the MiSTer.
Copyright (c) 2026 f3bandit. Licensed under the Apache License 2.0 (LICENSE, NOTICE).
"""
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'bin', 'restore-points')
SHM = '/dev/shm'


def _mounted(path):
    try:
        with open('/proc/mounts') as f:
            return any(l.split()[1] == path for l in f)
    except OSError:
        return False


@unittest.skipUnless(shutil.which('bash') and _mounted(SHM), 'needs bash and /dev/shm')
class RestorePoints(unittest.TestCase):
    def setUp(self):
        self.sd = tempfile.mkdtemp(dir=SHM)
        self.rootfs = tempfile.mkdtemp(dir=SHM)
        os.makedirs(os.path.join(self.sd, 'linux'))
        with open(os.path.join(self.rootfs, 'MiSTer.version'), 'w') as f:
            f.write('260912\n')
        self.put('MiSTer', b'main-1')
        self.put('menu.rbf', b'menu-1')
        self.put('linux/zImage_dtb', b'kernel-1')

    def tearDown(self):
        shutil.rmtree(self.sd, ignore_errors=True)
        shutil.rmtree(self.rootfs, ignore_errors=True)

    def put(self, rel, data):
        with open(os.path.join(self.sd, rel), 'wb') as f:
            f.write(data)

    def get(self, rel):
        with open(os.path.join(self.sd, rel), 'rb') as f:
            return f.read()

    def run_rp(self, *args, update_guard=None):
        env = dict(os.environ, CORESHELL_SD=self.sd, CORESHELL_ROOTFS=self.rootfs,
                   CORESHELL_UPDATE_GUARD=update_guard or os.path.join(self.sd, 'none'))
        return subprocess.run(['bash', SCRIPT] + list(args), env=env, capture_output=True, text=True, timeout=60)

    def test_save_rollback_undo(self):
        r = self.run_rp('save-point', 'before-update-all')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('Saved restore point', r.stdout)
        # an update replaces Main and the menu core
        self.put('MiSTer', b'main-two')
        self.put('menu.rbf', b'menu-two')
        r = self.run_rp('save-point', 'after')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.run_rp('points').stdout.splitlines()), 2)
        # rollback goes to the set before the one installed
        r = self.run_rp('rollback')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.get('MiSTer'), b'main-1')
        self.assertEqual(self.get('menu.rbf'), b'menu-1')
        self.assertEqual(self.get('linux/zImage_dtb'), b'kernel-1')
        undo = [l.split()[-1] for l in r.stdout.splitlines() if l.startswith('To undo:')]
        self.assertTrue(undo and undo[0].endswith('-pre-rollback'), r.stdout)
        r = self.run_rp('rollback', undo[0])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.get('MiSTer'), b'main-two')
        self.assertEqual(self.get('menu.rbf'), b'menu-two')

    def test_damaged_copy_changes_nothing(self):
        self.run_rp('save-point', 'one')
        self.put('MiSTer', b'main-two')
        store = os.path.join(self.sd, 'coreshell', 'restore-points', 'store')
        for n in os.listdir(store):
            if n.endswith('-MiSTer'):
                with open(os.path.join(store, n), 'wb') as f:
                    f.write(b'broken')
        r = self.run_rp('rollback')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('damaged', r.stdout)
        self.assertEqual(self.get('MiSTer'), b'main-two')

    def root(self, rel, data=None, mode=None):
        """a file inside the fake Linux: written when data is given; its contents (or None)"""
        p = os.path.join(self.rootfs, rel.lstrip('/'))
        if data is not None:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, 'wb') as f:
                f.write(data)
            if mode is not None:
                os.chmod(p, mode)
        if not os.path.exists(p):
            return None
        with open(p, 'rb') as f:
            return f.read()

    def mode(self, rel):
        return oct(os.stat(os.path.join(self.rootfs, rel.lstrip('/'))).st_mode & 0o777)

    def test_settings_go_with_the_point(self):
        # your settings: a key with SSH's own permissions, and a hostname
        os.makedirs(os.path.join(self.rootfs, 'root/.ssh'), mode=0o700)
        os.chmod(os.path.join(self.rootfs, 'root/.ssh'), 0o700)
        self.root('/root/.ssh/authorized_keys', b'ssh-ed25519 AAAA mine\n', 0o600)
        self.root('/etc/hostname', b'my-ss1\n', 0o644)
        r = self.run_rp('save-point', 'before-update-all')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        before = r.stdout.split()[-1]
        # an update: a new Main, and the settings back to stock (no key, folder 775, hostname MiSTer); the same Linux
        # (a Linux rollback: the next test)
        self.put('MiSTer', b'main-two')
        os.remove(os.path.join(self.rootfs, 'root/.ssh/authorized_keys'))
        os.chmod(os.path.join(self.rootfs, 'root/.ssh'), 0o775)
        self.root('/etc/hostname', b'MiSTer\n')
        r = self.run_rp('rollback', before)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.get('MiSTer'), b'main-1')
        # no Linux change: the settings went straight back, with their permissions
        self.assertEqual(self.root('/root/.ssh/authorized_keys'), b'ssh-ed25519 AAAA mine\n')
        self.assertEqual(self.mode('/root/.ssh/authorized_keys'), '0o600')
        self.assertEqual(self.mode('/root/.ssh'), '0o700')
        self.assertEqual(self.root('/etc/hostname'), b'my-ss1\n')
        # undo: the pre-rollback point noted the key as absent, so it goes again
        undo = [l.split()[-1] for l in r.stdout.splitlines() if l.startswith('To undo:')][0]
        r = self.run_rp('rollback', undo)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.get('MiSTer'), b'main-two')
        self.assertIsNone(self.root('/root/.ssh/authorized_keys'))
        self.assertEqual(self.root('/etc/hostname'), b'MiSTer\n')

    def test_settings_after_a_linux_rollback_wait_for_boot(self):
        # linux.img kept in the points (so the rollback puts Linux back from the store)
        os.makedirs(os.path.join(self.sd, 'coreshell', 'settings'))
        with open(os.path.join(self.sd, 'coreshell', 'settings', 'restore-points.ini'), 'w') as f:
            f.write('SYSTEM_FILES="MiSTer|menu.rbf|linux/zImage_dtb|linux/linux.img"\n')
        img = os.path.join(self.sd, 'linux', 'linux.img')
        if not shutil.which('mke2fs'):
            self.skipTest('needs mke2fs')
        subprocess.run(['dd', 'if=/dev/zero', 'of=' + img, 'bs=1k', 'count=256'], capture_output=True)
        subprocess.run(['mke2fs', '-q', '-F', img], capture_output=True)
        self.root('/etc/hostname', b'my-ss1\n', 0o644)
        r = self.run_rp('save-point', 'before')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        before = r.stdout.split()[-1]
        # the update: Linux 261203 (another image), hostname back to stock
        subprocess.run(['dd', 'if=/dev/zero', 'of=' + img, 'bs=1k', 'count=300'], capture_output=True)
        subprocess.run(['mke2fs', '-q', '-F', img], capture_output=True)
        with open(os.path.join(self.rootfs, 'MiSTer.version'), 'w') as f:
            f.write('261203\n')
        self.root('/etc/hostname', b'MiSTer\n')
        r = self.run_rp('rollback', before)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('next boot', r.stdout)
        self.assertEqual(self.root('/etc/hostname'), b'MiSTer\n')          # the running Linux left alone
        # the next boot, in the Linux the rollback put back
        with open(os.path.join(self.rootfs, 'MiSTer.version'), 'w') as f:
            f.write('260912\n')
        r = self.run_rp('boot')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.root('/etc/hostname'), b'my-ss1\n')
        self.assertFalse(os.path.exists(os.path.join(self.sd, 'coreshell', 'restore-points', 'settings-at-boot')))

    def test_settings_only_rollback(self):
        self.root('/etc/hosts', b'127.0.0.1 localhost\n', 0o644)
        r = self.run_rp('save-point', 'mine')
        p = r.stdout.split()[-1]
        self.root('/etc/hosts', b'changed\n', 0o600)
        r = self.run_rp('rollback', p)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.root('/etc/hosts'), b'127.0.0.1 localhost\n')
        self.assertEqual(self.mode('/etc/hosts'), '0o644')
        self.assertIn('already match', self.run_rp('rollback', p).stdout)

    def test_update_guard_takes_over(self):
        ug = os.path.join(self.sd, 'ug.sh')
        with open(ug, 'w') as f:
            f.write('#!/bin/sh\necho "update-guard $*"\n')
        os.chmod(ug, 0o755)
        r = self.run_rp('save-point', 'x', update_guard=ug)
        self.assertEqual(r.stdout.strip(), 'update-guard save-point x')
        self.assertFalse(os.path.exists(os.path.join(self.sd, 'coreshell', 'restore-points')))


if __name__ == '__main__':
    unittest.main()
