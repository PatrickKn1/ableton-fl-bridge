# SPDX-License-Identifier: GPL-3.0-or-later
"""FL Bridge for Ableton Live 12: swaps the notes of the selected MIDI clip with FL Studio's piano roll.

Chosen as a control surface in Live's Settings. It answers requests the helper (buttons and shortcut) leaves in the
bridge's data folder, opens FL Studio's plugin in the set, and starts the helper if it is not running yet.
It opens no network connection.
"""
import json
import os
import re
import subprocess
import time

import Live
from _Framework.ControlSurface import ControlSurface

from . import bridge_core as core

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = 'FL Studio VSTi'
# where FL's Mod X and Mod Y go, by FL's own convention: the instrument's filter; in a rack without one, Macro 1 and 2
MOD = dict(x=r'(filter|fil|flt|f1|lp).*(freq|cutoff)|^cutoff', y=r'(filter|fil|flt|f1|lp).*(res|reso)|^reso')
LANE_NAMES = dict(n='Pan', x='Mod X', y='Mod Y')
PRESET = 'FL Studio Bridge'    # FL with a MIDI Out channel, so its notes can play the clip's own instrument
LOADING_LIMIT = 90           # seconds a plugin may take to appear before loading it is tried again


def create_instance(c_instance):
    return FLBridge(c_instance)


def write_json(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    os.replace(tmp, path)


class FLBridge(ControlSurface):

    def __init__(self, c_instance):
        super(FLBridge, self).__init__(c_instance)
        self._sent = None            # the clip FL is working on: dict(clip, base, bar, notes, made)
        self._loading = None         # while FL's plugin loads: dict(at, and what was selected before)
        self._listening = None       # the track that hears FL while its clip is being edited, and how it was set before
        self._woken = False
        self._shown = False          # the clip open in Clip View; False until the first look
        self._opened = 0
        self._heard = None           # the clip whose note changes are being followed
        self._touched = False
        self._data = ''
        try:
            with open(os.path.join(HERE, 'paths.json'), encoding='utf-8') as f:
                self._paths = json.load(f)
            self._data = self._paths['data']
            os.makedirs(os.path.join(self._data, 'backups'), exist_ok=True)
            self._request = os.path.join(self._data, 'live_request.json')
            for name in ('live_request.json', 'live_response.json'):
                p = os.path.join(self._data, name)
                if os.path.exists(p):
                    os.remove(p)
            self._start_helper()
            self.log_message('FL Bridge ready')
        except Exception as e:  # noqa: BLE001 (a script must never stop Live from starting)
            self._data = ''
            self.log_message('FL Bridge could not start: %r' % (e,))

    # ------------------------------------------------------------------------------------------ helper
    def _start_helper(self):
        # it normally runs from sign-in; a second copy closes itself at once
        subprocess.Popen([self._paths['pythonw'], self._paths['helper']], creationflags=0x00000008 | 0x00000200, close_fds=True)

    # ----------------------------------------------------------------------------------------- requests
    def update_display(self):
        super(FLBridge, self).update_display()
        if self._data and not self._woken:
            self._woken = True
            self._tidy_up()
        if self._data:
            try:
                self._watch()
                self._follow_transport()
            except Exception as e:  # noqa: BLE001
                self.log_message('FL Bridge watch: %r' % (e,))
        if not self._data or not os.path.exists(self._request):
            return
        seq = None
        try:
            with open(self._request, encoding='utf-8') as f:
                req = json.load(f)
            os.remove(self._request)
            seq = req.get('seq')
            if time.time() - float(req.get('at', 0)) > 15:
                return                                  # left over from an earlier press
            out = dict(export=lambda: self._export(req), fl_open=lambda: self._fl_open(req), fl_close=self._fl_close,
                       listen=self._listen, unlisten=self._unlisten, done=self._done, play=self._play,
                       undo=lambda: self._step(-1), redo=lambda: self._step(1)).get(
                req.get('op'), lambda: self._import(req))()
        except Exception as e:  # noqa: BLE001
            self.log_message('FL Bridge: %r' % (e,))
            out = dict(ok=False, why='error', text='Ableton could not do that: %s' % (e,))
        out['seq'] = seq
        if out.get('text'):
            self.show_message('FL Bridge: ' + out['text'])
        write_json(os.path.join(self._data, 'live_response.json'), out)

    # -------------------------------------------------------------------------------------------- clips
    def _bar(self, clip=None):
        src = clip if clip is not None else self.song()
        return 4.0 * src.signature_numerator / src.signature_denominator

    def _pick_clip(self):
        """The clip to edit, and whether it was made just now. Raises ValueError with a plain reason."""
        view = self.song().view
        if self.application().view.is_view_visible('Session'):
            slot = view.highlighted_clip_slot
            if slot is not None:
                if slot.has_clip:
                    if not slot.clip.is_midi_clip:
                        raise ValueError('That is an audio clip. Pick a MIDI clip.')
                    return slot.clip, False
                track = slot.canonical_parent
                if getattr(track, 'has_midi_input', False) and not getattr(track, 'is_foldable', False):
                    slot.create_clip(4 * self._bar())
                    return slot.clip, True
        clip = view.detail_clip
        if clip is not None and clip.is_midi_clip:
            return clip, False
        raise ValueError('Select a MIDI clip, or an empty slot on a MIDI track, first.')

    @staticmethod
    def _read(clip):
        return [dict(id=n.note_id, pitch=n.pitch, start=n.start_time, dur=n.duration, vel=n.velocity, mute=bool(n.mute),
                     prob=n.probability, vdev=n.velocity_deviation, rvel=n.release_velocity)
                for n in clip.get_all_notes_extended()]

    @staticmethod
    def _alive(clip):
        try:
            return clip is not None and bool(clip.is_midi_clip)
        except Exception:  # noqa: BLE001 (Live raises for a deleted clip)
            return False

    # ------------------------------------------------------------------- following what is open in Ableton
    def _open_clip(self):
        """The MIDI clip whose notes Clip View shows, or None."""
        clip = self.song().view.detail_clip
        if clip is None or not self.application().view.is_view_visible('Detail/Clip') or not clip.is_midi_clip \
                or self._fl_on(self._track_of(clip)) is not None:
            return None
        return clip

    def _watch(self):
        """Tells the helper when another clip is opened, when none is, and when the clip FL shows changed here."""
        clip = self._open_clip()
        if self._shown is False:                        # whatever was open when the set was loaded stays as it is
            self._shown = clip
        elif clip != self._shown:
            self._shown = clip
            if clip is None or not clip.is_recording:   # a new take stays in peace, also once it is finished
                self._tell(clip is not None)
        sent = self._sent['clip'] if self._sent and self._alive(self._sent['clip']) else None
        if sent != self._heard:
            if self._heard is not None and self._alive(self._heard) and self._heard.notes_has_listener(self._on_notes):
                self._heard.remove_notes_listener(self._on_notes)
            self._heard, self._touched = sent, False
            if sent is not None:
                sent.add_notes_listener(self._on_notes)
        if self._touched:
            self._touched = False
            if sent is not None and not core.same_notes(self._read(sent), self._sent['notes']):
                self._tell(True, changed=True)

    def _on_notes(self):
        self._touched = True

    def _tell(self, clip, changed=False):
        self._opened += 1
        write_json(os.path.join(self._data, 'opened.json'), dict(
            n=self._opened, at=time.time(), clip=clip, changed=changed, fl=self._bridge_track() is not None))

    def _bridge_track(self):
        return next((t for t in self.song().tracks if self._fl_on(t) is not None
                     and any(PRESET.lower() in d.name.lower() for d in self._devices(t))), None)

    @staticmethod
    def _track_of(clip):
        parent = clip.canonical_parent                  # a Session clip sits in a slot, an Arrangement clip on the track
        return parent if hasattr(parent, 'clip_slots') else parent.canonical_parent

    def _title(self, clip):
        track = self._track_of(clip)
        name = clip.name
        if not name:
            at = [n for n, slot in enumerate(track.clip_slots) if slot.has_clip and slot.clip == clip]
            name = 'clip %d' % (at[0] + 1) if at else 'clip'
        return '%s  \u2013  %s' % (re.sub(r'^\d+-', '', track.name) or track.name, name)     # '1-Electric' is shown as Electric

    def _done(self):
        """Editing is finished: the track plays itself again, and Clip View closes so opening the clip counts anew."""
        self._unlisten()
        self.application().view.hide_view('Detail/Clip')
        return dict(ok=True)

    def _play(self):
        song, clip = self.song(), self._sent['clip'] if self._sent else None
        if song.is_playing:
            song.stop_playing()
        elif self._alive(clip) and not hasattr(clip.canonical_parent, 'clip_slots'):
            clip.fire()                                 # a Session clip: start the one being edited, not just the clock
        else:
            song.start_playing()
        return dict(ok=True)

    def _clip_sounds(self):
        """Whether Ableton is playing the clip that FL shows. If not, its track can play the piano roll instead."""
        clip = self._sent['clip'] if self._sent else None
        return bool(self.song().is_playing and self._alive(clip) and clip.is_playing)

    def _step(self, way):
        """Undo or redo, but only through the edits that came from FL since this clip was opened."""
        s, song = self._sent, self.song()
        done, undone = (s.get('done', 0), s.get('undone', 0)) if s else (0, 0)
        if not (done if way < 0 else undone) or not (song.can_undo if way < 0 else song.can_redo):
            return dict(ok=False, why='end')
        song.undo() if way < 0 else song.redo()
        s.update(done=done + way, undone=undone - way)
        return dict(ok=True)

    def _export(self, req):
        try:
            if req.get('again'):
                clip, made = self._sent['clip'] if self._sent else None, False
                if not self._alive(clip):
                    raise ValueError('That clip is gone.')
            elif req.get('open'):
                clip, made = self._open_clip(), False
                if clip is None:
                    raise ValueError('No MIDI clip is open.')
            else:
                clip, made = self._pick_clip()
        except ValueError as e:
            return dict(ok=False, why='pick', text=str(e))
        if clip.is_recording:
            return dict(ok=False, why='recording', text='That clip is recording. Stop it first.')
        notes = self._read(clip)
        bar = self._bar(clip)
        base = core.base_beat(notes, clip.loop_start, bar)
        old = self._sent if self._sent and self._sent['clip'] == clip else {}       # shown again after an undo: keep the count
        self._sent = dict(clip=clip, base=base, bar=bar, notes=notes, made=made or bool(old.get('made')),
                          **{k: old[k] for k in ('done', 'undone', 'kept') if k in old})
        self._read_lanes(clip, notes)
        self._sent['lanes'] = {core.lane_key(n): {k: n[k] for k in core.LANES if k in n} for n in notes}
        self._remember()
        name = clip.name or 'MIDI clip'
        return dict(ok=True, clip=name, title=self._title(clip), notes=core.to_fl(notes, base), text='%d notes sent to FL Studio' % len(notes))

    def _import(self, req):
        if not req.get('stay'):                         # 'stay': still editing in FL, this is a save along the way
            self._unlisten()                            # before the notes, so one Ctrl+Z still undoes just the notes
        s = self._sent
        if s is None or not self._alive(s['clip']):     # Ableton was closed, another set was opened, or the clip is gone
            s = self._recall()
        if s is None:
            if not req['notes']:
                return dict(ok=False, why='none', text='There are no notes in this piano roll to send.')
            s = self._new_clip()
        self._sent = s
        clip = s['clip']
        old = self._read(clip)
        if not core.same_notes(old, s['notes']) and not req.get('force'):
            return dict(ok=False, why='changed', text='The clip was also changed in Ableton.')
        new = core.from_fl(req['notes'], s['base'])
        remove, add, kept = core.plan(old, new, req.get('ppq', 96))
        if not s.get('kept'):                           # one backup per visit, not one per edit
            self._backup(clip, old)
            s['kept'] = True
        song = self.song()
        lanes, s['lanes'] = core.lane_changes(s.get('lanes', {}), new)
        if not remove and not add and not lanes:        # nothing changed, so no empty undo step
            return dict(ok=True, text='0 added, 0 removed, %d unchanged' % kept)
        lane_text = ''
        song.begin_undo_step()
        try:
            if remove:
                clip.remove_notes_by_id(tuple(remove))
            if add:
                clip.add_new_notes(tuple(Live.Clip.MidiNoteSpecification(
                    pitch=n['pitch'], start_time=n['start'], duration=n['dur'], velocity=n['vel'], mute=n['mute'],
                    probability=n['prob'], velocity_deviation=n['vdev'], release_velocity=n['rvel']) for n in add))
            lane_text = self._write_lanes(clip, lanes)
            if s['made'] and new:                       # a clip the bridge made grows to fit what was written
                end = s['base'] + core.bars_to_cover(new, s['base'], s['bar'])
                if end > clip.loop_end:
                    clip.loop_end = end
                    clip.end_marker = end
        finally:
            song.end_undo_step()
        s['notes'] = self._read(clip)
        if remove or add or lanes:
            s.update(done=s.get('done', 0) + 1, undone=0)
        self._remember()
        beyond = sum(1 for n in new if n['start'] >= clip.loop_end - 1e-6)
        text = '%d added, %d removed, %d unchanged' % (len(add), len(remove), kept)
        if s.pop('new', None):
            text = 'New clip with %d notes' % len(new)
        text += lane_text
        if beyond:
            text += '. %d notes sit past the end of the clip, so lengthen it to hear them' % beyond
        return dict(ok=True, text=text)

    # ------------------------------------------------------------------ which clip, after Ableton was closed
    def _where(self, clip):
        for t, track in enumerate(self.song().tracks):
            for c, slot in enumerate(track.clip_slots):
                if slot.has_clip and slot.clip == clip:
                    return [t, c]
        return None

    def _remember(self):
        """Keeps which clip FL Studio is working on, so the notes still find it after Ableton was closed."""
        s = self._sent
        write_json(os.path.join(self._data, 'sent.json'), dict(
            set=getattr(self.song(), 'file_path', '') or '', at=self._where(s['clip']),
            base=s['base'], bar=s['bar'], made=s['made'], notes=s['notes']))

    def _recall(self):
        """That clip, if it is the same saved set and the clip still holds exactly the notes that were sent."""
        try:
            with open(os.path.join(self._data, 'sent.json'), encoding='utf-8') as f:
                d = json.load(f)
            if not d['at'] or not d['set'] or d['set'] != getattr(self.song(), 'file_path', ''):
                return None
            slot = self.song().tracks[d['at'][0]].clip_slots[d['at'][1]]
            if slot.has_clip and slot.clip.is_midi_clip and core.same_notes(self._read(slot.clip), d['notes']):
                return dict(clip=slot.clip, base=d['base'], bar=d['bar'], notes=d['notes'], made=d['made'])
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            pass
        return None

    def _new_clip(self):
        """An empty clip for notes that were started in FL Studio: the selected slot if it can hold them, or the
        first free slot of the selected MIDI track, or of the first MIDI track."""
        song = self.song()

        def usable(track):
            return getattr(track, 'has_midi_input', False) and not getattr(track, 'is_foldable', False) \
                and not self._fl_on(track)
        slot = song.view.highlighted_clip_slot
        if slot is None or slot.has_clip or not usable(slot.canonical_parent):
            tracks = [t for t in [song.view.selected_track] + list(song.tracks) if usable(t)]
            if not tracks:
                song.create_midi_track(-1)
                tracks = [song.tracks[-1]]
            free = [c for t in tracks for c in t.clip_slots if not c.has_clip]
            if not free:
                song.create_scene(-1)
                free = [c for c in tracks[0].clip_slots if not c.has_clip]
            slot = free[0]
        bar = self._bar()
        slot.create_clip(bar)
        slot.clip.name = 'From FL Studio'
        song.view.highlighted_clip_slot = slot
        return dict(clip=slot.clip, base=0.0, bar=bar, notes=[], made=True, new=True)

    # ------------------------------------------------------------------------------- FL Studio's plugin
    def _devices(self, holder):
        for d in holder.devices:
            yield d
            if getattr(d, 'can_have_chains', False):
                for chain in d.chains:
                    for inner in self._devices(chain):
                        yield inner

    def _fl_on(self, track):
        for d in self._devices(track):
            if getattr(d, 'class_name', '') == 'PluginDevice' and PLUGIN.lower() in (
                    '%s %s' % (getattr(d, 'class_display_name', ''), d.name)).lower():
                return d
        return None

    def _fl_item(self):
        """What to load: the bridge's own preset if it is in the User Library, else the plain plugin, else the one
        with 16 outputs."""
        browser = self.application().browser

        def search(root, name, inside):
            found, todo = [], [(root, 0)]
            while todo:
                item, depth = todo.pop()
                for i in item.children:
                    if i.is_loadable and i.name.lower().startswith(name.lower()):
                        found.append(i)
                    elif i.is_folder and depth < 5 and (inside is None or any(x in i.name.lower() for x in inside)):
                        todo.append((i, depth + 1))
            return min(found, key=lambda i: len(i.name)) if found else None
        return search(browser.user_library, PRESET, ('preset', 'instrument', 'plug', 'vst', 'fl studio', 'image-line')) \
            or search(browser.plugins, PLUGIN, None)

    def _fl_open(self, req):
        """Opens FL Studio's plugin window; puts the plugin on a track of its own first if the set has none.
        state: 'open', 'loading' (ask again), 'none' when Ableton does not know the plugin, or 'playing': loading it
        interrupts the sound for about 0.2 s at any buffer size, so that waits until playback stops, or 'stop' allows it."""
        song = self.song()
        device = next((d for d in map(self._fl_on, song.tracks) if d is not None), None)
        if device is not None:
            before, self._loading = self._loading, None
            if before:
                self._select(before)
                self._deafen(self._bridge_track())
                for t in before['armed']:               # adding a track with an instrument arms it and disarms the others
                    try:
                        t.arm = True
                    except Exception as e:  # noqa: BLE001 (that track may be gone by now)
                        self.log_message('FL Bridge arming: %r' % (e,))
            device.is_editor_open = True
            return dict(ok=True, state='open')
        if self._loading and time.time() - self._loading['at'] < LOADING_LIMIT:
            return dict(ok=True, state='loading')
        item = self._fl_item()
        if item is None:
            return dict(ok=True, state='none')
        if song.is_playing:
            if not req.get('stop'):
                return dict(ok=True, state='playing')
            song.stop_playing()
            return dict(ok=True, state='loading')       # the next time it is asked, the sound has stopped
        view = song.view
        self._loading = dict(at=time.time(), track=view.selected_track, slot=view.highlighted_clip_slot,
                             armed=[t for t in song.tracks if getattr(t, 'can_be_armed', False) and t.arm])
        song.create_midi_track(-1)
        track = song.tracks[-1]
        track.name = 'FL Studio'
        view.selected_track = track
        self.application().browser.load_item(item)
        return dict(ok=True, state='loading', text='Adding FL Studio to this set')

    def _select(self, was):
        try:
            self.song().view.selected_track = was['track']
            if was['slot'] is not None:
                self.song().view.highlighted_clip_slot = was['slot']
        except Exception as e:  # noqa: BLE001 (the track may be gone by now)
            self.log_message('FL Bridge selection: %r' % (e,))

    def _fl_close(self):
        for track in self.song().tracks:
            d = self._fl_on(track)
            if d is not None:
                d.is_editor_open = False
        return dict(ok=True)

    # ---------------------------------------------------------- hearing the clip's own instrument while in FL
    def _listen(self):
        """The clip's track takes its notes from FL, so its own instrument plays what is being edited."""
        s = self._sent
        fl = self._bridge_track()
        if fl is None or s is None or not self._alive(s['clip']):
            return dict(ok=True, listening=False)
        track = self._track_of(s['clip'])
        if track == fl:
            return dict(ok=True, listening=False)
        if self._listening is None or self._listening['track'] != track:
            self._unlisten()
            source = next((t for t in track.available_input_routing_types
                           if getattr(t, 'attached_object', None) == fl or t.display_name == fl.name), None)
            if source is None:
                return dict(ok=True, listening=False)
            was = dict(type=track.input_routing_type.display_name, channel=track.input_routing_channel.display_name,
                       monitor=track.current_monitoring_state)
            self._listening = dict(track=track, was=was, on=True)
            write_json(os.path.join(self._data, 'listening.json'), dict(
                was, set=getattr(self.song(), 'file_path', '') or '', track=list(self.song().tracks).index(track)))
        if self._clip_sounds():                         # the clip itself plays, edits reach it within a second
            self._listening['on'] = False
            return dict(ok=True, listening=True)
        source = next(t for t in track.available_input_routing_types
                      if getattr(t, 'attached_object', None) == fl or t.display_name == fl.name)
        if track.input_routing_type.display_name != source.display_name:
            track.input_routing_type = source
        # the list has "rack | chain | Pre FX", "... | Post FX" and "... | FL Studio VSTi": only the last one is the plugin
        channel = next((c for c in track.available_input_routing_channels
                        if PLUGIN in c.display_name.split('|')[-1]), None)
        if channel is None:
            return dict(ok=True, listening=False, again=True)   # Ableton fills this list a moment later
        track.input_routing_channel = channel
        track.current_monitoring_state = 0              # In: the clip itself is silent, only FL's notes play
        self._listening['on'] = True
        self._pass_on(track, self._listening['was'], fl)
        return dict(ok=True, listening=True)

    def _follow_transport(self):
        """While Ableton plays this clip, the track plays it in time; otherwise it sounds what FL plays or previews."""
        now = self._listening
        if now is None or self._clip_sounds() != now['on']:
            return
        if now['on']:
            now['on'] = False
            self._restore(now['track'], now['was'])
            self._deafen(self._bridge_track())
        else:
            self._listen()

    @staticmethod
    def _route(track, kind, channel):
        """Sets a track's MIDI From by the names Ableton shows."""
        for options, prop, name in (('available_input_routing_types', 'input_routing_type', kind),
                                    ('available_input_routing_channels', 'input_routing_channel', channel)):
            hit = next((o for o in getattr(track, options) if o.display_name == name), None)
            if hit is not None and getattr(track, prop).display_name != name:
                setattr(track, prop, hit)

    def _deafen(self, fl):
        """FL's own track takes no MIDI, so keyboards, drums and Push go to the tracks they are meant for."""
        if fl is None:
            return
        if fl.arm:
            fl.arm = False
        self._route(fl, 'No Input', None)
        fl.current_monitoring_state = 1

    def _pass_on(self, track, was, fl):
        """The edited track hears only FL, so what is played on it goes through FL: in at FL's track, out of its MIDI Out."""
        if (getattr(track, 'can_be_armed', False) and track.arm) or was['monitor'] == 0:
            self._route(fl, was['type'], was['channel'])
            fl.current_monitoring_state = 0
        else:
            self._deafen(fl)

    @staticmethod
    def _restore(track, was):
        FLBridge._route(track, was['type'], was['channel'])
        track.current_monitoring_state = was['monitor']

    def _unlisten(self):
        now, self._listening = self._listening, None
        if now is not None:
            try:
                self._restore(now['track'], now['was'])
                self._deafen(self._bridge_track())
            except Exception as e:  # noqa: BLE001 (the track may be gone by now)
                self.log_message('FL Bridge routing: %r' % (e,))
            self._forget()
        return dict(ok=True)

    def _forget(self):
        p = os.path.join(self._data, 'listening.json')
        if os.path.exists(p):
            os.remove(p)

    def _tidy_up(self):
        """A set saved while FL was being used still listens to FL: put that track back when the set is opened."""
        try:
            with open(os.path.join(self._data, 'listening.json'), encoding='utf-8') as f:
                d = json.load(f)
            if d['set'] and d['set'] == getattr(self.song(), 'file_path', ''):
                track = self.song().tracks[d['track']]
                if PLUGIN in track.input_routing_channel.display_name:
                    self._restore(track, d)
                    self._deafen(self._bridge_track())
                self._forget()
        except (OSError, ValueError, KeyError, IndexError):
            pass

    # ------------------------------------------------------------ pan, Mod X and Mod Y, as automation in the clip
    def _lane_targets(self, clip):
        """What FL's three note values move on this track: {lane: parameter}."""
        track = self._track_of(clip)
        out = dict(n=track.mixer_device.panning)
        devices = list(self._devices(track))
        for lane, words in MOD.items():
            hit = next((p for d in devices for p in d.parameters if re.search(words, p.name, re.I) and p.max > p.min), None)
            if hit is None:
                rack = next((d for d in devices if getattr(d, 'can_have_chains', False) and len(d.parameters) > 2), None)
                hit = rack.parameters[1 if lane == 'x' else 2] if rack is not None else None
            if hit is not None:
                out[lane] = hit
        return out

    def _read_lanes(self, clip, notes):
        """Gives the notes the values the clip's automation has where they start, so FL shows them."""
        if not notes:
            return
        for lane, p in self._lane_targets(clip).items():
            envelope = clip.automation_envelope(p)
            if envelope is not None:
                for n in notes:
                    n[lane] = max(0.0, min(1.0, (envelope.value_at_time(n['start'] + 0.001) - p.min) / (p.max - p.min)))

    def _write_lanes(self, clip, lanes):
        """Writes changed values as one automation step per note. Returns words about it for the status line."""
        if not lanes:
            return ''
        targets, done, lost = self._lane_targets(clip), [], []
        for lane, steps in sorted(lanes.items()):
            p = targets.get(lane)
            envelope = None if p is None else clip.automation_envelope(p) or clip.create_automation_envelope(p)
            if envelope is None:                        # no filter or macro here, or an Arrangement clip
                lost.append(LANE_NAMES[lane])
                continue
            for start, length, value in steps:
                envelope.insert_step(start, length, p.min + value * (p.max - p.min))
            done.append('%s to %s' % (LANE_NAMES[lane], p.name))
        return (', ' + ', '.join(done) if done else '') + ('. %s found nothing to move on this track' % ' and '.join(lost) if lost else '')

    def _backup(self, clip, notes):
        folder = os.path.join(self._data, 'backups')
        name = ''.join(c for c in (clip.name or 'clip') if c.isalnum() or c in ' -_')[:40].strip() or 'clip'
        write_json(os.path.join(folder, '%s %s.json' % (time.strftime('%Y-%m-%d %H-%M-%S'), name)), notes)
        for old in sorted(f for f in os.listdir(folder) if f.endswith('.json'))[:-50]:
            os.remove(os.path.join(folder, old))
