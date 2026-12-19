# SPDX-License-Identifier: GPL-3.0-or-later
"""Note handling for the Ableton <-> FL Studio bridge. Plain Python, no Ableton imports, so it can be tested alone.

A note is a dict: id, pitch, start, dur (beats), vel (1-127), mute, prob, vdev, rvel.
"""
import math

MIN_DUR = 0.25          # FL step notes have no length of their own: they become a 16th
VEL_SLACK = 1.01        # FL keeps 128 velocity steps, Ableton keeps decimals
LANES = 'nxy'           # FL's pan, Mod X and Mod Y of a note, 0 to 1; 0.5 is untouched


def base_beat(notes, loop_start, bar):
    """The clip position that FL's bar 1 stands for: the bar holding the loop start, or the first note if earlier."""
    first = min([float(loop_start)] + [n['start'] for n in notes])
    bar = bar if bar and bar > 0 else 4.0
    return math.floor(first / bar + 1e-9) * bar


def to_fl(notes, base):
    """Ableton notes as FL wants them: beats from bar 1, velocity 0-1."""
    return [dict(p=int(n['pitch']), t=n['start'] - base, l=n['dur'], v=max(0.0, min(1.0, n['vel'] / 128.0)), m=bool(n['mute']),
                 r=max(0.0, min(1.0, n.get('rvel', 64.0) / 128.0)), **{k: n[k] for k in LANES if k in n})
            for n in notes]


def from_fl(items, base):
    out = []
    for i in items:
        pitch = int(i['p'])
        if not 0 <= pitch <= 127:
            continue
        dur = float(i['l'])
        out.append(dict(pitch=pitch, start=base + float(i['t']), dur=dur if dur > 0 else MIN_DUR,
                        vel=max(1.0, min(127.0, float(i['v']) * 128.0)), mute=bool(i.get('m')),
                        **{k: float(i[k]) for k in LANES if k in i}))
        if 'r' in i:
            out[-1]['rvel'] = max(0.0, min(127.0, float(i['r']) * 128.0))
    return out


def same_notes(a, b):
    """Whether two snapshots of a clip hold the same notes (order does not matter)."""
    def key(n):
        return (n['pitch'], round(n['start'], 4), round(n['dur'], 4), round(n['vel'], 2), bool(n['mute']))
    return sorted(map(key, a)) == sorted(map(key, b))


def plan(old, new, ppq):
    """What to change in the clip so it holds ``new``. Notes FL did not touch stay exactly as they are, with their
    chance, velocity range and expression. Returns (ids to remove, notes to add, number kept)."""
    tick = 1.0 / float(ppq or 96)
    near = tick * 0.75
    left = list(old)
    todo = []

    def take(test):
        for k, o in enumerate(left):
            if test(o):
                return left.pop(k)
        return None

    kept = 0
    for n in new:
        hit = take(lambda o: o['pitch'] == n['pitch'] and abs(o['start'] - n['start']) <= near
                   and (abs(o['dur'] - n['dur']) <= near or (o['dur'] < tick and n['dur'] <= MIN_DUR))
                   and abs(o['vel'] - n['vel']) <= VEL_SLACK and bool(o['mute']) == n['mute']
                   and abs(o['rvel'] - n.get('rvel', o['rvel'])) <= VEL_SLACK)
        if hit is None:
            todo.append(n)
        else:
            kept += 1

    removed = [o['id'] for o in left]
    tests = (lambda o, n: o['pitch'] == n['pitch'] and abs(o['start'] - n['start']) <= near,
             lambda o, n: abs(o['start'] - n['start']) <= near and abs(o['dur'] - n['dur']) <= near,
             lambda o, n: o['pitch'] == n['pitch'] and abs(o['dur'] - n['dur']) <= near)
    add = [dict(n) for n in todo]
    waiting = list(range(len(add)))
    for test in tests:                       # an edited note keeps the extras of the note it came from
        for i in list(waiting):
            src = take(lambda o: test(o, add[i]))
            if src is not None:
                for k in ('prob', 'vdev'):
                    add[i][k] = src[k]
                add[i].setdefault('rvel', src['rvel'])
                waiting.remove(i)
    for i in waiting:
        add[i].update(prob=1.0, vdev=0.0)
        add[i].setdefault('rvel', 64.0)
    return removed, add, kept


def lane_key(n):
    return '%d@%.3f' % (n['pitch'], n['start'])


def lane_changes(known, notes):
    """Which pan, Mod X and Mod Y values were set in FL since ``known`` (what the piano roll was given or last saved).
    Returns {lane: [(start, length, value)]} and the new ``known``."""
    out, now = {}, {}
    for n in notes:
        was = known.get(lane_key(n), {})
        for k in LANES:
            if k in n:
                now.setdefault(lane_key(n), {})[k] = n[k]
                if abs(n[k] - was.get(k, 0.5)) > 0.004:
                    out.setdefault(k, []).append((n['start'], n['dur'], n[k]))
    return out, now


def bars_to_cover(notes, base, bar):
    """Length in beats, in whole bars, that covers every note from ``base``."""
    end = max([n['start'] + n['dur'] for n in notes] or [base])
    return max(1, math.ceil((end - base) / bar - 1e-6)) * bar
