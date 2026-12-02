# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Shared configuration, the constants module and the preset files.
import os
import unittest

import support
from support import module

M = module('MVave_SMC_PAD.midi_layout')
SEQ = module('MVave_SMC_STEPSEQ.settings')
DRUMS = module('MVave_SMC_STEPSEQ.drums')
KNOBS = module('MVave_SMC_KNOBS.settings')
LAYOUTS = module('MVave_SMC_KNOBS.layouts')
ENCODERS = module('MVave_SMC_KNOBS.encoders')
PADCTL = module('MVave_SMC_PAD.pad_controls')
LAYOUT = module('MVave_SMC_PAD.KeysLayout')
KEYS = module('MVave_SMC_PAD.KeysMode')

# docs/HARDWARE.md 4.5: velocities 0-125 are measured entries (126/127 lit nothing).
PALETTE = frozenset(range(126))

PRESETS = os.path.join(support.REPO, 'presets')
PRESET_FILES = ('preset1-launcher-mixer.spc', 'preset2-sequencer-drums.spc',
                'preset3-keys.spc', 'preset4-chords.spc')


def flat(value):
    """Every int inside value (ints, tuples, lists, dict keys and values)."""
    if isinstance(value, bool):
        return []
    if isinstance(value, int):
        return [value]
    if isinstance(value, dict):
        return flat(list(value.keys())) + flat(list(value.values()))
    if isinstance(value, (tuple, list, set, frozenset)):
        out = []
        for item in value:
            out += flat(item)
        return out
    return []


def grid(rows):
    return [n for row in rows for n in row]


# ------------------------------------------------------------ preset files

class Preset(object):
    """docs/HARDWARE.md 5: one .spc file."""

    def __init__(self, name):
        with open(os.path.join(PRESETS, name), 'rb') as f:
            self.data = bytearray(f.read())

    def buttons(self):
        """[(note, LED or None)] left to right."""
        out = []
        for r in range(5):
            rec = self.data[r * 23:(r + 1) * 23]
            out.append((rec[2], None if rec[22] == 0xFF else rec[22]))
        return out

    def encoders(self, bank):
        """CCs of encoders 1-8 of bank 1 or 2."""
        first = 0 if bank == 1 else 8
        return tuple(self.data[115 + r * 6 + 3] for r in range(first, first + 8))

    def pads(self, bank):
        """[(note, LED or None, lit)] PAD1 first, for PAD BANK 'A' or 'B'."""
        first = 32 if bank == 'A' else 48
        out = []
        for r in range(first, first + 16):
            rec = self.data[211 + r * 26:211 + (r + 1) * 26]
            out.append((rec[2], None if rec[8] == 0xFF else rec[8], rec[0] == 0x04))
        return out


def pad1_first(rows):
    """A top-row-first grid in PAD1-first (bottom-left, reading upward) order."""
    return [n for row in reversed(rows) for n in row]


class GridAndOwnership(unittest.TestCase):

    def test_grid_size(self):
        for name, notes in (('CLIP_GRID_NOTES', grid(M.CLIP_GRID_NOTES)),
                            ('STEPNOTEMAP', grid(M.STEPNOTEMAP)),
                            ('STEP_PAD_NOTES', SEQ.STEP_PAD_NOTES),
                            ('KEYS_NOTES', M.KEYS_NOTES), ('CHORDS_NOTES', M.CHORDS_NOTES),
                            ('SETTINGS_NOTES', M.SETTINGS_NOTES),
                            ('CHORDS_SETTINGS_NOTES', M.CHORDS_SETTINGS_NOTES)):
            self.assertEqual(len(notes), 16, name)
            self.assertEqual(len(set(notes)), 16, name + ' repeats a note')
        self.assertEqual(len(SEQ.FALLBACK_ROWS), 4)

    def pad_numbers(self):
        """Notes and LED numbers the PAD script uses on port 3."""
        notes = set(grid(M.CLIP_GRID_NOTES)) | set(M.MIXER_ON_NOTES + M.MIXER_SOLO_NOTES +
                                               M.MIXER_ARM_NOTES + M.MIXER_STOP_NOTES)
        notes |= {M.PLAY_NOTE, M.STOP_NOTE, M.RECORD_NOTE, M.LEFT_NOTE, M.RIGHT_NOTE}
        notes |= set(M.KEYS_NOTES + M.SETTINGS_NOTES + M.CHORDS_NOTES + M.CHORDS_SETTINGS_NOTES)
        # The framework feeds back on the grid, the mixer, Play and Record;
        # KeysMode paints its pads through its own LED tuples.
        fed_back = set(grid(M.CLIP_GRID_NOTES)) | set(M.MIXER_ON_NOTES + M.MIXER_SOLO_NOTES +
                                                  M.MIXER_ARM_NOTES + M.MIXER_STOP_NOTES)
        fed_back |= {M.PLAY_NOTE, M.RECORD_NOTE}
        leds = set(PADCTL.feedback_route(n)[0] for n in fed_back)
        leds |= set(M.KEYS_LEDS + M.SETTINGS_LEDS + M.CHORDS_LEDS + M.CHORDS_SETTINGS_LEDS)
        return notes, leds

    def test_port3_scripts_never_collide(self):
        pad_notes, pad_leds = self.pad_numbers()
        seq_notes = set(SEQ.STEP_PAD_NOTES + SEQ.BUTTON_NOTES)
        seq_leds = set(n + SEQ.STEP_LED_OFFSET for n in SEQ.STEP_PAD_NOTES) | set(SEQ.BUTTON_NOTES)
        self.assertEqual(pad_notes & seq_notes, set())
        self.assertEqual(pad_leds & seq_leds, set())

    def test_pad_layouts_never_collide(self):
        layouts = [grid(M.CLIP_GRID_NOTES),
                   M.MIXER_ON_NOTES + M.MIXER_SOLO_NOTES + M.MIXER_ARM_NOTES + M.MIXER_STOP_NOTES,
                   (M.PLAY_NOTE, M.STOP_NOTE, M.RECORD_NOTE, M.LEFT_NOTE, M.RIGHT_NOTE),
                   M.KEYS_NOTES, M.SETTINGS_NOTES, M.CHORDS_NOTES, M.CHORDS_SETTINGS_NOTES]
        seen = set()
        for notes in layouts:
            self.assertEqual(seen & set(notes), set(), notes)
            seen |= set(notes)

    def test_stepseq_pads_and_buttons_distinct(self):
        self.assertEqual(set(SEQ.STEP_PAD_NOTES) & set(SEQ.BUTTON_NOTES), set())
        self.assertEqual(len(SEQ.BUTTON_NOTES), 5)

    def test_legal_midi_bytes(self):
        for mod in (M, SEQ, KNOBS, LAYOUTS):
            for name in dir(mod):
                if not name.isupper() or 'OFFSET' in name:
                    continue
                value = getattr(mod, name)
                if 'CHANNEL' in name:
                    for v in flat(value):
                        self.assertTrue(0 <= v <= 15, '%s.%s = %r' % (mod.__name__, name, v))
                elif any(w in name for w in ('NOTE', 'LED', '_CC', 'CCS')):
                    for v in flat(value):
                        self.assertTrue(0 <= v <= 127, '%s.%s = %r' % (mod.__name__, name, v))

    def test_decode_scheme_setting(self):
        self.assertIn(KNOBS.ENCODER_SCHEME, ('offset64', 'twos_complement'))
        self.assertEqual(ENCODERS.decode(65, 'offset64'), 1)
        self.assertEqual(ENCODERS.decode(63, 'offset64'), -1)
        self.assertEqual(ENCODERS.decode(1, 'twos_complement'), 1)
        self.assertEqual(ENCODERS.decode(127, 'twos_complement'), -1)


class Colours(unittest.TestCase):

    def colour_settings(self):
        """(where, value) for every colour constant and setting in the scripts.
        Button on-values (127, an on/off LED) are not colours."""
        found = []
        names = ['CLIP_PLAYING', 'CLIP_STOPPED', 'CLIP_RECORDING', 'CLIP_QUEUED_PLAY',
                 'CLIP_QUEUED_RECORD', 'MIXER_ON_COLOUR', 'MIXER_SOLO_COLOUR', 'MIXER_ARM_COLOUR',
                 'MIXER_STOP_COLOUR', 'MIXER_STOP_QUEUED_COLOUR', 'KEYS_ROOT', 'KEYS_FIFTH',
                 'KEYS_IN_SCALE', 'KEYS_OUT_OF_SCALE', 'KEYS_SETTINGS_ROOT',
                 'KEYS_SETTINGS_CHROMATIC', 'KEYS_SETTINGS_WHITE', 'KEYS_SETTINGS_BLACK',
                 'KEYS_OCTAVE_COLOURS', 'KEYS_SETTINGS_SCALE', 'KEYS_SCALE_FLASH',
                 'KEYS_SETTINGS_CHORDS', 'INTRO_FLAG', 'INTRO_RAINBOW', 'INTRO_FLASH_COLOUR']
        for name in names:
            found += [('midi_layout.' + name, v) for v in flat(getattr(M, name))]
        for name in ('OFF', 'PLAYHEAD_EMPTY', 'PLAYHEAD_NOTE', 'BEAT_MARKER', 'PICKER_LANE',
                     'FALLBACK_STEP', 'FALLBACK_ROWS', 'FALLBACK_PICKER_NOTES',
                     'FALLBACK_PICKER_LOADED'):
            found += [('stepseq.' + name, v) for v in flat(getattr(SEQ, name))]
        found += [('drums.' + kind[0], kind[1]) for kind in DRUMS.KINDS]
        found.append(('drums.OTHER_COLOUR', DRUMS.OTHER_COLOUR))
        return found

    def test_palette_only(self):
        found = self.colour_settings()
        self.assertGreater(len(found), 40)
        for where, value in found:
            self.assertIn(value, PALETTE, where)

    def test_clip_palette_range(self):
        clip = module('MVave_SMC_PAD.clip_launcher')
        for name, colour in clip.SLOT_COLOURS + clip.STOP_COLOURS:
            self.assertIn(colour, PALETTE, name)


class ConstantsModule(unittest.TestCase):
    """midi_layout names the carried-over files use as indexes or counts."""

    def test_lists_are_sixteen_long(self):
        for name in ('KEYS_NOTES', 'KEYS_LEDS', 'SETTINGS_NOTES', 'SETTINGS_LEDS', 'CHORDS_NOTES',
                     'CHORDS_LEDS', 'CHORDS_SETTINGS_NOTES', 'CHORDS_SETTINGS_LEDS'):
            self.assertEqual(len(getattr(M, name)), 16, name)
        # KeysMode's fixed settings-pad indexes fall inside those lists.
        for index in (KEYS.OCTAVE_DOWN, KEYS.OCTAVE_UP, KEYS.SCALE_PREV, KEYS.SCALE_NEXT):
            self.assertTrue(12 <= index < 16)

    def test_grid_dimensions(self):
        for name in ('SESSION_TRACKS', 'SESSION_SCENES'):
            self.assertIsInstance(getattr(M, name), int)
        self.assertEqual(len(M.CLIP_GRID_NOTES), M.SESSION_SCENES)
        for row in M.CLIP_GRID_NOTES:
            self.assertEqual(len(row), M.SESSION_TRACKS)

    def test_octaves_and_presets(self):
        self.assertLessEqual(M.KEYS_OCTAVE_MIN, M.KEYS_OCTAVE)
        self.assertLessEqual(M.KEYS_OCTAVE, M.KEYS_OCTAVE_MAX)
        self.assertLessEqual(M.KEYS_OCTAVE_MIN, M.CHORDS_OCTAVE)
        self.assertLessEqual(M.CHORDS_OCTAVE, M.KEYS_OCTAVE_MAX)
        self.assertGreaterEqual(len(M.KEYS_OCTAVE_COLOURS), M.KEYS_OCTAVE_MAX - M.KEYS_OCTAVE_MIN + 1)
        self.assertIn(M.KEYS_PRESET, range(4))
        self.assertIn(M.CHORDS_PRESET, range(4))
        self.assertNotEqual(M.KEYS_PRESET, M.CHORDS_PRESET)
        self.assertIn(M.KEYS_ROOT_NOTE, range(12))
        self.assertIn(M.KEYS_SCALE, [name for name, _ in LAYOUT.SCALES])
        for preset in M.SESSION_RECORD_PRESETS:
            self.assertIn(preset, range(4))

    def test_intro_settings(self):
        self.assertIn(M.INTRO_STYLE, ('flag', 'rainbow'))
        for name in ('INTRO_SHOW_TICKS', 'INTRO_WAVE_TICKS', 'INTRO_COLOUR_TICKS',
                     'INTRO_FLASH_TICKS', 'INTRO_FLASH_STEP', 'INTRO_FALLBACK_TICKS'):
            value = getattr(M, name)
            self.assertIsInstance(value, int, name)
            self.assertGreater(value, 0, name)
        self.assertTrue(M.INTRO_FLAG and M.INTRO_RAINBOW)

    def test_stepseq_counts(self):
        self.assertEqual(len(SEQ.VELOCITIES), 4)
        self.assertIsInstance(SEQ.MAX_STEPS, int)
        self.assertEqual(SEQ.MAX_STEPS % 16, 0)


class PresetFiles(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.files = [Preset(name) for name in PRESET_FILES]

    def test_sizes(self):
        for name, preset in zip(PRESET_FILES, self.files):
            self.assertEqual(len(preset.data), 3539, name)

    def test_buttons(self):
        # Records are not in panel order; compare note -> LED.
        pad_buttons = {M.PLAY_NOTE: M.PLAY_NOTE, M.STOP_NOTE: None, M.RECORD_NOTE: M.RECORD_NOTE,
                       M.LEFT_NOTE: None, M.RIGHT_NOTE: None}
        for index in (0, 2, 3):
            self.assertEqual(dict(self.files[index].buttons()), pad_buttons, PRESET_FILES[index])
        self.assertEqual(sorted(b[0] for b in self.files[1].buttons()), sorted(SEQ.BUTTON_NOTES))

    def test_buttons_the_scripts_light_have_leds(self):
        seq = dict(self.files[1].buttons())
        for note in SEQ.BUTTON_NOTES:       # STEPSEQ lights all five
            self.assertEqual(seq.get(note), note, 'STEPSEQ button %d' % note)
        for index in (0, 2, 3):              # PAD lights Play and Record
            leds = dict(self.files[index].buttons())
            for note in (M.PLAY_NOTE, M.RECORD_NOTE):
                self.assertIsNotNone(leds.get(note))

    def test_launcher_and_mixer(self):
        p = self.files[0]
        self.assertEqual([n for n, _, _ in p.pads('A')], pad1_first(M.CLIP_GRID_NOTES))
        mixer = set(M.MIXER_ON_NOTES + M.MIXER_SOLO_NOTES + M.MIXER_ARM_NOTES + M.MIXER_STOP_NOTES)
        self.assertEqual(set(n for n, _, _ in p.pads('B')), mixer)
        for bank in 'AB':
            for note, led, lit in p.pads(bank):
                self.assertTrue(lit)
                self.assertEqual(led, PADCTL.feedback_route(note)[0], 'note %d' % note)

    def test_sequencer_and_drums(self):
        p = self.files[1]
        self.assertEqual([n for n, _, _ in p.pads('A')], pad1_first(M.STEPNOTEMAP))
        for note, led, lit in p.pads('A'):
            self.assertEqual(led, note + SEQ.STEP_LED_OFFSET)
            self.assertIn(note, SEQ.STEP_PAD_NOTES)
        self.assertEqual([n for n, _, _ in p.pads('B')], list(M.DRUM_NOTES))
        for note, led, lit in p.pads('B'):
            self.assertFalse(lit)
            self.assertIsNone(led)
        self.assertEqual(tuple(KNOBS.DRUM_NOTES), tuple(M.DRUM_NOTES))

    def test_keys_and_chords(self):
        for p, keys, key_leds, settings, settings_leds in (
                (self.files[2], M.KEYS_NOTES, M.KEYS_LEDS, M.SETTINGS_NOTES, M.SETTINGS_LEDS),
                (self.files[3], M.CHORDS_NOTES, M.CHORDS_LEDS, M.CHORDS_SETTINGS_NOTES,
                 M.CHORDS_SETTINGS_LEDS)):
            self.assertEqual([(n, l) for n, l, _ in p.pads('A')], list(zip(keys, key_leds)))
            self.assertEqual([(n, l) for n, l, _ in p.pads('B')],
                             list(zip(settings, settings_leds)))
        self.assertEqual(tuple(KNOBS.KEYS_REPEAT_NOTES), tuple(M.KEYS_NOTES))
        self.assertEqual(tuple(KNOBS.CHORDS_REPEAT_NOTES), tuple(M.CHORDS_NOTES))

    def test_encoders(self):
        expected = ((M.ENCODER_CCS_P12_BANK1, M.ENCODER_CCS_P1_BANK2),
                    (M.ENCODER_CCS_P12_BANK1, M.ENCODER_CCS_P2_BANK2),
                    (M.ENCODER_CCS_P34_BANK1, M.ENCODER_CCS_P34_BANK2),
                    (M.ENCODER_CCS_P34_BANK1, M.ENCODER_CCS_P34_BANK2))
        for name, p, (bank1, bank2) in zip(PRESET_FILES, self.files, expected):
            # Records run in the device's own order, not panel order.
            self.assertEqual(sorted(p.encoders(1)), sorted(bank1), name)
            self.assertEqual(sorted(p.encoders(2)), sorted(bank2), name)
        used = set(M.ENCODER_CCS_P12_BANK1 + M.ENCODER_CCS_P1_BANK2 + M.ENCODER_CCS_P2_BANK2 +
                   M.ENCODER_CCS_P34_BANK1 + M.ENCODER_CCS_P34_BANK2)
        self.assertEqual(used, set(KNOBS.ENCODER_CCS))

    def test_preset4_copies_preset3_controls(self):
        keys, chords = self.files[2], self.files[3]
        self.assertEqual(chords.data[:211], keys.data[:211])


if __name__ == '__main__':
    unittest.main()


class Revisions(unittest.TestCase):
    """Each script logs its SCRIPT_REVISION when it loads, so a pasted Log.txt
    says which version the user has installed."""

    def test_each_script_logs_its_revision(self):
        for package in ('MVave_SMC_PAD', 'MVave_SMC_STEPSEQ', 'MVave_SMC_KNOBS'):
            with self.subTest(package=package):
                revision = module(package + '.surface').SCRIPT_REVISION
                self.assertIsInstance(revision, int)
                self.assertGreaterEqual(revision, 1)
                rig = support.Rig()
                self.addCleanup(rig.close)
                rig.load(package)
                loaded = [line for line in rig.log if line.startswith(package + ': loaded (')]
                self.assertEqual(len(loaded), 1, rig.log)
                self.assertIn('(rev %d, ' % revision, loaded[0])


class Scheduling(unittest.TestCase):
    """The _Framework stand-in schedules the way Live does."""

    def test_falsy_parameter_is_dropped(self):
        from _Framework import core as framework
        rig = support.Rig()
        surface = framework.ControlSurface(support.CInstance(rig))
        self.addCleanup(surface.disconnect)
        calls = []

        def record(*args):
            calls.append(args)

        for parameter in (None, False, 0, '', 'x', 3, True):
            surface.schedule_message(1, record, parameter)
        surface.update_display()
        self.assertEqual(calls, [(), (), (), (), ('x',), (3,), (True,)])
