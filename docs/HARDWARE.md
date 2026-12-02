<!-- SPDX-FileCopyrightText: 2026 puppi3-music -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->

# Hardware facts: M-Vave SMC-PAD

What the controller sends, what it accepts, and how its settings and state can be read and written. Every value
here was observed on one unit with the presets in `presets/`. Statements marked **Unconfirmed** are inferences that
have not been tested; build so that they can be wrong.

Code comments cite this file by section number ("docs/HARDWARE.md 4.2"), so keep the numbering stable.

Numbering in this file: MIDI channels are 1-16 as a person counts them unless a value is written as "0-based".
Presets are 1-4 and PAD BANK positions A/B as printed on the device; the state block counts both from 0.
"Tick" means one of Live's display ticks (`schedule_message` units), about 100 ms.

## 1. Ports

The controller shows up as three independent input/output pairs.

| Port | macOS name | Windows name | Device → host | Host → device |
|---|---|---|---|---|
| 1 | `SINCO SMC-PAD-Private` | `SMC-PAD` | encoder CCs; plain-MIDI pad notes; note repeat; the state SysEx (section 7) | the state/config SysEx only. LEDs ignore it. |
| 2 | `SINCO SMC-PAD-Master` | `MIDIIN2` / `MIDIOUT2` | the same notes and CCs as port 1 (a mirror), no SysEx | nothing useful. LEDs ignore it. |
| 3 | `SINCO Port 3` | `MIDIIN3` / `MIDIOUT3` | lit (MCP-type) pad notes and the five buttons | pad and button LED colours |

- Encoders never arrive on port 3. Lit pads never arrive on ports 1 or 2. So no single port carries both the lit
  grid and the knobs, and since a Remote Script has one input port, the pads and the knobs need separate scripts:
  `MVave_SMC_PAD` and `MVave_SMC_STEPSEQ` on port 3, `MVave_SMC_KNOBS` on port 1.
- Ports 1 and 2 carry identical CC numbers and message counts.
- Only port 1 answers the state request (section 7). The script that polls it needs port 1 as its output as well
  as its input.
- Which port a pad uses follows its assignment type in the preset: MCP-type pads go to port 3, are fixed at
  velocity 127 and can be lit; plain-MIDI pads go to ports 1 and 2, are velocity-sensitive and cannot be lit with
  note-ons. **Unconfirmed** as the mechanism (the one-pad experiment has not been run), but every measurement so
  far fits it.
- On Windows a port can be open in one process only; a probe tool must run with Live closed or the port released.
  On macOS (CoreMIDI) ports are shared.
- On Windows, "SMC-PAD" is a substring of all three port names, so name matching by substring is ambiguous there.
- Linux has not been tested.

## 2. Messages from the pads and buttons (port 3)

- Channel 1 (0-based 0, `CONTROL_CHANNEL` in the scripts) for every pad and button on every preset.
- Press: note-on, velocity 127 every time, however hard the pad is struck.
- Release: note-on with velocity 0. The device never sends note-off (`0x80`).
- The five buttons above the grid use the same press/release encoding.
- The notes are not Mackie Control numbering, despite port 3 being the "DAW" port. Each preset sets its own notes;
  nothing is fixed by the device.
- SHIFT sends nothing on any port. The firmware keeps it for Shift + pad combinations (preset select, VELOCITY,
  transpose, octave). SHIFT also has no host-reachable LED. There is no spare modifier key: a "hold to modify"
  feature has to use one of the five buttons.
- PAD BANK and KNOB BANK send nothing either.

## 3. Per-preset map

A preset is selected with Shift + pad 1-4. Each preset has two pad layouts, flipped by PAD BANK (A and B), two
knob banks, flipped by KNOB BANK, and its own five button notes. PAD BANK has exactly two positions.

The device numbers its pads bottom-up: PAD1 is bottom-left, PAD4 bottom-right, PAD13 top-left. The grids below are
drawn as the device is seen from the front, top row first. Each cell is `note / LED number`; `-` means the pad
cannot be lit.

### 3.1 Buttons

| Button (left to right as labelled) | Presets 1, 3, 4 | Preset 2 |
|---|---|---|
| Play | 17 | 117 |
| Stop | 18 | 118 |
| Record | 19 | 119 |
| `<` | 20 | 120 |
| `>` | 21 | 121 |

Button LED numbers, from the presets: on presets 1, 3 and 4 only Play (17) and Record (19) have one, equal to their
note; Stop and the arrows have none. On preset 2 all five have one, equal to their own note (117-121).
**Unconfirmed**: that the button record's last byte really is its LED number (it fits what lit and what stayed
dark), and whether button LEDs take the palette or are just on/off. A button only shows host colours if its
feedback option is on in the M-Vave editor; with it off, the button lights itself while held and ignores the host.

### 3.2 Preset 1: clip launcher (A) and mixer (B)

Bank A, the clip grid. Note 1 is top-left: the notes run in reading order. In `CLIP_GRID_NOTES`, the first tuple
`(1, 2, 3, 4)` is therefore the top row of the device.

```
  1/33    2/34    3/35    4/36      <- top
  5/37    6/38    7/39    8/40
  9/41   10/42   11/43   12/44
 13/45   14/46   15/47   16/48      <- bottom (PAD1 = 13)
```

Bank B, the mixer (one column per track of the session box, track 1 on the left):

```
 49/85   50/86   51/87   52/88      <- top: track on/off
 53/89   54/90   55/91   56/92         solo
 57/93   58/94   59/95   60/96         arm
 61/97   62/98   63/99   64/100     <- bottom: stop clip
```

### 3.3 Preset 2: step sequencer (A) and drum pads (B)

Bank A, the steps. Reading order, top-left first:

```
101/69  102/70  103/71  104/72      <- top
105/73  106/74  107/75  108/76
109/77  110/78  111/79  112/80
113/81  114/82  115/83  116/84      <- bottom
```

Bank B is plain MIDI: it plays a Drum Rack directly and cannot be lit. Notes 36-51, PAD1 (bottom-left) = 36,
rising left to right then upwards like Live's Drum Rack. These arrive on ports 1 and 2 (not port 3), velocity
sensitive, on channel 10. Channel 1 has also been seen for them; which one the presets really send was not pinned
down, so accept both. On VELOCITY 4 they sent 127 for every strike.

```
 48/-    49/-    50/-    51/-       <- top
 44/-    45/-    46/-    47/-
 40/-    41/-    42/-    43/-
 36/-    37/-    38/-    39/-       <- bottom (PAD1 = 36)
```

### 3.4 Preset 3: keyboard (A) and its settings page (B)

Here PAD1 (bottom-left) has the lowest number. These are the values of `KEYS_NOTES`/`KEYS_LEDS` and
`SETTINGS_NOTES`/`SETTINGS_LEDS`, PAD1 first.

```
Bank A                                  Bank B
 97/13   98/14   99/15  100/16           34/61   35/62   36/63   37/64
 93/9    94/10   95/11   96/12           30/57   31/58   32/59   33/60
 89/5    90/6    91/7    92/8            26/53   27/54   28/55   29/56
 85/1    86/2    87/3    88/4            22/49   23/50   24/51   25/52
```

### 3.5 Preset 4: chords (A) and its settings page (B)

PAD1 first again; these are `CHORDS_NOTES`/`CHORDS_LEDS` and `CHORDS_SETTINGS_NOTES`/`CHORDS_SETTINGS_LEDS`. The
settings page uses three separate runs because the other numbers on port 3 are taken.

```
Bank A                                  Bank B
 77/113  78/114  79/115  80/116          82/66   83/67   84/68  122/123
 73/109  74/110  75/111  76/112          46/30   47/31   48/32   81/65
 69/105  70/106  71/107  72/108          42/26   43/27   44/28   45/29
 65/101  66/102  67/103  68/104          38/22   39/23   40/24   41/25
```

### 3.6 Encoders

Eight encoders in a block two wide and four tall, numbered bottom-up like the pads: encoder 1 bottom-left,
encoder 2 bottom-right, encoder 7 top-left. KNOB BANK switches all eight between bank 1 and bank 2; a mapping on
one bank does nothing while the other is selected. All encoders on all presets are relative (section 6). All send
on channel 1 (0-based 0), on ports 1 and 2.

| Encoder (position) | Bank 1, presets 1-2 | Bank 2, preset 1 | Bank 2, preset 2 | Bank 1, presets 3-4 | Bank 2, presets 3-4 |
|---|---|---|---|---|---|
| 7 (top-left) | 1 | 9 | 9 | 21 | 29 |
| 8 (top-right) | 2 | 10 | 10 | 22 | 30 |
| 5 | 3 | 11 | 11 | 23 | 31 |
| 6 | 4 | 12 | 12 | 24 | 32 |
| 3 | 5 | 13 | 13 | 25 | 33 |
| 4 | 6 | 14 | 14 | 26 | 34 |
| 1 (bottom-left) | 7 | 17 | 15 | 27 | 35 |
| 2 (bottom-right) | 8 | 18 | 16 | 28 | 36 |

So in panel reading order (top-left first) presets 1 and 2 send CC 1-8 on bank 1 and CC 9-14 then the bottom
pair on bank 2; presets 3 and 4 send CC 21-28 then 29-36. The CC numbers were chosen so that no CC means two things
across presets:

| CCs | Sent by |
|---|---|
| 1-14 | presets 1 and 2 |
| 15-16 | preset 2 only (bank 2 bottom pair) |
| 17-18 | preset 1 only (bank 2 bottom pair) |
| 21-36 | presets 3 and 4 |

These numbers are configuration, not hardware: an earlier reading of the same unit, before it was reprogrammed,
had different CCs and mostly absolute encoders. Wiring controls in CC order rather than panel order scatters them.

### 3.7 Who owns which number on port 3

Every layout uses notes and LED numbers no other layout uses, so a press identifies the layout it came from (see
7.5) and an LED write for one layout cannot land on another's pads.

| Layout (preset, bank) | Notes | LED numbers |
|---|---|---|
| 1A clips | 1-16 | 33-48 |
| 1B mixer | 49-64 | 85-100 |
| 2A steps | 101-116 | 69-84 |
| 2B drums | 36-51 (ports 1/2 only) | none |
| 3A keyboard | 85-100 | 1-16 |
| 3B key/scale settings | 22-37 | 49-64 |
| 4A chords | 65-80 | 101-116 |
| 4B key/scale settings | 38-48, 81-84, 122 | 22-32, 65-68, 123 |
| buttons, presets 1/3/4 | 17-21 | 17, 19 |
| buttons, preset 2 | 117-121 | 117-121 |

Notes free on port 3 across all presets: 0, 123-127. The encoders' CCs never appear on port 3.

## 4. Pad LEDs (host → port 3)

### 4.1 How to light a pad

Send a note-on on port 3 to the pad's **LED number** (not its note). The velocity picks a colour from a fixed
palette in the firmware. It is not a brightness, and it ignores the colour configured for the pad in the editor.

- The channel does not matter for colour: green sent on each of channels 1-16 lit the same green. The scripts send
  on channel 1 (`CONTROL_CHANNEL`).
- Off is note-on with velocity 0. A note-off (`0x80`) is silently ignored, so a "clear" built from note-offs leaves
  every pad lit. `_Framework`'s note-button `send_value` already sends note-on with the value as velocity,
  including 0, so it works as is.
- A note-on to a number that the current layout doesn't use as an LED number does nothing.
- Pads never recolour themselves when struck, and a host colour survives a strike: set a colour once and it stays.
- The VELOCITY setting (Shift + pad 9-12) does not change LED colours.

### 4.2 The LED-offset quirk

Each pad in a preset has an LED number separate from its note. In M-Vave's own editor exports the two are equal,
which hides the difference. **A pad whose LED number equals its own note cannot be switched off**: at velocity 0
it shows white. With the LED number moved off the note, velocity 0 is dark. So every lit pad in `presets/` has its
LED number elsewhere (table 3.7), and the scripts must light the LED number.

For the clip grid this is note + `PAD_LED_OFFSET` (32): notes 1-16 light at 33-48. The mixer is note + 36
(49-64 → 85-100). The step grid is note − 32 (101-116 → 69-84). The keyboard and chords pages have no single
offset; use the tables.

### 4.3 Sending pace

Sending note-ons to all 128 numbers in one tight burst overruns the device's input buffer and some pads stay dark
(the first bulk test made pad 16 look broken; on its own it lit fine). Send only the LEDs a layout uses, and spread
full repaints over ticks rather than sending two full repaints back to back. Do not conclude a pad is dead from a
bulk write.

### 4.4 Pads keep their colour across a switch

The device neither clears nor redraws the pads when the preset or PAD BANK changes: each pad keeps whatever colour
it last showed, even though it now belongs to another layout. Nothing arrives on port 3 when this happens. So after
every preset or bank change, the script owning the new layout must repaint all of its LEDs, and the repaint must
land after any other script's (section 7.5).

### 4.5 Palette (velocity → colour)

Colour names are a description by eye from two surveys, one from phone photos and one with pads side by side;
they are good for picking and ordering colours, not as measurements. Where the two disagree, the side-by-side
survey is given.

| Vel | Colour | Vel | Colour | Vel | Colour |
|---|---|---|---|---|---|
| 0 | off | 22-23 | bright blue (as 21) | 45 | warm white |
| 1-2 | pastel orange | 24 | light purple | 46 | yellow (the true yellow) |
| 3 | yellow-white | 25 | lavender-white | 47 | pale mint-aqua |
| 4 | yellow-lime | 26 | violet, strong | 48 | pale sky / blue-white |
| 5 | green | 27 | blue-white | 49, 51 | periwinkle |
| 6 | turquoise | 28 | pale pink | 50 | light blue |
| 7 | cyan-sky (looks like 20) | 29-30 | pinkish white | 52 | lavender-violet |
| 8 | cold white-blue | 31-32 | pale blue | 53 | pale periwinkle |
| 9 | periwinkle | 33 | white | 54 | pale lilac |
| 10 | white-blue | 34 | pale cyan | 55 | pale blue |
| 11 | blue-violet | 35-39 | pale periwinkle → blue-violet (38 pale lavender) | 56 | pink, nearly as deep as 14 |
| 12 | pink / orchid | 40 | white | 57 | pale pink |
| 13 | white | 41 | pale blue | 58 | pale lilac |
| 14 | red-pink (the nearest to red) | 42, 44 | lavender | 59 | apricot |
| 15 | orange | 43 | pale pink-lavender | 60 | pale yellow-green |
| 16 | pastel pink-orange | | | 61 | pale mint |
| 17 | yellow, pale | | | 62 | sky blue, as strong as 21 |
| 18 | pastel green | | | 63 | cornflower |
| 19 | absinth green | | | 64-112 | one flat blue, no variation |
| 20 | turquoise / teal | | | 113 | pale lavender |
| 21 | bright blue | | | 114-125 | repeat 53-63 and 113 in order |

126 and 127 lit nothing on MCP pads configured magenta (an older reading saw 127 as green on pads configured
green). On host-lit pads, nothing above 63 is useful.

Practical consequences:
- The vivid colours are 1-24 plus 26, 46, 56, 59, 62, 63. Everything else is pale or a repeat.
- There is no saturated red; 14 is the closest. 14 and 15 sit next to each other in the hue cycle and can be hard
  to tell apart.
- Well-separated anchors: 0 off, 5 green, 14 red-pink, 15 orange, 21 blue, 24 light purple, 40 white.
- Side by side, these fourteen can all be told apart at once: 14, 5, 46, 21, 24, 19, 28, 26, 60, 47, 16, 1, plus
  15 and 40. A design needing more has to reuse one.
- Pairs that blur: 6 and 20 with 21 (and 62 with all three: there is one usable blue); 56 with 14; 12 with 26 and
  with 28; 4 with 46; 59 with 15. 9, 63, 18, 3 and 54 each look like one of the fourteen.
- Pale pinks (28, 57) read as white on a moving display.
- There is no dim version of a colour and no blink: neither velocity nor channel gives one.

### 4.6 Per-pad RGB (not used by the presets)

The RGB stored for each pad in the preset can be changed live by writing the preset memory (section 8.5). It takes
effect at once and is not saved to flash. But only plain-MIDI pads show it; MCP (host-lit) pads use the palette
only. Full RGB would mean plain-MIDI pads on ports 1/2, lit by memory writes. Not tried; listed only as a known
possibility.

## 5. Preset file layout (`.spc`)

`tools/make_presets.py` builds the four presets; the scripts don't read these files. This is here so the numbers
above can be traced to bytes. One file is one preset, 3539 bytes, no header:

| Offset | Records × size | Content |
|---|---|---|
| 0 | 5 × 23 | buttons: byte 0 = `05`, byte 2 = the note sent, byte 22 = LED number (`ff` = none, **Unconfirmed**) |
| 115 | 16 × 6 | encoders, bank 1 records 0-7 then bank 2 records 8-15, record *r* of a bank = encoder *r*+1: type, `02`, `00`, CC, two data bytes |
| 211 | 128 × 26 | pads: flag, type, note, `00`, velocity, R, G, B, LED number, zeros |

- Encoder type 3 = relative CC, data bytes = the values sent per anticlockwise/clockwise click (`3f 41`, 63/65).
  Type 0 = absolute CC, data bytes = min/max.
- Pad flag `04` = MCP (port 3, lit, fixed velocity), `00` = plain MIDI (ports 1/2, LED byte `ff`).
  The velocity byte is fixed at `7f`: that is why lit pads always send 127.
- PAD BANK A is records 32-47 and B is records 48-63, each in PAD1-first (bottom-up) order. Records 112-127 hold the
  same factory notes as 48-63; the presets write layout B to both.

## 6. Relative encoders

Every encoder is set to relative, binary offset around 64:

| Value | Meaning |
|---|---|
| 63 | one click anticlockwise (−1) |
| 64 | no movement |
| 65 | one click clockwise (+1) |

So a value *v* means *v* − 64 steps. Only ±1 has been seen.

The other common relative scheme, two's complement (1 = +1, 127 = −1), cannot be told apart from this one by
looking at values: 63 is −1 here and +63 there. If a script offers both, it must be a setting, and every script
decoding these encoders must use the same one. Decoding with the wrong scheme moves a target by 63 per click
without any error.

Relative matters because the targets (session box position, device parameters) are also moved by the mouse and
keyboard; an absolute encoder's stored position would jump the target on the next touch. `_Framework`'s
`SliderElement` reads only absolute values: fed 63/65 it parks the target near the middle and jitters, silently.

When a click is applied to a continuous Live parameter, a step of range / 127 gives exactly one unit per click on
a 0-127 rack macro; range / 128 never lands on integers.

## 7. State: reading the preset, bank and VELOCITY setting

Nothing on port 3 reveals a preset or PAD BANK change, and SHIFT, PAD BANK and KNOB BANK send nothing. The state is
read over the editor's SysEx protocol on port 1.

### 7.1 The state block

A 12-byte block (memory type 4) holds the controller's live settings. Known bytes, by offset in the block (and by
offset in the unpacked reply packet, section 8.3):

| Block offset | Reply byte | Meaning | Values |
|---|---|---|---|
| `08` | 22 | VELOCITY setting | 0-3 = VELOCITY 1-4 (Shift + pad 9-12) |
| `0A` | 24 | preset | 0-3 = presets 1-4 |
| `0B` | 25 | PAD BANK | 0 = A, 1 = B |

The others are unknown. Each value changes the moment the setting is changed on the device. Preset 4 reading 3 was
seen in Live, not on a capture.

### 7.2 Reading it

Send this on port 1 (the read of type 4, address 0, 12 bytes):

```
F0 00 32 0D 41 00 00 00 02 00 00 00 00 40 01 00 00 6F 01 F7
```

The device answers on port 1 within about 0.1-1.4 ms with a 33-byte message starting `F0 00 32 0D 21 01`. Ports 2
and 3 don't answer. Polling every 50 ms saw every switch the moment it happened. Each request and reply blinks
Live's MIDI activity lights, so a slower steady poll (every 2 ticks, ~0.2 s) is kinder to the eye. Switches tend to
come in runs, so polling every tick for a few seconds after a detected switch catches the ones that follow.

An example reply (preset 1, bank A, VELOCITY 2):

```
F0 00 32 0D 21 01 00 00 02 00 00 00 00 40 01 00 00 78 00 48 21 00 00 00 01 00 02 04 00 00 20 0F F7
```

The raw bytes 28-31 change with the state, but not only with it (the VELOCITY setting moves them too): always
unpack and read reply bytes 22, 24 and 25, never the packed bytes.

### 7.3 Does the device send it unprompted?

Unclear. One capture saw the same 33-byte status about once a second with nothing asking (possibly something on the
computer polling); another, with Live idle, saw exactly one per Live display tick and no separate beat; and after
Live and the editor quit, all three ports went silent, switches included. Don't rely on an unprompted status. A
preset switch is also followed, ~0-5 ms after the next status, by a dump of the whole preset (28 SysEx messages of
1173 bytes and one of 88, about 150 ms); PAD BANK sends no dump. Treat any other SysEx starting `F0 00 32` as the
device talking and ignore it quietly.

### 7.4 Writing it

One byte of the state block is written with the write command, and the device switches at once and replies OK on
port 1 within ~1.3 ms. Captured from the editor, and the same bytes sent from a script did the same:

| Change | Message |
|---|---|
| preset 1 (`0A` = 0) | `F0 00 32 09 49 00 00 00 02 0A 00 00 00 10 00 00 00 00 60 03 F7` |
| preset 2 (`0A` = 1) | `F0 00 32 09 49 00 00 00 02 0A 00 00 00 10 00 00 00 01 5E 03 F7` |
| PAD BANK A (`0B` = 0) | `F0 00 32 09 49 00 00 00 02 0B 00 00 00 10 00 00 00 00 5E 03 F7` |
| PAD BANK B (`0B` = 1) | `F0 00 32 09 49 00 00 00 02 0B 00 00 00 10 00 00 00 01 5C 03 F7` |

The OK reply is `F0 00 32 01 08 00 00 00 00 7F 01 F7`. Presets 3 and 4 are the same message with value 2 or 3
(built by the rule in section 8). Writing VELOCITY (`08`) has not been tried. Program Change on any port or channel
switches nothing. Writes go to working memory, not flash, so repeating them wears nothing.

### 7.5 Spotting a switch from the first touch

Every layout sends its own notes (table 3.7) and every preset its own CCs (3.6), so a note or CC that the current
layout doesn't send means the controller has switched; that is a cue to read the state at once rather than wait
for the next poll. Exceptions: notes 17-21 are shared by presets 1, 3 and 4 (both banks), 117-121 by both banks of
preset 2, and CC 1-14 by presets 1 and 2. Before the first reply, the layout is unknown.

Because pads keep their colour across a switch (4.4), when more than one script draws on port 3, each should
repaint after a change, one or two ticks apart, with the script owning the new layout last, so its LEDs win if the
others' land too.

### 7.6 Putting the controller in a known state at startup

The writes in 7.4 can put the controller on a known preset and bank when Live loads. Write only if the first reply
shows something else, one write per reply, and cap the number of writes, so a controller that ignores writes is
left alone.

## 8. SysEx packets and 7-bit packing

The editor protocol (M-Vave's MidiSuite 1.x) carries 8-bit packets inside SysEx.

### 8.1 Packing

The message is `F0`, then the packet's bytes packed into 7-bit bytes, then `F7`. Packing treats the packet as one
long bit stream, least significant bits first: the first output byte is the low 7 bits of packet byte 0; the next
takes the remaining 1 bit of byte 0 as its low bit and the low 6 bits of byte 1 above it; and so on. A final
partial group is sent as one more byte, padded with zeros above. Unpacking reverses this and drops leftover bits
that don't fill a whole byte. An *n*-byte packet becomes ceil(8*n*/7) bytes.

Because every packet starts `00 59`, every message from or to the device starts `F0 00 32`: `00 32` is the packed
head, not a manufacturer ID.

### 8.2 Packet layout

| Bytes | Content |
|---|---|
| 0-1 | head, `00 59` |
| 2 | command: `22` = memory write, `23` = memory read (the reply to a read also carries `23`), `00` = OK |
| 3-5 | payload length, 3 bytes, low byte first |
| 6 … | payload |
| last | checksum: the sum of the payload bytes, inverted, low 8 bits (`~sum & 0xFF`) |

A read or write payload is: memory type (1 byte), address (4 bytes, low first), count (3 bytes, low first), then,
for a write or a reply, the data.

### 8.3 Worked examples

- State read: payload `04 00000000 0C0000` (type 4, address 0, count 12), checksum `EF`. Packet
  `00 59 23 08 00 00 04 00 00 00 00 0C 00 00 EF` packs to the request in 7.2.
- State write of the preset: payload `04 0A000000 010000 vv`, command `22`, packed as in 7.4.
- Reply to the state read: unpacks to 27 bytes, `00 59 23 14 00 00`, then type/address/count echoed
  (`04 00 00 00 00 0C 00 00`), the 12 state bytes at packet bytes 14-25, and the checksum at 26. In the example in
  7.2 the state bytes are `78 00 32 04 00 00 02 00 01 01 00 00`: VELOCITY 2, preset 1, bank A.
- OK: unpacks to `00 59 00 01 00 00 00 FF` (command 0, one payload byte `00`).

A reply is identified by its first six raw bytes `F0 00 32 0D 21 01` and a length of 33.

### 8.4 What the editor protocol has

Only memory read, write, erase, checksum and save commands. There is no LED command, and the palette is not stored
in memory: it is in the firmware.

### 8.5 Memory type 5: the presets

Type 5 holds all eight presets back to back in the `.spc` layout, 3539 bytes each, preset *n* (from 0) starting at
*n* × 3539. So pad record *r*'s RGB is at *n* × 3539 + 211 + 26*r* + 5. Presets 5-8 hold the factory layout
(plain MIDI, no LED numbers). A write (command `22`, type 5) takes effect at once and lasts until power-off; only the
editor's separate save makes it permanent. Sixteen writes sent right after a preset switch were lost without a
reply; sent later, they worked. Whether a whole block can be written in one message is untested.

## 9. Note repeat and the VELOCITY setting

- **Note repeat** ignores the pad's port, type and channel. Holding a pad with note repeat on (measured on preset 3,
  PAD1, note 85) sends nothing on port 3. Instead the repeats come out on ports 1 and 2 as plain MIDI, channel 10,
  the pad's own note, about 8 per second, note-on velocity 10-15 and note-off velocity 64. A script on port 3 never
  sees them. On presets 3 and 4 they are the raw pad notes (85-100, 65-80), not the scale notes the pads play, so
  they must be translated on port 1 to be musical.
- **VELOCITY 1-4** (Shift + pad 9-12): lit pads send 127 on every setting. The setting is readable (7.1), so a
  script can use it to choose a velocity for what it writes. What 1-3 do to the plain-MIDI drum pads is unmeasured.

## 10. Live-side facts tied to this hardware

- Giving a port to a Control Surface slot switches off Track, Sync and Remote for that port in Live, so MIDI-map
  (Ctrl/Cmd+M) mappings on that port stop working, silently. Since ports 1 and 2 mirror each other, one goes to the
  KNOBS script and the other stays free for MIDI mapping. With Track on, port 2 would also pass note repeat to the
  armed track as raw notes, so Track should be off on port 2, with the KNOBS script passing plain MIDI through.
- When a script translates a note to another channel or pitch, Live looks the translated note up in that script's
  own map. A key pad translated onto channel 1 landed on a mixer button (a scale note of 55 pressed solo for track
  3). That is why translated notes go to channel 2 (`KEYS_CHANNEL` = 1, 0-based), which nothing on port 3 uses.
- In factory DAW (Mackie) mode the grid is select/arm/solo/mute for 4 tracks, PAD BANK flips to tracks 5-8, and
  there is no clip launching, because Mackie Control has no clip grid. A custom script in the slot replaces that.

## 11. Open questions

1. Whether the assignment type is what sets a pad's port, velocity and lighting together (1).
2. Whether the button record's last byte is the button's LED number, and whether button LEDs take colours (3.1).
3. Whether the drum pads (2B) send on channel 10, channel 1, or both (3.3).
4. Whether the device sends its status without being asked (7.3).
5. What VELOCITY 1-3 do to velocity-sensitive pads (9).
6. Whether notes 17-21 were ever a factory default or only this unit's configuration.
7. What a press does to a plain-MIDI pad's RGB, and whether a block of records can be written at once (8.5).
8. Anything on Linux.
