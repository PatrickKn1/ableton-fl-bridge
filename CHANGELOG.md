# Changelog

## 0.9.2

- Loading FL Studio into a set interrupts the sound for a moment. If Ableton is playing, the bridge now asks before it stops playback to do that.

## 0.9.1

- Needs FL Studio 21.2 instead of 21.1: only from 21.2 on can the bridge delete notes when you press Delete in the piano roll.
- The instructions call the control surface FL Bridge, the way Ableton's list shows it.

## 0.9.0

First public version.

- Opens the selected Ableton MIDI clip in FL Studio's piano roll with one button, and shows only the piano roll.
- Saves edits back into the clip while you work, with undo and redo through Ableton.
- Plays the clip's own Ableton instrument while you edit.
- Carries velocity, release velocity, pan, Mod X and Mod Y.
- Leaves MIDI keyboards, drum kits and Push on their own tracks.
- Windows installer that checks for Ableton Live and FL Studio first, and an uninstaller.
