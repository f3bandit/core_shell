"""osdmask.py: which options MiSTer's menu shows, hides or greys out, as Main's menu_conf_state weighs the
H/h/D/d flags by the core's menu mask."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from coreshell import confstr, osdmask, profile as pf  # noqa: E402

# NeoGeo's own lines (dumped Nov 13 2026): bit 3 is "debug menu off", bit 2 "not MVS"
NEOGEO = ('NEOGEO;;'
          'H3O[44],FM,On,Off;'
          'H3O[45],ADPCMA,On,Off;'
          'O[2:1],System Type,Console(AES),Arcade(MVS),CD,CDZ;'
          'H2O[12],Memory Card,On,Off;'
          'h2O[13],MVS only,No,Yes;'
          'D0O[14],Greyed while bit 0,A,B;'
          'H1P1,Debug;'
          'P1O[20],In the hidden page,X,Y;'
          'P2,Video;'
          'P2O[21],In a shown page,X,Y;'
          'V,v123')


def test_flag_bits_are_main_letters():
    assert osdmask.flag_bit('H3') == 3
    assert osdmask.flag_bit('hC') == 12
    assert osdmask.flag_bit('DF') == 15


def test_state_weighs_like_main():
    m = {3: 1, 2: 0, 0: 1}
    assert osdmask.state(['H3'], m) == 'h'
    assert osdmask.state(['h3'], m) == '.'
    assert osdmask.state(['H2'], m) == '.'
    assert osdmask.state(['h2'], m) == 'h'
    assert osdmask.state(['D0'], m) == 'd'
    assert osdmask.state(['d0'], m) == '.'
    assert osdmask.state(['H2', 'D0'], m) == 'd'
    assert osdmask.state(['H3', 'D0'], m) == 'h'           # hidden first, as Main
    assert osdmask.state(['H9'], m) == '.'                  # a bit not known weighs nothing
    assert osdmask.state([], m) == '.'


def test_line_flags_leave_dip_alone():
    assert osdmask.line_flags('H3O[44],FM,On,Off') == ['H3']
    assert osdmask.line_flags('h2D0O[13],X,A,B') == ['h2', 'D0']
    assert osdmask.line_flags('DIP') == []
    assert osdmask.line_flags('H1DIP') == ['H1']


def test_mask_read_back_from_states():
    lines = NEOGEO.split(';')
    # as Main would say them with bits 3=1 (no debug), 2=0 (AES), 1=1, 0=1
    m = {3: 1, 2: 0, 1: 1, 0: 1}
    states = ''.join('.' if n < 2 else osdmask.state(osdmask.line_flags(x), m) for n, x in enumerate(lines))
    got = osdmask.mask_from_states(lines, states)
    assert got == m


def test_mask_bit_two_lines_disagree_on_is_left_out():
    lines = ['X', '', 'H4O[1],A,0,1', 'h4O[2],B,0,1']
    assert 4 not in osdmask.mask_from_states(lines, '..hh')      # (can't both be hidden)
    assert osdmask.mask_from_states(lines, '...h') == {4: 0}


def test_page_header_flags_hide_its_lines():
    prof = pf.build(NEOGEO, 'neogeo', 'Neo Geo', '_Console/NeoGeo')
    flags = {o['name']: o['core_flags'] for o in prof['menu']}
    assert flags['In the hidden page'] == ['H1']
    assert flags['In a shown page'] == []
    names = [o['name'] for o in pf.visible_menu(prof, {1: 1, 2: 0, 3: 1, 0: 1})]
    assert 'In the hidden page' not in names and 'In a shown page' in names


def test_visible_menu_matches_mister():
    prof = pf.build(NEOGEO, 'neogeo', 'Neo Geo', '_Console/NeoGeo')
    aes = [o['name'] for o in pf.visible_menu(prof, {3: 1, 2: 1, 1: 0, 0: 0})]
    assert 'FM' not in aes and 'ADPCMA' not in aes            # debug lines: hidden as in MiSTer's menu
    assert 'Memory Card' not in aes and 'MVS only' in aes
    assert 'Greyed while bit 0' in aes                         # (shown; the frontend greys it while D0 holds)
    everything = [o['name'] for o in pf.visible_menu(prof)]   # no mask known: all shown, as before
    assert 'FM' in everything and 'Memory Card' in everything


def test_known_mask_last_seen_then_profile():
    class P(object):
        pass
    with tempfile.TemporaryDirectory() as d:
        paths = P()
        paths.home = d
        prof = {'core_name': 'NEOGEO', 'osd_mask': {'3': 1}}
        assert osdmask.known(paths, 'neogeo', prof) == {3: 1}
        osdmask.remember(paths, 'neogeo', {3: 0, 2: 1})
        assert osdmask.known(paths, 'neogeo', prof) == {3: 0, 2: 1}
        with open(os.path.join(d, 'osd_masks.json')) as f:
            assert json.load(f)['neogeo']['mask'] == {'2': 1, '3': 0}
        assert osdmask.known(paths, 'other', {}) == {}


def test_running_mask_only_for_this_core():
    lines = NEOGEO.split(';')
    states = ''.join('.' if n < 2 else osdmask.state(osdmask.line_flags(x), {3: 1}) for n, x in enumerate(lines))
    a = {'ok': True, 'core': 'NEOGEO', 'lines': lines, 'state': states}
    assert osdmask.running_mask({'core_name': 'NEOGEO'}, a)[3] == 1
    assert osdmask.running_mask({'core_name': 'SNES'}, a) is None


def test_confstr_keeps_page_flags():
    core = confstr.parse(NEOGEO)
    assert core['page_flags'] == {1: ['H1']}
