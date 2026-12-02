# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Numbers and settings for the step sequencer (hardware facts:
# docs/HARDWARE.md 3.3). No logic lives here. This package does not import
# MVave_SMC_PAD, so it works with the PAD script absent; the hardware numbers
# below must agree with MVave_SMC_PAD/midi_layout.py.
# Channels are 0-based. Colours are palette numbers (note-on velocity).

# ---------------------------------------------------------------- hardware

CONTROL_CHANNEL = 0

# Preset 2, bank A: the 16 step pads in reading order (top-left first).
STEP_PAD_NOTES = tuple(range(101, 117))
STEP_LED_OFFSET = -32           # LED number = note - 32 (69-84)

# The five buttons on preset 2, left to right. Their LED numbers are their notes.
PLAY_NOTE, STOP_NOTE, MOD_NOTE, LEFT_NOTE, RIGHT_NOTE = 117, 118, 119, 120, 121
BUTTON_NOTES = (PLAY_NOTE, STOP_NOTE, MOD_NOTE, LEFT_NOTE, RIGHT_NOTE)

# ---------------------------------------------------------------- settings

STEP_BEATS = 0.25               # one 16th
MAX_STEPS = 256                 # 16 bars: view ceiling and longest loop
START_LANE = 36                 # C1
PICKER_BASE = 36
NEW_CLIP_BARS = 1               # 0 = a press with no clip does nothing
VELOCITIES = (40, 70, 100, 127)  # for VELOCITY 1-4
DEFAULT_VELOCITY = 127          # before the setting is known
FOLLOW_PLAYHEAD = True
RESUME_ON_WRAP = True
DRUM_COLOURS = True
PICKER_FLASH = True
BUTTON_LEDS = True
ARROW_LEDS = True
PAGE_MESSAGES = True
STEP_MESSAGES = True

# ---------------------------------------------------------------- colours

OFF = 0
PLAYHEAD_EMPTY = 15             # amber
PLAYHEAD_NOTE = 40              # white
BEAT_MARKER = 0                 # every 4th empty step in focus; 21 would show one
PICKER_LANE = 40                # white
BUTTON_ON = 127

FALLBACK_STEP = 20              # focus steps, drum colours off
FALLBACK_ROWS = (5, 14, 21, 24)  # overview rows, bottom row up
FALLBACK_PICKER_NOTES = 20      # a drum with notes
FALLBACK_PICKER_LOADED = 21     # a loaded drum without notes
