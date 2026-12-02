<!-- SPDX-FileCopyrightText: 2026 puppi3-music -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->

# The probe: measuring the controller

`tools/probe.py` is a command-line tool that talks to the SMC-PAD directly. It opens the MIDI ports itself, logs
what the controller sends, lights pads, and prints tables. It doesn't use the Remote Scripts and never touches Live
or a set.

Use it when:

- the pads or knobs do nothing in Live, and you want to know whether the controller is sending at all;
- you want to check that the presets loaded (each preset's pads send their own notes);
- you're reporting a hardware finding, or checking one in [HARDWARE.md](HARDWARE.md). Most of that page was
  measured with this tool.

It has been run on Windows only. The macOS and Linux steps below are the standard ones, but nobody has tried the
tool there yet. If you do, say so in an issue, whether it worked or not.

## Setting it up

The probe needs Python 3.8 or later and two MIDI packages, `mido` and `python-rtmidi`, pinned in
`tools/requirements.txt`. (That Python is separate from the one inside Live; the scripts don't need it.) Without the
packages, the probe stops at once and prints the setup commands below.

### Windows

Run the probe through `tools\run_probe.bat`, passing the probe's flags to it:

```bat
tools\run_probe.bat --list
```

The first run makes a Python environment in `tools\venv-midi` and installs the packages there. It tries `py -3`
first, then `python`. Later runs start straight away, and reinstall only when `requirements.txt` has changed. If
setup fails, the window stays open with one of four messages:

| Message says | Do this |
|---|---|
| the folder is on a network path | Map the network folder to a drive letter and run it from there. |
| it couldn't find a Python | Install Python 3.8+ from python.org. The `python` that opens the Microsoft Store is only a placeholder. |
| installing the packages failed | Check the network, or there may be no ready-made package for your Python version (it prints the version). |
| the packages won't import | The MIDI backend is broken on this machine. Delete `tools\venv-midi` and run it again, or try another Python version. |

If the probe itself exits with an error, the window prints the exit code and waits for a key.

### macOS and Linux

Make the environment once, from the repository folder:

```sh
python3 -m venv tools/venv-midi
tools/venv-midi/bin/pip install -r tools/requirements.txt
```

Then run the probe with that environment's Python:

```sh
tools/venv-midi/bin/python tools/probe.py --list
```

The examples below write `probe` for whichever of the two commands applies to you.

### Removing it

The probe writes nothing outside `tools/`. To remove it, delete `tools/venv-midi` (and the tool files, if you like).

## Picking a port

The controller shows up as three input/output pairs ([HARDWARE.md](HARDWARE.md) section 1). The ones that matter:

| | macOS name | Windows name | Carries |
|---|---|---|---|
| Port 1 | `SINCO SMC-PAD-Private` | `SMC-PAD` | the knobs, plain-MIDI pads (preset 2's drums), note repeat |
| Port 2 | `SINCO SMC-PAD-Master` | `MIDIIN2` / `MIDIOUT2` | a copy of port 1 |
| Port 3 | `SINCO Port 3` | `MIDIIN3` / `MIDIOUT3` | the lit pads and the five buttons, and their lights |

Start with `probe --list` to see the exact names on your machine, inputs and outputs separately.

`--port` takes any part of a name, ignoring case. Every mode except `--listen` needs it to match exactly one port;
if it matches none or several, the probe lists the candidates and stops. It never picks one for you.

- **macOS:** a distinctive word is enough: `--port "Port 3"`, `--port Private`, `--port Master`. `--port SINCO`
  matches all three, which is what you want for `--listen`.
- **Windows:** `SMC-PAD` appears in all three names, so on its own it matches all three. That's right for
  `--listen`; for anything else, use a longer piece, in quotes, such as `--port MIDIIN3` (port 3 input),
  `--port MIDIOUT3` (port 3 output), or the full name of port 1 including the number `--list` shows after it.
- **Not a bare number.** `--port 1` is refused: the MIDI backend numbers ports from 0 at the end of each name, so "1"
  would quietly pick the second port.

### Live and the ports

On Windows a MIDI port can be open in only one program. If Live is using it (a Track, Sync or Remote box ticked, or
a Control Surface row set to it, even with nothing playing), the probe can't open it. Quit Live first, or set that
port's rows to None. `--listen` opens what it can and tells you which ports it couldn't.

On macOS, ports are shared, so the probe runs with Live open. For the modes that light pads it's still best to quit
Live, or set the Control Surface rows to None, so the scripts don't repaint over what the probe sends.

## The modes

Each run does one thing, picked with one of these flags:

| Mode | Uses | Answers |
|---|---|---|
| `--list` | nothing | What are the ports called? |
| `--listen` | inputs | What does each control send, and where? |
| `--light` | an output | Does the controller light pads from the computer at all? |
| `--sweep` | an output | Which numbers light something? |
| `--colours` | an output | Which velocity gives which colour? (asks you at each step) |
| `--clear` | an output | Switches every pad off. |
| `--curves` | inputs | What do the VELOCITY 1-4 settings change? (asks you at each step) |
| `--knobs` | an input | Which CC, channel and encoding does each knob send? (asks you at each step) |

Every option is checked before any port opens. A value out of range stops the probe with a message naming the flag
and the allowed range, so you never get halfway through answering questions before it fails.

### Lighting uses LED numbers, not notes

On this project's presets every lit pad has two numbers: the **note** it sends when pressed, and a separate **LED
number** that the computer sends to light it ([HARDWARE.md](HARDWARE.md) 4.2 explains why). `--light`, `--sweep` and
`--colours` send to the number you give them, so give them the LED number. Sending a pad's note lights nothing.

The LED numbers per layout are in [HARDWARE.md](HARDWARE.md) 3.7. For example, preset 1's clip grid sends notes 1-16
and lights at 33-48. The controller only lights numbers that the layout on screen uses, so switch to the right
preset and bank before you send.

### `--list`

```sh
probe --list
```

Prints the input ports, then the output ports. A port being listed says nothing about what it carries.

### `--listen`

```sh
probe --listen --port SINCO               # macOS: all three ports
probe --listen --port SMC-PAD             # Windows: all three ports
probe --listen --port "Port 3" --seconds 30
```

Watches every port that matches `--port` for `--seconds` (default 60). Press every pad and button and turn every knob
both ways; Ctrl+C ends early. Each message is logged as it arrives, with the time and the port. Aftertouch is left
out, as it floods the log.

At the end it prints a summary: one row per port, message type, channel and note or CC, with how many arrived and
which values. Things to read from it:

- **A control with no row sent nothing.** That's normal for SHIFT, PAD BANK and KNOB BANK: the controller keeps them
  to itself.
- **A pad showing only 0 and 127** is a lit pad: it always sends 127 and releases with a note-on at 0, not a note-off.
- **A knob whose values cluster around one point** (63 and 65, say) is a relative encoder, sending a direction per
  click. A wide spread of values means it sends a position instead. The summary adds this hint when it sees CCs.
- **Did the presets load?** Switch presets and press the pads: each preset's pads send different notes
  ([HARDWARE.md](HARDWARE.md) 3.2-3.5 lists them). If every preset sends the same notes, the presets in `presets/`
  aren't on the controller.

### `--light`

```sh
probe --light --port "Port 3" --lo 33 --hi 48           # preset 1, clip grid
probe --light --port MIDIOUT3 --lo 33 --hi 48 --velocity 21 --hold 5
```

Sends a note-on to every number from `--lo` to `--hi` (default 0-127) on `--channel` (default 1), at `--velocity`
(default 127), holds for `--hold` seconds (default 3), then switches them off. It always switches them off, even if
you press Ctrl+C during the hold. Then it asks whether anything lit.

If one pad stays dark in a larger range, test it on its own (`--lo` and `--hi` both set to its LED number) before
deciding it's broken. The probe already spaces its messages 2 ms apart, but the controller can drop the end of a
burst, and the first time this was measured a working pad looked dead.

### `--sweep`

```sh
probe --sweep --port "Port 3"
probe --sweep --port "Port 3" --lo 32 --hi 47 --step 1
```

Finds which numbers light something when you don't know. It lights the range block by block (`--step` numbers at a
time, default 16), holding each block for `--hold` seconds and printing which block is on. Note the block that lit,
then run again over that block with `--step 1`.

### `--colours`

```sh
probe --colours --port "Port 3" --note 33
probe --colours --port "Port 3" --note 33 --velocities all
probe --colours --port "Port 3" --note 33 --velocities 5,21,45,53
```

Lights one pad (`--note` is its LED number) at one velocity after another and waits for you to type what you see.
Enter alone records `?`; `q` stops early and keeps your answers. The pad is switched off at the end, however you stop.

`--velocities` is `coarse` (21 values from 1 to 127, the default), `all` (1-127) or your own comma list. The result
is printed twice: velocity by velocity, then grouped into ranges that gave the same answer. The grouped table is the
one to keep. On this controller the velocity picks a colour from a fixed palette, not a brightness
([HARDWARE.md](HARDWARE.md) 4.5).

### `--clear`

```sh
probe --clear --port "Port 3"
```

Switches off every number 0-127. The pads keep their last colour when Live quits or a run crashes, so this is the way
to get a dark grid back. "Off" here, and everywhere in the probe, is a note-on at velocity 0: the controller ignores
note-offs.

### `--curves`

```sh
probe --curves --port "Port 3" --port2 Private          # macOS
probe --curves --port MIDIIN3 --port2 "SMC-PAD 0"       # Windows: use the names --list shows
```

Measures what the four VELOCITY settings (Shift + pads 9-12) change. It runs four rounds. In each, it asks you to pick
the setting, then to hit one pad about ten times from softest to hardest, then what that pad's light did. `--port2` is
optional: a second input to watch at the same time, so you can compare a lit pad on port 3 with a plain-MIDI pad on
port 1.

It prints, per setting and port, how many hits arrived and the lowest, highest and distinct velocities, then your
notes on the light. If the figures are the same on every setting, the setting doesn't reach that port; on the lit
pads that's expected, as they always send 127.

### `--knobs`

```sh
probe --knobs --port Private                  # macOS
probe --knobs --port "SMC-PAD 0"              # Windows: use the name --list shows
probe --knobs --port Private --banks 1 --count 4
```

Maps every encoder, one at a time. For each bank (`--banks`, default 2) it asks you to switch to that bank with KNOB
BANK, then for each encoder (`--count`, default 8) to turn it a few clicks each way and press Enter. Each knob's
result prints straight away, while your hand is still on it, so a slip is easy to redo. Enter without turning records
the knob as silent; `q` stops and prints what it has so far.

For each knob it shows the channel, the CC, the message count, a few of the values, and a verdict:

| Verdict | Values seen | Means |
|---|---|---|
| relative, centred | all within 8 of 64 | sends clicks; `ENCODER_SCHEME = 'offset64'` in `MVave_SMC_KNOBS/settings.py` (what the presets use) |
| relative, two's complement | all 8 or below, or 120 or above | sends clicks the other way; `ENCODER_SCHEME = 'twos_complement'` |
| relative? | three or fewer values, neither pattern | probably clicks; turn it further and run again |
| absolute | anything else | sends a position on 0-127 |
| `-` | nothing | on another bank, unassigned, or missed |

The final report lists every bank, knob and CC, then the knobs that sent nothing, then any **CLASH**: two knobs
sending the same CC on the same channel in the same bank. The same CC on different channels is not a clash.

The script can't tell the two relative schemes apart by itself ([HARDWARE.md](HARDWARE.md) 6), which is why the
probe names the one it saw.

## Common checks

| Problem | Try |
|---|---|
| Nothing happens in Live at all | `probe --listen` on all ports and press some pads. No rows means the controller isn't sending: check the cable and that it's awake. |
| Pads send, but nothing lights | Switch to preset 1, bank A, then `probe --light --port "Port 3" --lo 33 --hi 48` (Windows: `MIDIOUT3`). If that lights the grid, the controller is fine and the problem is on Live's side; see [INSTALL.md](INSTALL.md). |
| Pads behave as on the factory presets | `probe --listen` and check the notes against [HARDWARE.md](HARDWARE.md) 3.2-3.5. Load the presets again ([INSTALL.md](INSTALL.md) step 1). |
| Knobs do nothing, or jump | `probe --knobs` on port 1 and compare the CCs and verdicts with [HARDWARE.md](HARDWARE.md) 3.6 and 6. |
| The grid stays lit after Live quits | `probe --clear --port "Port 3"`. |

## Options

| Option | Default | Allowed | Used by |
|---|---|---|---|
| `--port` | none | part of a port name | every mode but `--list` |
| `--port2` | none | part of a port name, not the same port | `--curves` |
| `--channel` | 1 | 1-16 | `--light`, `--sweep`, `--colours`, `--clear` |
| `--lo`, `--hi` | 0, 127 | 0-127, `--lo` not above `--hi` | `--light`, `--sweep` |
| `--velocity` | 127 | 0-127 | `--light`, `--sweep` |
| `--hold` | 3 | 0-3600 seconds | `--light`, `--sweep` |
| `--step` | 16 | 1-128 | `--sweep` |
| `--seconds` | 60 | 1-86400 | `--listen` |
| `--banks` | 2 | 1-16 | `--knobs` |
| `--count` | 8 | 1-64 | `--knobs` |
| `--note` | 0 | 0-127 | `--colours` |
| `--velocities` | `coarse` | `coarse`, `all`, or a comma list of 0-127 | `--colours` |

The input modes accept whatever channel arrives and print it on every row; `--channel` only affects what the probe
sends. `probe --help` prints the same list.

## What the probe can't do

- It can't send or read SysEx, so it can't read the controller's state or edit presets ([HARDWARE.md](HARDWARE.md)
  7-8 cover those, measured another way).
- It reports what it sees and assumes nothing from port names. Port 3 is called the "DAW" port in the controller's
  manual, but it doesn't speak Mackie Control.

## Measuring another controller

Six of the modes (`--list`, `--listen`, `--light`, `--sweep`, `--colours`, `--clear`) know nothing about the SMC-PAD
beyond their defaults and the wording of the prompts, so they work for other MIDI controllers too. `--curves` asks
for this controller's Shift + pad settings, and `--knobs` assumes one bank button that moves every encoder (use
`--banks 1` if there is none).
