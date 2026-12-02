# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Turning the clip into 16 pad colours.
# "Read" builds a Frame from the clip; "overlay" puts the playhead or the
# picker flashes on top of it without touching the clip, so the per-step
# repaint stays cheap.
from . import settings as S
from .steps import picker_pitch

PADS = 16


class Frame(object):
    """What a read found: base colours, which pads hold a note, the picker's
    flashes by step, and the pitches that have notes in the loop."""

    def __init__(self):
        self.colours = [S.OFF] * PADS
        self.noted = [False] * PADS
        self.flashes = {}           # step -> [(pad, colour)]
        self.pitches_with_notes = set()


def _drum_colour(kit, pitch, fallback):
    return kit.colour(pitch) if S.DRUM_COLOURS else fallback


def read_focus(link, kit, page, lane, count):
    frame = Frame()
    if link.clip is None:
        return frame
    first = page * PADS
    hits = link.note_steps(lane, 1, first, PADS).get(lane, set())
    colour = _drum_colour(kit, lane, S.FALLBACK_STEP)
    for i in range(PADS):
        step = first + i
        if step >= count:
            continue
        if step in hits:
            frame.colours[i] = colour
            frame.noted[i] = True
        elif step % 4 == 0:
            frame.colours[i] = S.BEAT_MARKER
    return frame


def read_overview(link, kit, page, window, count):
    frame = Frame()
    if link.clip is None:
        return frame
    first = page * 4
    hits = link.note_steps(window, 4, first, 4)
    for row in range(4):
        pitch = window + (3 - row)
        steps = hits.get(pitch, set())
        colour = _drum_colour(kit, pitch, S.FALLBACK_ROWS[3 - row])
        for col in range(4):
            step = first + col
            if step < count and step in steps:
                pad = row * 4 + col
                frame.colours[pad] = colour
                frame.noted[pad] = True
    return frame


def read_picker(link, kit, base, lane, count):
    frame = Frame()
    by_pitch = {}
    if link.clip is not None and count > 0:
        by_pitch = link.note_steps(0, 128, 0, count)
    frame.pitches_with_notes = set(by_pitch)
    for row in range(4):
        for col in range(4):
            pad = row * 4 + col
            pitch = picker_pitch(base, row, col)
            has_notes = pitch in by_pitch
            if S.DRUM_COLOURS:
                drum = kit.colour(pitch)
            else:
                drum = S.FALLBACK_PICKER_NOTES if has_notes else S.FALLBACK_PICKER_LOADED
            if pitch == lane:
                shown = S.PICKER_LANE
            elif has_notes or kit.holds_sound(pitch):
                shown = drum
            else:
                shown = S.OFF
            frame.colours[pad] = shown
            if S.PICKER_FLASH and has_notes:
                flash = drum if drum != shown else S.PICKER_LANE
                for step in by_pitch[pitch]:
                    frame.flashes.setdefault(step, []).append((pad, flash))
    return frame


def bank_usable(kit, pitches_with_notes, lane):
    """With a Drum Rack, a bank is usable if it holds a sound, has notes in
    the loop or holds the current lane (spec 6.2). None: every bank is."""
    if kit.rack is None:
        return None

    def usable(base):
        for pitch in range(base, base + PADS):
            if pitch == lane or pitch in pitches_with_notes or kit.holds_sound(pitch):
                return True
        return False
    return usable


def overlay(frame, picker, overview, page, play_step):
    """The colours to send: the frame plus the playhead (steps views) or the
    flashes (picker)."""
    colours = list(frame.colours)
    if play_step is None:
        return colours
    if picker:
        for pad, colour in frame.flashes.get(play_step, ()):
            colours[pad] = colour
        return colours
    if overview:
        col = play_step - page * 4
        if 0 <= col < 4:
            for row in range(4):
                pad = row * 4 + col
                colours[pad] = S.PLAYHEAD_NOTE if frame.noted[pad] else S.PLAYHEAD_EMPTY
    else:
        pad = play_step - page * PADS
        if 0 <= pad < PADS:
            colours[pad] = S.PLAYHEAD_NOTE if frame.noted[pad] else S.PLAYHEAD_EMPTY
    return colours
