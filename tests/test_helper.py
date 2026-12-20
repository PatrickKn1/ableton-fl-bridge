# SPDX-License-Identifier: GPL-3.0-or-later
"""The helper draws windows and presses keys, so most of it is tried by hand. This checks its patience with FL Studio, with a
stand-in for the piano roll, and that every name it uses exists."""
import ast, builtins, importlib.machinery, importlib.util, json, os, sys, tempfile, threading, time, unittest
from unittest import mock
sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(ROOT, 'helper'))


class Roll(unittest.TestCase):
    """FL's side is played by a thread: it starts the script some time after it was dropped, if the drop arrived at all."""
    def setUp(s):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); s.addCleanup(t.cleanup); s.d = t.name
        json.dump(dict(data=s.d, fl_data=s.d, script='x', fl='x', live='x', shortcut='Ctrl+Alt+B'), open(os.path.join(s.d, 'config.json'), 'w'))
        loader = importlib.machinery.SourceFileLoader('bridge_helper', os.path.join(ROOT, 'helper', 'bridge_helper.pyw'))
        with mock.patch.dict(os.environ, BRIDGE_HOME=s.d): s.h = importlib.util.module_from_spec(importlib.util.spec_from_loader('bridge_helper', loader)); loader.exec_module(s.h)
        s.delay, s.arrives, s.enabled, s.drops, s.ran, s.busy, s.boxes, s.threads = 0, lambda n: True, True, [], [], 0, 0, []
        s.u = mock.Mock(); s.u.WindowFromPoint.return_value = 0; s.u.IsWindowEnabled.side_effect = lambda h: s.enabled
        for name, value in dict(u=s.u, drop_file=s.drop, open_spot=s.spot, rect=lambda h: (0, 0, 9, 9), responds=lambda h: not s.busy, text_of=lambda *a: '', whole_fl=lambda *a: None).items(): p = mock.patch.object(s.h, name, value); p.start(); s.addCleanup(p.stop)
    def tearDown(s): [t.join() for t in s.threads]
    def spot(s, fl, roll, skip=0): return (skip, skip) if s.enabled else None
    def drop(s, path, x, y):
        s.drops.append((x, y)); s.h.HOW[0] = 'dropped after 7 looks' if s.arrives(len(s.drops)) else 'the press did not land'
        if s.arrives(len(s.drops)): s.busy += 1; t = threading.Thread(target=s.script); s.threads.append(t); t.start()
    def script(s):
        time.sleep(s.delay)
        try: command = json.load(open(os.path.join(s.d, 'fl_command.json')))
        except (OSError, ValueError): command = None
        done = s.ran[-1] if s.ran else None
        if command and command['seq'] != done:
            s.ran.append(command['seq']); s.h.put('fl_state.json', dict(done=command['seq'])); s.h.put('fl_answer.json', dict(ok=True, seq=command['seq'], notes=[]))
        s.busy -= 1
    def test_a_quick_fl_is_asked_once(s): s.assertTrue(s.h.ask_roll(1, 'save')['ok']); s.assertEqual(len(s.drops), 1)
    def test_a_slow_start_is_waited_for_not_repeated(s): s.delay = 2.5; s.assertTrue(s.h.ask_roll(1, 'save')['ok']); s.assertEqual((len(s.drops), len(s.ran)), (1, 1))
    def test_a_press_that_missed_is_tried_again_elsewhere_at_once(s):
        s.arrives = lambda n: n == 3; t = time.time(); s.assertTrue(s.h.ask_roll(1, 'save')['ok']); s.assertEqual(len(set(s.drops)), 3); s.assertLess(time.time() - t, 1.5)
    def test_it_works_again_after_a_failure(s):
        s.arrives = lambda n: False
        with s.assertRaises(s.h.Stop): s.h.ask_roll(1, 'save')
        s.arrives = lambda n: True; s.assertTrue(s.h.ask_roll(1, 'save')['ok'])
    def test_a_window_of_fl_that_blocks_it_is_named(s):
        s.enabled = False
        with s.assertRaisesRegex(s.h.Stop, 'waiting for an answer'): s.h.ask_roll(1, 'save')
        s.assertEqual(s.drops, [])


class Edits(Roll):
    """Nothing the user draws may be forgotten, whatever the helper is doing at that moment."""
    test_a_quick_fl_is_asked_once = test_a_slow_start_is_waited_for_not_repeated = test_a_press_that_missed_is_tried_again_elsewhere_at_once = None
    test_it_works_again_after_a_failure = test_a_window_of_fl_that_blocks_it_is_named = None
    def setUp(s):
        super().setUp(); s.held, s.under, s.started, h = False, 7, [], s.h
        s.u.GetAsyncKeyState.side_effect = lambda v: 0x8000 if v == 1 and s.held else 0
        s.u.WindowFromPoint.side_effect = lambda p: s.under; s.u.GetAncestor.side_effect = lambda x, n: x; s.u.GetForegroundWindow.return_value = 0
        for name, value in dict(roll_window=lambda: 7, catch_keys=lambda on: None, behind=lambda f, *a: s.started.append(f), is_live=lambda e: False).items(): p = mock.patch.object(h, name, value); p.start(); s.addCleanup(p.stop)
        h.ROLL.update(title='Bass', dirty=False, pos=(0, 0), still=0.0, stamp=1, at=0.0)
    def looks(s, start, seconds): [s.h.watch(start + n * .06) for n in range(int(seconds / .06))]
    def during(s, under, turn=0):
        s.addCleanup(s.h.TURN.__setitem__, 0, 0)
        with s.h.WORK:
            s.looks(100, .2); s.held, s.under, s.h.TURN[0] = True, under, turn; s.looks(100.2, .3); s.held = False; s.looks(100.5, .2)
        s.under, s.h.TURN[0] = 7, turn + turn % 2; s.looks(101, 2); return s.h.save_by_itself in s.started
    def test_a_note_moved_while_the_clip_was_still_loading_is_saved(s): s.assertTrue(s.during(7))
    def test_the_press_that_drops_the_script_is_not_taken_for_an_edit(s): s.assertFalse(s.during(99)); s.assertFalse(s.during(7, turn=1))
    def test_a_note_moved_at_rest_is_saved(s): s.held = True; s.looks(100, .3); s.held = False; s.looks(100.3, 2); s.assertIn(s.h.save_by_itself, s.started)
    def test_it_waits_while_note_properties_is_open(s):
        s.held = True; s.looks(100, .3); s.held = False
        with mock.patch.object(s.h, 'dialog_over', lambda h: True): s.looks(100.3, 3); s.assertEqual(s.started, [])
        s.looks(103.4, .2); s.assertIn(s.h.save_by_itself, s.started)
    def test_the_next_clip_can_be_asked_for_while_the_last_one_closes(s):
        opened, closing = threading.Event(), threading.Event(); s.h.finish_roll = closes = lambda: closing.wait(5)
        with mock.patch.object(s.h, 'show_clip', opened.set), mock.patch.object(s.h, 'status', lambda t: None):
            t = threading.Thread(target=s.h.swap, args=(closes,)); t.start(); s.assertTrue(s.h.until(s.h.WORK.locked, 2)); s.assertTrue(s.h.until(lambda: s.h.NOW[0] is closes, 2))
            s.h.press('live', None); closing.set(); t.join(); s.assertTrue(opened.wait(3)); s.assertTrue(s.h.until(lambda: not s.h.WORK.locked(), 2))
    def test_a_save_that_failed_is_still_to_be_done(s):
        s.enabled = False; s.h.ROLL['dirty'] = True
        with s.assertRaises(s.h.Stop): s.h.finish_roll()
        s.assertTrue(s.h.unsaved())


class Loading(Roll):
    """FL is loaded into a playing set only when the user agrees to stop it."""
    test_a_quick_fl_is_asked_once = test_a_slow_start_is_waited_for_not_repeated = test_a_press_that_missed_is_tried_again_elsewhere_at_once = None
    test_it_works_again_after_a_failure = test_a_window_of_fl_that_blocks_it_is_named = None
    def opens(s, answer):
        s.asked, s.said, there = [], [], []
        def live(op, seconds=6, stop=False):
            s.asked.append(stop)
            if not stop: return dict(state='playing')
            if s.asked.count(True) == 1: return dict(state='loading')
            there.append(7); return dict(state='open')
        fakes = dict(ask_live=live, say=lambda text, ask=False: s.said.append((text, ask)) or answer, solo_roll=lambda: there[0] if there else None, fl_main=lambda: 1, ready=lambda *a: True, status=lambda t: None)
        with mock.patch.multiple(s.h, **fakes): s.h.swap(lambda: s.got.append(s.h.open_fl()))
    def test_yes_stops_playback_and_loads(s): s.got = []; s.opens(True); s.assertEqual((s.got, s.asked, len(s.said)), ([7], [False, True, True], 1))
    def test_no_leaves_everything_and_says_nothing_more(s): s.got = []; s.opens(False); s.assertEqual((s.got, s.asked, len(s.said)), ([], [False], 1)); s.assertFalse(s.h.WORK.locked())


class Aiming(unittest.TestCase):
    def drive(s, path, rate, until=1.0):
        """Feeds pointer places at ``rate`` reports a second; returns when it let go and where the pointer was."""
        import ole_drop
        aim = ole_drop.Aim(1000, 900)
        for n in range(int(rate * until)):
            x, y = path(n / rate)
            if aim.settled(x, y, n / rate): return n / rate, (x, y)
        return None, None
    def test_a_fast_mouse_still_on_its_way_is_not_let_go(s):
        there = .05; path = lambda t: (2300 - 1300 * min(t / there, 1), 40 + 860 * min(t / there, 1))
        for rate in (60, 125, 1000, 8000):
            with s.subTest(rate): t, at = s.drive(path, rate); s.assertGreaterEqual(t, there); s.assertLess(t, there + .15); s.assertEqual(at, (1000, 900))
    def test_a_pointer_torn_away_has_to_come_back(s): t, at = s.drive(lambda t: (1000, 900) if t < .03 or t > .2 else (400, 100), 1000); s.assertGreater(t, .23); s.assertEqual(at, (1000, 900))
    def test_a_pointer_that_never_arrives_lets_nothing_go(s): s.assertEqual(s.drive(lambda t: (500, 500), 1000), (None, None))


class Names(unittest.TestCase):
    def test_every_name_it_uses_exists(s):
        for path in ('helper/bridge_helper.pyw', 'helper/ole_drop.py', 'setup/install.py', 'setup/locate.py'):
            nodes = list(ast.walk(ast.parse(open(os.path.join(ROOT, path), encoding='utf-8').read())))
            used = {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
            made = set(dir(builtins)) | {'__file__'} | {n.id for n in nodes if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
            made |= {n.name for n in nodes if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.ExceptHandler)) and n.name}
            made |= {(a.asname or a.name).split('.')[0] for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names} | {n.arg for n in nodes if isinstance(n, ast.arg)}
            with s.subTest(path): s.assertEqual(sorted(used - made), [])


if __name__ == '__main__': unittest.main(warnings='ignore')
