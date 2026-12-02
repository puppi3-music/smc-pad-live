# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# LED output for the step pads and the five buttons, diffed against what was
# last sent. The diff is required: a burst of LED messages overruns the
# device's input and some pads never light (docs/HARDWARE.md 4.3).
# Every message is a note-on; velocity 0 is the only "off" the device knows.
from .settings import (CONTROL_CHANNEL, STEP_PAD_NOTES, STEP_LED_OFFSET, BUTTON_NOTES,
                       LEFT_NOTE, RIGHT_NOTE, BUTTON_LEDS, ARROW_LEDS, BUTTON_ON, OFF)

NOTE_ON = 0x90 | CONTROL_CHANNEL
PAD_LEDS = tuple(note + STEP_LED_OFFSET for note in STEP_PAD_NOTES)


def _button_enabled(note):
    if not BUTTON_LEDS:
        return False
    return ARROW_LEDS or note not in (LEFT_NOTE, RIGHT_NOTE)


class Leds(object):

    def __init__(self, send):
        self._send = send           # callable taking a MIDI tuple
        self._pads = [None] * 16
        self._buttons = {}

    def forget(self):
        """Drop the caches so the next paint sends everything."""
        self._pads = [None] * 16
        self._buttons = {}

    def pads(self, colours):
        for i, colour in enumerate(colours):
            if self._pads[i] != colour:
                self._send((NOTE_ON, PAD_LEDS[i], colour))
                self._pads[i] = colour

    def buttons(self, lit):
        """`lit`: {button note: bool}. Buttons switched off in the settings
        are never sent."""
        for note, on in lit.items():
            if not _button_enabled(note):
                continue
            value = BUTTON_ON if on else OFF
            if self._buttons.get(note) != value:
                self._send((NOTE_ON, note, value))
                self._buttons[note] = value

    def all_off(self):
        """Every pad and every enabled button off, regardless of the cache."""
        self.forget()
        self.pads([OFF] * 16)
        self.buttons(dict((note, False) for note in BUTTON_NOTES))
