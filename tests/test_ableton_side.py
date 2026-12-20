# SPDX-License-Identifier: GPL-3.0-or-later
"""The control surface against a stand-in for Live: picking a clip, writing it back, refusing when it should."""
import importlib.util, json, os, sys, tempfile, time, types, unittest, warnings
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PKG = os.path.join(ROOT, 'ableton', 'FL_Bridge')
NS = types.SimpleNamespace


class Spec:
    def __init__(s, **k): s.__dict__.update(k)


class Clip:
    is_midi_clip = True; is_recording = False; signature_numerator = 4; signature_denominator = 4; name = 'Bass: take/1'
    def __init__(s, length=16.0): s.loop_start = 0.0; s.loop_end = length; s.end_marker = length; s.n = {}; s.next = 1
    def add_new_notes(s, specs):
        for x in specs: s.n[s.next] = Spec(note_id=s.next, **x.__dict__); s.next += 1
    def remove_notes_by_id(s, ids):
        for i in ids: del s.n[i]
    def get_all_notes_extended(s): return list(s.n.values())
    heard = None; arrangement = False; is_playing = False
    def fire(s): s.is_playing = True; s.canonical_parent.canonical_parent.song.is_playing = True
    def automation_envelope(s, p): return s.__dict__.setdefault('env', {}).get(p)
    def create_automation_envelope(s, p):
        if s.arrangement: return None
        s.__dict__.setdefault('env', {})[p] = Envelope((p.min + p.max) / 2); return s.env[p]
    def add_notes_listener(s, f): s.heard = f
    def remove_notes_listener(s, f): s.heard = None
    def notes_has_listener(s, f): return s.heard is not None


class Slot:
    def __init__(s, clip=None, midi=True, track=None): s._c = None; s.clip = clip; s.canonical_parent = track or Track(midi, [s])
    clip = property(lambda s: s._c)
    @clip.setter
    def clip(s, c):
        s._c = c
        if c is not None: c.canonical_parent = s
    has_clip = property(lambda s: s.clip is not None)
    def create_clip(s, n): s.clip = Clip(n)


class Param:
    def __init__(s, name, lo, hi): s.name = name; s.min = lo; s.max = hi


class Envelope:
    def __init__(s, rest): s.steps = []; s.rest = rest
    def insert_step(s, start, length, value): s.steps.append((start, length, value))
    def value_at_time(s, t): return next((v for a, l, v in reversed(s.steps) if a <= t < a + l), s.rest)


class Route:
    def __init__(s, name, to=None): s.display_name = name; s.attached_object = to


class Track:
    is_foldable = False; current_monitoring_state = 1; song = None; can_be_armed = True; arm = False
    ins = Route('All Ins'); none = Route('No Input'); input_routing_type = ins; every = Route('All Channels'); input_routing_channel = every
    available_input_routing_types = property(lambda s: [Track.ins, Track.none, Route('Keys')] + [Route(t.name or 'x', t) for t in (s.song.tracks if s.song else []) if t is not s])
    @property
    def available_input_routing_channels(s):
        to = s.input_routing_type.attached_object
        return [Route('Pre FX'), Route('Post FX')] + [Route('FL Studio Bridge | FL Studio VSTi | ' + x) for d in to.devices for x in ('Pre FX', 'Post FX', 'FL Studio VSTi')] if to else [Track.every, Route('Ch. 10')]
    def __init__(s, midi=True, slots=None): s.mixer_device = NS(panning=Param('Track Panning', -1.0, 1.0)); s.has_midi_input = midi; s.name = ''; s.devices = []; s.clip_slots = slots if slots is not None else [Slot(track=s) for _ in range(2)]


class Song:
    is_playing = False; file_path = 'C:/a.als'; signature_numerator = signature_denominator = 4
    def __init__(s, slot, steps): s.tracks = [slot.canonical_parent]; s.view = NS(highlighted_clip_slot=slot, detail_clip=None, selected_track=s.tracks[0]); s.begin_undo_step = lambda: steps.append('b'); s.end_undo_step = lambda: steps.append('e')
    def create_midi_track(s, i): s.tracks.append(Track()); s.view.selected_track = s.tracks[-1]
    def create_scene(s, i):
        for t in s.tracks: t.clip_slots.append(Slot(track=t))


class Item:
    def __init__(s, name, *children): s.name = name; s.children = children; s.is_folder = bool(children); s.is_loadable = not children


class Surface:
    def __init__(s, c): s.shown = []
    def song(s): return s.S
    def application(s): return NS(view=NS(is_view_visible=lambda n: s.session if n == 'Session' else s.clip_view, hide_view=lambda n: setattr(s, 'clip_view', False)), browser=NS(plugins=s.plugins, user_library=s.mine, load_item=s.loaded.append))
    def show_message(s, t): s.shown.append(t)
    def log_message(s, t): s.shown.append('LOG ' + t)
    def update_display(s): pass
    def disconnect(s): pass


live = types.ModuleType('Live'); live.Clip = NS(MidiNoteSpecification=Spec); fw = types.ModuleType('_Framework'); cs = types.ModuleType('_Framework.ControlSurface'); cs.ControlSurface = Surface
sys.modules.update({'Live': live, '_Framework': fw, '_Framework.ControlSurface': cs})


class Side(unittest.TestCase):
    def setUp(s):
        s.tmp = tempfile.TemporaryDirectory(); s.d = s.tmp.name; spec = importlib.util.spec_from_file_location('FL_Bridge', os.path.join(PKG, '__init__.py'), submodule_search_locations=[PKG])
        s.m = importlib.util.module_from_spec(spec); sys.modules['FL_Bridge'] = s.m; spec.loader.exec_module(s.m); s.m.HERE = s.d
        json.dump(dict(data=s.d, pythonw='x', helper='y'), open(os.path.join(s.d, 'paths.json'), 'w')); s.m.FLBridge._start_helper = lambda x: None
        s.b = s.m.create_instance(None); s.steps = []; s.slot = Slot(Clip()); s.b.session = True
        s.b.S = Song(s.slot, s.steps); s.b.plugins = Item('root', Item('VST2', Item('FL Studio VSTi (Multi)'), Item('FL Studio VSTi')), Item('Serum')); s.b.mine = Item('User Library'); s.b.loaded = []; s.b.clip_view = False
    def tearDown(s): s.tmp.cleanup()
    def ask(s, op, at=None, **k):
        json.dump(dict(op=op, seq=5, at=time.time() if at is None else at, **k), open(os.path.join(s.d, 'live_request.json'), 'w')); s.b.update_display(); p = os.path.join(s.d, 'live_response.json')
        if not os.path.exists(p): return None
        r = json.load(open(p)); os.remove(p); return r
    def fill(s, *n): s.slot.clip.add_new_notes([Spec(pitch=p, start_time=t, duration=1.0, velocity=100.0, mute=False, probability=.4, velocity_deviation=3.0, release_velocity=64.0) for p, t in n])
    def test_there_and_back(s):
        s.fill((60, 0.0), (64, 1.0)); r = s.ask('export'); s.assertTrue(r['ok'], r); s.assertEqual(len(r['notes']), 2); r['notes'][0]['p'] = 72; r['notes'].append(dict(p=40, t=3.0, l=.5, v=.5, m=False))
        x = s.ask('import', notes=r['notes'], ppq=96); s.assertTrue(x['ok'], x); s.assertEqual(sorted((n.pitch, n.probability) for n in s.slot.clip.n.values()), [(40, 1.0), (64, .4), (72, .4)]); s.assertIn(2, s.slot.clip.n); s.assertEqual(s.steps, ['b', 'e'])
        s.assertEqual(len(os.listdir(os.path.join(s.d, 'backups'))), 1); s.assertTrue(s.ask('import', notes=r['notes'], ppq=96)['ok'])
    def test_changed_in_both_places(s):
        s.fill((60, 0.0)); r = s.ask('export'); s.fill((61, 2.0)); x = s.ask('import', notes=r['notes'], ppq=96); s.assertEqual(x['why'], 'changed'); s.assertEqual(len(s.slot.clip.n), 2); s.assertTrue(s.ask('import', notes=r['notes'], ppq=96, force=True)['ok']); s.assertEqual(len(s.slot.clip.n), 1)
    def test_empty_slot_gets_a_clip_that_grows(s):
        s.slot.clip = None; s.assertTrue(s.ask('export')['ok']); s.assertEqual(s.slot.clip.loop_end, 16.0); s.ask('import', notes=[dict(p=60, t=17.0, l=1.0, v=.8, m=False)], ppq=96); s.assertEqual((s.slot.clip.loop_end, s.slot.clip.end_marker), (20.0, 20.0))
    def test_notes_past_the_end_are_mentioned(s): s.fill((60, 0.0)); r = s.ask('export'); x = s.ask('import', notes=r['notes'] + [dict(p=60, t=20.0, l=1.0, v=.8, m=False)], ppq=96); s.assertIn('past the end', x['text']); s.assertEqual(s.slot.clip.loop_end, 16.0)
    def test_refusals(s):
        s.assertEqual(s.ask('import', notes=[], ppq=96)['why'], 'none')
        s.slot.clip.is_midi_clip = False; s.assertEqual(s.ask('export')['why'], 'pick'); s.slot.clip.is_midi_clip = True; s.slot.clip.is_recording = True; s.assertEqual(s.ask('export')['why'], 'recording')
        s.b.S.view.highlighted_clip_slot = Slot(None, midi=False); s.assertEqual(s.ask('export')['why'], 'pick'); s.assertIsNone(s.ask('export', at=1))
    def test_arrangement_uses_the_open_clip(s): s.b.session = False; c = Clip(); c.canonical_parent = s.b.S.tracks[0]; s.b.S.view.detail_clip = c; s.assertTrue(s.ask('export')['ok']); s.assertIs(s.b._sent['clip'], c)

    ONE = [dict(p=60, t=17.0, l=1.0, v=.8, m=False)]
    def test_notes_started_in_fl_get_a_new_clip(s):
        x = s.ask('import', notes=s.ONE, ppq=96); s.assertTrue(x['ok'], x); s.assertEqual(len(s.slot.clip.n), 0)       # the selected clip is not overwritten
        new = s.b._sent['clip']; s.assertEqual((new.name, new.loop_end, len(new.n)), ('From FL Studio', 20.0, 1)); s.assertIn('New clip', x['text'])
        x = s.ask('import', notes=s.ONE, ppq=96); s.assertIs(s.b._sent['clip'], new); s.assertIn('1 unchanged', x['text'])       # a second press goes to the same clip
    def test_new_clip_goes_into_the_selected_empty_slot(s): s.slot.clip = None; s.ask('import', notes=s.ONE, ppq=96); s.assertEqual(s.slot.clip.name, 'From FL Studio')
    def test_new_clip_makes_a_track_when_there_is_none(s): s.b.S.view.highlighted_clip_slot = Slot(None, midi=False); s.b.S.tracks = [Track(False)]; s.b.S.view.selected_track = s.b.S.tracks[0]; s.ask('import', notes=s.ONE, ppq=96); s.assertEqual(len(s.b.S.tracks), 2); s.assertEqual(s.b.S.tracks[1].clip_slots[0].clip.name, 'From FL Studio')
    def test_finds_the_clip_again_after_a_restart(s):
        s.fill((60, 0.0)); r = s.ask('export'); s.b._sent = None; r['notes'][0]['p'] = 62; x = s.ask('import', notes=r['notes'], ppq=96); s.assertTrue(x['ok'], x); s.assertEqual([n.pitch for n in s.slot.clip.n.values()], [62])
    def test_a_different_set_is_left_alone(s):
        s.fill((60, 0.0)); r = s.ask('export'); s.b._sent = None; s.b.S.file_path = 'C:/b.als'; s.ask('import', notes=r['notes'], ppq=96); s.assertEqual(len(s.slot.clip.n), 1); s.assertIsNot(s.b._sent['clip'], s.slot.clip)
    def test_clip_deleted_meanwhile(s): s.fill((60, 0.0)); r = s.ask('export'); s.slot.clip = None; s.b._sent['clip'] = None; x = s.ask('import', notes=r['notes'], ppq=96); s.assertTrue(x['ok'], x); s.assertEqual(s.slot.clip.name, 'From FL Studio')
    def test_fl_plugin_is_added_once_then_opened(s):
        s.assertEqual(s.ask('fl_open')['state'], 'loading'); s.assertEqual([i.name for i in s.b.loaded], ['FL Studio VSTi']); s.assertEqual(s.ask('fl_open')['state'], 'loading'); s.assertEqual(len(s.b.loaded), 1)
        d = NS(class_name='PluginDevice', name='FL Studio VSTi', is_editor_open=False, parameters=[]); s.b.S.tracks[-1].devices.append(d); s.assertEqual(s.ask('fl_open')['state'], 'open'); s.assertTrue(d.is_editor_open); s.assertIs(s.b.S.view.selected_track, s.b.S.tracks[0]); s.ask('fl_close'); s.assertFalse(d.is_editor_open)
    def test_fl_is_not_loaded_while_ableton_plays(s):
        S = s.b.S; S.stop_playing = lambda: setattr(S, 'is_playing', False); S.is_playing = True; n = len(S.tracks)
        s.assertEqual(s.ask('fl_open')['state'], 'playing'); s.assertEqual((S.is_playing, len(S.tracks), s.b.loaded), (True, n, []))
        s.assertEqual(s.ask('fl_open', stop=True)['state'], 'loading'); s.assertEqual((S.is_playing, len(S.tracks), s.b.loaded), (False, n, []))
        s.assertEqual(s.ask('fl_open', stop=True)['state'], 'loading'); s.assertEqual([i.name for i in s.b.loaded], ['FL Studio VSTi'])
    def test_fl_that_is_there_opens_while_ableton_plays(s): s.with_fl(); s.b.S.is_playing = True; s.assertEqual(s.ask('fl_open')['state'], 'open'); s.assertTrue(s.b.S.is_playing)
    def test_without_the_plugin_playback_is_left_alone(s): s.b.plugins = Item('root', Item('Serum')); s.b.S.is_playing = True; s.assertEqual(s.ask('fl_open')['state'], 'none'); s.assertTrue(s.b.S.is_playing)
    def test_fl_plugin_inside_a_rack_is_found(s): d = NS(class_name='PluginDevice', name='Mine', class_display_name='FL Studio VSTi', is_editor_open=False, parameters=[]); s.b.S.tracks[0].devices.append(NS(class_name='InstrumentGroupDevice', name='Rack', can_have_chains=True, parameters=[], chains=[NS(devices=[d])])); s.assertEqual(s.ask('fl_open')['state'], 'open')
    def test_without_the_plugin(s): s.b.plugins = Item('root', Item('Serum')); s.assertEqual(s.ask('fl_open')['state'], 'none'); s.assertEqual(len(s.b.S.tracks), 1)

    def with_fl(s, name='FL Studio Bridge'):
        t = Track(); t.name = 'FL Studio'; d = NS(class_name='PluginDevice', name='FL Studio VSTi', class_display_name='FL Studio VSTi', is_editor_open=False, parameters=[]); t.devices.append(NS(class_name='InstrumentGroupDevice', name=name, can_have_chains=True, parameters=[], chains=[NS(devices=[d])])); s.b.S.tracks.append(t); s.b.S.tracks[0].song = s.b.S; return s.b.S.tracks[0]
    def test_the_track_plays_fl_while_editing(s):
        t = s.with_fl(); s.fill((60, 0.0)); r = s.ask('export'); s.assertTrue(s.ask('listen')['listening']); s.assertEqual((t.input_routing_type.display_name, t.input_routing_channel.display_name, t.current_monitoring_state), ('FL Studio', 'FL Studio Bridge | FL Studio VSTi | FL Studio VSTi', 0))
        s.assertTrue(s.ask('listen')['listening']); s.ask('import', notes=r['notes'], ppq=96); s.assertEqual((t.input_routing_type.display_name, t.input_routing_channel.display_name, t.current_monitoring_state), ('All Ins', 'All Channels', 1)); s.assertFalse(os.path.exists(os.path.join(s.d, 'listening.json')))
    def test_closing_fl_puts_the_track_back(s): t = s.with_fl(); s.ask('export'); s.ask('listen'); s.ask('unlisten'); s.assertEqual((t.input_routing_type.display_name, t.current_monitoring_state), ('All Ins', 1))
    def test_no_listening_without_the_bridge_preset(s): t = s.with_fl('My rack'); s.ask('export'); s.assertFalse(s.ask('listen')['listening']); s.assertEqual(t.current_monitoring_state, 1)
    def test_a_set_saved_while_editing_is_put_back(s):
        t = s.with_fl(); s.ask('export'); s.ask('listen'); s.b._listening = None; s.b._woken = False; s.b.update_display(); s.assertEqual((t.input_routing_type.display_name, t.current_monitoring_state), ('All Ins', 1))
    def test_the_bridge_preset_is_loaded_first(s):
        s.b.mine = Item('User Library', Item('Clips', Item('FL Studio Bridge old')), Item('Presets', Item('Instruments', Item('VST', Item('FL Studio Bridge.adv'))))); s.ask('fl_open'); s.assertEqual([i.name for i in s.b.loaded], ['FL Studio Bridge.adv'])

    def opened(s):
        p = os.path.join(s.d, 'opened.json')
        if not os.path.exists(p): return None
        r = json.load(open(p)); os.remove(p); return r
    def look(s, clip, shown=True): s.b.S.view.detail_clip = clip; s.b.clip_view = shown; s.b.update_display(); return s.opened()
    def test_opening_a_clip_is_noticed_once(s):
        s.with_fl(); c = s.slot.clip; s.assertIsNone(s.look(None)); r = s.look(c); s.assertTrue(r['clip'] and r['fl'] and not r['changed'], r); s.assertIsNone(s.look(c)); s.assertFalse(s.look(c, shown=False)['clip']); s.assertTrue(s.look(c)['clip'])
    def test_a_clip_already_open_when_the_set_loads_is_left_alone(s): s.assertIsNone(s.look(s.slot.clip))
    def test_audio_clips_and_the_fl_track_do_not_count(s): s.with_fl(); s.look(None); c = Clip(); c.is_midi_clip = False; c.canonical_parent = s.slot; s.assertIsNone(s.look(c)); d = Clip(); d.canonical_parent = s.b.S.tracks[1]; s.assertIsNone(s.look(d))
    def test_undo_in_ableton_is_passed_on_but_our_own_writing_is_not(s):
        s.fill((60, 0.0)); r = s.ask('export'); s.b.update_display(); r['notes'][0]['p'] = 65; s.ask('import', notes=r['notes'], ppq=96, stay=True); s.slot.clip.heard(); s.b.update_display(); s.assertIsNone(s.opened())
        s.fill((70, 1.0)); s.slot.clip.heard(); s.b.update_display(); s.assertTrue(s.opened()['changed'])
    def test_the_open_clip_is_exported_with_its_title(s):
        s.b.S.tracks[0].name = '1-Electric'; other = Clip(); other.name = ''; other.canonical_parent = Slot(other, track=s.b.S.tracks[0]); s.b.S.tracks[0].clip_slots.append(other.canonical_parent); s.look(None); s.look(other); r = s.ask('export', open=True); s.assertEqual(r['title'], 'Electric  \u2013  clip 2'); s.assertIs(s.b._sent['clip'], other)
    def test_playing_lets_the_clip_play_itself(s):
        t = s.with_fl(); s.ask('export'); s.ask('listen'); s.assertEqual(t.current_monitoring_state, 0); s.b.S.is_playing = True; s.b.update_display(); s.assertEqual(t.current_monitoring_state, 0)       # something else plays: FL is still heard
        s.slot.clip.is_playing = True; s.b.update_display(); s.assertEqual((t.input_routing_type.display_name, t.current_monitoring_state), ('All Ins', 1)); s.b.S.is_playing = False; s.b.update_display(); s.assertEqual((t.input_routing_type.display_name, t.current_monitoring_state), ('FL Studio', 0))
        s.ask('done'); s.assertEqual((t.input_routing_type.display_name, t.current_monitoring_state, s.b.clip_view), ('All Ins', 1, False))
    def test_saving_along_the_way_keeps_listening_and_makes_one_backup(s):
        t = s.with_fl(); s.fill((60, 0.0)); r = s.ask('export'); s.ask('listen')
        for p in (61, 62, 63): r['notes'][0]['p'] = p; s.ask('import', notes=r['notes'], ppq=96, stay=True)
        s.assertEqual(t.current_monitoring_state, 0); s.assertEqual(len(os.listdir(os.path.join(s.d, 'backups'))), 1); s.assertEqual([n.pitch for n in s.slot.clip.n.values()], [63])

    def test_undo_stops_at_the_edits_that_came_from_fl(s):
        calls = []; S = s.b.S; S.can_undo = S.can_redo = True; S.undo = lambda: calls.append('u'); S.redo = lambda: calls.append('r')
        s.fill((60, 0.0)); r = s.ask('export'); s.assertFalse(s.ask('undo')['ok'])
        for p in (61, 62): r['notes'][0]['p'] = p; s.ask('import', notes=r['notes'], ppq=96, stay=True)
        s.ask('import', notes=r['notes'], ppq=96, stay=True); s.assertEqual(s.steps, ['b', 'e'] * 2)       # an unchanged save is no undo step
        s.assertTrue(s.ask('undo')['ok']); s.ask('export'); s.assertTrue(s.ask('undo')['ok']); s.assertFalse(s.ask('undo')['ok']); s.assertTrue(s.ask('redo')['ok']); s.assertEqual(calls, ['u', 'u', 'r'])

    def test_pan_and_mod_x_become_automation_and_come_back(s):
        t = s.slot.canonical_parent; cut = Param('Filter Freq', 0.0, 200.0); t.devices.append(NS(class_name='Operator', name='Operator', parameters=[Param('On', 0, 1), cut]))
        s.fill((60, 0.0), (64, 1.0)); r = s.ask('export'); s.assertNotIn('n', r['notes'][0]); n = r['notes']
        for i in n: i.update(n=.5, x=.5, y=.5)
        n[1].update(n=1.0, x=.25, y=.9); x = s.ask('import', notes=n, ppq=96, stay=True); s.assertEqual((s.slot.clip.env[t.mixer_device.panning].steps, s.slot.clip.env[cut].steps), ([(1.0, 1.0, 1.0)], [(1.0, 1.0, 50.0)]), x); s.assertIn('Mod Y found nothing', x['text'])
        s.assertEqual(s.steps, ['b', 'e']); s.ask('import', notes=n, ppq=96, stay=True); s.assertEqual(s.steps, ['b', 'e']); again = s.ask('export', again=True)['notes']; s.assertEqual([round(i['n'], 2) for i in again], [.5, 1.0]); s.assertEqual([round(i['x'], 2) for i in again], [.5, .25])
    def test_untouched_lanes_leave_the_clip_without_automation(s): s.fill((60, 0.0)); n = s.ask('export')['notes']; n[0].update(n=.5, x=.5, y=.5, p=61); s.ask('import', notes=n, ppq=96); s.assertEqual(s.slot.clip.__dict__.get('env', {}), {})
    def test_a_rack_takes_mod_on_its_macros(s):
        t = s.slot.canonical_parent; m = [Param('On', 0, 1), Param('Macro 1', 0, 127), Param('Macro 2', 0, 127)]; t.devices.append(NS(class_name='InstrumentGroupDevice', name='Rack', can_have_chains=True, chains=[], parameters=m)); s.fill((60, 0.0)); n = s.ask('export')['notes']; n[0].update(x=1.0, y=0.0); s.ask('import', notes=n, ppq=96)
        s.assertEqual((s.slot.clip.env[m[1]].steps, s.slot.clip.env[m[2]].steps), ([(0.0, 1.0, 127.0)], [(0.0, 1.0, 0.0)]))
    def test_refresh_works_without_clip_view(s): s.fill((60, 0.0)); s.ask('export'); s.b.clip_view = False; s.assertTrue(s.ask('export', again=True)['ok']); s.assertFalse(s.ask('export', open=True)['ok'])

    def test_space_starts_the_clip_being_edited(s):
        s.with_fl(); S = s.b.S; S.stop_playing = lambda: setattr(S, 'is_playing', False); s.ask('export'); s.ask('play'); s.assertTrue(s.slot.clip.is_playing and S.is_playing); s.ask('play'); s.assertFalse(S.is_playing)

    def how(s, t): return t.input_routing_type.display_name, t.current_monitoring_state, t.arm
    def test_adding_fl_leaves_the_armed_track_armed(s):
        t = s.b.S.tracks[0]; t.arm = True; s.b.mine = Item('User Library', Item('Presets', Item('FL Studio Bridge.adg'))); s.ask('fl_open'); t.arm = False; fl = s.b.S.tracks[-1]; fl.arm = True
        fl.devices.append(NS(class_name='InstrumentGroupDevice', name='FL Studio Bridge', can_have_chains=True, parameters=[], chains=[NS(devices=[NS(class_name='PluginDevice', name='FL Studio VSTi', is_editor_open=False, parameters=[])])]))
        s.assertEqual(s.ask('fl_open')['state'], 'open'); s.assertTrue(t.arm); s.assertEqual(s.how(fl), ('No Input', 1, False))
    def test_playing_goes_through_fl_while_the_roll_is_open(s):
        t = s.with_fl(); fl = s.b.S.tracks[1]; t.arm = True; t.input_routing_type = Route('Keys'); t.input_routing_channel = Route('Ch. 10'); r = s.ask('export'); s.ask('listen'); s.assertEqual(s.how(t), ('FL Studio', 0, True)); s.assertEqual(s.how(fl), ('Keys', 0, False)); s.assertEqual(fl.input_routing_channel.display_name, 'Ch. 10')
        s.b.S.is_playing = s.slot.clip.is_playing = True; s.b.update_display(); s.assertEqual(s.how(t), ('Keys', 1, True)); s.assertEqual(s.how(fl), ('No Input', 1, False)); s.b.S.is_playing = False; s.b.update_display(); s.assertEqual(s.how(fl), ('Keys', 0, False))
        s.ask('import', notes=r['notes'], ppq=96); s.assertEqual(s.how(t), ('Keys', 1, True)); s.assertEqual(t.input_routing_channel.display_name, 'Ch. 10'); s.assertEqual(s.how(fl), ('No Input', 1, False))
    def test_an_unarmed_track_stays_silent_to_the_keyboard(s): s.with_fl(); s.ask('export'); s.ask('listen'); s.assertEqual(s.how(s.b.S.tracks[1]), ('No Input', 1, False))
    def test_a_new_take_does_not_open_the_roll(s):
        s.with_fl(); c = s.slot.clip; s.look(None); c.is_recording = True; s.assertIsNone(s.look(c)); c.is_recording = False; s.assertIsNone(s.look(c)); s.look(c, shown=False); s.assertTrue(s.look(c)['clip'])


if __name__ == '__main__': unittest.main(warnings='ignore')
