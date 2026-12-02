# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Port 1's plain MIDI to the armed track. Track is off on
# port 2, so this script passes the drum pads and the note repeats through
# itself, with Live's note translation: each element below is a note button
# whose message is retargeted onto the PAD keyboard's channel, with
# forwarding to the script switched off, so Live sends the translated note
# straight to the track.
#
# Must be built inside the surface's component_guard: that is what makes the
# MIDI map install the translations.
from _Framework.ButtonElement import ButtonElement
from _Framework.InputControlElement import MIDI_NOTE_TYPE


def _element(channel, note, name):
    element = ButtonElement(True, MIDI_NOTE_TYPE, channel, note)
    element.name = name
    element.suppress_script_forwarding = True
    return element


class PassThrough(object):

    def __init__(self, request_rebuild, pass_channel, drum_notes, drum_channels,
                 repeat_channel, keys_notes, chords_notes):
        self._request_rebuild = request_rebuild
        self._pass_channel = pass_channel
        self._drums = []
        for channel in drum_channels:
            for note in drum_notes:
                element = _element(channel, note, 'Drum_%d_%d' % (channel + 1, note))
                element.set_channel(pass_channel)
                self._drums.append(element)
        # Repeats start untranslated: they go nowhere until targets arrive.
        self._repeats = {
            'keys': [_element(repeat_channel, n, 'Repeat_keys_%d' % n) for n in keys_notes],
            'chords': [_element(repeat_channel, n, 'Repeat_chords_%d' % n) for n in chords_notes],
        }

    def retarget(self, which, targets):
        """Point the 16 repeat notes of 'keys' or 'chords' at `targets` (16
        notes or None, PAD1 first). A None target sends that pad nowhere."""
        elements = self._repeats.get(which) or []
        targets = list(targets) if targets is not None else []
        for index, element in enumerate(elements):
            target = targets[index] if index < len(targets) else None
            if target is None:
                element.use_default_message()
            else:
                element.set_identifier(int(target))
                element.set_channel(self._pass_channel)
        self._request_rebuild()

    def disconnect(self):
        self._repeats = {}
        self._drums = []
