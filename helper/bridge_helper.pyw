# SPDX-License-Identifier: GPL-3.0-or-later
"""Buttons and shortcut for the Ableton <-> FL Studio bridge (Windows).

Runs from sign-in, so it is there whichever program is opened first. It draws one small button on the window in front:
  on Ableton   "Edit in FL Studio"   the selected clip goes to FL Studio's piano roll
  on FL Studio "Send to Ableton"     the notes go back into that clip, or into a new one
The shortcut does the same. With FL's plugin in the set only FL's piano roll shows, on top of Ableton, labelled with
the clip, and edits go back by themselves. "auto" in config.json also opens it when a clip is opened in Ableton. A program that is closed is opened first. FL Studio is the plugin inside Ableton when the
set can load it, otherwise the separate program. Nothing here uses the network.
"""
import ctypes
import json
import os
import sys
import threading
import time
from ctypes import wintypes as w

sys.dont_write_bytecode = True      # the program folder stays as it was installed
from ole_drop import HOW, TURN, drop_file  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
u = ctypes.WinDLL('user32', use_last_error=True)
k = ctypes.WinDLL('kernel32', use_last_error=True)
ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
u.GetForegroundWindow.restype = w.HWND
u.GetAncestor.restype = w.HWND
u.GetAncestor.argtypes = [w.HWND, w.UINT]
u.SetForegroundWindow.argtypes = [w.HWND]
u.IsWindowVisible.argtypes = [w.HWND]
u.IsIconic.argtypes = [w.HWND]
u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
u.EnumWindows.argtypes = [ENUM, w.LPARAM]
u.EnumChildWindows.argtypes = [w.HWND, ENUM, w.LPARAM]
u.MessageBoxW.argtypes = [w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT]
u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
u.WindowFromPoint.argtypes = [w.POINT]
u.WindowFromPoint.restype = w.HWND
k.OpenProcess.restype = w.HANDLE
k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
k.CloseHandle.argtypes = [w.HANDLE]
k.CreateMutexW.restype = w.HANDLE
k.GetTickCount.restype = w.DWORD

VK = {'CTRL': 0x11, 'ALT': 0x12, 'SHIFT': 0x10, 'WIN': 0x5B}
MOD = {'ALT': 1, 'CTRL': 2, 'SHIFT': 4, 'WIN': 8}
TITLE = 'Ableton FL Bridge'

CONFIG = os.path.join(os.environ.get('BRIDGE_HOME') or os.path.join(os.environ['LOCALAPPDATA'], 'Ableton FL Bridge'), 'config.json')
try:
    with open(CONFIG, encoding='utf-8') as _f:
        CFG = json.load(_f)
except (OSError, ValueError):
    u.MessageBoxW(None, 'The bridge is not set up on this PC yet. Run its installer.', TITLE, 0x50010)
    sys.exit(1)
DATA = CFG['data']


def log(*a):
    path = os.path.join(DATA, 'helper.log')
    try:
        if os.path.exists(path) and os.path.getsize(path) > 500_000:
            os.replace(path, path + '.old')
        with open(path, 'a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + ' '.join(map(str, a)) + '\n')
    except OSError:
        pass


def say(text, ask=False):
    """A small message on top of everything. With ``ask``, True when the user chose Yes."""
    return u.MessageBoxW(None, text, TITLE, (0x24 if ask else 0x40) | 0x40000 | 0x10000) == 6


# ---------------------------------------------------------------------------------------------- files
def path(name):
    # FL Studio's scripts may only use files in their own folder, so what FL reads and writes lives there
    return os.path.join(CFG['fl_data'] if name.startswith('fl_') else DATA, name)


def fl_started(seq):
    try:
        with open(path('fl_state.json'), encoding='utf-8') as f:
            return json.load(f).get('done') == seq
    except (OSError, ValueError):
        return False


def put(name, data):
    with open(path(name) + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(data, f)
    os.replace(path(name) + '.tmp', path(name))


def drop(name):
    try:
        os.remove(path(name))
    except FileNotFoundError:
        pass


def wait_for(name, seq, seconds):
    """The answer to request ``seq``, or None when it did not come in time."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            with open(path(name), encoding='utf-8') as f:
                d = json.load(f)
            if d.get('seq') == seq:
                drop(name)
                return d
        except (OSError, ValueError):
            pass
        time.sleep(0.02)
    return None


# -------------------------------------------------------------------------------------------- windows
def text_of(h, fn=u.GetWindowTextW):
    b = ctypes.create_unicode_buffer(300)
    fn(h, b, 300)
    return b.value


def exe_of(h):
    pid = w.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    p = k.OpenProcess(0x1000, False, pid.value)
    if not p:
        return ''
    b, n = ctypes.create_unicode_buffer(600), w.DWORD(600)
    ok = k.QueryFullProcessImageNameW(p, 0, b, ctypes.byref(n))
    k.CloseHandle(p)
    return os.path.basename(b.value).lower() if ok else ''


def top_windows(hidden=False):
    out = []
    u.EnumWindows(ENUM(lambda h, _: out.append(h) or True), 0)
    return [h for h in out if hidden or u.IsWindowVisible(h)]


def pid_of(h):
    pid = w.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value


def children(h):
    out = []
    u.EnumChildWindows(h, ENUM(lambda c, _: out.append(c) or True), 0)
    return out


def is_live(exe):
    return exe.startswith('ableton live')


def is_fl(exe):
    return exe in ('fl64.exe', 'fl64 (scaled).exe')


def main_window(test, cls, name=''):
    """The program's main window. Live's Settings window has the same class, so its title decides."""
    found = [h for h in top_windows() if test(exe_of(h)) and text_of(h, u.GetClassNameW) == cls]
    return ([h for h in found if name in text_of(h)] or found or [None])[0]


def front(h):
    if u.IsIconic(h):
        u.ShowWindow(h, 9)
    u.SetForegroundWindow(h)
    end = time.time() + 1.5
    while time.time() < end:
        f = u.GetForegroundWindow()
        if f == h or (f and exe_of(f) == exe_of(h)):
            return True
        time.sleep(0.02)
    return False


def keys(*names):
    """Press a combination once the user's own fingers are off Ctrl, Alt and Shift."""
    end = time.time() + 2
    while time.time() < end and any(u.GetAsyncKeyState(v) & 0x8000 for v in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
        time.sleep(0.01)
    codes = [VK.get(n) or n for n in names]
    for c in codes:
        u.keybd_event(c, u.MapVirtualKeyW(c, 0), 0, 0)
        time.sleep(0.01)
    for c in reversed(codes):
        u.keybd_event(c, u.MapVirtualKeyW(c, 0), 2, 0)


def piano_roll(fl):
    for c in children(fl):
        if u.IsWindowVisible(c) and text_of(c).lower().startswith('piano roll'):
            return c
    return None


def rect(h):
    r = w.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def open_spot(fl, roll, skip=0):
    """A point on the piano roll's note area that no other window covers, or None. ``skip``: another one than last time."""
    free = []
    a, b = rect(roll), rect(fl)
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    for fy in (0.5, 0.35, 0.65, 0.2, 0.8):
        for fx in (0.5, 0.35, 0.65, 0.2, 0.8, 0.12, 0.9, 0.05, 0.96):
            x, y = int(x0 + (x1 - x0) * fx), int(y0 + (y1 - y0) * fy)
            if u.WindowFromPoint(w.POINT(x, y)) == roll:
                free.append((x, y))
                if len(free) > skip:
                    return x, y
    return free[-1] if free else None


def fl_window(in_live=None):
    """FL Studio's main window. ``in_live``: True for the plugin inside Ableton, False for the separate program."""
    for h in top_windows():
        if text_of(h, u.GetClassNameW) == FL_CLASS and in_live in (None, is_live(exe_of(h))):
            return h
    return None


def live_window():
    h = main_window(is_live, LIVE_CLASS, ' - Ableton Live')
    return h if h and ' - Ableton Live' in text_of(h) else None


def responds(h):
    out = ctypes.c_size_t()
    return bool(u.SendMessageTimeoutW(h, 0, 0, 0, 2, 300, ctypes.byref(out)))


# ---------------------------------------------------------------------------------------------- swaps
SEQ = [int(time.time() * 1000)]


class Stop(Exception):
    """Ends a swap with a message for the user (or silently, when empty)."""


def next_seq():
    SEQ[0] += 1
    return SEQ[0]


def program(which):
    """Where Ableton ('live') or FL Studio ('fl') is now. An update can move them, so they are looked for again if need be."""
    if not os.path.isfile(CFG[which]):
        sys.path.append(os.path.join(os.path.dirname(HERE), 'setup'))
        import locate
        found = (locate.find_live if which == 'live' else locate.find_fl)()[0]
        if not found:
            raise Stop('%s was not found on this PC.' % ('Ableton Live' if which == 'live' else 'FL Studio'))
        CFG[which] = found
        save_config()
    return CFG[which]


def until(test, seconds):
    end = time.time() + seconds
    while time.time() < end:
        found = test()
        if found:
            return found
        time.sleep(0.05)
    return None


def ask_live(op, seconds=6, **more):
    """Ableton's answer. Asks again every few seconds, so it also works while Ableton is still starting."""
    end = time.time() + seconds
    while True:
        seq = next_seq()
        drop('live_response.json')
        put('live_request.json', dict(op=op, seq=seq, at=time.time(), **more))
        r = wait_for('live_response.json', seq, min(6, max(0.5, end - time.time())))
        if r is not None:
            return r
        if time.time() >= end:
            drop('live_request.json')
            raise Stop('Ableton did not answer. Check that "FL Bridge" is chosen as a Control Surface under\n'
                       'Settings > Tempo & MIDI, and that no Ableton window is waiting for an answer.')


def show_roll(fl):
    """Brings FL's piano roll up, on top of FL's other windows and fully on screen."""
    roll = piano_roll(fl)
    if roll is None:
        keys(0x76)                                      # F7 opens the piano roll
        roll = until(lambda: piano_roll(fl), 3)
        if roll is None:
            return None
    area, now = rect(u.GetParent(roll)), rect(roll)
    flags = 0x4010                                      # no activation, and do not wait for FL
    if now[0] < area[0] or now[1] < area[1] or now[2] > area[2] or now[3] > area[3]:
        u.SetWindowPos(roll, None, 0, 0, area[2] - area[0], area[3] - area[1], flags)
    else:
        u.SetWindowPos(roll, None, 0, 0, 0, 0, flags | 3)
    time.sleep(0.05)
    return roll


def run_script(fl, seq):
    """Has FL run the bridge script: dropped on the piano roll, or with FL's own 'run last script again'."""
    roll = show_roll(fl)
    spot = open_spot(fl, roll) if roll else None
    if spot:
        drop_file(CFG['script'], *spot)
        if until(lambda: fl_started(seq), 1.5):
            return True
    log('the drop did not start the script', spot)
    front(fl)
    keys('CTRL', 'ALT', ord('Y'))
    return bool(until(lambda: fl_started(seq), 1.5))


def ask_fl(fl, op, **more):
    seq = next_seq()
    drop('fl_answer.json')
    put('fl_command.json', dict(op=op, seq=seq, **more))
    for _ in range(3):
        ready(fl)
        if not front(fl):
            log('FL did not come to the front')
        if run_script(fl, seq):
            break
    else:
        log('asking for the script to be chosen by hand')
        say('FL Studio did not start the bridge by itself. In its piano roll, click the wrench (tools) at the top left\n'
            'and choose "Ableton Bridge". It will pick up from there.')
        front(fl)
    r = wait_for('fl_answer.json', seq, 120)            # FL may be asking whether to replace other notes
    drop('fl_command.json')
    if r is None:
        raise Stop('')
    if r.get('again'):
        return ask_fl(fl, op, **dict(more, picked=r['picked']))
    if not r['ok'] and r.get('why') == 'error':
        raise Stop('FL Studio could not handle the notes.\n\n' + r.get('text', ''))
    return r


def past_welcome(fl):
    """True once FL takes input. A fresh FL shows its Welcome window first, which locks everything else: close that."""
    if u.IsWindowEnabled(fl):
        return True
    for h in top_windows():
        if text_of(h, u.GetClassNameW) == 'TWelcomeWizard' and pid_of(h) == pid_of(fl):
            u.PostMessageW(h, 0x10, 0, 0)
            time.sleep(0.2)
    return False


def ready(fl, steady=0):
    """Waits until FL has been taking input for ``steady`` seconds in a row."""
    since, end = None, time.time() + 60
    while time.time() < end:
        if past_welcome(fl) and responds(fl):
            since = since or time.time()
            if time.time() - since >= steady:
                return True
        else:
            since = None
        time.sleep(0.05)
    return False


ROLL = dict(h=None, title='', dirty=False, at=0.0, looked=0.0, down=False, pos=None, still=0.0, event=None, stamp=0)


def roll_window(hidden=False):
    """The plugin's piano roll when it is a window of its own ('Detached' in its menu)."""
    h = ROLL['h']
    if not h or not u.IsWindow(h):
        h = ROLL['h'] = next((x for x in top_windows(hidden=True) if text_of(x, u.GetClassNameW) == 'TEventEditForm'
                              and text_of(x).lower().startswith('piano roll') and is_live(exe_of(x))), None)
    return h if h and (hidden or u.IsWindowVisible(h)) else None


def fl_main():
    """The main window of FL's plugin inside Ableton, shown or not."""
    return next((h for h in top_windows(hidden=True) if text_of(h, u.GetClassNameW) == FL_CLASS and is_live(program_of(h))), None)


def fl_key(key):
    """Hands FL one of its shortcuts. 0xBD00 is the "is this a shortcut?" message FL's own program sends to its windows;
    inside Ableton nobody sends it. Works while FL's main window is hidden. True when FL used it."""
    main, out = fl_main(), ctypes.c_size_t()
    return bool(main and u.SendMessageTimeoutW(main, 0xBD00, key, 1 | u.MapVirtualKeyW(key, 0) << 16, 2, 1000, ctypes.byref(out))
                and out.value)


def solo_roll():
    """Shows just the piano roll, held on top of Ableton; the rest of FL Studio stays out of sight. None when there is
    no FL plugin yet, or when it keeps its piano roll inside its main window."""
    live, main = live_window(), fl_main()
    if not live or not main:
        return None
    roll = roll_window()
    if not roll:
        fl_key(0x76)                                    # F7 makes the piano roll, as a new window each time
        roll = until(roll_window, 1.5)
        if not roll:
            return None
    if u.GetWindow(roll, 4) != live:
        u.SetWindowLongPtrW(roll, -8, live)             # stays above Ableton, and is minimised with it
    if u.IsWindowVisible(main):
        u.ShowWindow(main, 0)
    if ROLL.get('placed') != roll:
        a, kept = rect(live), CFG.get('roll')
        if not kept or not u.MonitorFromPoint(w.POINT(kept[0] + 60, kept[1] + 10), 0):
            top = a[1] + int((a[3] - a[1]) * 0.42)
            kept = [a[0] + 8, top, a[2] - a[0] - 16, a[3] - 8 - top]
        u.SetWindowPos(roll, 0, *kept, 0x50)
        ROLL['placed'] = roll
        until(lambda: responds(roll), 3)
    return roll


def hide_roll():
    roll = roll_window()
    if roll:
        a = rect(roll)
        place = [a[0], a[1], a[2] - a[0], a[3] - a[1]]
        if place != CFG.get('roll'):
            CFG['roll'] = place
            save_config()
        fl_key(0x76)
        until(lambda: not roll_window(), 1)


def dialog_over(roll):
    """Whether one of FL's own windows, like Note properties, is open over the piano roll and has to be closed first."""
    return not u.IsWindowEnabled(roll) and any(
        h != roll and u.IsWindowEnabled(h) and is_live(exe_of(h)) and text_of(h, u.GetClassNameW).startswith('T')
        and text_of(h, u.GetClassNameW) != FL_CLASS for h in top_windows())


def ask_roll(roll, op, **more):
    """Like ask_fl, for the piano roll on its own: the script is dropped where the pointer already is if it can be."""
    seq = next_seq()
    drop('fl_answer.json')
    put('fl_command.json', dict(op=op, seq=seq, force=True, **more))
    for n in range(4):
        if not u.IsWindowEnabled(roll):
            drop('fl_command.json')
            if not dialog_over(roll):                   # nothing to be seen: it is somewhere in FL's hidden window
                whole_fl(True)
            raise Stop('FL Studio is waiting for an answer in a window of its own. Answer it there, then try again.')
        HOW[0] = 'no free spot on it'
        u.SetWindowPos(roll, 0, 0, 0, 0, 0, 0x13)           # above plug-in windows, which Ableton keeps in front as well
        p = w.POINT()
        u.GetCursorPos(ctypes.byref(p))
        spot = (p.x, p.y) if n == 0 and u.WindowFromPoint(p) == roll else open_spot(roll, roll, n)
        if spot:
            drop_file(CFG['script'], *spot)
            if script_ran(roll, seq):
                r = wait_for('fl_answer.json', seq, 10)
                drop('fl_command.json')
                if r and r.get('again'):                # there was a selection: FL shows every note only now
                    return ask_roll(roll, op, **dict(more, picked=r['picked']))
                if r and r['ok']:
                    return r
                raise Stop('FL Studio could not handle the notes.\n\n' + (r or {}).get('text', ''))
        log('the piano roll did not start the script:', HOW[0], 'at', spot, 'roll', rect(roll), 'shown', bool(u.IsWindowVisible(roll)),
            'enabled', bool(u.IsWindowEnabled(roll)), 'under the spot:', text_of(u.WindowFromPoint(w.POINT(*(spot or (p.x, p.y)))), u.GetClassNameW))
        time.sleep(0.1)
    drop('fl_command.json')
    raise Stop('FL Studio\'s piano roll did not answer. Try again in a moment. If it keeps happening, helper.log in\n%s says why.' % DATA)


def script_ran(roll, seq):
    """Whether FL started the script it was just given. FL runs it on the thread that also answers messages, so as long as it
    does not answer, the script may still be on its way, and giving it again would run it twice."""
    if not HOW[0].startswith('dropped'):
        return fl_started(seq)
    start = time.time()
    while time.time() - start < 20:
        if fl_started(seq):
            return True
        if time.time() - start > 1 and responds(roll):
            return fl_started(seq)
        time.sleep(0.02)
    return False


def show_clip(opened=False, again=False):
    """The clip open (or selected) in Ableton, in FL's piano roll. ``again``: the one already shown, as it is now."""
    r = ask_live('export', open=opened, again=again)
    if not r['ok']:
        if opened or again:
            return
        raise Stop(r['text'])
    target = open_fl()
    if text_of(target, u.GetClassNameW) == 'TEventEditForm':
        a = ask_roll(target, 'load', notes=r['notes'], clip=r['clip'])
        ROLL.update(title=r['title'], dirty=False)
    else:
        status('Sending...')
        a = ask_fl(target, 'load', notes=r['notes'], clip=r['clip'])
    if a['ok'] and is_live(exe_of(target)):             # the plugin can play the clip's own instrument in Ableton
        for _ in range(10):
            heard = ask_live('listen')
            if not heard.get('again'):
                break
            time.sleep(0.1)
        HEAR['on'] = heard['listening']
    log('to FL', r['title'], len(r['notes']), 'notes ->', {x: a[x] for x in a if x != 'notes'})


def save_roll(op='save'):
    """The edits made in the piano roll go into the clip; the piano roll stays. 'delete' removes the selected notes first."""
    ROLL.update(dirty=False, touched=False)
    try:
        a = ask_roll(roll_window(), op, all=ROLL.pop('all', False) and op == 'delete')
        r = ask_live('import', notes=a['notes'], ppq=a['ppq'], stay=True)
        if r.get('why') == 'changed':
            r = ask_live('import', notes=a['notes'], ppq=a['ppq'], stay=True, force=True)
    except Exception:
        ROLL.update(dirty=True, at=time.time() + 1)     # still to be saved, also when Done is pressed again
        raise
    log('saved', ROLL['title'], len(a['notes']), 'notes ->', r.get('text'))


def unsaved():
    """Whether the piano roll may hold an edit that is not in the clip yet."""
    return ROLL['dirty'] or ROLL.get('touched')


def save_by_itself():
    """A save nobody asked for: when it does not work, it is tried again a little later instead of interrupting."""
    try:
        save_roll()
        ROLL['failed'] = 0
    except Stop as e:
        ROLL['failed'] = ROLL.get('failed', 0) + 1
        log('not saved yet, try', ROLL['failed'], str(e).replace('\n', ' '))
        if ROLL['failed'] == 5:                         # something is really in the way
            raise


def finish_roll(closed=False):
    """Editing is over: last edits saved, piano roll away, Ableton as it was."""
    if unsaved() and (solo_roll() if closed else roll_window()):    # closed with FL's own X before the last edit was saved
        save_roll()
    hide_roll()
    HEAR['on'] = False
    ROLL.update(title='', dirty=False)
    ask_live('done')


def press_logo():
    """FL's plugin opens as a small window in Ableton; its FL logo brings up the full FL Studio. Presses that logo."""
    for h in top_windows(hidden=True):
        if text_of(h, u.GetClassNameW) == 'AbletonVstPlugClass' and is_live(exe_of(h)):
            parts = children(h)
            if any(text_of(c, u.GetClassNameW) == 'TSynthEditorForm' for c in parts):
                for c in parts:
                    if text_of(c, u.GetClassNameW) == 'TWPControl':
                        a = rect(c)
                        spot = int((a[3] - a[1]) * 0.41) << 16 | int((a[2] - a[0]) * 0.876)
                        for msg, held in ((0x200, 0), (0x201, 1), (0x202, 0)):
                            u.PostMessageW(c, msg, held, spot)


def plugin_window():
    """The full FL Studio window of the plugin inside Ableton, once it shows."""
    for _ in range(15):
        fl = until(lambda: fl_window(True), 0.1)
        if fl:
            return fl
        press_logo()
        fl = until(lambda: fl_window(True), 2)
        if fl:
            return fl
    return None


def open_fl():
    """FL Studio, opened if need be: the plugin's piano roll on its own, the plugin's full window when that is not
    possible, or the separate program when Ableton has no FL plugin."""
    if CFG.get('fl_as') != 'program':
        roll = solo_roll()
        if roll:
            return roll
        start, state, stop = time.time(), 'loading', False
        while state == 'loading' and time.time() - start < 90:
            state = ask_live('fl_open', 90, stop=stop)['state']
            if state == 'playing':
                if not say('FL Studio is not in this set yet, and loading it interrupts the sound for a moment.\n\n'
                           'Stop playback and load it now?', ask=True):
                    raise Stop('')                      # the user's own choice, so there is nothing to tell
                start, state, stop = time.time(), 'loading', True
            if state == 'loading':
                status('Opening FL Studio...')
                time.sleep(0.3)
        if state == 'open':
            main = until(fl_main, 30)
            if main and ready(main):
                roll = solo_roll()
                if roll:
                    return roll
            fl = plugin_window()
            if fl:
                ready(fl, 1)
                return fl
            raise Stop('FL Studio is in this set, but its window did not open. Click the FL logo in its plugin window,\n'
                       'then press the button again.')
        log('Ableton has no FL Studio plugin, using the separate program')
    fl = fl_window(False)
    if fl is None:
        status('Opening FL Studio...')
        os.startfile(program('fl'))
        fl = until(lambda: fl_window(False), 90)
        if fl is None:
            raise Stop('FL Studio did not open in time. Press the button again when it has.')
        ready(fl, 1)                                    # it takes input for a moment before its Welcome window comes up
    return fl


def fl_to_live(fl):
    a = ask_fl(fl, 'save')
    live, wait = live_window(), 6
    if live is None:
        status('Opening Ableton...')
        if not any(is_live(exe_of(h)) for h in top_windows()):
            os.startfile(program('live'))
        wait = 150
    r = ask_live('import', wait, notes=a['notes'], ppq=a['ppq'])
    HEAR['on'] = False
    if r.get('why') == 'changed':
        if not say('This clip was also changed in Ableton since you sent it to FL Studio.\n\n'
                   'Replace it with the notes from FL Studio? (Ctrl+Z in Ableton undoes it.)', ask=True):
            raise Stop('')
        r = ask_live('import', notes=a['notes'], ppq=a['ppq'], force=True)
    log('to Ableton', len(a['notes']), 'notes, slides left out', a.get('slides'), '->', r)
    if not r['ok']:
        raise Stop(r['text'])
    if is_live(exe_of(fl)):
        ask_live('fl_close')
    live = live or until(live_window, 10)
    if live:
        front(live)
    if a.get('slides'):
        say('%d slide notes stayed in FL Studio, because Ableton has no slide notes.' % a['slides'])


# --------------------------------------------------------------------------------------------- button
FL_CLASS, LIVE_CLASS = 'TFruityLoopsMainForm', 'Ableton Live Window Class'
LABEL = {'live': 'Edit in FL Studio', 'fl': 'Send to Ableton', 'roll': 'Done'}
LRESULT = ctypes.c_ssize_t
PROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
g = ctypes.WinDLL('gdi32')


class WndClass(ctypes.Structure):
    _fields_ = [('style', w.UINT), ('proc', PROC), ('a', ctypes.c_int), ('b', ctypes.c_int), ('inst', w.HINSTANCE),
                ('icon', w.HANDLE), ('cursor', w.HANDLE), ('brush', w.HANDLE), ('menu', w.LPCWSTR), ('name', w.LPCWSTR)]


class Paint(ctypes.Structure):
    _fields_ = [('dc', w.HDC), ('erase', w.BOOL), ('r', w.RECT), ('x', w.BOOL), ('y', w.BOOL), ('z', ctypes.c_byte * 32)]


H, I = w.HWND, ctypes.c_int
for f, types in ((u.GetWindow, [H, w.UINT]), (u.IsWindow, [H]), (u.SetWindowLongPtrW, [H, I, ctypes.c_ssize_t]),
                 (u.MonitorFromPoint, [w.POINT, w.DWORD]), (u.GetParent, [H]), (u.IsWindowEnabled, [H]), (u.IsZoomed, [H]), (u.GetDpiForWindow, [H]),
                 (u.SetWindowPos, [H, H, I, I, I, I, w.UINT]), (u.DefWindowProcW, [H, w.UINT, w.WPARAM, w.LPARAM]),
                 (u.PostMessageW, [H, w.UINT, w.WPARAM, w.LPARAM]), (u.InvalidateRect, [H, ctypes.c_void_p, w.BOOL]),
                 (u.BeginPaint, [H, ctypes.POINTER(Paint)]), (u.EndPaint, [H, ctypes.POINTER(Paint)]),
                 (u.FillRect, [w.HDC, ctypes.POINTER(w.RECT), w.HANDLE]), (u.FrameRect, [w.HDC, ctypes.POINTER(w.RECT), w.HANDLE]),
                 (u.DrawTextW, [w.HDC, w.LPCWSTR, I, ctypes.POINTER(w.RECT), w.UINT]), (u.GetDC, [H]), (u.ReleaseDC, [H, w.HDC]),
                 (u.SetCapture, [H]), (u.SetTimer, [H, ctypes.c_size_t, w.UINT, ctypes.c_void_p]), (u.DestroyWindow, [H]),
                 (u.RegisterHotKey, [H, I, w.UINT, w.UINT]), (u.UnregisterHotKey, [H, I]), (u.LoadCursorW, [w.HINSTANCE, ctypes.c_void_p]),
                 (u.CreateWindowExW, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, I, I, I, I, H, w.HANDLE, w.HINSTANCE, ctypes.c_void_p]),
                 (u.SendMessageTimeoutW, [H, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.c_void_p]),
                 (g.SelectObject, [w.HDC, w.HANDLE]), (g.DeleteObject, [w.HANDLE]), (g.SetTextColor, [w.HDC, w.DWORD]),
                 (g.SetBkMode, [w.HDC, I]), (g.GetTextExtentPoint32W, [w.HDC, w.LPCWSTR, I, ctypes.POINTER(w.SIZE)])):
    f.argtypes = types
for f in (u.GetWindow, u.GetParent, u.GetDC, u.BeginPaint, u.LoadCursorW, u.CreateWindowExW, g.SelectObject, g.CreateSolidBrush,
          g.CreateFontW, u.FindWindowW):
    f.restype = w.HANDLE
u.DefWindowProcW.restype = u.SetWindowLongPtrW.restype = LRESULT
u.MonitorFromPoint.restype = w.HANDLE
def new_button():
    return dict(hwnd=None, kind=None, target=None, hot=False, busy='', at=None, size=(0, 0), font=None, scale=0, press=None,
                dragged=False, panel=None, title='', split=0)


BUTTON, STRIP = new_button(), new_button()
EXES = {}


HEAR = dict(on=False, at=0.0)
EDIT_KEYS = [0x08, 0x0D] + list(range(0x21, 0x29)) + list(range(0x30, 0x3A)) + list(range(0x41, 0x5B))


def stop_hearing():
    """FL's plugin window was closed without sending the notes back: the clip's track stops listening to FL."""
    HEAR['on'] = False
    ask_live('unlisten')
    log('FL was closed, so the track plays its own clips again')


# FL only acts on its shortcuts in its own program, so inside Ableton they are passed on while its piano roll is in front.
# name: (key, modifiers for RegisterHotKey, what it does)
KEYS = {'all': (0x41, 2, 'fl'), 'cut': (0x58, 2, 'fl'), 'copy': (0x43, 2, 'fl'), 'paste': (0x56, 2, 'fl'), 'duplicate': (0x42, 2, 'fl'),
        'delete': (0x2E, 0, 'delete'), 'undo': (0x5A, 2, 'undo'), 'redo': (0x59, 2, 'redo'), 'redo2': (0x5A, 6, 'redo'),
        'play': (0x20, 0x4000, 'play')}


def catch_keys(on):
    """Claims those keys while the piano roll is in front, so they do not act on Ableton underneath, and lets them go after."""
    if on != ROLL.get('keys', False):
        ROLL['keys'] = on
        for n, (key, mods, _) in enumerate(KEYS.values()):
            if on:
                u.RegisterHotKey(BUTTON['hwnd'], 10 + n, mods, key)
            else:
                u.UnregisterHotKey(BUTTON['hwnd'], 10 + n)


def shortcut(n):
    key, _, what = list(KEYS.values())[n]
    now = time.time()
    ROLL['hot'] = now
    if what == 'fl':
        short = not u.GetAsyncKeyState(0x11) & 0x8000   # Ctrl is up again already: FL looks at the key itself, so hold it
        if short:
            u.keybd_event(0x11, 0x1D, 0, 0)
            time.sleep(0.04)
        used = fl_key(key)
        if short:
            u.keybd_event(0x11, 0x1D, 2, 0)
        if key != 0x43:
            ROLL['all'] = key == 0x41                   # with every note selected, FL tells a script that none is
        if used and key not in (0x41, 0x43):
            ROLL.update(dirty=True, at=now)
    elif what == 'delete':
        in_turn(save_roll, 'delete')
    elif what == 'play':
        in_turn(ask_live, 'play')
    else:
        in_turn(step_back, what)


def step_back(what):
    """Undo and redo are Ableton's: every edit saved from FL is one step there, and the piano roll follows the clip."""
    if unsaved():
        save_roll()
    if ask_live(what)['ok']:
        show_clip(again=True)


def in_turn(work, *args):
    """Like behind(), but waits for its turn instead of being dropped."""
    threading.Thread(target=swap, args=(work,) + args, kwargs=dict(wait=3), daemon=True).start()


def behind(work, *args):
    """Runs one piece of work on its own thread, unless another is still running."""
    if WORK.locked():
        return False
    threading.Thread(target=swap, args=(work,) + args, daemon=True).start()
    return True


class LastInput(ctypes.Structure):
    _fields_ = [('size', w.UINT), ('tick', w.DWORD)]


def idle():
    """Seconds since the mouse or the computer keyboard was used."""
    i = LastInput(ctypes.sizeof(LastInput), 0)
    u.GetLastInputInfo(ctypes.byref(i))
    return ((k.GetTickCount() - i.tick) & 0xFFFFFFFF) / 1000


def watch(now):
    """Follows Ableton and the piano roll: opens clips, saves edits, notices when the piano roll is closed."""
    r, p, turn = ROLL, w.POINT(), TURN[0]
    u.GetCursorPos(ctypes.byref(p))
    buttons = [u.GetAsyncKeyState(v) for v in (1, 2, 4)]
    held, tapped = any(v & 0x8000 for v in buttons), any(v & 1 for v in buttons)    # tapped: pressed since the last look
    if WORK.locked():
        # dropping the script presses a button too: that is not the user's, any other press on the piano roll is
        if (held or tapped) and not turn % 2 and turn == TURN[0] and not r.get('touched') \
                and u.GetAncestor(u.WindowFromPoint(p), 2) == roll_window():
            r['touched'] = True
        r.update(drain=True, down=False)
        tapped = False
    elif r.pop('drain', False):
        tapped, began = False, r.pop('began', None)
        if began and abs(p.x - began[0]) + abs(p.y - began[1]) > 4:
            r.update(dirty=True, at=now)                # the user went on working during that save: look once more
        if r.get('touched'):
            r.update(dirty=True, at=now, touched=False)
    if held or (p.x, p.y) != r['pos']:
        r.update(pos=(p.x, p.y), still=now)
    resting = now - r['still']
    try:
        stamp = os.stat(path('opened.json')).st_mtime_ns
        if stamp != r['stamp']:
            first, r['stamp'] = r['stamp'] == 0, stamp
            with open(path('opened.json'), encoding='utf-8') as f:
                e = json.load(f)
            wanted = CFG.get('auto') and in_front()[0] == 'live' and idle() < 2      # only if asked for, and never from Push
            if (not first or time.time() - e['at'] < 5) and (wanted or r['title']):
                r['event'] = e
    except (OSError, ValueError):
        pass
    roll = roll_window() if r['title'] or r['event'] else None
    if not (roll and r['title']):
        catch_keys(False)
    if r['title'] and not roll and not WORK.locked():
        behind(finish_roll, True)                       # closed with its own X
        return
    if roll and r['title']:
        under = u.WindowFromPoint(p)
        over = under and u.GetAncestor(under, 2) == roll
        if over and (held or tapped) and not WORK.locked():
            r['all'] = False
        if over and held and not WORK.locked():
            r['down'] = True
        elif (r['down'] or over and tapped) and not held:
            r.update(down=False, dirty=True, at=now)
        mine = u.GetForegroundWindow() == roll
        pressed = [v for v in EDIT_KEYS if u.GetAsyncKeyState(v) & 0x8001]
        if pressed and mine and now - r.get('hot', 0) > 0.6 and not any(u.GetAsyncKeyState(v) & 0x8000 for v in (0x11, 0x12)):
            r.update(dirty=True, at=now)
        catch_keys(mine)
        menu = under and not over and text_of(u.GetAncestor(under, 2), u.GetClassNameW).startswith('T') \
            and is_live(program_of(under))              # one of FL's menus or windows is open over it
        wait = 0.5 if over else 0.2
        if r['dirty'] and not held and not menu and now - r['at'] > wait and resting > min(wait, 0.3) \
                and not dialog_over(roll):
            r['began'] = (p.x, p.y)
            behind(save_by_itself)
            return
    e = r['event']
    if e and not held and resting > 0.3 and not WORK.locked():  # a double-click has ended by then
        r['event'] = None
        if not e['clip']:
            if r['title']:
                behind(finish_roll)
        elif e['changed']:
            if r['title'] and not r['dirty']:
                behind(show_clip, False, True)
        elif e['fl'] or r['title']:
            behind(open_next)


def open_next():
    if ROLL['title'] and unsaved() and roll_window():
        save_roll()
    show_clip(True)


def status(text):
    """What the button says while a swap is running; '' puts its normal label back."""
    BUTTON['busy'] = text
    if BUTTON['hwnd']:
        u.InvalidateRect(BUTTON['hwnd'], None, True)


def program_of(h):
    pid = w.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    if pid.value not in EXES:
        if len(EXES) > 200:
            EXES.clear()
        EXES[pid.value] = exe_of(h)
    return EXES[pid.value]


def in_front():
    """('live' or 'fl', window) when one of the two programs, or a window belonging to it, is in front."""
    h, n = u.GetForegroundWindow(), 0
    while h and n < 8:
        c = text_of(h, u.GetClassNameW)
        if c == FL_CLASS and u.IsWindowVisible(h):
            return 'fl', h
        if c == LIVE_CLASS and is_live(program_of(h)) and ' - Ableton Live' in text_of(h):
            return 'live', h
        h, n = u.GetWindow(h, 4), n + 1
    return None, None


def corner(kind, h, scale):
    """Where the button's right edge and middle belong: beside the window's own buttons, at the top right."""
    a = rect(h)
    if kind == 'roll':                                  # in the piano roll's own title bar, left of its buttons
        return a[2] - int(84 * scale), a[1] + int(13 * scale)
    if kind == 'live':
        c = w.RECT()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(w.HWND(h), 5, ctypes.byref(c), 16)
        left = a[0] + c.left if c.right > c.left > 0 else a[2] - int(150 * scale)
        top = a[1] + (int(8 * scale) if u.IsZoomed(h) else 0)
        return left - int(10 * scale), (top + a[1] + (c.bottom if c.bottom > 10 else int(30 * scale))) // 2
    panel = BUTTON['panel']                             # FL draws its own title bar; its last toolbar panel holds the buttons
    if not panel or panel[0] != h or not u.IsWindowVisible(panel[1]):
        ps = [c for c in children(h) if text_of(c, u.GetClassNameW) == 'TQuickEditToolbarPanel' and u.IsWindowVisible(c)]
        top = min((rect(c)[1] for c in ps), default=0)
        ps = [c for c in ps if rect(c)[1] == top]
        panel = BUTTON['panel'] = (h, max(ps, key=lambda c: rect(c)[2])) if ps else None
    if panel:
        p = rect(panel[1])
        return p[0] - int(8 * scale), (p[1] + p[3]) // 2
    return a[2] - int(90 * scale), a[1] + int(26 * scale)


def wake_ableton(now):
    """FL's plugin takes the keyboard when a set loads, although its window is hidden: hand it back to Ableton."""
    h = u.GetForegroundWindow()
    if h and not WORK.locked() and now - HEAR.get('woke', 0) > 0.5 and text_of(h, u.GetClassNameW) == FL_CLASS and not u.IsWindowVisible(h) \
            and is_live(program_of(h)):
        HEAR['woke'] = now
        live = live_window()
        if live and u.IsWindowEnabled(live) and not u.IsIconic(live):
            u.keybd_event(0xE8, 0, 0, 0)                # a key that means nothing: Windows lets the last typist switch windows
            u.keybd_event(0xE8, 0, 2, 0)
            u.SetForegroundWindow(live)


def tick():
    now = time.time()
    wake_ableton(now)
    if HEAR['on'] and now - HEAR['at'] > 1:
        HEAR['at'] = now
        if not WORK.locked() and not ROLL['title'] and fl_window(True) is None:
            behind(stop_hearing)
    watch(now)
    draw(BUTTON, *in_front())
    front_window, roll = u.GetForegroundWindow(), roll_window() if ROLL['title'] else None
    mine = roll and front_window and is_live(program_of(front_window)) and not u.IsIconic(roll)
    draw(STRIP, 'roll' if mine else None, roll)


def draw(b, kind, h):
    """Puts one button where it belongs, or away."""
    if b['press'] and b['dragged']:
        return
    if kind is None or u.IsIconic(h):
        if b['kind']:
            u.ShowWindow(b['hwnd'], 0)
            b.update(kind=None, at=None)
        return
    if u.IsIconic(b['hwnd']):                           # 'Show desktop' minimises it along with everything else
        u.ShowWindow(b['hwnd'], 4)
        b['at'] = None
    scale = max(1.0, u.GetDpiForWindow(h) / 96)
    if scale != b['scale']:
        if b['font']:
            g.DeleteObject(b['font'])
        b.update(scale=scale, font=g.CreateFontW(-int(13 * scale), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, 'Segoe UI'))
    text, title = b['busy'] or LABEL[kind], ROLL['title'] if kind == 'roll' else ''
    dc, size = u.GetDC(b['hwnd']), w.SIZE()
    old = g.SelectObject(dc, b['font'])
    g.GetTextExtentPoint32W(dc, text, len(text), ctypes.byref(size))
    wide = size.cx + int(22 * scale)
    g.GetTextExtentPoint32W(dc, title, len(title), ctypes.byref(size))
    split = size.cx + int(24 * scale) if title else 0   # the label takes the left part, the button the right part
    g.SelectObject(dc, old)
    u.ReleaseDC(b['hwnd'], dc)
    wide, high = wide + split, int({'live': 22, 'fl': 26, 'roll': 20}[kind] * scale)
    right, middle = corner(kind, h, scale)
    dx, dy = CFG.get('moved', {}).get(kind, (0, 0))
    at = (right - wide + dx, middle - high // 2 + dy, wide, high, text, title)
    p = w.POINT()
    u.GetCursorPos(ctypes.byref(p))
    hot = at[0] + split <= p.x < at[0] + wide and at[1] <= p.y < at[1] + high
    b.update(target=h, split=split, title=title)
    if at != b['at'] or kind != b['kind']:
        b.update(at=at, kind=kind, size=(wide, high))
        u.SetWindowPos(b['hwnd'], -1, at[0], at[1], wide, high, 0x50)
        u.InvalidateRect(b['hwnd'], None, True)
    elif hot != b['hot']:
        u.InvalidateRect(b['hwnd'], None, True)
    b['hot'] = hot


def paint(h):
    b, ps = STRIP if h == STRIP['hwnd'] else BUTTON, Paint()
    dc = u.BeginPaint(h, ctypes.byref(ps))
    wide, high = b['size']
    old = g.SelectObject(dc, b['font'])
    g.SetBkMode(dc, 1)

    def part(x0, x1, fill, edge, ink, text):            # colours are 0xBBGGRR
        r = w.RECT(x0, 0, x1, high)
        for shape, colour in ((u.FillRect, fill), (u.FrameRect, edge)):
            brush = g.CreateSolidBrush(colour)
            shape(dc, ctypes.byref(r), brush)
            g.DeleteObject(brush)
        g.SetTextColor(dc, ink)
        u.DrawTextW(dc, text, -1, ctypes.byref(r), 0x825)
    if b['split']:
        part(0, b['split'], 0x2A2420, 0x2A2420, 0xF2F2F2, b['title'])
    look = (0x3A3A3A, 0x5A5A5A, 0xB0B0B0) if b['busy'] else (0x6BC1FF, 0x6BC1FF, 0x141414) if b['hot'] \
        else (0x43A5F5, 0x43A5F5, 0x141414)             # the orange both programs use
    part(b['split'], wide, *look, b['busy'] or LABEL.get(b['kind'], ''))
    g.SelectObject(dc, old)
    u.EndPaint(h, ctypes.byref(ps))


def save_config():
    with open(CONFIG + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(CFG, f, indent=1)
    os.replace(CONFIG + '.tmp', CONFIG)


def save_moved(kind, dx, dy):
    moved = dict(CFG.get('moved', {}))
    old = moved.get(kind, (0, 0))
    moved[kind] = [old[0] + dx, old[1] + dy]
    CFG['moved'] = moved
    save_config()


# ----------------------------------------------------------------------------------------------- main
WORK = threading.Lock()
NOW = [None]        # what is being done while WORK is locked


def swap(work, *args, wait=0):
    """One press or one step of the piano roll, on a thread of its own so the buttons keep drawing."""
    if not (WORK.acquire(timeout=wait) if wait else WORK.acquire(blocking=False)):
        return
    message = ''
    NOW[0] = work
    try:
        work(*args)
    except Stop as e:
        message = str(e)
    except Exception as e:  # noqa: BLE001
        log('error', repr(e))
        message = 'Something went wrong, and nothing was changed after that point.\n\n%r' % (e,)
    finally:
        status('')
        NOW[0] = None
        WORK.release()
    if message:
        log('told the user:', message.replace('\n', ' '))
        say(message)


def press(kind, h):
    if kind == 'live':
        (in_turn if NOW[0] is finish_roll else behind)(show_clip)   # the next clip may be asked for while the last one closes
    elif kind == 'fl':
        behind(fl_to_live, h)
    elif kind == 'roll':
        behind(finish_roll)


def whole_fl(show=False):
    """The rest of FL Studio, for when its other windows are needed. The next clip hides it again."""
    main = fl_main()
    if main:
        u.ShowWindow(main, 0 if u.IsWindowVisible(main) and not show else 5)


def window_proc(h, msg, wp, lp):
    b = STRIP if h == STRIP['hwnd'] else BUTTON
    try:
        if msg == 0x113:
            tick()
        elif msg == 0x205 and b is STRIP:
            whole_fl()
        elif msg == 0x0F:
            paint(h)
        elif msg == 0x21:
            return 3                                    # never take the keyboard away from the program underneath
        elif msg == 0x312 and wp >= 10:
            shortcut(wp - 10)
        elif msg == 0x312:
            press(*(('roll', None) if ROLL['title'] and roll_window() else in_front()))
        elif msg == 0x201:
            p = w.POINT()
            u.GetCursorPos(ctypes.byref(p))
            b.update(press=(p.x, p.y), dragged=False)
            u.SetCapture(h)
        elif msg == 0x200 and b['press']:
            p = w.POINT()
            u.GetCursorPos(ctypes.byref(p))
            dx, dy = p.x - b['press'][0], p.y - b['press'][1]
            if b['dragged'] or abs(dx) + abs(dy) > 8:   # drag it aside if it covers something
                b['dragged'] = True
                u.SetWindowPos(h, -1, b['at'][0] + dx, b['at'][1] + dy, 0, 0, 0x51)
        elif msg == 0x202 and b['press']:
            p = w.POINT()
            u.GetCursorPos(ctypes.byref(p))
            (x, y), dragged = b['press'], b['dragged']
            b['press'] = None
            u.ReleaseCapture()
            if dragged:
                save_moved(b['kind'], p.x - x, p.y - y)
                b['dragged'] = False
            elif b['kind'] and x >= b['at'][0] + b['split']:
                press(b['kind'], b['target'])
        elif msg == 0x10:
            u.DestroyWindow(h)
        elif msg == 2:
            u.PostQuitMessage(0)                        # closing either window ends the helper
        elif msg == 0x14:
            return 1
        else:
            return u.DefWindowProcW(h, msg, wp, lp)
    except Exception as e:  # noqa: BLE001
        log('window', hex(msg), repr(e))
    return 0


def main():
    u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    other = u.FindWindowW('AbletonFLBridge', None)
    if other:
        if '--replace' not in sys.argv:
            return
        u.PostMessageW(other, 0x10, 0, 0)
        until(lambda: not u.FindWindowW('AbletonFLBridge', None), 5)
        time.sleep(0.3)
    k.CreateMutexW(None, False, 'AbletonFLBridgeHelper')
    if ctypes.get_last_error() == 183:
        return
    proc = PROC(window_proc)
    kind = WndClass(0, proc, 0, 0, None, None, u.LoadCursorW(None, 32649), None, None, 'AbletonFLBridge')
    u.RegisterClassW(ctypes.byref(kind))
    for b in (BUTTON, STRIP):
        b['hwnd'] = u.CreateWindowExW(0x08000088, 'AbletonFLBridge', TITLE, 0x80000000, 0, 0, 10, 10, None, None, None, None)
    h = BUTTON['hwnd']
    *mods, key = [p.strip().upper() for p in CFG['shortcut'].split('+')]
    flags = 0x4000
    for m in mods:
        flags |= MOD[m]
    if not u.RegisterHotKey(h, 1, flags, ord(key)):
        log('shortcut taken by another program, the buttons still work:', CFG['shortcut'])
    u.SetTimer(h, 1, 60, None)
    log('ready on', CFG['shortcut'])
    msg = w.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        u.TranslateMessage(ctypes.byref(msg))
        u.DispatchMessageW(ctypes.byref(msg))
    log('closed')


if __name__ == '__main__':
    main()
