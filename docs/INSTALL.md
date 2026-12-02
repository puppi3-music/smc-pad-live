<!-- SPDX-FileCopyrightText: 2026 puppi3-music -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->

# Installing the SMC-PAD scripts

Three things need to be in place: the presets on the controller, the scripts in Live's Remote Scripts folder, and
the ports in Live's settings. This page covers macOS and Windows. Once it's done, the
[user guide](smc-pad-guide.html) shows what each preset does.

## What you need

- An M-Vave SMC-PAD, connected over USB.
- Ableton Live 12.
- MidiSuite, M-Vave's editor, to load the presets onto the controller.
- This repository: on GitHub, **Code → Download ZIP** and unzip it, or `git clone` it.

## 1. Presets on the controller

Open MidiSuite. Import each file from `presets/` and write it to its preset slot:

| File | Preset slot | Gives you |
|---|---|---|
| `presets/preset1-launcher-mixer.spc` | Preset 1 | Clip launcher; **PAD BANK** → mixer |
| `presets/preset2-sequencer-drums.spc` | Preset 2 | Step sequencer; **PAD BANK** → drum pads |
| `presets/preset3-keys.spc` | Preset 3 | Scale keyboard and device knobs; **PAD BANK** → key and scale |
| `presets/preset4-chords.spc` | Preset 4 | Chords and device knobs; **PAD BANK** → key and scale |

Only load files from `presets/`. The files in `reference/` are what the presets are built from, not presets to load.
On the controller, hold **Shift** and press pad 1, 2, 3 or 4 to switch presets.

## 2. Scripts in Live's folder

Copy the three folders `MVave_SMC_PAD`, `MVave_SMC_KNOBS` and `MVave_SMC_STEPSEQ` into Live's Remote Scripts
folder, replacing any older copies:

- **macOS:** `Remote Scripts` inside your User Library, the folder set in Live's **Settings → Library**. By default
  that's `~/Music/Ableton/User Library/Remote Scripts/`. Create the `Remote Scripts` folder if it isn't there.
- **Windows:** `%APPDATA%\Ableton\Live <version>\Preferences\User Remote Scripts\`, where `<version>` is the folder
  that's there, such as `Live 12.1.5`.

Copy the folders themselves, not their contents: you should end up with `…/Remote Scripts/MVave_SMC_PAD/__init__.py`.

| Folder | Runs |
|---|---|
| `MVave_SMC_PAD` | Pads, buttons and lights for presets 1, 3 and 4: clips, the mixer, the keyboard and the chords |
| `MVave_SMC_KNOBS` | The knobs on every preset, preset 2's drum pads and the note repeat on presets 3 and 4 |
| `MVave_SMC_STEPSEQ` | Preset 2's step sequencer |

All three are needed. Then quit and reopen Live: it only reads Remote Scripts when it starts.

## 3. Ports in Live

Open **Settings → Link, Tempo & MIDI** (Preferences on Windows). Fill three Control Surface rows, with the same port
as input and output on each:

| Control Surface | Input and output, macOS | Input and output, Windows |
|---|---|---|
| `MVave_SMC_PAD` | SINCO Port 3 | MIDIIN3 (SMC-PAD) / MIDIOUT3 (SMC-PAD) |
| `MVave_SMC_KNOBS` | SINCO SMC-PAD-Private | SMC-PAD (the first port) |
| `MVave_SMC_STEPSEQ` | SINCO Port 3 | MIDIIN3 (SMC-PAD) / MIDIOUT3 (SMC-PAD) |

Then in the MIDI Ports list below, find the input **SINCO SMC-PAD-Master** (Windows: **MIDIIN2 (SMC-PAD)**), switch on
**Remote** (so you can still map knobs with Cmd+M, or Ctrl+M on Windows) and leave **Track** off. Leave that port out
of the Control Surface rows.

Preset 2's drum pads and note repeat reach your tracks through `MVave_SMC_KNOBS`, on MIDI channel 2. With Track on
for the Master port they'd play twice, and note repeat would ignore the keyboard's key and octave.

## Check it works

Switch to preset 1 with a few clips in the set: the pads should light where there's a clip inside the coloured outline
in Session View. If they don't, look in Live's log. After Live starts, `Log.txt` should hold one line from each
script:

```
MVave_SMC_PAD: loaded (…)
MVave_SMC_KNOBS: loaded (…)
MVave_SMC_STEPSEQ: loaded (…)
```

A script with no `loaded` line didn't start: check its folder is in the right place (step 2) and that it's picked in
a Control Surface row (step 3). Other lines starting with the script's name say what went wrong. The user guide's
"If something's off" section covers the common problems.

### Where `Log.txt` lives

- **macOS:** `~/Library/Preferences/Ableton/Live <version>/Log.txt`. In Finder, use **Go → Go to Folder…** and paste
  the path, as `Library` is hidden.
- **Windows:** `%APPDATA%\Ableton\Live <version>\Preferences\Log.txt`.

Live rewrites the file each time it starts, so copy the lines you need before restarting. When reporting a bug,
attach the lines that mention `MVave` or `SMC`.

## Updating

Copy the three new script folders over the old ones (step 2) and restart Live. If the release notes say the presets
changed, load them onto the controller again (step 1). The port settings stay as they are.

## Uninstalling

Set the three Control Surface rows back to None, quit Live and delete the three folders from the Remote Scripts
folder.
