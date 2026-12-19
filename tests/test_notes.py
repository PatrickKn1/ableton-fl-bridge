# SPDX-License-Identifier: GPL-3.0-or-later
"""Notes there and back: runs the real FL script and the real Ableton note code against stand-ins for both programs."""
import importlib.util, json, os, random, sys, tempfile, types, unittest, warnings
warnings.simplefilter('ignore', ResourceWarning)
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location('bridge_core', os.path.join(ROOT, 'ableton', 'FL_Bridge', 'bridge_core.py'))
core = importlib.util.module_from_spec(spec); spec.loader.exec_module(core)


class Note:
    def __init__(s): s.number = 60; s.time = 0; s.length = 24; s.velocity = .8; s.muted = False; s.slide = False; s.selected = False; s.release = s.pan = s.fcut = s.fres = .5


class FL:
    """FL's piano roll: whole ticks, 128 velocity steps."""
    def __init__(s, ppq=96): s.notes = []; s.PPQ = ppq; s.answer = True; s.shown = []
    # FL 2026, measured: while some notes are selected, a script sees, clears and deletes only those
    seen = None
    def look(s): picked = [n for n in s.notes if n.selected]; s.seen = picked or list(s.notes)
    @property
    def noteCount(s): return len(s.seen if s.seen is not None else s.notes)
    def getNote(s, i): return (s.seen if s.seen is not None else s.notes)[i]
    def clearNotes(s, all=False): gone = s.seen if s.seen is not None else s.notes; s.notes = [n for n in s.notes if not any(n is g for g in gone)]; s.seen = None if s.seen is None else []
    def deleteNote(s, i): n = s.seen.pop(i); s.notes = [x for x in s.notes if x is not n]
    def addNote(s, n): n.time = int(n.time); n.length = int(n.length); n.velocity = int(n.velocity * 128) / 128; s.notes.append(n); s.seen is None or s.seen.append(n)

    def run(s, data, command=None):
        s.seq = getattr(s, 'seq', 6) + 1
        if command: json.dump(dict(command, seq=s.seq), open(os.path.join(data, 'fl_command.json'), 'w'))
        fl = s
        class Dialog:
            def __init__(d, *a): fl.shown.append(a)
            def execute(d): return fl.answer
        m = types.ModuleType('flpianoroll'); m.score = s; m.Note = Note; m.ScriptDialog = Dialog
        m.Utils = types.SimpleNamespace(ShowMessage=lambda t: s.shown.append(t)); sys.modules['flpianoroll'] = m
        src = open(os.path.join(ROOT, 'fl', 'Ableton Bridge.pyscript'), encoding='utf-8').read().replace('@DATA@', data)
        # FL 2026's limits, measured: files only inside the scripts folder, no renaming, no deleting
        def no(*a, **k): raise SystemError('error return without exception set')
        def fl_open(f, *a, **k):
            if not os.path.abspath(f).startswith(os.path.abspath(data)): no()
            return open(f, *a, **k)
        keep = os.replace, os.remove, os.rename; os.replace = os.remove = os.rename = no
        s.look()
        try: exec(compile(src, 'fl', 'exec'), {'open': fl_open})
        finally: s.seen = None; os.replace, os.remove, os.rename = keep
        p = os.path.join(data, 'fl_answer.json')
        if command: a = json.load(open(p)); os.remove(p); assert a['seq'] == s.seq; return s.run(data, dict(command, picked=a['picked'])) if a.get('again') else a


def live(i, pitch, start, dur, vel=100.0, mute=False, **x):
    return dict(dict(id=i, pitch=pitch, start=start, dur=dur, vel=vel, mute=mute, prob=1.0, vdev=0.0, rvel=64.0), **x)


class Trip(unittest.TestCase):
    def setUp(s): s.tmp = tempfile.TemporaryDirectory(); s.data = s.tmp.name; s.fl = FL()
    def tearDown(s): s.tmp.cleanup()
    def there(s, notes, loop=0.0, bar=4.0):
        base = core.base_beat(notes, loop, bar); a = s.fl.run(s.data, dict(op='load', notes=core.to_fl(notes, base))); s.assertTrue(a['ok'], a); return base
    def back(s, notes, base):
        a = s.fl.run(s.data, dict(op='save')); s.assertTrue(a['ok'], a); return core.plan(notes, core.from_fl(a['notes'], base), a['ppq'])

    def test_untouched_clip_is_left_alone(s):
        r = random.Random(4)
        for ppq in (24, 96, 480, 960):
            s.fl = FL(ppq); notes = [live(i, r.randrange(128), r.uniform(0, 32), r.uniform(.05, 4), r.uniform(1, 127), r.random() < .1) for i in range(300)]
            json.dump({}, open(os.path.join(s.data, 'fl_state.json'), 'w')); base = s.there(notes); rem, add, kept = s.back(notes, base)
            s.assertEqual((rem, add, kept), ([], [], 300), ppq)
    def test_stacked_twins(s):
        notes = [live(i, 60, 1.0, .5) for i in range(4)]; rem, add, kept = s.back(notes, s.there(notes)); s.assertEqual((rem, add, kept), ([], [], 4))
    def test_edits(s):
        notes = [live(1, 60, 0, 1, prob=.5, vdev=9.0), live(2, 64, 1, 1, rvel=20.0), live(3, 67, 2, 1), live(4, 72, 3, 1)]; base = s.there(notes)
        s.fl.notes[0].number = 62; s.fl.notes[1].length = 192; del s.fl.notes[2]
        n = Note(); n.number = 48; n.time = 336; n.length = 48; n.velocity = .5; s.fl.notes.append(n)
        rem, add, kept = s.back(notes, base); s.assertEqual(sorted(rem), [1, 2, 3]); s.assertEqual(kept, 1)
        by = {a['pitch']: a for a in add}; s.assertEqual(set(by), {62, 64, 48})
        s.assertEqual((by[62]['prob'], by[62]['vdev']), (.5, 9.0)); s.assertEqual((by[64]['dur'], by[64]['rvel']), (2.0, 20.0))
        s.assertEqual((by[48]['start'], by[48]['dur'], by[48]['vel'], by[48]['prob']), (3.5, .5, 64.0, 1.0))
    def test_clip_that_starts_late_or_early(s):
        for loop, first in ((16.0, 17.5), (8.0, 2.25), (0.0, -1.5)):
            s.fl = FL(); json.dump({}, open(os.path.join(s.data, 'fl_state.json'), 'w'))
            notes = [live(1, 60, first, 1)]; base = s.there(notes, loop); s.assertGreaterEqual(s.fl.notes[0].time, 0); s.assertEqual(s.back(notes, base)[2], 1)
    def test_odd_bars(s): s.assertEqual(core.base_beat([], 10.5, 3.5), 10.5); s.assertEqual(core.base_beat([live(1, 60, 4.0, 1)], 7.0, 3.0), 3.0)
    def test_slides_and_step_notes(s):
        a, b = Note(), Note(); a.slide = True; b.length = 0; s.fl.notes = [a, b]; r = s.fl.run(s.data, dict(op='save'))
        s.assertEqual((len(r['notes']), r['slides']), (1, 1)); s.assertEqual(core.from_fl(r['notes'], 0)[0]['dur'], .25)
    def four(s): s.there([live(i, p, float(i), .5) for i, p in enumerate((60, 64, 67, 72))]); s.fl.notes[1].selected = True
    def test_a_selection_never_hides_notes_from_a_save(s): s.four(); r = s.fl.run(s.data, dict(op='save')); s.assertEqual(len(r['notes']), 4); s.assertEqual([n.selected for n in s.fl.notes], [False, True, False, False])
    def test_a_selection_never_leaves_old_notes_behind(s): s.four(); s.there([live(1, 50, 0, 1), live(2, 64, 1, .5)]); s.assertEqual([(n.number, n.selected) for n in s.fl.notes], [(50, False), (64, False)])
    def test_delete_takes_only_the_selection(s):
        s.four(); r = s.fl.run(s.data, dict(op='delete')); s.assertEqual(sorted(i['p'] for i in r['notes']), [60, 67, 72]); s.assertEqual(len(s.fl.run(s.data, dict(op='delete'))['notes']), 3); s.assertEqual(s.fl.run(s.data, dict(op='delete', all=True))['notes'], [])
    def test_release_velocity_both_ways(s):
        a = live(1, 60, 0, 1, rvel=100.0); b = live(2, 62, 1, 1); base = s.there([a, b]); s.assertAlmostEqual(s.fl.notes[0].release * 128, 100, delta=1)
        s.assertEqual(s.back([a, b], base)[2], 2); s.fl.notes[1].release = .25; r, add, kept = s.back([a, b], base); s.assertEqual((r, kept), ([2], 1)); s.assertAlmostEqual(add[0]['rvel'], 32)
    def test_pan_and_mod_changes_are_found_once(s):
        n = [dict(pitch=60, start=0.0, dur=1.0, n=.5, x=.5, y=.5), dict(pitch=64, start=1.0, dur=.5, n=.9, x=.5, y=.2)]
        out, known = core.lane_changes({}, n); s.assertEqual(out, {'n': [(1.0, .5, .9)], 'y': [(1.0, .5, .2)]}); s.assertEqual(core.lane_changes(known, n)[0], {}); n[1]['n'] = .5; s.assertEqual(core.lane_changes(known, n)[0], {'n': [(1.0, .5, .5)]})
    def test_other_peoples_notes_are_protected(s):
        s.fl.notes = [Note()]; s.fl.answer = False; a = s.fl.run(s.data, dict(op='load', notes=[]))
        s.assertEqual((a['ok'], a['why'], s.fl.noteCount), (False, 'kept', 1)); s.fl.answer = True; s.assertTrue(s.fl.run(s.data, dict(op='load', notes=[]))['ok']); s.assertEqual(s.fl.noteCount, 0)
    def test_second_swap_needs_no_question(s):
        notes = [live(1, 60, 0, 1)]; s.there(notes); s.fl.notes[0].number = 61; s.fl.run(s.data, dict(op='save')); s.fl.shown = []; s.there(notes); s.assertEqual(s.fl.shown, [])
    def test_run_by_hand_changes_nothing(s): s.fl.notes = [Note()]; s.fl.run(s.data); s.assertEqual(s.fl.noteCount, 1); s.assertEqual(s.fl.shown, [])       # a message would block FL unseen while its window is hidden
    def test_old_request_is_not_run_twice(s): s.there([live(1, 60, 0, 1)]); s.fl.notes[0].number = 61; s.fl.shown = []; s.fl.run(s.data); s.assertEqual((s.fl.notes[0].number, s.fl.shown), (61, []))
    def test_refused_load_keeps_protecting(s): s.fl.notes = [Note()]; s.fl.answer = False; [s.assertFalse(s.fl.run(s.data, dict(op='load', notes=[]))['ok']) for _ in range(2)]; s.assertEqual(len(s.fl.shown), 2)
    def test_empty_both_ways(s): s.assertEqual(s.back([], s.there([])), ([], [], 0)); s.assertEqual(core.bars_to_cover([live(1, 60, 4, 4.5)], 0, 4), 12)
    def test_changed_in_ableton_is_noticed(s):
        a = [live(1, 60, 0, 1), live(2, 61, 0, 1)]; s.assertTrue(core.same_notes(a, a[::-1])); s.assertFalse(core.same_notes(a, [a[0], dict(a[1], vel=90)])); s.assertFalse(core.same_notes(a, a[:1]))


if __name__ == '__main__': unittest.main(warnings='ignore')
