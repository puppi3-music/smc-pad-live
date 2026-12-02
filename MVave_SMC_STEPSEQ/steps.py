# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Pure arithmetic for the step sequencer: times to steps, pages, lanes, picker
# banks and clip lengths. No Live API here, so all of it
# can be tested outside Live.
import math

from .settings import STEP_BEATS, MAX_STEPS

# A time a hair under a step boundary from float arithmetic still counts as
# that step: floor with this much slack, in steps.
FLOOR_SLACK = 1e-9
# Trimmed off a loop's length before counting, so a loop of exactly n steps
# has n steps and not n + 1. Larger than FLOOR_SLACK in beats.
LOOP_TRIM = 1e-6

FOCUS_PAGE = 16
OVERVIEW_PAGE = 4
PICKER_TOP = 112                # highest picker base (bank of 16 ends at 127)
WINDOW_TOP = 124                # highest overview window (four lanes end at 127)
BAR_STEPS = 16


def to_step(time, loop_start):
    """The step whose window holds `time` (floored, never rounded)."""
    return int(math.floor((time - loop_start) / STEP_BEATS + FLOOR_SLACK))


def step_time(step, loop_start):
    return loop_start + step * STEP_BEATS


def true_step_count(loop_start, loop_end):
    """Steps in the loop, a partial last step counted, not capped."""
    return max(0, to_step(loop_end - LOOP_TRIM, loop_start) + 1)


def step_count(loop_start, loop_end):
    return min(MAX_STEPS, true_step_count(loop_start, loop_end))


def worth_following(step, loop_start, loop_end):
    """At least half of the step lies inside the loop (spec 7.3)."""
    return (loop_end - step_time(step, loop_start)) >= STEP_BEATS / 2.0 - 1e-9


def page_size(overview):
    return OVERVIEW_PAGE if overview else FOCUS_PAGE


def page_count(count, overview):
    size = page_size(overview)
    return max(1, (count + size - 1) // size)


def clamp_page(page, count, overview):
    return max(0, min(page, page_count(count, overview) - 1))


def page_of(step, overview):
    return step // page_size(overview)


def switch_page(page, to_overview):
    """Keep the musical position across a view switch (spec 6.4)."""
    return page * 4 if to_overview else page // 4


def picker_pitch(base, row, col):
    """Drum Rack layout: lowest pitch bottom-left."""
    return base + (3 - row) * 4 + col


def clamp_window(pitch):
    return max(0, min(WINDOW_TOP, pitch))


# ---------------------------------------------------------------- picker banks

def _setting_base(setting):
    return max(0, min(PICKER_TOP, setting))


def bank_base(setting, bank):
    return max(0, min(PICKER_TOP, _setting_base(setting) + 16 * bank))


def bank_range(setting):
    """(lowest, highest) bank: the ones that just reach 0 and PICKER_TOP."""
    start = _setting_base(setting)
    low = -((start + 15) // 16)
    high = (PICKER_TOP - start + 15) // 16
    return low, high


def next_bank(setting, bank, direction, usable):
    """The nearest bank past `bank` in `direction` (+1/-1) that `usable(base)`
    accepts, or None. `usable` None means every bank is usable."""
    low, high = bank_range(setting)
    here = bank_base(setting, bank)
    probe = bank + direction
    while low <= probe <= high:
        base = bank_base(setting, probe)
        if base != here and (usable is None or usable(base)):
            return probe
        probe += direction
    return None


# ---------------------------------------------------------------- clip length

def longer_steps(steps):
    """Next whole bar up, or None past MAX_STEPS (spec 6.7)."""
    target = (steps // BAR_STEPS + 1) * BAR_STEPS
    return target if target <= MAX_STEPS else None


def shorter_steps(steps):
    target = ((steps - 1) // BAR_STEPS) * BAR_STEPS
    return target if target >= BAR_STEPS else None


def bars_text(steps):
    bars = steps / float(BAR_STEPS)
    if bars == int(bars):
        bars = int(bars)
        return '1 bar' if bars == 1 else '%d bars' % bars
    return ('%.2f' % bars).rstrip('0').rstrip('.') + ' bars'


# ---------------------------------------------------------------- names

_PITCH_NAMES = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')


def pitch_name(pitch):
    """Live's spelling: 36 = C1, 60 = C3."""
    return '%s%d' % (_PITCH_NAMES[pitch % 12], pitch // 12 - 2)
