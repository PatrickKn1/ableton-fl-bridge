# Contributing

Bug reports help most when they say which versions of Windows, Ableton Live and FL Studio you use, and include the last lines of
`%LOCALAPPDATA%\Ableton FL Bridge\helper.log`. The log holds track and clip names, so look it over before you post it.

## Working on it

You need Windows, 64-bit Python 3.14 from python.org, Ableton Live and FL Studio.

```powershell
python setup/install.py                              # puts your working copy into Ableton and FL Studio
pythonw helper/bridge_helper.pyw --replace           # starts your copy of the helper instead of the running one
```

Restart Ableton after changing anything in `ableton/`. Changes to the FL script count from the next time it runs, but run
`install.py` first.

## Tests

```powershell
Get-ChildItem tests/test_*.py | ForEach-Object { python $_.FullName }
```

They need neither Ableton nor FL Studio: both are played by stand-ins that copy what we measured in the real programs. When the real
programs turn out to behave differently, change the stand-in first and see the test fail.

## Building the installer

```powershell
powershell -ExecutionPolicy Bypass -File setup/build.ps1
```

This needs [Inno Setup](https://jrsoftware.org/isinfo.php) 6.3 or newer. It runs the tests, makes a small private Python and writes the
installer to `build/`. The version comes from the newest heading in `CHANGELOG.md`.

To see what the installer does on a PC that lacks something, set `BRIDGE_PRETEND` before starting it: `no-live`, `no-fl`, `old-live`,
`old-fl`, `untested-fl` or `no-plugin`, or several with commas.

## Changing the preset

Save it in Ableton, then run `python setup/clean_preset.py SAVED.adg "preset/FL Studio Bridge.adg"`. Never commit a preset straight
from Ableton: it holds your FL Studio licence name and your Windows user name. A test checks for both.

By contributing you agree that your work is released under the GPL, version 3 or later.
