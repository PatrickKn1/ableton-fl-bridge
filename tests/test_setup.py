# SPDX-License-Identifier: GPL-3.0-or-later
"""The installer's side: finding both programs, refusing without them, placing the files, and taking them out again."""
import configparser, gzip, json, os, re, shutil, sys, tempfile, unittest
from unittest import mock
sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(ROOT, 'setup'))
import clean_preset, install, locate

PRESET = os.path.join(ROOT, 'preset', 'FL Studio Bridge.adg')
CFG = '<Ableton><ContentLibrary><UserLibrary><LibraryProject Id="0"><ProjectName Value="%s" /><ProjectPath Value="%s" /></LibraryProject></UserLibrary></ContentLibrary></Ableton>'


class Setup(unittest.TestCase):
    def setUp(s):
        t = tempfile.TemporaryDirectory(); s.addCleanup(t.cleanup); s.d = t.name
        s.home = os.path.join(s.d, 'home'); s.library = os.path.join(s.d, 'Müsik & more', 'User Library'); s.scripts = os.path.join(s.d, 'fl scripts')
        os.makedirs(s.library); s.live = ('live.exe', (12, 4, 17)); s.fl = ('fl.exe', (26, 2, 2)); s.plugin = 'vst'
        for target, value in (('find_live', lambda: s.live), ('find_fl', lambda: s.fl), ('fl_plugin', lambda: s.plugin), ('user_library', lambda: s.library), ('fl_scripts', lambda: s.scripts)):
            p = mock.patch.object(locate, target, value); p.start(); s.addCleanup(p.stop)
        for name, value in (('HOME', s.home), ('CONFIG', os.path.join(s.home, 'config.json'))): p = mock.patch.object(install, name, value); p.start(); s.addCleanup(p.stop)
    def test_both_programs_there(s): r = locate.check(); s.assertEqual((r['stop'], r['warn'], r['live_version'], r['fl_version']), ([], [], '12.4.17', '26.2.2'))
    def test_refuses_without_ableton(s): s.live = (None, ()); r = locate.check()['stop']; s.assertEqual(len(r), 1); s.assertIn('Ableton Live was not found', r[0])
    def test_refuses_without_fl_studio(s): s.fl = (None, ()); r = locate.check()['stop']; s.assertEqual(len(r), 1); s.assertIn('FL Studio was not found', r[0])
    def test_names_both_when_both_are_missing(s): s.live = s.fl = (None, ()); s.assertEqual(len(locate.check()['stop']), 2)
    def test_refuses_versions_that_are_too_old(s):
        s.live = ('x', (12, 4, 2)); s.assertIn('12.4.2 is too old', locate.check()['stop'][0]); s.live = ('x', (12, 4, 3)); s.assertEqual(locate.check()['stop'], []); s.fl = ('x', (21, 1, 1)); s.assertIn('21.1.1 is too old', locate.check()['stop'][0]); s.fl = ('x', (21, 2)); s.assertEqual(locate.check()['stop'], [])
    def test_an_unreadable_version_is_not_let_through(s): s.live = ('x', ()); s.assertIn('unknown version', locate.check()['stop'][0])
    def test_warns_but_goes_on(s): s.fl = ('x', (24, 2)); s.assertEqual((len(locate.check()['warn']), locate.check()['stop']), (1, [])); s.plugin = None; s.assertEqual(len(locate.check()['warn']), 2)
    def test_result_file_keeps_every_letter(s):
        s.plugin = 'C:\\Prógram | Files'; s.live = (None, ()); p = os.path.join(s.d, 'r.ini'); locate.main(p); c = configparser.ConfigParser(interpolation=None); c.read(p, encoding='utf-16'); s.assertEqual((c['found']['plugin'], c['found']['done']), (s.plugin, '1')); s.assertIn('not found', c['found']['stop'])
    def test_nothing_is_written_when_a_program_is_missing(s):
        s.fl = (None, ()); report = os.path.join(s.d, 'report.txt'); s.assertEqual(install.main(['--report', report]), 1); s.assertIn('FL Studio was not found', open(report, encoding='utf-8-sig').read()); s.assertEqual((os.path.exists(s.home), os.listdir(s.library), os.path.exists(s.scripts)), (False, [], False))
    def test_in_and_out_again(s):
        s.assertEqual(install.main([]), 0); c = json.load(open(install.CONFIG, encoding='utf-8')); p = json.load(open(os.path.join(s.library, 'Remote Scripts', 'FL_Bridge', 'paths.json'), encoding='utf-8'))
        s.assertEqual((c['live'], c['fl'], c['auto'], p['data']), ('live.exe', 'fl.exe', False, s.home)); s.assertTrue(os.path.exists(p['helper'])); script = open(c['script'], encoding='utf-8').read(); s.assertNotIn('@DATA@', script); s.assertIn(c['fl_data'], script)
        os.makedirs(os.path.join(s.home, 'backups')); open(os.path.join(s.home, 'backups', 'a.json'), 'w').close(); mine = os.path.join(s.library, 'Remote Scripts', 'Mine'); os.makedirs(mine)
        s.assertEqual(install.main(['--remove']), 0); left = [f for _, _, fs in os.walk(s.d) for f in fs]; s.assertEqual(left, ['a.json']); s.assertTrue(os.path.isdir(mine))
    def test_no_empty_folder_stays_behind(s): install.main([]); install.main(['--remove']); s.assertFalse(os.path.exists(s.home)); s.assertEqual(install.main(['--remove']), 0)
    def test_an_update_keeps_your_settings(s):
        install.main([]); c = json.load(open(install.CONFIG)); c.update(shortcut='Ctrl+Shift+E', auto=True, roll=[1, 2, 3, 4]); json.dump(c, open(install.CONFIG, 'w')); s.live = ('new.exe', (12, 5)); install.main([]); n = json.load(open(install.CONFIG)); s.assertEqual((n['shortcut'], n['auto'], n['roll'], n['live']), ('Ctrl+Shift+E', True, [1, 2, 3, 4], 'new.exe'))
    def test_a_preset_you_changed_is_left_alone(s):
        install.main([]); p = install.places()['preset']; open(p, 'ab').write(b'mine'); install.main([]); s.assertTrue(open(p, 'rb').read().endswith(b'mine')); install.main(['--remove']); s.assertTrue(os.path.exists(p))


class Places(unittest.TestCase):
    def test_the_newest_ableton_decides_the_user_library(s):
        with tempfile.TemporaryDirectory() as d:
            for version, name in (('12.4.9', 'Old'), ('12.4.17', 'Ben &amp; Jo')):
                real = os.path.join(d, name.replace('&amp;', '&'), 'User Library'); os.makedirs(real); prefs = os.path.join(d, 'Ableton', 'Live ' + version, 'Preferences'); os.makedirs(prefs); open(os.path.join(prefs, 'Library.cfg'), 'w').write(CFG % ('User Library', os.path.join(d, name).replace('\\', '/')))
            with mock.patch.dict(os.environ, APPDATA=d): s.assertEqual(locate.user_library(), os.path.join(d, 'Ben & Jo', 'User Library'))
    def test_without_ableton_settings_it_is_in_documents(s):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, APPDATA=d), mock.patch.object(locate, 'documents', lambda: 'D:\\Docs'): s.assertEqual(locate.user_library(), 'D:\\Docs\\Ableton\\User Library')
    def test_versions_are_compared_as_numbers(s): s.assertGreater(locate.numbers('12.4.17'), locate.numbers('12.4.9')); s.assertEqual(locate.numbers('26.2.2.5885 (x)'), (26, 2, 2, 5885))
    def test_version_of_a_real_program(s): s.assertGreater(locate.file_version(os.path.join(os.environ['SystemRoot'], 'System32', 'notepad.exe')), (6,)); s.assertEqual(locate.file_version('nothing.exe'), ())


class Published(unittest.TestCase):
    def test_the_preset_holds_nobody_s_details(s):
        xml = gzip.open(PRESET).read().decode('utf-8'); s.assertEqual(re.findall(r'Value="[^"]*(?:[A-Za-z]:[\\/]|Users)[^"]*"', xml), [])
        project = clean_preset.buffer_of(xml)[1]; start, length = clean_preset.licence(project); name = project[start:start + length].decode('utf-16le').rstrip('\0'); s.assertEqual({chr(ord(c) - 26 + i) for i, c in enumerate(name)}, {'0'})
    def test_cleaning_changes_only_the_name_and_the_paths(s):
        body = 'FL Studio 26.2.2.5885\0'.encode('utf-16le') + b'\x25\x01\xc8\x08' + 'abc\0'.encode('utf-16le') + b'rest'; xml = '<a><Path Value="C:/Users/me/x.adg" /><Name Value="keep" /><Buffer>%s</Buffer></a>' % body.hex(); out = clean_preset.clean(xml)
        s.assertIn('<Path Value="" />', out); s.assertIn('"keep"', out); got = clean_preset.buffer_of(out)[1]; s.assertEqual((len(got), got[-4:]), (len(body), b'rest')); s.assertNotIn('abc'.encode('utf-16le'), got)
    def test_an_unknown_layout_is_not_called_clean(s):
        with s.assertRaises(SystemExit): clean_preset.clean('<a><Buffer>0011</Buffer></a>')


if __name__ == '__main__': unittest.main(warnings='ignore')
