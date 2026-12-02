# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Numbers and settings for the M-Vave SMC-PAD scripts. No logic lives here.
#
# Three kinds of value:
#   - hardware facts (what the controller sends and lights), see docs/HARDWARE.md;
#   - the user's own settings for the keyboard, chords and intro, whose names are
#     fixed because KeysMode.py, ChordDevices.py and StartupIntro.py import them;
#   - the PAD script's settings.
# Channels are 0-based. Presets are counted from 0 (preset 1 on the device = 0).
# Colours are palette numbers: the velocity of a note-on picks the colour.

# ---------------------------------------------------------------- hardware

CONTROL_CHANNEL = 0               # every lit pad and button on port 3, and LED writes

# Preset 1, bank A: the clip grid, top row first (note 1 is the top-left pad).
CLIP_GRID_NOTES = ((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15, 16))
PAD_LED_OFFSET = 32             # a clip pad's LED number is its note + 32

# Preset 1, bank B: the mixer. One row per function, left column first.
MIXER_ON_NOTES = (49, 50, 51, 52)       # track on/off (mute, inverted)
MIXER_SOLO_NOTES = (53, 54, 55, 56)
MIXER_ARM_NOTES = (57, 58, 59, 60)
MIXER_STOP_NOTES = (61, 62, 63, 64)     # stop the track's clips
MIXER_LED_OFFSET = 36                   # a mixer pad's LED number is its note + 36

# The five buttons above the grid, left to right: Play, Stop, Record, <, >.
PLAY_NOTE, STOP_NOTE, RECORD_NOTE, LEFT_NOTE, RIGHT_NOTE = 17, 18, 19, 20, 21
# On preset 2 the same buttons send 117-121 (the step sequencer's).
SEQ_PLAY_NOTE, SEQ_STOP_NOTE, SEQ_RECORD_NOTE, SEQ_LEFT_NOTE, SEQ_RIGHT_NOTE = (
    117, 118, 119, 120, 121)

# Preset 2, bank A: the step grid, top row first. LED number = note - 32.
STEPNOTEMAP = ((101, 102, 103, 104), (105, 106, 107, 108),
               (109, 110, 111, 112), (113, 114, 115, 116))
STEP_LED_OFFSET = -32

# Preset 2, bank B: plain-MIDI drum pads on ports 1/2, PAD1 (bottom-left) first.
DRUM_NOTES = tuple(range(36, 52))
DRUM_CHANNELS = (9, 0)          # seen as channel 10; channel 1 accepted as well

# Encoders: CC numbers in panel reading order (top-left first, two per row),
# all relative, channel 0, ports 1 and 2.
ENCODER_CCS_P12_BANK1 = (1, 2, 3, 4, 5, 6, 7, 8)
ENCODER_CCS_P1_BANK2 = (9, 10, 11, 12, 13, 14, 17, 18)
ENCODER_CCS_P2_BANK2 = (9, 10, 11, 12, 13, 14, 15, 16)
ENCODER_CCS_P34_BANK1 = (21, 22, 23, 24, 25, 26, 27, 28)
ENCODER_CCS_P34_BANK2 = (29, 30, 31, 32, 33, 34, 35, 36)

# Port names (port 3 for PAD and STEPSEQ, port 1 for KNOBS).
PORT1_NAMES = ('SINCO SMC-PAD-Private', 'SMC-PAD')
PORT3_NAMES = ('SINCO Port 3', 'MIDIIN3', 'MIDIOUT3')

# ------------------------------------------------- keys (preset 3), chords (4)

KEYS_NOTES = tuple(range(85, 101))          # notes the 16 key pads send (PAD1 first)
KEYS_LEDS = tuple(range(1, 17))             # LED numbers of those pads
SETTINGS_NOTES = tuple(range(22, 38))       # the 16 pads on PAD BANK's settings page, preset 3
SETTINGS_LEDS = tuple(range(49, 65))
KEYS_CHANNEL = 1                            # channel key pads are translated onto
KEYS_ROOT_NOTE = 0                          # C; used until Live's scale is read
KEYS_SCALE = 'Major'
KEYS_OCTAVE = 3                             # bottom-left pad's octave, Live naming (C3 = 60)
KEYS_OCTAVE_MIN = -2
KEYS_OCTAVE_MAX = 8
KEYS_CHROMATIC = False
KEYS_FOLLOW_LIVE_SCALE = True
KEYS_ROOT = 21
KEYS_FIFTH = 24
KEYS_IN_SCALE = 40
KEYS_OUT_OF_SCALE = 0
KEYS_SETTINGS_ROOT = 21
KEYS_SETTINGS_CHROMATIC = 8
KEYS_SETTINGS_WHITE = 40
KEYS_SETTINGS_BLACK = 24
KEYS_OCTAVE_COLOURS = (26, 24, 21, 7, 6, 4, 15, 14, 12, 11, 13)
KEYS_SETTINGS_SCALE = 5
KEYS_SCALE_FLASH = 40
KEYS_SCALE_FLASH_TIMES = 3
KEYS_SCALE_FLASH_TICKS = 1
CHORDS_NOTES = tuple(range(65, 81))
CHORDS_LEDS = tuple(range(101, 117))
CHORDS_SETTINGS_NOTES = tuple(range(38, 49)) + tuple(range(81, 85)) + (122,)
CHORDS_SETTINGS_LEDS = tuple(range(22, 33)) + tuple(range(65, 69)) + (123,)
KEYS_PRESET = 2                             # preset 3, counted from 0
CHORDS_PRESET = 3                           # preset 4, counted from 0
CHORDS_OCTAVE = 3
KEYS_SETTINGS_CHORDS = 56
CHORDS_DEVICE = 'Chord'                     # '' = never add or switch Chord devices
CHORDS_SHIFTS = (2, 4)                      # scale-degree shifts of an added Chord device

# ------------------------------------------------------------ startup intro

INTRO_ENABLED = True
INTRO_STYLE = 'flag'                        # 'flag' or 'rainbow'
INTRO_SHOW_TICKS = 50
INTRO_FLAG = (62, 56, 40, 56, 62)
INTRO_WAVE_TICKS = 10
INTRO_RAINBOW = (14, 15, 59, 46, 4, 19, 5, 6, 20, 62, 21, 63, 9, 24, 11, 26, 12, 56)
INTRO_COLOUR_TICKS = 1
INTRO_FLASH_TICKS = 20
INTRO_FLASH_COLOUR = 40
INTRO_FLASH_STEP = 2
INTRO_FALLBACK_TICKS = 20                   # the PAD script starts the intro itself after this

# ------------------------------------------------------- PAD script settings

SESSION_TRACKS = 4
SESSION_SCENES = 4

CLIP_PLAYING = 5                # green
CLIP_STOPPED = 15               # orange: holds a clip that is not playing
CLIP_RECORDING = 14             # red-pink
CLIP_QUEUED_PLAY = 21           # bright blue
CLIP_QUEUED_RECORD = 24         # light purple

MIXER_ON_COLOUR = 17            # yellow, lit while the track is not muted
MIXER_SOLO_COLOUR = 21          # bright blue
MIXER_ARM_COLOUR = 14           # red-pink
MIXER_STOP_COLOUR = 24          # light purple, a clip is playing on the track
MIXER_STOP_QUEUED_COLOUR = 40   # white, the stop waits for the quantise point

NEW_CLIP_BARS = 1               # length of a clip made on an empty MIDI slot; 0 = off
SESSION_RECORD_PRESETS = (2, 3)  # presets (from 0) where Record means Session Record
