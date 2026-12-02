# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Numbers and settings for the KNOBS script (hardware facts:
# docs/HARDWARE.md 3.6, 6, 7). No logic lives here. This package imports
# neither MVave_SMC_PAD nor MVave_SMC_STEPSEQ, so it loads without them; the
# hardware numbers below must agree with theirs (the test suite compares).
# Channels are 0-based.

# ---------------------------------------------------------------- encoders

ENCODER_CHANNEL = 0

# How a relative value decodes into clicks: 'offset64' (v - 64) or
# 'twos_complement' (1 = +1, 127 = -1). Every script that decodes these
# encoders must use the same one (docs/HARDWARE.md 6).
ENCODER_SCHEME = 'offset64'

# CC -> macro number. Explicit on purpose: today it is the identity, but only
# because the presets were numbered that way.
MACRO_CCS = dict((cc, cc) for cc in range(1, 17))

NAV_TRACK_CC = 17
NAV_SCENE_CC = 18

FIRST_SLOT_CC = 21
SLOT_BANKS = 2
SLOTS_PER_BANK = 8
SLOT_COUNT = SLOT_BANKS * SLOTS_PER_BANK
SLOT_CCS = tuple(range(FIRST_SLOT_CC, FIRST_SLOT_CC + SLOT_COUNT))   # 21-36

ENCODER_CCS = tuple(sorted(MACRO_CCS)) + (NAV_TRACK_CC, NAV_SCENE_CC) + SLOT_CCS

STEPS_PER_SWEEP = 127           # clicks across a continuous parameter's range

# ---------------------------------------------------------------- controller state

POLL_EVERY_TICKS = 2            # quiet polling
FAST_POLL_TICKS = 40            # every tick for this long after a switch
REPAINT_DELAYS = (1, 2)         # ticks: first script, then the layout's owner
CALL_DELAY_TICKS = 1            # PAD's intro and preset entry

# Where to put the controller when Live loads. None leaves that one alone.
STARTUP_PRESET = 0              # preset 1
STARTUP_BANK = 0                # PAD BANK A
STARTUP_WRITE_LIMIT = 4

SEQUENCER_PRESET = 1            # preset 2
SEQUENCER_LAYOUT = (1, 0)       # preset 2, bank A: owned by STEPSEQ
INTRO_LAYOUT = (0, 0)           # preset 1, bank A

# ---------------------------------------------------------------- pass-through

PASS_CHANNEL = 1                # the PAD keyboard's channel; nothing on port 3 uses it
REPEAT_CHANNEL = 9
DRUM_NOTES = tuple(range(36, 52))
DRUM_CHANNELS = (9, 0)
KEYS_REPEAT_NOTES = tuple(range(85, 101))     # preset 3, PAD1 first
CHORDS_REPEAT_NOTES = tuple(range(65, 81))    # preset 4, PAD1 first
