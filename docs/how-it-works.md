# How it works

Three small programs pass notes to each other through files. Nothing uses the network.

| Part | Runs in | Does |
| --- | --- | --- |
| `ableton/FL_Bridge` | Ableton Live, as a control surface | Reads and writes clips, loads FL Studio's plug-in, points the clip's track at FL while you edit |
| `fl/Ableton Bridge.pyscript` | FL Studio's piano roll | Puts notes into the piano roll and hands them back |
| `helper/bridge_helper.pyw` | Windows, from sign-in | Draws the buttons, catches shortcuts, decides when to load and save |

## Opening a clip

1. The helper asks the control surface for the selected clip.
2. If the set has no FL Studio yet, the control surface adds a track with the preset `FL Studio Bridge`: FL's VST2 plug-in with one
   MIDI Out channel and a detached piano roll.
3. The helper has FL open only the piano roll and keeps the rest of FL hidden.
4. It drops the script on the piano roll, which makes FL run it. The script reads the notes from a file.
5. The clip's track takes its MIDI from FL, so your own instrument plays what you click.

Edits are saved about half a second after you pause. Notes you did not touch stay exactly as they were in Ableton, including chance
and velocity range.

## What we measured

None of this is documented by the makers. It was found by trying, with FL Studio 26.2.2 and Ableton Live 12.4.17.

**FL Studio**

- Piano roll scripts exist since FL Studio 21.1, and `deleteNote` since 21.2.
- Piano roll scripts may read and write files only inside their own folder, and may never rename or delete one.
- A script dropped on the piano roll runs at once.
- While some notes are selected, a script sees only those. Reading then would lose the other notes, so the script lifts the selection
  first and puts it back afterwards.
- A message shown by a script blocks FL. With FL's window hidden nobody can see it, so the script never shows one.
- Inside another program FL ignores its own shortcuts, because it waits for a message (`0xBD00`) that only its own program sends.
  The helper sends it. This also works while FL's main window is hidden.
- The plug-in's MIDI output is port 10.
- FL saves the licence holder's name, scrambled, in every project. `setup/clean_preset.py` takes it out of the preset.

**Ableton Live**

- Scripts can open a plug-in's window since Live 12.4.3.
- Adding a track with an instrument moves the arm button to it. The bridge puts it back.
- Loading FL's plug-in while Live plays dropped 160 to 260 ms of sound, with 4 or 56 busy tracks and with a buffer of 128 or 512 samples.
  So the bridge loads it only while playback is stopped.
- Changing a track's MIDI From while Live plays can drop two buffers. With 56 busy tracks it did so almost every time at 128 samples,
  sometimes at 256 and never at 512; with 4 tracks never. Showing and hiding the piano roll's window dropped nothing.
- Scripts cannot write per-note pan or expression. Pan, Mod X and Mod Y become automation in the clip instead, which Live allows only
  for Session clips.

## Files on your PC

| Where | What |
| --- | --- |
| `%LOCALAPPDATA%\Programs\Ableton FL Bridge` | The program |
| `%LOCALAPPDATA%\Ableton FL Bridge` | `config.json`, `helper.log`, and `backups` with the last 50 versions of edited clips |
| Ableton's User Library, `Remote Scripts\FL_Bridge` | The control surface |
| Ableton's User Library, `Presets\Instruments\Instrument Rack` | The preset `FL Studio Bridge` |
| FL Studio's `Settings\Piano roll scripts` | The script and its exchange folder |

## Settings

`config.json` is read when the helper starts, so sign out and in after a change.

| Name | Meaning |
| --- | --- |
| `shortcut` | The key that does the same as the button. Default `Ctrl+Alt+B` |
| `auto` | `true` also opens the piano roll when you double-click a clip. Default `false` |
| `fl_as` | `plugin`, or `program` to use FL Studio as a separate program |
| `moved`, `roll` | Where you put the buttons and the piano roll |
