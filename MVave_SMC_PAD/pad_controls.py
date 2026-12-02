# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The note buttons on port 3, and where their feedback goes.
#
# A pad is lit through its LED number, which differs from the note it sends
# (docs/HARDWARE.md 4.2). Each button here keeps its note for input and rewrites
# any note-on the framework sends for it onto its LED number, optionally
# swapping the value for a colour. Only the outgoing message is rewritten, so
# the framework's own send cache, and KeysMode's re-targeting of the input
# (set_identifier / set_channel), are left alone.
from _Framework.ButtonElement import ButtonElement
from _Framework.InputControlElement import MIDI_NOTE_TYPE

from .midi_layout import (CONTROL_CHANNEL, CLIP_GRID_NOTES, PAD_LED_OFFSET, MIXER_LED_OFFSET,
                       MIXER_ON_NOTES, MIXER_SOLO_NOTES, MIXER_ARM_NOTES, MIXER_STOP_NOTES,
                       MIXER_ON_COLOUR, MIXER_SOLO_COLOUR, MIXER_ARM_COLOUR,
                       KEYS_NOTES, KEYS_LEDS, SETTINGS_NOTES, SETTINGS_LEDS)

NOTE_ON = 0x90


def _as_is(value):
    return value


def _lit_as(colour):
    def colour_for(value):
        return colour if value else 0
    return colour_for


def feedback_route(note):
    """(LED number, value -> colour) for a note on CONTROL_CHANNEL."""
    clip_notes = [n for row in CLIP_GRID_NOTES for n in row]
    if note in clip_notes:
        return note + PAD_LED_OFFSET, _as_is
    for notes, colour in ((MIXER_ON_NOTES, MIXER_ON_COLOUR),
                          (MIXER_SOLO_NOTES, MIXER_SOLO_COLOUR),
                          (MIXER_ARM_NOTES, MIXER_ARM_COLOUR)):
        if note in notes:
            return note + MIXER_LED_OFFSET, _lit_as(colour)
    if note in MIXER_STOP_NOTES:
        return note + MIXER_LED_OFFSET, _as_is
    for notes, leds in ((KEYS_NOTES, KEYS_LEDS), (SETTINGS_NOTES, SETTINGS_LEDS)):
        if note in notes:
            return leds[notes.index(note)], _as_is
    return note, _as_is


class PadButton(ButtonElement):
    """A momentary note button whose feedback lands on its LED number."""

    def __init__(self, note, *a, **k):
        super(PadButton, self).__init__(True, MIDI_NOTE_TYPE, CONTROL_CHANNEL, note, *a, **k)
        self._led, self._colour_for = feedback_route(note)

    def send_midi(self, message):
        if len(message) == 3 and (message[0] & 0xF0) == NOTE_ON:
            message = (NOTE_ON | CONTROL_CHANNEL, self._led, self._colour_for(message[2]))
        return super(PadButton, self).send_midi(message)


def build_note_map():
    """One PadButton for each note 0-127, indexed by note. Must run inside the
    surface's component_guard so the framework registers the buttons."""
    note_map = []
    for note in range(128):
        button = PadButton(note)
        button.name = 'Note_%d' % note
        note_map.append(button)
    return note_map
