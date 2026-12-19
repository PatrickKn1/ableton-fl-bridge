# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes the small private Python that ships with the bridge, so nobody has to install Python: python make_runtime.py FOLDER

It holds the interpreter of the Python that runs this file and only the library modules the bridge uses.
"""
import importlib.util
import marshal
import modulefinder
import os
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OURS = [os.path.join(ROOT, *p) for p in (('helper', 'bridge_helper.pyw'), ('helper', 'ole_drop.py'), ('setup', 'locate.py'), ('setup', 'install.py'))]
NAME = 'python%d%d' % sys.version_info[:2]
BASE = sys.base_prefix


def library_modules():
    """Every standard module the bridge can reach: {name: module}, found by following its imports."""
    out = {}
    for path in OURS:
        finder = modulefinder.ModuleFinder([os.path.join(ROOT, 'helper'), os.path.join(ROOT, 'setup')] + sys.path[1:],
                                           excludes=['tkinter', 'unittest', 'pydoc', 'test', 'multiprocessing', 'asyncio', 'ssl'])
        finder.run_script(path)
        out.update({n: m for n, m in finder.modules.items() if n not in ('__main__', 'ole_drop', 'locate', 'install')})
    return out


def main(folder):
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    modules = library_modules()
    for name in ('pythonw.exe', NAME + '.dll', 'python3.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'):
        shutil.copy2(os.path.join(BASE, name), folder)
    shutil.copy2(os.path.join(BASE, 'LICENSE.txt'), os.path.join(folder, 'PYTHON-LICENSE.txt'))
    for m in modules.values():                              # compiled modules, such as _ctypes
        if m.__file__ and m.__file__.lower().endswith(('.pyd', '.dll')):
            shutil.copy2(m.__file__, folder)
    shutil.copy2(os.path.join(BASE, 'DLLs', 'libffi-8.dll'), folder)
    sources = {m.__file__ for m in modules.values() if m.__file__ and m.__file__.endswith('.py')}
    # some parts are only asked for while running, by compiled code or by name, so packages go in whole
    for package in {os.path.dirname(p) for p in sources if os.path.basename(p) == '__init__.py'} | {os.path.join(BASE, 'Lib', 'encodings')}:
        sources |= {os.path.join(package, f) for f in os.listdir(package) if f.endswith('.py')}
    with zipfile.ZipFile(os.path.join(folder, NAME + '.zip'), 'w', zipfile.ZIP_STORED) as z:
        for path in sorted(sources):
            inside = os.path.relpath(path, os.path.join(BASE, 'Lib')).replace(os.sep, '/')
            with open(path, 'rb') as f:
                code = compile(f.read(), inside, 'exec', dont_inherit=True, optimize=2)
            z.writestr(zipfile.ZipInfo(inside + 'c', (2026, 1, 1, 0, 0, 0)),
                       importlib.util.MAGIC_NUMBER + bytes(12) + marshal.dumps(code))
    with open(os.path.join(folder, NAME + '._pth'), 'w', encoding='ascii') as f:
        f.write(NAME + '.zip\n.\n..\\helper\n..\\setup\n')   # nothing from a Python or a setting on the user's PC gets in
    size = sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder))
    print('%d library files, %.1f MB in %s' % (len(sources), size / 1048576, folder))


if __name__ == '__main__':
    main(sys.argv[1])
