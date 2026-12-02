<!-- SPDX-FileCopyrightText: 2026 puppi3-music -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->

# Working on the scripts

How Live runs the three Remote Scripts, how they divide the controller between them, and the mistakes that cost the
most time because nothing in Live shows them. Read this before changing the scripts; [CONTRIBUTING.md](../CONTRIBUTING.md)
has the steps for sending a change.

The hardware side (ports, notes, LED numbers, the state SysEx) is in [HARDWARE.md](HARDWARE.md). Code comments cite
it by section, as in `docs/HARDWARE.md 4.2`.

## What's where

| Path | What |
|---|---|
| `MVave_SMC_PAD/` | The script on port 3 for presets 1, 3 and 4: clip launcher, mixer, the five buttons, and the keyboard, chord and intro classes |
| `MVave_SMC_STEPSEQ/` | The script on port 3 for preset 2, bank A: the step sequencer |
| `MVave_SMC_KNOBS/` | The script on port 1: the encoders, the controller's state, note repeat and drum pass-through |
| `tests/` | The self-test: `run.py`, the test files, and `standins/`, a fake `Live` and `_Framework` |
| `tools/probe.py` | Measures the controller without Live ([PROBE.md](PROBE.md)) |
| `tools/make_presets.py` | Builds `presets/` from `reference/` |
| `tools/play_intro.py` | Plays the startup intro on the controller without Live |
| `presets/` | The four presets to load onto the controller |
| `docs/` | This page, the install and hardware pages, and the user guide |

Each script folder has a numbers-and-settings module with no logic in it: `midi_layout.py` for PAD, `settings.py` for
the other two. Hardware numbers go there, never inline.

## How Live runs a script

- **Loading.** When Live starts, it imports each folder in the Remote Scripts folder as a Python package. Choosing
  the folder's name in a Control Surface row makes Live call the package's `create_instance(c_instance)`, which here
  returns an instance of the script's class, a subclass of `_Framework`'s `ControlSurface`. `c_instance` is Live's
  handle for that row: the song, MIDI out on the row's output port, the status bar and the log.
- **One input port each.** A Control Surface row has one input and one output. The controller sends the lit pads and
  buttons on port 3 and the encoders on port 1 ([HARDWARE.md](HARDWARE.md) 1), so no single script could see both.
  That is why there are three scripts and not one.
- **Restart after editing.** Live reads the scripts when it starts. After changing code, quit and reopen Live.
  Setting a row to None and back makes a new instance (the old one's `disconnect()` runs first), which is the way to
  test a clean disconnect, but don't count on it to pick up edited code.
- **The interpreter.** Write for Python 3.7, standard library only: Live's embedded Python is what runs this, and
  there is nothing to install packages into. The code uses `%` formatting throughout.
- **The log.** `self.log_message(text)` writes a line to Live's `Log.txt` ([INSTALL.md](INSTALL.md) says where it is).
  Start every line with the script's name, as the existing lines do, so a bug report can be filtered for `MVave`.
  Each script logs one `loaded (rev …)` line at the end of its constructor; if it's missing, the constructor failed.
  The number is `SCRIPT_REVISION`, at the top of the script's main module: raise it by one in every change to that
  script, so a pasted log says which version someone has.

## How the three share the controller

### Who owns what

| | PAD | STEPSEQ | KNOBS |
|---|---|---|---|
| Port | 3 | 3 | 1, input and output |
| Presets | 1, 3, 4 | 2 (bank A) | all |
| Pads and buttons | clip grid, mixer, keyboard, chords, buttons | step pads and its buttons | preset 2's drum pads (passed to the track) |
| Encoders | none | none | all |
| Reads the controller's state | no | no | yes (only port 1 answers the request) |

PAD and STEPSEQ both listen on port 3. Every layout uses notes and LED numbers no other layout uses
([HARDWARE.md](HARDWARE.md) 3.7), so each script handles only its own and hands everything else back to the
framework. The test suite checks that the two scripts' numbers never overlap.

### Finding each other

All three run in the same Python inside Live, and the only link between them is importing the other package by name
at the moment it's needed:

- Each script class keeps a class-level list, `_active_instances`, joined at the end of the constructor and left in
  `disconnect()`. The first entry is the one the others use.
- A script that wants another does `__import__('MVave_SMC_KNOBS.surface', …)` and reads that list. A failed
  import counts as "not loaded". PAD and STEPSEQ look KNOBS up this way; KNOBS finds the other two through
  `MVave_SMC_KNOBS/siblings.py`.
- **Never keep the result.** Live loads the rows in an order no script controls, and a script can be reloaded, which
  makes a new instance. Look the other script up each time.
- **No package imports another at load time.** Each must load and work with the other two missing. That is why
  numbers both sides need (port-3 notes, the encoder decode scheme) are written in each package's settings module,
  and small helpers such as `fault_log.py` exist in every package. The test suite compares the copied numbers, so a
  number changed in one package and not the other fails the tests. The helper copies aren't compared: change them
  together.
- Calls into another script look the method up with `getattr` and run guarded: an older copy of the other script may
  not have it.

### What goes between them

1. **Every port-3 message**, before PAD or STEPSEQ handle it, is passed to KNOBS's `port3_seen(midi_bytes)`. A note
   the last known layout can't send means the controller has switched preset or bank, so KNOBS asks for the state at
   once rather than waiting for its next poll.
2. **KNOBS polls the controller's state** (preset, PAD BANK, VELOCITY) over SysEx on port 1
   ([HARDWARE.md](HARDWARE.md) 7). On a change it tells the others:
   - STEPSEQ: `preset2_shown(up)`, and `velocity_setting_changed(setting, quiet)` for the VELOCITY setting;
   - PAD: `preset_changed(preset)`, and once, on the first reading, `play_intro(show)`;
   - both: `refresh_state()`, one tick apart, the script that owns the new layout last, so its LEDs win if both land.
     The pads keep their colour across a switch ([HARDWARE.md](HARDWARE.md) 4.4), so each script must repaint.
3. **Late loaders.** A PAD or STEPSEQ instance that appears after KNOBS's first reading is caught up once with the
   last reading. PAD also starts its own intro after a timeout, in case KNOBS never reports.
4. **Note repeat targets.** PAD's keyboard and chord classes push the notes each pad plays to KNOBS
   (`keys_changed`, `chords_changed`), so the note repeat arriving on port 1 is translated to the right notes.
5. **The session box.** KNOBS has no box of its own; its navigation encoders move PAD's `session_box`.

Calls that change another script's state (for example `preset_changed`, which can add a Chord device to a track) are
scheduled on that script with its own `schedule_message`, so they run in its context, not in the caller's MIDI
callback.

## `_Framework` pitfalls that fail silently

Each of these has cost a debugging session. None of them raises an error you would see in Live.

- **An exception in a callback switches the script off.** An uncaught exception inside `receive_midi`, a listener or
  a scheduled call can leave the whole surface dead until Live restarts, with nothing in Live's window to say so.
  Wrap every handler, listener and scheduled call the script owns, and send the exception to the script's fault log.
- **Log a fault once.** One track click reaches every surface, and a broken listener fails on every click after
  that. The fault log writes each distinct fault (label, innermost file and line, final message) once and stops after
  32, so the first, useful entry isn't buried. Use the same latching for "this Live has no X" notes, and log
  per-message events once per session at most ("first macro CC: …"), not once per message.
- **The framework calls you before your constructor finishes.** `ControlSurface.__init__` can already call
  `refresh_state()` and the selected-track handler. Set every attribute those touch *before* calling the parent
  constructor, and make them cope with parts that aren't built yet.
- **Build controls inside `component_guard()`.** Controls and components belong to the surface that was in its
  guard when they were made. Made outside it, a control is created without complaint, but its MIDI-map entries (the
  note translations KNOBS uses for note repeat, for one) are never installed.
- **Live only forwards what you ask for.** A script receives a CC in `receive_midi` only if `build_midi_map` asked for
  it (`Live.MidiMap.forward_midi_cc`). Forget one and that knob is simply dead.
- **Pass on what you don't handle.** A message a script doesn't own goes back to the framework's handler unchanged.
  Swallowing it breaks something else quietly. The exception: SysEx replies the script expects but doesn't use
  (preset dumps, write acknowledgements) are dropped, or the framework logs each one as unknown.
- **`schedule_message` drops a falsy argument.** `schedule_message(1, fn, False)` calls `fn()`, not `fn(False)`, and
  preset 0 arrives as no preset at all. Bind the argument into the callable: `partial(fn, False)`.
- **`SliderElement` is for absolute controls only.** The encoders are relative ([HARDWARE.md](HARDWARE.md) 6). Fed
  63/65, a slider parks its target near the middle and jitters. KNOBS decodes the clicks itself.
- **The two relative schemes look alike.** Decoding with the wrong one moves a target 63 steps per click, with no
  error. The scheme is one setting, `ENCODER_SCHEME` in `MVave_SMC_KNOBS/settings.py`.
- **"On" is 127, and 127 isn't a colour you want.** The framework's feedback sends 127 for "lit", which on this
  controller is a palette entry, not "bright" ([HARDWARE.md](HARDWARE.md) 4.5). Map each "on" to the colour you mean
  on the way out.
- **Check the framework's defaults, not just its methods.** Some feedback defaults differ from what you'd guess. The
  mixer's mute LED, for example, lights while the track *is* muted unless the strip is told
  `set_invert_mute_feedback(True)`; the PAD mixer wants the opposite, so it asks.
- **The API differs between Live versions.** Clip colour setters, session offsets (a method on some versions, an
  attribute on others), the extended note API, loop listeners: look each one up with `getattr`, use it if it's
  there, and log once if it isn't. A missing optional feature should cost that feature, not the script.
- **Asserts inside callbacks.** Some framework calls assert on their arguments, such as a negative session offset.
  Inside a MIDI callback that's the first pitfall again. Clamp before calling.
- **Giving a port to a Control Surface takes it away from MIDI mapping.** Live switches off Track and Remote for that
  port, so Cmd/Ctrl+M mappings on it stop working. That's why port 2 stays free ([INSTALL.md](INSTALL.md) step 3).
- **Translated notes are looked up in your own map.** When a script translates a note to another pitch or channel,
  Live matches the result against that script's own controls. A keyboard note translated onto channel 1 once landed
  on a mixer button. Translated notes go to channel 2, which nothing on port 3 uses.

## Lighting the pads

The rules the LED code follows, all measured on the controller ([HARDWARE.md](HARDWARE.md) 4):

- **Light the LED number, not the note.** Every lit pad's LED number is moved off its note (a pad whose LED number
  equals its note can't be switched off). The offsets and tables are in the settings modules.
- **Off is note-on at velocity 0.** The controller ignores note-off, so a clear built from note-offs leaves every pad
  lit.
- **Don't send bursts.** The controller drops the end of a long burst, and a working pad looks dead. Send only the
  LEDs a layout uses, cache what was sent and send changes, and spread full repaints over ticks. STEPSEQ, for
  example, doesn't blank its pads before its first draw: the first draw already sends all sixteen.
- **Velocity picks a palette colour.** Colours in the settings are palette numbers.

## Testing

```sh
python3 tests/run.py            # everything, in about a second
python3 tests/run.py -v         # one line per test
python3 tests/run.py test_pad   # one file
```

The tests run the real script classes against `tests/standins/`: a fake `Live` module and a fake `_Framework`. The
rig in `tests/support.py` hosts a script, feeds it MIDI, ticks the clock and records what it sends, so a test can say
"press this pad, expect these LED messages". `test_config.py` checks the numbers (no two layouts share a note or LED
number, the copies in each package agree); `test_repo.py` checks the files themselves (licence headers, and that
the scripts parse as Python 3.7).

What the fakes can't tell you:

- **They are written from the framework's public behaviour, and kept small.** Where a fake is kinder than the real
  framework (a default it gets "right" for you, an argument it doesn't drop), a script can pass every test and still
  fail in Live. When a change depends on a framework default, check that the fake models Live's real default, and
  test that the script asks for the behaviour itself.
- **Timing and the device.** Burst drops, how a repaint looks, and the SysEx state replies are only real on the
  controller.

Before a pull request, if you have the controller, try in Live: each script logs its `loaded` line; preset 1 lights
the clips inside the coloured outline in Session View; switching presets and banks repaints the grid; the knobs move what they should; quitting
Live and reopening leaves no fault lines in `Log.txt`. Say in the pull request what you tried, or that you couldn't.

## Debugging in Live

1. Look in `Log.txt` for lines starting with the script's name. No `loaded` line: the constructor failed, or the
   script isn't in a Control Surface row. A fault line names the handler (its label) and has the traceback.
2. Faults are written once each. If you're chasing one, restart Live to see it again rather than repeating the action.
3. If nothing arrives at all, take Live out of the question with the probe: `--listen` shows what the controller
   sends, `--light` whether it lights from the computer ([PROBE.md](PROBE.md)).
4. A grid left lit after a crash: `tools/probe.py --clear` on port 3.

## Habits in the code

- Calls into Live's API are guarded with `getattr`, and anything optional degrades to "log once and carry on".
- Comments say *why*: the measurement or the failure that made the code this way, with the `HARDWARE.md` section.
- Every file starts with the SPDX copyright and licence lines: `AGPL-3.0-or-later` for code, `CC-BY-SA-4.0` for docs.
- Keep the three folder names: existing Live setups refer to them.
