# SPDX-License-Identifier: GPL-3.0-or-later
"""Puts the bridge where Ableton and FL Studio look for it, or takes it out again with --remove.

The installer runs this after copying the files. For development, run it by hand after changing anything.
"""
import hashlib
import json
import os
import shutil
import sys
import traceback

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'setup'))
import locate  # noqa: E402

HOME = os.environ.get('BRIDGE_HOME') or os.path.join(os.environ['LOCALAPPDATA'], 'Ableton FL Bridge')     # settings, log, backups
CONFIG = os.path.join(HOME, 'config.json')
YOURS = dict(shortcut='Ctrl+Alt+B', fl_as='plugin', auto=False, moved={}, roll=None)        # kept when the bridge is updated
PRESET = 'FL Studio Bridge.adg'


def read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1)
    os.replace(path + '.tmp', path)


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def places():
    library, scripts = locate.user_library(), locate.fl_scripts()
    return dict(surface=os.path.join(library, 'Remote Scripts', 'FL_Bridge'),
                preset=os.path.join(library, 'Presets', 'Instruments', 'Instrument Rack', PRESET),
                script=os.path.join(scripts, 'Ableton Bridge.pyscript'), fl_data=os.path.join(scripts, 'Ableton Bridge data'))


def put_in():
    found, to = locate.check(), places()
    if found['stop']:
        raise SystemExit('\n'.join(found['stop']))
    old = read_json(CONFIG)
    for folder in (HOME, to['surface'], to['fl_data'], os.path.dirname(to['preset'])):
        os.makedirs(folder, exist_ok=True)
    for name in ('__init__.py', 'bridge_core.py'):
        shutil.copyfile(os.path.join(ROOT, 'ableton', 'FL_Bridge', name), os.path.join(to['surface'], name))
    write_json(os.path.join(to['surface'], 'paths.json'), dict(
        data=HOME, helper=os.path.join(ROOT, 'helper', 'bridge_helper.pyw'),
        pythonw=os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')))
    with open(os.path.join(ROOT, 'fl', 'Ableton Bridge.pyscript'), encoding='utf-8') as f:
        script = f.read().replace('@DATA@', to['fl_data'])          # FL lets scripts use files only in its scripts folder
    with open(to['script'], 'w', encoding='utf-8', newline='\n') as f:
        f.write(script)
    ours = os.path.join(ROOT, 'preset', PRESET)
    if not os.path.exists(to['preset']) or sha(to['preset']) == old.get('preset_sha'):      # a preset you changed is left alone
        shutil.copyfile(ours, to['preset'])
        old['preset_sha'] = sha(ours)
    write_json(CONFIG, dict({k: old.get(k, v) for k, v in YOURS.items()}, data=HOME, fl_data=to['fl_data'], script=to['script'],
                            fl=found['fl'], live=found['live'], preset_sha=old.get('preset_sha')))
    return to


def take_out():
    """Removes what put_in() placed. Backups of edited clips stay, and so does a preset that was changed."""
    to, old = places(), read_json(CONFIG)
    for folder in (to['surface'], to['fl_data']):
        shutil.rmtree(folder, ignore_errors=True)
    for path in (to['script'], to['preset'] if os.path.exists(to['preset']) and sha(to['preset']) == old.get('preset_sha') else ''):
        if path and os.path.exists(path):
            os.remove(path)
    for name in os.listdir(HOME) if os.path.isdir(HOME) else ():
        if name != 'backups':
            os.remove(os.path.join(HOME, name))
    for folder in (os.path.join(HOME, 'backups'), HOME):
        if os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)


def main(args):
    """Exit code 0 when all went well. ``--report FILE`` writes the reason when it did not, for the installer to show."""
    report = args[args.index('--report') + 1] if '--report' in args else None
    try:
        if '--remove' in args:
            take_out()
        else:
            put_in()
        return 0
    except (Exception, SystemExit) as e:  # noqa: BLE001
        text = str(e) if isinstance(e, SystemExit) else traceback.format_exc()
        if report:
            with open(report, 'w', encoding='utf-8-sig') as f:
                f.write(text)
        elif sys.stderr:
            print(text, file=sys.stderr)
        return 1


if __name__ == '__main__':
    code = main(sys.argv[1:])
    if sys.stdout and not code:
        print('taken out' if '--remove' in sys.argv else '\n'.join('%s -> %s' % p for p in places().items()))
    sys.exit(code)
