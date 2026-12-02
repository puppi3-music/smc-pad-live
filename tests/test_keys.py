# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The keyboard (preset 3) and the chord keyboard
# (preset 4), driven through the PAD script and the fake Live song.
import support  # noqa: F401  (first: puts the Live stand-ins on the path)
import unittest

import Live

from support import PadCase, module

M = module('MVave_SMC_PAD.midi_layout')
KEYS = module('MVave_SMC_PAD.KeysMode')
LAYOUT = module('MVave_SMC_PAD.KeysLayout')
SEQ = module('MVave_SMC_STEPSEQ.settings')

ROOT_PADS = range(12)
DOWN, UP, PREV, NEXT = KEYS.OCTAVE_DOWN, KEYS.OCTAVE_UP, KEYS.SCALE_PREV, KEYS.SCALE_NEXT
SCALE_NAMES = [name for name, _ in LAYOUT.SCALES]

# docs/HARDWARE.md 4.5: colours that blur together on the device.
BLURRING = {(6, 21), (20, 21), (6, 62), (20, 62), (21, 62), (14, 56), (12, 26), (12, 28),
            (4, 46), (15, 59)}


def blur(a, b):
    return (min(a, b), max(a, b)) in BLURRING


class KeysCase(PadCase):

    chords = False

    def mode(self):
        return self.pad.chords_mode if self.chords else self.pad.keys_mode

    def settings(self, index):
        notes = M.CHORDS_SETTINGS_NOTES if self.chords else M.SETTINGS_NOTES
        self.rig.tap(notes[index])
        self.rig.tick(2)

    def settings_led(self, index):
        leds = M.CHORDS_SETTINGS_LEDS if self.chords else M.SETTINGS_LEDS
        return leds[index]

    def key_leds(self):
        return M.CHORDS_LEDS if self.chords else M.KEYS_LEDS

    def targets(self):
        return self.mode().targets()

    def live_scale(self, name, intervals=None):
        self.song.set_scale(name, intervals or Live.SCALE_INTERVALS[name])
        self.rig.tick(2)

    def live_root(self, root):
        self.song.root_note = root
        self.rig.tick(2)

    def octave_to_end(self, index, presses=15):
        for _ in range(presses):
            self.settings(index)


# ------------------------------------------------------------------ keyboard (preset 3)

class Keyboard(KeysCase, unittest.TestCase):

    def test_rows_in_fourths(self):
        notes = self.targets()
        scale = LAYOUT.SCALES[0][1]
        positions = []
        for note in notes[::4]:
            offset = note - notes[0]
            positions.append(7 * (offset // 12) + scale.index(offset % 12))
        self.assertEqual(positions, [0, 3, 6, 9])      # a fourth up the scale each row
        self.assertEqual(notes[4] - notes[0], 5)

    def test_key_pads_are_translated(self):
        targets = self.targets()
        for index, note in enumerate(M.KEYS_NOTES):
            routes = self.rig.press(note)
            self.assertEqual(routes, [('track', M.KEYS_CHANNEL, targets[index])])

    def test_key_colours(self):
        leds = self.rig.leds()
        for index, note in enumerate(self.targets()):
            expected = {0: M.KEYS_ROOT, 7: M.KEYS_FIFTH}.get(note % 12, M.KEYS_IN_SCALE)
            self.assertEqual(leds[M.KEYS_LEDS[index]], expected, index)
        self.assertEqual((M.KEYS_ROOT, M.KEYS_FIFTH), (21, 24))

    def test_the_fifth_colour_stands_out(self):
        others = (M.KEYS_ROOT, M.KEYS_IN_SCALE, M.KEYS_OUT_OF_SCALE)
        for other in others:
            self.assertNotEqual(M.KEYS_FIFTH, other)
            self.assertFalse(blur(M.KEYS_FIFTH, other), other)

    def test_lit_root_toggles_chromatic(self):
        in_key = self.targets()
        self.settings(0)
        chromatic = self.targets()
        self.assertEqual(chromatic, [chromatic[0] + (i // 4) * 4 + i % 4 for i in range(16)])
        self.assertIn('chromatic', self.rig.status[-1])
        self.settings(0)
        self.assertEqual(self.targets(), in_key)
        self.assertIn('in key', self.rig.status[-1])

    def test_chromatic_colours(self):
        self.settings(0)
        self.assertEqual(self.rig.leds()[self.settings_led(0)], M.KEYS_SETTINGS_CHROMATIC)
        self.settings(2)                    # key of D, still chromatic
        notes = self.targets()
        self.assertEqual(notes[0] % 12, 2)
        self.assertEqual(notes, [notes[0] + (i // 4) * 4 + i % 4 for i in range(16)])
        leds = self.rig.leds()
        major = (0, 2, 4, 5, 7, 9, 11)
        for index, note in enumerate(notes):
            offset = (note - 2) % 12
            if offset == 0:
                expected = M.KEYS_ROOT
            elif offset == 7:
                expected = M.KEYS_FIFTH
            elif offset in major:
                expected = M.KEYS_IN_SCALE
            else:
                expected = M.KEYS_OUT_OF_SCALE
            self.assertEqual(leds[M.KEYS_LEDS[index]], expected, index)
        for pad in ROOT_PADS:
            if pad == 2:
                continue
            colour = M.KEYS_SETTINGS_BLACK if pad in LAYOUT.BLACK_KEYS else M.KEYS_SETTINGS_WHITE
            self.assertEqual(leds[self.settings_led(pad)], colour)

    def test_locrian_has_no_fifth(self):
        self.live_scale('Locrian')
        leds = self.rig.leds()
        self.assertNotIn(M.KEYS_FIFTH, [leds[led] for led in M.KEYS_LEDS])

    def test_root_pad_sets_the_key(self):
        self.settings(5)
        self.assertEqual(self.song.root_note, 5)
        self.assertEqual(self.targets()[0] % 12, 5)

    def test_next_and_previous_scale(self):
        self.settings(NEXT)
        self.assertEqual(self.song.scale_name, SCALE_NAMES[1])
        root = self.targets()[0]
        self.assertEqual(set((n - root) % 12 for n in self.targets()), set(LAYOUT.SCALES[1][1]))
        self.settings(PREV)
        self.settings(PREV)                 # previous from the first wraps
        self.assertEqual(self.song.scale_name, SCALE_NAMES[-1])

    def flicker_count(self, index, ticks=12):
        led = self.settings_led(index)
        colours = []
        for _ in range(ticks):
            colours += [m[2] for m in self.rig.sent if m[1] == led]
            del self.rig.sent[:]
            self.rig.tick()
        return colours

    def test_flicker_on_reaching_major(self):
        self.settings(PREV)                 # onto the last scale
        self.rig.clear()
        self.settings(NEXT)                 # wraps to Major
        colours = self.flicker_count(NEXT)
        self.assertEqual(colours.count(M.KEYS_SCALE_FLASH), M.KEYS_SCALE_FLASH_TIMES)
        self.assertEqual(colours[-1], M.KEYS_SETTINGS_SCALE)
        self.settings(NEXT)                 # Minor
        self.rig.clear()
        self.settings(PREV)                 # previous landing on Major
        self.assertEqual(self.flicker_count(PREV).count(M.KEYS_SCALE_FLASH),
                         M.KEYS_SCALE_FLASH_TIMES)
        self.rig.clear()
        self.settings(NEXT)                 # Minor: no flicker
        self.assertNotIn(M.KEYS_SCALE_FLASH, self.flicker_count(NEXT))
        self.assertNotEqual(M.KEYS_SCALE_FLASH, M.KEYS_SETTINGS_SCALE)

    def test_flicker_cut_short(self):
        self.settings(PREV)
        self.settings(NEXT)                 # flicker starts
        self.settings(NEXT)                 # off Major
        self.rig.clear()
        self.rig.tick(10)
        self.assertEqual([m for m in self.rig.sent if m[1] in M.SETTINGS_LEDS], [])

    def test_flicker_after_disconnect(self):
        self.settings(PREV)
        self.rig.tap(M.SETTINGS_NOTES[NEXT])
        self.rig.tick()                 # the flicker is under way, its next tick scheduled
        self.assertGreater(self.pad.pending_tasks(), 0)
        self.pad.disconnect()
        self.rig.clear()
        for _ in range(10):
            self.pad.update_display()
        self.assertEqual(self.rig.sent, [])

    def test_unknown_scale_still_plays(self):
        self.live_scale('Bebop Major', (0, 2, 4, 5, 7, 8, 9, 11))
        targets = self.targets()
        self.assertNotIn(None, targets)
        self.assertEqual((targets[1] - targets[0]) % 12, 2)
        self.assertEqual(self.rig.press(M.KEYS_NOTES[5]), [('track', M.KEYS_CHANNEL, targets[5])])

    def test_pads_follow_live(self):
        before = self.targets()
        self.live_scale('Minor')
        after = self.targets()
        self.assertNotEqual(before, after)
        self.assertEqual(self.rig.press(M.KEYS_NOTES[2]), [('track', M.KEYS_CHANNEL, after[2])])

    def test_octave_buttons(self):
        start = self.targets()[0]
        self.settings(UP)
        self.assertEqual(self.targets()[0], start + 12)
        self.octave_to_end(UP)
        top = self.targets()[0]
        self.assertEqual(top, 12 * (M.KEYS_OCTAVE_MAX + 2))
        self.octave_to_end(DOWN)
        self.assertEqual(self.targets()[0], 12 * (M.KEYS_OCTAVE_MIN + 2))

    def test_high_root_stops_an_octave_early(self):
        self.settings(11)
        self.octave_to_end(UP)
        targets = self.targets()
        self.assertTrue(any(n is not None for n in targets))
        self.assertLessEqual(targets[0], 127)
        self.settings(DOWN)
        lower = self.targets()[0]
        self.assertEqual(targets[0] - lower, 12)

    def test_root_change_at_the_top_octave(self):
        self.octave_to_end(UP)
        top = self.targets()[0]
        self.settings(11)
        self.assertEqual(self.targets()[0], top - 12 + 11)     # stepped down an octave
        self.settings(0)
        self.assertEqual(self.targets()[0], top)               # back to the octave asked for

    def test_root_from_live_drops_the_octave(self):
        self.octave_to_end(UP)
        self.rig.clear()
        self.live_root(11)
        self.assertTrue(self.rig.status)
        self.assertIn('octave held down', self.rig.status[-1])

    def test_top_octave_count(self):
        self.octave_to_end(UP)
        playing = sum(1 for n in self.targets() if n is not None)
        self.assertLess(playing, 16)
        self.assertIn('%d of 16 pads play' % playing, self.rig.status[-1])

    def test_bottom_reaches_0(self):
        self.octave_to_end(DOWN)
        self.assertEqual(self.targets()[0], 0)

    def test_octave_down_from_what_plays(self):
        self.settings(11)
        self.octave_to_end(UP)          # asked for the top; played one lower
        played = self.targets()[0]
        self.settings(DOWN)
        self.assertEqual(self.targets()[0], played - 12)

    def test_octave_pad_leds(self):
        leds = self.rig.leds()
        step = M.KEYS_OCTAVE - M.KEYS_OCTAVE_MIN
        self.assertEqual(leds[self.settings_led(DOWN)], M.KEYS_OCTAVE_COLOURS[step - 1])
        self.assertEqual(leds[self.settings_led(UP)], M.KEYS_OCTAVE_COLOURS[step + 1])
        self.settings(UP)
        leds = self.rig.leds()
        self.assertEqual(leds[self.settings_led(DOWN)], M.KEYS_OCTAVE_COLOURS[step])
        self.assertEqual(leds[self.settings_led(UP)], M.KEYS_OCTAVE_COLOURS[step + 2])

    def test_no_collision(self):
        # Translated notes go out on KEYS_CHANNEL; nothing on port 3 listens there.
        self.assertNotIn(M.KEYS_CHANNEL, (M.CONTROL_CHANNEL, SEQ.CONTROL_CHANNEL))
        handle = self.rig.midi_map(self.pad)
        scripts = set((c, n) for kind, c, n in handle.forwarded if kind == 'note')
        for _, intervals in LAYOUT.SCALES:
            for root in range(12):
                for octave in range(M.KEYS_OCTAVE_MIN, M.KEYS_OCTAVE_MAX + 1):
                    for chromatic in (False, True):
                        for index in range(16):
                            note = LAYOUT.pad_note(index, root, octave, intervals, chromatic)
                            if note is not None:
                                self.assertNotIn((M.KEYS_CHANNEL, note), scripts)
                        for index in range(16):
                            note = LAYOUT.chord_note(index, root, octave, intervals)
                            if note is not None:
                                self.assertNotIn((M.KEYS_CHANNEL, note), scripts)

    def test_disconnect(self):
        mode = self.mode()
        self.assertGreater(self.song.listener_count('root_note'), 0)
        self.pad.disconnect()
        self.assertEqual(self.song.listener_count('root_note'), 0)
        self.assertEqual(self.song.listener_count('scale_name'), 0)
        for note in M.SETTINGS_NOTES:
            button = self.rig.control(self.pad, 'Note_%d' % note)
            self.assertEqual(button._value_listeners, [])
        self.assertIsNotNone(mode)


# ------------------------------------------------------------------ chord keyboard (preset 4)

class Chords(KeysCase, unittest.TestCase):

    chords = True

    def test_chords_up_the_scale(self):
        notes = self.targets()
        scale = LAYOUT.SCALES[0][1]
        for index, note in enumerate(notes):
            self.assertEqual(note - notes[0], 12 * (index // 7) + scale[index % 7], index)

    def test_chord_colours(self):
        leds = self.rig.leds()
        for index, note in enumerate(self.targets()):
            if note % 12 == 0:
                self.assertEqual(leds[M.CHORDS_LEDS[index]], M.KEYS_ROOT)
            elif note % 12 == 7:
                self.assertEqual(leds[M.CHORDS_LEDS[index]], M.KEYS_FIFTH)

    def test_preset3_untouched(self):
        keys = self.pad.keys_mode.targets()
        self.settings(UP)
        self.assertEqual(self.pad.keys_mode.targets(), keys)
        self.assertEqual(self.pad.keys_mode.targets(),
                         [LAYOUT.pad_note(i, 0, M.KEYS_OCTAVE, LAYOUT.SCALES[0][1])
                          for i in range(16)])

    def test_lit_root_is_inert(self):
        before = self.targets()
        self.settings(0)
        self.assertEqual(self.targets(), before)
        self.assertEqual(self.rig.leds()[self.settings_led(0)], M.KEYS_SETTINGS_CHORDS)
        self.assertEqual(M.KEYS_SETTINGS_CHORDS, 56)

    def test_shared_and_separate_state(self):
        keys_before = self.pad.keys_mode.targets()
        self.settings(2)                        # key of D on preset 4
        self.assertEqual(self.pad.keys_mode.targets()[0] % 12, 2)
        self.settings(NEXT)                     # scale on preset 4
        self.assertEqual(self.pad.keys_mode._scale_name, self.mode()._scale_name)
        keys_now = self.pad.keys_mode.targets()
        self.settings(UP)                       # octave on preset 4 only
        self.assertEqual(self.pad.keys_mode.targets(), keys_now)
        self.assertNotEqual(keys_before, keys_now)

    def test_follows_live(self):
        before = self.targets()
        self.live_scale('Minor')
        self.assertNotEqual(self.targets(), before)

    def test_chord_pads_are_translated(self):
        targets = self.targets()
        for index, note in enumerate(M.CHORDS_NOTES):
            self.assertEqual(self.rig.press(note), [('track', M.KEYS_CHANNEL, targets[index])])

    def test_notes_and_leds_free(self):
        chord_notes = set(M.CHORDS_NOTES + M.CHORDS_SETTINGS_NOTES)
        chord_leds = set(M.CHORDS_LEDS + M.CHORDS_SETTINGS_LEDS)
        other_notes = set(M.KEYS_NOTES + M.SETTINGS_NOTES) | set(
            n for row in M.CLIP_GRID_NOTES for n in row) | set(range(49, 65)) | set(range(17, 22))
        other_leds = set(M.KEYS_LEDS + M.SETTINGS_LEDS) | set(range(33, 49)) | set(
            range(85, 101)) | {17, 19}
        self.assertEqual(chord_notes & other_notes, set())
        self.assertEqual(chord_leds & other_leds, set())


if __name__ == '__main__':
    unittest.main()
