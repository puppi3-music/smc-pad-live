# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Drums: what kind of sound a pad is and its colour, finding the Drum Rack
# on a track, and the device list Stop + arrow walks.
import re

from .steps import pitch_name

# (colour, name keys, General MIDI pitches), tried in this order; first match wins.
KINDS = (
    ('kick', 14, ('kick', 'bd', 'bassdrum'), (35, 36)),
    ('snare', 5, ('snare', 'sd', 'clap', 'handclap', 'snap', 'rim', 'stick', 'sidestick'),
     (37, 38, 39, 40)),
    ('hats', 46, ('hat', 'hh', 'hihat', 'closedhh', 'openhh', 'hhc', 'hho', 'hhp', 'ch'),
     (42, 44, 46)),
    ('cymbals', 21, ('crash', 'ride', 'cymbal', 'cym', 'china', 'splash'),
     (49, 51, 52, 53, 55, 57, 59)),
    ('toms', 24, ('tom', 'conga', 'bongo', 'timbale', 'djembe', 'tumba', 'cuica', 'tabla',
                  'darbuka', 'doumbek', 'taiko', 'surdo', 'cajon', 'timpani', 'timp'),
     (41, 43, 45, 47, 48, 50) + tuple(range(60, 67)) + (78, 79)),
    ('hand percussion', 19, ('shake', 'tamb', 'cabasa', 'cabassa', 'maraca', 'guiro',
                             'triangle', 'cowbell', 'clave', 'castanet', 'agogo', 'woodblock',
                             'vibraslap', 'flexatone', 'jingle', 'whip'),
     (54, 56, 58) + tuple(range(67, 71)) + tuple(range(73, 78)) + (80, 81, 82)),
    ('vocals', 28, ('vocal', 'vox', 'voice', 'vocoder', 'choir', 'chant', 'shout'), ()),
    ('loops', 1, ('loop', 'chop', 'break', 'bpm'), ()),
    ('effects', 16, ('fx', 'sfx', 'rise', 'impact', 'noise', 'zap', 'glitch', 'laser', 'siren',
                     'reverse', 'swirl', 'atmo', 'sweep', 'drone', 'foley', 'blip', 'bleep',
                     'whoosh', 'swoosh', 'crackle', 'stutter', 'scratch', 'uplifter',
                     'downlifter'), ()),
    ('pitched', 47, ('synth', 'bass', 'sub', 'chord', 'piano', 'stab', 'guitar', 'pad',
                     'string', 'organ', 'lead', 'arp', 'keys', 'brass', 'pluck', 'harp', 'note',
                     'melod', 'horn', 'pizzicato', 'flute', 'marimba', 'vibra', 'kalimba',
                     'glock', 'xylo'), ()),
    ('other percussion', 60, ('perc', 'wood', 'bell', 'metal', 'knock', 'rattle', 'clang',
                              'clank', 'block', 'anvil', 'bottle', 'pot', 'slap', 'tube',
                              'strike', 'mallet', 'gong', 'tamtam', 'chime'), ()),
)
OTHER_COLOUR = 26

_GM = {}
for _kind, _colour, _keys, _pitches in KINDS:
    for _p in _pitches:
        _GM[_p] = _colour


def _words(name):
    return [w for w in re.split(r'[\W_]+', name.lower()) if w]


def _key_matches(key, words):
    if len(key) < 3:
        return key in words
    for i in range(len(words)):
        if ''.join(words[i:]).startswith(key):
            return True
    return False


def _kind_entry(name):
    words = _words(name)
    for entry in KINDS:
        for key in entry[2]:
            if _key_matches(key, words):
                return entry
    return None


def kind_of_name(name):
    """The kind's name for a pad name, or None if it matches nothing."""
    entry = _kind_entry(name)
    return entry[0] if entry else None


def colour_of_name(name):
    entry = _kind_entry(name)
    return entry[1] if entry else OTHER_COLOUR


def colour_of_pitch(pitch):
    return _GM.get(pitch, OTHER_COLOUR)


# ---------------------------------------------------------------- the rack

RACK_DEPTH = 3


def find_drum_rack(track):
    """First Drum Rack on `track`: top level first, then breadth-first inside
    Instrument and Effect Rack chains up to RACK_DEPTH levels, never inside a
    Drum Rack's pads."""
    if track is None:
        return None
    level = list(track.devices)
    for depth in range(RACK_DEPTH + 1):
        for device in level:
            if getattr(device, 'can_have_drum_pads', False):
                return device
        if depth == RACK_DEPTH:
            break
        deeper = []
        for device in level:
            if getattr(device, 'can_have_chains', False):
                for chain in device.chains:
                    deeper.extend(chain.devices)
        level = deeper
    return None


class Kit(object):
    """One draw's view of a Drum Rack: the pad list is read once here and
    reused for every pitch (reading it builds all 128 pads)."""

    def __init__(self, rack):
        self.rack = rack
        self._pads = {}
        if rack is not None:
            for pad in rack.drum_pads:
                self._pads[pad.note] = pad

    def pad(self, pitch):
        return self._pads.get(pitch)

    def holds_sound(self, pitch):
        pad = self._pads.get(pitch)
        return pad is not None and len(pad.chains) > 0

    def pad_name(self, pitch):
        """The name of a pad that holds a sound, or ''."""
        if not self.holds_sound(pitch):
            return ''
        return (self._pads[pitch].name or '').strip()

    def colour(self, pitch):
        name = self.pad_name(pitch)
        return colour_of_name(name) if name else colour_of_pitch(pitch)

    def label(self, pitch):
        """"Name (C1)" for a named pad, else the pitch name (spec 9)."""
        name = self.pad_name(pitch)
        if name:
            return '%s (%s)' % (name, pitch_name(pitch))
        return pitch_name(pitch)


# ---------------------------------------------------------------- blue hand

def device_list(track):
    """The track's devices in order, a Drum Rack's selected pad's chain
    devices inserted after it, recursively (spec 6.4)."""
    out = []

    def walk(devices):
        for device in devices:
            out.append(device)
            if getattr(device, 'can_have_drum_pads', False):
                pad = device.view.selected_drum_pad
                if pad is not None:
                    for chain in pad.chains:
                        walk(chain.devices)

    if track is not None:
        walk(track.devices)
    return out


def step_device(devices, current, direction):
    """The device to select: the first if `current` is not listed, else one
    step along, held at both ends. None with an empty list."""
    if not devices:
        return None
    for i, device in enumerate(devices):
        if device == current:
            j = max(0, min(len(devices) - 1, i + direction))
            return devices[j]
    return devices[0]
