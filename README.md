<!-- SPDX-FileCopyrightText: 2026 puppi3-music -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->

# smc-pad-live

Ableton Live Remote Scripts for the **M-Vave SMC-PAD**: a 16-pad controller with eight knobs, turned into a clip
launcher, mixer, step sequencer, drum pads, scale keyboard and chord player for Live 12.

![The M-Vave SMC-PAD](docs/smc-pad.jpg)

## What you get

Four presets, switched on the controller with **Shift** + pad 1–4. **PAD BANK** flips each one to its second page.

| Preset | Pads | PAD BANK |
|---|---|---|
| 1 | Clip launcher, following Live's coloured session outline | Mixer |
| 2 | Step sequencer: 16 steps of a drum pattern in the selected MIDI clip | Drum pads |
| 3 | Scale keyboard, with knobs on the selected device | Key and scale |
| 4 | Chords, with knobs on the selected device | Key and scale |

The knobs work on every preset. The [user guide](https://puppi3-music.github.io/smc-pad-live/smc-pad-guide.html) shows what every pad, button and knob does.

## Quick start

1. Load the four files in [`presets/`](presets/) onto the controller with MidiSuite, M-Vave's editor.
2. Copy `MVave_SMC_PAD`, `MVave_SMC_KNOBS` and `MVave_SMC_STEPSEQ` into Live's Remote Scripts folder.
3. Restart Live and pick the three scripts as Control Surfaces, each on its own port.

[docs/INSTALL.md](docs/INSTALL.md) has the full steps for macOS and Windows: folder paths, which port goes with
which script, and how to check it worked.

## Requirements

- An M-Vave SMC-PAD over USB
- Ableton Live 12
- MidiSuite, to load the presets

The scripts run on Live's own Python and need nothing else installed.

## Documentation

| Page | For |
|---|---|
| [User guide](https://puppi3-music.github.io/smc-pad-live/smc-pad-guide.html) | Playing: what each preset does |
| [INSTALL.md](docs/INSTALL.md) | Setting up, updating, uninstalling, finding `Log.txt` |
| [HARDWARE.md](docs/HARDWARE.md) | The controller's ports, notes, LEDs and SysEx, as measured |
| [PROBE.md](docs/PROBE.md) | `tools/probe.py`, for testing the controller without Live |
| [DEVELOPMENT.md](docs/DEVELOPMENT.md) | How the three scripts work and share the controller |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Reporting bugs and sending changes |

## Development

The scripts target Live's embedded Python 3.7 and the `_Framework` API. The self-test runs them against stand-ins for
Live, with no Live or controller needed:

```sh
python3 tests/run.py
```

See [DEVELOPMENT.md](docs/DEVELOPMENT.md) before changing the scripts.

## Licence

Code is [AGPL-3.0-or-later](LICENSES/AGPL-3.0-or-later.txt); docs and the photo are
[CC BY-SA 4.0](LICENSES/CC-BY-SA-4.0.txt). Details in [LICENSE.md](LICENSE.md).

This project isn't affiliated with M-Vave or Ableton.
