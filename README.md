<img src="assets/icon.png" width="96" alt="">

# Ableton FL Bridge

Edit Ableton Live clips in FL Studio's piano roll. One button opens only the piano roll, right on top of Ableton, and your changes go
back into the clip while you work.

![Ableton Live with FL Studio's piano roll over its lower half, labelled with the instrument and clip](docs/images/piano-roll.jpg)

- **Just the piano roll.** The rest of FL Studio stays hidden.
- **Your own sounds.** The clip's Ableton instrument plays while you edit.
- **Nothing to save.** Edits reach the clip within about a second. Ctrl+Z works.
- **More than notes.** Velocity, release velocity, pan, Mod X and Mod Y come along.
- **Your gear keeps working.** Keyboards, drum kits and Push stay on their own tracks.

## Download

Get `AbletonFLBridge-Setup` from the [latest release](https://github.com/PatrickKn1/ableton-fl-bridge/releases) and run it. It installs for
your Windows account only and needs no administrator rights.

The installer looks for Ableton Live and FL Studio first, and stops without changing anything if one is missing or too old.

Windows may say it protected your PC, because the installer is not signed. If you downloaded it from this page, choose
**More info**, then **Run anyway**. Each release lists a checksum you can compare.

## What you need

| | Needed | Tested with |
| --- | --- | --- |
| Windows | 10 or 11, 64-bit | 11 |
| Ableton Live | 12.4.3 or newer | 12.4.17 Suite |
| FL Studio | 21.2 or newer, with its VST plug-in | 2026 (26.2.2) Producer Edition |

The VST plug-in is an option in FL Studio's installer. If you don't have it, run that installer again and make sure **VSTi** is selected
under **FL plugin (64bit)**. Without it, the bridge opens the whole FL Studio program instead of just the piano roll.

This is an early version, tested on one PC. Please [tell us](https://github.com/PatrickKn1/ableton-fl-bridge/issues) how it goes on yours.

## Set up Ableton once

1. Restart Ableton and open **Options > Settings**.
2. **Tempo & MIDI:** choose **FL Bridge** in an empty Control Surface row.
3. **Plug-Ins:** set **VST2 Plug-In Custom Folder** to the folder with FL Studio's plug-in, normally `C:\Program Files\Common Files\VST2`,
   and switch on **Use VST2 Plug-In Custom Folder**.

## Use it

1. Select a MIDI clip, or an empty slot on a MIDI track.
2. Click **Edit in FL Studio** at the top right of Ableton, or press Ctrl+Alt+B.
3. Edit, then click **Done**.

The first time in a set this adds a track called FL Studio, which takes a few seconds and interrupts the sound for a moment. If Ableton is
playing, the bridge asks before it stops playback for that. To skip it, drag the preset **FL Studio Bridge** from your User Library into
your template.

There is a [guide with pictures](docs/guide.html) too; the installer puts it in your Start menu.

## Good to know

- FL Studio's C5 is Ableton's C3. It is the same note.
- Pan, Mod X and Mod Y become automation in the clip. Mod X moves the instrument's filter, or Macro 1 of a rack; Mod Y its resonance, or
  Macro 2. Ableton allows this only for clips in Session View.
- In a heavy set with a buffer of 256 samples or less, opening a clip that is not playing can drop a few milliseconds of sound while the
  rest of the set plays. A larger buffer avoids it.
- Slide notes, fine pitch, note repeats and FL's automation curves cannot leave FL Studio.
- The last 50 versions of edited clips are kept in `%LOCALAPPDATA%\Ableton FL Bridge\backups`.
- To remove the bridge, uninstall it in Windows Settings. Your backups stay. Ableton remembers its own settings, so also set the
  **FL Bridge** row back to **None** under **Options > Settings > Tempo & MIDI**.

## More

- [How it works](docs/how-it-works.md), with the settings and what we found out about both programs
- [Contributing](CONTRIBUTING.md), with how to test and build
- [Changelog](CHANGELOG.md)

## Licence

[GPL, version 3 or later](LICENSE). The installer includes Python, under its own
[licence](https://docs.python.org/3/license.html).

Ableton and Live are trademarks of Ableton AG. FL Studio is a trademark of Image-Line. This project is not made, endorsed or supported by
either of them.
