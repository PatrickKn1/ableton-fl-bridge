# SPDX-License-Identifier: GPL-3.0-or-later
"""Drops one file on a window, the way dragging it there by hand would, and puts the mouse back where it was.

FL Studio runs a piano roll script that is dropped on its piano roll, so this needs no shortcut and no set-up.
"""
import ctypes
import threading
import time
from ctypes import wintypes as w

ole = ctypes.OleDLL('ole32')
shell = ctypes.OleDLL('shell32')
u = ctypes.WinDLL('user32', use_last_error=True)
P = ctypes.c_void_p
u.CreateWindowExW.restype = w.HWND
u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [w.HWND, P, P, P]
u.ClipCursor.argtypes = [P]
u.SetCapture.argtypes = u.DestroyWindow.argtypes = [w.HWND]
u.SetLayeredWindowAttributes.argtypes = [w.HWND, w.DWORD, ctypes.c_ubyte, w.DWORD]
u.SetWindowPos.argtypes = [w.HWND, w.HWND] + [ctypes.c_int] * 4 + [w.UINT]
u.PeekMessageW.argtypes = [P, w.HWND, w.UINT, w.UINT, w.UINT]
MOVE, DOWN, UP = 1, 2, 4
shell.SHParseDisplayName.argtypes = [w.LPCWSTR, P, ctypes.POINTER(P), w.ULONG, P]
shell.SHBindToParent.argtypes = [P, P, ctypes.POINTER(P), ctypes.POINTER(P)]
ole.DoDragDrop.argtypes = [P, P, w.DWORD, ctypes.POINTER(w.DWORD)]
ole.CoTaskMemFree.argtypes = [P]
ole.CoTaskMemFree.restype = None


class GUID(ctypes.Structure):
    _fields_ = [('a', w.DWORD), ('b', w.WORD), ('c', w.WORD), ('d', ctypes.c_ubyte * 8)]

    def __init__(self, text):
        super().__init__()
        ole.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(self))


def method(obj, index, *types):
    """Method ``index`` of a COM object, ready to call."""
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(P))).contents
    return lambda *a: ctypes.WINFUNCTYPE(ctypes.HRESULT, P, *types)(table[index])(obj, *a)


QI = ctypes.WINFUNCTYPE(ctypes.c_long, P, P, ctypes.POINTER(P))
REF = ctypes.WINFUNCTYPE(w.ULONG, P)
CONT = ctypes.WINFUNCTYPE(ctypes.c_long, P, w.BOOL, w.DWORD)
FEED = ctypes.WINFUNCTYPE(ctypes.c_long, P, w.DWORD)
DROP, CANCEL, DEFAULT_CURSORS = 0x40100, 0x40101, 0x40102


class Table(ctypes.Structure):
    _fields_ = [('qi', QI), ('add', REF), ('rel', REF), ('cont', CONT), ('feed', FEED)]


class Source(ctypes.Structure):
    _fields_ = [('table', ctypes.POINTER(Table))]


HOW = ['']
TURN = [0]     # goes up when a drop takes the mouse button and again when it is done with it: odd while the press is not the user's


class Aim:
    """Decides when to let go. A real mouse can report a thousand times a second, so counting reports says nothing about where
    the pointer is: it has to have been at the target for several looks in a row, and for a moment."""

    def __init__(self, x, y, looks=5, moment=0.04, near=12):
        self.x, self.y, self.looks, self.moment, self.near = x, y, looks, moment, near
        self.count, self.since = 0, None

    def settled(self, x, y, now):
        if abs(x - self.x) > self.near or abs(y - self.y) > self.near:
            self.count, self.since = 0, None
            return False
        self.since = now if self.since is None else self.since
        self.count += 1
        return self.count > self.looks and now - self.since >= self.moment


def drop_file(path, x, y, seconds=3):
    """Drop ``path`` at screen point (x, y). Returns the drop effect; 0 means the window refused it.

    Windows runs a drag only while a mouse button is held on one of the caller's own windows, so a window nobody can see
    takes the press. It covers every screen for that moment: people move the mouse right after clicking, and the press must
    never reach another program. Gives up after ``seconds``; ``HOW`` then says how far it got.
    """
    ole.OleInitialize(None)
    pidl, parent, child, data = P(), P(), P(), P()
    old, effect, start, held, grip = w.POINT(), w.DWORD(0), time.time(), False, None
    aim, gone, cage = Aim(x, y), [], w.RECT(x - 2, y - 2, x + 3, y + 3)

    def query(this, iid, out):
        out[0] = this
        return 0

    def go_on(this, escape, buttons):
        if escape or time.time() - start > seconds:
            return CANCEL
        p = w.POINT()
        u.GetCursorPos(ctypes.byref(p))
        u.ClipCursor(ctypes.byref(cage))                # the user's hand may go on moving: the pointer stays here until it is done
        if aim.settled(p.x, p.y, time.time()):
            gone.append(1)
            return DROP
        return 0

    table = Table(QI(query), REF(lambda t: 1), REF(lambda t: 1), CONT(go_on), FEED(lambda t, e: DEFAULT_CURSORS))
    source = Source(ctypes.pointer(table))
    done, feeder = threading.Event(), None

    def feed():                                         # the drag loop only turns when the mouse moves
        n = 0
        while not done.wait(0.015):
            n += 1
            u.ClipCursor(ctypes.byref(cage))
            u.SetCursorPos(x + n % 2, y)
            if time.time() - start > seconds + 1:       # last resort: let go, which ends any drag
                u.mouse_event(UP, 0, 0, 0, 0)
                return

    u.GetCursorPos(ctypes.byref(old))
    try:
        shell.SHParseDisplayName(path, None, ctypes.byref(pidl), 0, None)
        shell.SHBindToParent(pidl, ctypes.byref(GUID('{000214E6-0000-0000-C000-000000000046}')), ctypes.byref(parent),
                             ctypes.byref(child))
        kids = (P * 1)(child)
        method(parent, 10, w.HWND, w.UINT, P, P, P, ctypes.POINTER(P))(
            None, 1, kids, ctypes.byref(GUID('{0000010E-0000-0000-C000-000000000046}')), None, ctypes.byref(data))
        HOW[0] = 'the press did not land'
        left, top, wide, high = (u.GetSystemMetrics(n) for n in (76, 77, 78, 79))
        grip = u.CreateWindowExW(0x08080088, 'Static', '', 0x80000100, left, top, wide, high, None, None, None, None)
        u.SetLayeredWindowAttributes(grip, 0, 1, 2)         # 1 of 255: invisible, but it still takes the mouse
        u.SetWindowPos(grip, -1, 0, 0, 0, 0, 0x53)
        msg = w.MSG()
        TURN[0] += 1
        held = True
        u.mouse_event(DOWN, 0, 0, 0, 0)
        while time.time() - start < 1:                  # wait until the press has landed on our own window
            if u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == 0x201 and msg.hWnd == grip:
                    break
                u.DispatchMessageW(ctypes.byref(msg))
            else:
                time.sleep(0.002)
        else:
            return 0
        u.SetCapture(grip)
        u.SetWindowPos(grip, None, -32000, -32000, 0, 0, 0x15)  # out from under the pointer, or it would catch the drop itself
        feeder = threading.Thread(target=feed, daemon=True)
        feeder.start()
        ole.DoDragDrop(data, ctypes.byref(source), 7, ctypes.byref(effect))
        HOW[0] = 'dropped after %.2f s' % (time.time() - start) if gone else 'the drag ended early'
        return effect.value
    finally:
        done.set()
        if held:
            u.mouse_event(UP, 0, 0, 0, 0)
        if feeder:
            feeder.join(1)                              # or it could catch the pointer again after it was let go
        u.ClipCursor(None)
        time.sleep(0.03)
        u.SetCursorPos(old.x, old.y)
        if held:
            u.GetAsyncKeyState(1)                       # forgets that press, so nobody takes it for the user's
            TURN[0] += 1
        if grip:
            u.DestroyWindow(grip)
        for o in (data, parent):
            if o:
                ctypes.WINFUNCTYPE(w.ULONG, P)(ctypes.cast(o, ctypes.POINTER(ctypes.POINTER(P))).contents[2])(o)
        if pidl:
            ole.CoTaskMemFree(pidl)
        ole.OleUninitialize()
