# SPDX-License-Identifier: GPL-3.0-or-later
"""Finds Ableton Live and FL Studio on this PC, and says whether the bridge can work with them.

The installer runs this before it installs anything: python locate.py RESULT.ini
"""
import ctypes
import glob
import os
import re
import sys
import winreg
from ctypes import wintypes as w

LIVE_MIN = (12, 4, 3)       # the first Live whose scripts can open a plug-in's window
FL_MIN = (21, 2)            # piano roll scripts came with 21.1, but they can delete a single note only since 21.2
FL_TESTED = (26,)
PLUGIN = 'FL Studio VSTi.dll'
# For trying out the installer: no-live, no-fl, old-live, old-fl, untested-fl, no-plugin (comma-separated)
PRETEND = set(filter(None, os.environ.get('BRIDGE_PRETEND', '').split(',')))


def numbers(text):
    return tuple(int(n) for n in re.findall(r'\d+', text or '')[:4])


def shown(version):
    return '.'.join(map(str, version))


def file_version(path):
    """The version text inside a program file. Live's numeric version field always says 1.0.0.1, so the text is read."""
    v = ctypes.WinDLL('version')
    size = v.GetFileVersionInfoSizeW(path, None)
    if not size:
        return ()
    data, p, n = ctypes.create_string_buffer(size), ctypes.c_void_p(), w.UINT()
    v.GetFileVersionInfoW(path, 0, size, data)
    if not v.VerQueryValueW(data, '\\VarFileInfo\\Translation', ctypes.byref(p), ctypes.byref(n)) or n.value < 4:
        return ()
    lang, page = ctypes.cast(p, ctypes.POINTER(w.WORD))[:2]
    if not v.VerQueryValueW(data, '\\StringFileInfo\\%04x%04x\\FileVersion' % (lang, page), ctypes.byref(p), ctypes.byref(n)):
        return ()
    return numbers(ctypes.wstring_at(p))


def value(root, key, name, view=winreg.KEY_WOW64_64KEY):
    try:
        with winreg.OpenKey(root, key, 0, winreg.KEY_READ | view) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def uninstall_entries():
    """(name, folder, icon) of every installed program."""
    base = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'
    for root, view in ((winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
                       (winreg.HKEY_CURRENT_USER, 0)):
        try:
            with winreg.OpenKey(root, base, 0, winreg.KEY_READ | view) as k:
                for name in [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]:
                    sub = base + '\\' + name
                    yield tuple(value(root, sub, n, view) or '' for n in ('DisplayName', 'InstallLocation', 'DisplayIcon'))
        except OSError:
            pass


def documents():
    """The Documents folder, also when it was moved or is kept in OneDrive."""
    guid = (ctypes.c_byte * 16)()
    ctypes.OleDLL('ole32').CLSIDFromString('{FDD39AD0-238F-46AF-ADB4-6C85480369C7}', guid)
    p = ctypes.c_wchar_p()
    ctypes.OleDLL('shell32').SHGetKnownFolderPath(guid, 0, None, ctypes.byref(p))
    return p.value


def find_live():
    """(program, version) of the newest Ableton Live, or (None, ())."""
    if 'no-live' in PRETEND:
        return None, ()
    found = set()
    for name, folder, icon in uninstall_entries():
        if name.startswith('Ableton Live'):
            found.add(icon.split(',')[0].strip('"'))
            found.update(glob.glob(os.path.join(glob.escape(folder), 'Program', 'Ableton Live*.exe')) if folder else ())
    found.update(glob.glob(os.path.join(os.environ.get('ProgramData', r'C:\ProgramData'), 'Ableton', 'Live*', 'Program', 'Ableton Live*.exe')))
    programs = [(file_version(p), p) for p in found if p.lower().endswith('.exe') and os.path.isfile(p)]
    version, program = max(programs, default=((), None))
    return program, (11, 3, 0) if 'old-live' in PRETEND else version


def find_fl():
    """(program, version) of FL Studio, or (None, ()). FL keeps the path of the copy used last in the registry."""
    if 'no-fl' in PRETEND:
        return None, ()
    key = r'SOFTWARE\Image-Line\Shared\Paths'
    found = [value(root, key, 'FL Studio') for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)]
    found += sorted(glob.glob(os.path.join(os.environ.get('ProgramW6432', r'C:\Program Files'), 'Image-Line', 'FL Studio*', 'FL64.exe')),
                    key=lambda p: file_version(p), reverse=True)
    program = next((p for p in found if p and os.path.isfile(p)), None)
    if not program:
        return None, ()
    return program, (21, 1, 1) if 'old-fl' in PRETEND else (24, 2, 1) if 'untested-fl' in PRETEND else file_version(program)


def user_library():
    """Ableton's User Library, from the newest Live's own settings."""
    configs = glob.glob(os.path.join(os.environ['APPDATA'], 'Ableton', 'Live *', 'Preferences', 'Library.cfg'))
    for path in sorted(configs, key=lambda p: numbers(p.split('Live ')[-1].split(os.sep)[0]), reverse=True):
        with open(path, encoding='utf-8', errors='replace') as f:
            part = re.search(r'<UserLibrary>.*?</UserLibrary>', f.read(), re.S)
        names = [re.search(r'<%s Value="([^"]*)"' % t, part[0]) if part else None for t in ('ProjectPath', 'ProjectName')]
        if all(names):
            folder = os.path.normpath(os.path.join(*[n[1].replace('&amp;', '&').replace('&apos;', "'") for n in names]))
            if os.path.isdir(folder):
                return folder
    return os.path.join(documents(), 'Ableton', 'User Library')


def fl_scripts():
    """The folder FL Studio reads piano roll scripts from."""
    data = value(winreg.HKEY_CURRENT_USER, r'SOFTWARE\Image-Line\Shared\Paths', 'Shared data')
    return os.path.join(data or os.path.join(documents(), 'Image-Line'), 'FL Studio', 'Settings', 'Piano roll scripts')


def fl_plugin():
    """The folder that holds FL Studio's VST2 plug-in, or None when it was left out of FL's installation."""
    key = r'SOFTWARE\Image-Line\Shared\Paths'
    folders = [value(winreg.HKEY_LOCAL_MACHINE, key, 'VST plugins'), value(winreg.HKEY_CURRENT_USER, key, 'VST plugins'),
               os.path.join(os.environ.get('CommonProgramW6432', r'C:\Program Files\Common Files'), 'VST2')]
    if 'no-plugin' in PRETEND:
        return None
    return next((os.path.normpath(f) for f in folders if f and os.path.isfile(os.path.join(f, PLUGIN))), None)


def check():
    """Everything the installer needs to know. ``stop``: reasons not to install. ``warn``: things to tell first."""
    live, live_version = find_live()
    fl, fl_version = find_fl()
    plugin = fl_plugin() if fl else None
    stop, warn = [], []
    if not live:
        stop.append('Ableton Live was not found on this PC. The bridge needs Ableton Live %s or newer.' % shown(LIVE_MIN))
    elif live_version < LIVE_MIN:
        stop.append('Ableton Live %s is too old. The bridge needs %s or newer.' % (shown(live_version) or '(unknown version)', shown(LIVE_MIN)))
    if not fl:
        stop.append('FL Studio was not found on this PC. The bridge needs FL Studio %s or newer.' % shown(FL_MIN))
    elif fl_version < FL_MIN:
        stop.append('FL Studio %s is too old. The bridge needs %s or newer.' % (shown(fl_version) or '(unknown version)', shown(FL_MIN)))
    elif fl_version < FL_TESTED:
        warn.append('The bridge has only been tested with FL Studio 2026. With FL Studio %s it may not work.' % shown(fl_version))
    if fl and not stop and not plugin:
        warn.append('FL Studio\'s plug-in is not installed, so the bridge would open the whole FL Studio program instead of only its '
                    'piano roll. To add the plug-in, run FL Studio\'s installer again with "VSTi" selected.')
    return dict(live=live or '', live_version=shown(live_version), fl=fl or '', fl_version=shown(fl_version), plugin=plugin or '',
                stop=stop, warn=warn)


def main(path):
    found = check()
    with open(path, 'w', encoding='utf-16') as f:       # what Windows' own .ini functions read without losing letters
        f.write('[found]\n')
        for key, v in found.items():
            f.write('%s=%s\n' % (key, '|'.join(v) if isinstance(v, list) else v))
        f.write('done=1\n')


if __name__ == '__main__':
    main(sys.argv[1])
