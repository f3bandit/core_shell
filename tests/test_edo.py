"""MiSTer-devel's repositories through Edo Tensei: the profile build reads the forks, the daily sync keeps them up."""
import importlib.util, io, json, os, sys, tempfile, unittest, urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'tools', name + '.py'))
    m = importlib.util.module_from_spec(spec)
    sys.path.insert(0, ROOT)
    try:
        spec.loader.exec_module(m)
    finally:
        sys.path.remove(ROOT)
    return m


class ProfileSources(unittest.TestCase):
    def setUp(self):
        self.db = load('update_db')

    def test_distribution_through_edo(self):
        self.assertTrue(any('/f3bandit/EdoTensei_Distribution_MiSTer/' in u for u in self.db.SOURCES))
        self.assertFalse(any('/MiSTer-devel/' in u for u in self.db.SOURCES))

    def test_mister_devel_repos_mapped(self):
        self.assertEqual(self.db.edo('MiSTer-devel', 'NES_MiSTer'), ('f3bandit', 'EdoTensei_NES_MiSTer'))
        self.assertEqual(self.db.edo('theypsilon', 'Foo_MiSTer'), ('theypsilon', 'Foo_MiSTer'))   # (not MiSTer-devel's)

    def test_trace_source_tries_the_forks(self):
        tried = []
        with mock.patch.object(self.db, 'clone', side_effect=lambda o, r: tried.append((o, r))):
            url = 'https://raw.githubusercontent.com/MiSTer-devel/NES_MiSTer/%s/releases/NES_20260823.rbf' % ('a' * 40)
            self.assertIsNone(self.db.trace_source('_Console/NES_20260823.rbf', {'url': url, 'md5': 'x'}))
        self.assertEqual(tried, [('f3bandit', 'EdoTensei_NES_MiSTer')])     # (once: the db's repo is the same fork)
        tried.clear()
        with mock.patch.object(self.db, 'clone', side_effect=lambda o, r: tried.append((o, r))):
            url = 'https://raw.githubusercontent.com/MiSTer-devel/Distribution_MiSTer/%s/_Console/SNES.rbf' % ('b' * 40)
            self.db.trace_source('_Console/SNES_20260823.rbf', {'url': url, 'md5': 'x'})
        self.assertEqual(tried, [('f3bandit', 'EdoTensei_SNES_MiSTer')])

    def test_arcade_cores_from_their_forks(self):
        with tempfile.TemporaryDirectory() as d:
            lst = os.path.join(d, 'edo_forks.txt')
            with open(lst, 'w') as f:
                f.write('EdoTensei_NES_MiSTer master\nEdoTensei_Arcade-Defender_MiSTer master\n'
                        'EdoTensei_Arcade-Alpha68k_MiSTer master\nEdoTensei_Arcade-Arkanoid_MISTer master\n'
                        'EdoTensei_Arcade-CV1k main\n')
            repos = self.db.arcade_repos(lst)
        self.assertEqual(repos, {'defender': 'EdoTensei_Arcade-Defender_MiSTer', 'alpha68k': 'EdoTensei_Arcade-Alpha68k_MiSTer',
                                 'arkanoid': 'EdoTensei_Arcade-Arkanoid_MISTer', 'cv1k': 'EdoTensei_Arcade-CV1k'})
        self.assertEqual(self.db.arcade_candidates('Defender_20260714.rbf', repos), [('f3bandit', 'EdoTensei_Arcade-Defender_MiSTer')])
        self.assertEqual(self.db.arcade_candidates('Alpha68kMD_20261125.rbf', repos), [('f3bandit', 'EdoTensei_Arcade-Alpha68k_MiSTer')])
        self.assertEqual(self.db.arcade_candidates('jtcps1_20261101.rbf', repos), [])
        tried = []
        with mock.patch.object(self.db, 'arcade_repos', return_value=repos), \
             mock.patch.object(self.db, 'clone', side_effect=lambda o, r: tried.append((o, r))):
            self.db.trace_source('_Arcade/cores/Defender_20260714.rbf', {'url': None, 'md5': 'x'})
        self.assertEqual(tried, [('f3bandit', 'EdoTensei_Arcade-Defender_MiSTer')])    # (never Defender_MiSTer)


class Sync(unittest.TestCase):
    def setUp(self):
        self.s = load('edo_sync')
        self.d = tempfile.TemporaryDirectory()
        self.list = os.path.join(self.d.name, 'edo_forks.txt')
        with open(self.list, 'w') as f:
            f.write('# comment\nEdoTensei_NES_MiSTer master\n\nEdoTensei_Presets_MiSTer main   # a note\n')
        self.s.ROOT = self.d.name
        self.calls = []

    def tearDown(self):
        self.d.cleanup()

    def answer(self, by_repo):
        def urlopen(req, timeout=None):
            name = req.full_url.split('/repos/f3bandit/')[1].split('/')[0]
            self.calls.append((name, json.loads(req.data)['branch'], req.headers.get('Authorization')))
            a = by_repo[name]
            if isinstance(a, Exception):
                raise a
            r = mock.MagicMock()
            r.__enter__.return_value.read.return_value = json.dumps(a).encode()
            return r
        return mock.patch.object(self.s.urllib.request, 'urlopen', side_effect=urlopen)

    def alert(self):
        p = os.path.join(self.d.name, 'edo_alert.md')
        return open(p).read() if os.path.exists(p) else None

    def test_list(self):
        self.assertEqual(self.s.forks(self.list), [('EdoTensei_NES_MiSTer', 'master'), ('EdoTensei_Presets_MiSTer', 'main')])

    def test_fast_forward_and_up_to_date(self):
        with mock.patch.dict(os.environ, {'EDO_SYNC_TOKEN': 'T'}), mock.patch.object(self.s.time, 'sleep'), \
                self.answer({'EdoTensei_NES_MiSTer': {'merge_type': 'fast-forward', 'message': 'ok'},
                             'EdoTensei_Presets_MiSTer': {'message': 'This branch is not behind the upstream'}}):
            self.assertEqual(self.s.main(['--list', self.list]), 0)
        self.assertEqual([c[:2] for c in self.calls], [('EdoTensei_NES_MiSTer', 'master'), ('EdoTensei_Presets_MiSTer', 'main')])
        self.assertEqual(self.calls[0][2], 'Bearer T')
        self.assertIsNone(self.alert())

    def test_not_a_fast_forward_or_an_error_is_told(self):
        err = urllib.error.HTTPError('u', 409, 'conflict', {}, io.BytesIO(b'{"message":"merge conflict"}'))
        with mock.patch.dict(os.environ, {'EDO_SYNC_TOKEN': 'T'}), mock.patch.object(self.s.time, 'sleep'), \
                self.answer({'EdoTensei_NES_MiSTer': {'merge_type': 'merge'}, 'EdoTensei_Presets_MiSTer': err}):
            self.s.main(['--list', self.list])
        a = self.alert()
        self.assertIn('2 not brought up', a)
        self.assertIn('EdoTensei_NES_MiSTer', a)
        self.assertIn('HTTP 409', a)

    def test_no_token(self):
        with mock.patch.dict(os.environ, {'EDO_SYNC_TOKEN': ''}), self.answer({}):
            self.assertEqual(self.s.main(['--list', self.list]), 0)
        self.assertEqual(self.calls, [])
        self.assertIn('no EDO_SYNC_TOKEN', self.alert())


if __name__ == '__main__':
    unittest.main()
