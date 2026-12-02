# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The PAD script's inputs, LED routing, clip grid,
# buttons, selection, repaint and disconnect.
import support  # noqa: F401  (first: puts the Live stand-ins on the path)
import unittest

import Live
from _Framework.ClipSlotComponent import ClipSlotComponent

from support import (NOTE_ON, PadCase, Recorder, fake_sibling, hook, live_listener_count,
                     module, patched, removed)

M = module('MVave_SMC_PAD.midi_layout')
PAD = module('MVave_SMC_PAD.surface')
CLIPS = module('MVave_SMC_PAD.clip_launcher')
KEYS = module('MVave_SMC_PAD.KeysMode')
INTRO = module('MVave_SMC_PAD.StartupIntro')


def grid_note(row, col):
    return M.CLIP_GRID_NOTES[row][col]


def grid_led(row, col):
    return grid_note(row, col) + M.PAD_LED_OFFSET


class Boom(object):
    def __init__(self, *a, **k):
        raise RuntimeError('this Live has no scale API')


# ------------------------------------------------------------------ inputs, LED routing, clip grid

class InputsAndRouting(PadCase, unittest.TestCase):

    def test_every_port3_note_is_a_button(self):
        handle = self.rig.midi_map(self.pad)
        for note in range(128):
            self.assertNotEqual(handle.route('note', M.CONTROL_CHANNEL, note), ('nowhere',),
                                'note %d' % note)

    def test_clip_leds_go_to_led_numbers(self):
        self.rig.clear()
        self.song.tracks[0].clip_slots[0].put_clip().set_state(playing=True)
        self.assertIn((NOTE_ON, grid_led(0, 0), M.CLIP_PLAYING), self.rig.sent)
        self.assertNotIn(grid_note(0, 0), self.rig.leds())

    def test_mixer_on_becomes_the_row_colour(self):
        self.rig.clear()
        self.song.tracks[0].solo = True
        led = M.MIXER_SOLO_NOTES[0] + M.MIXER_LED_OFFSET
        self.assertEqual(self.rig.leds()[led], M.MIXER_SOLO_COLOUR)
        self.assertEqual(M.MIXER_SOLO_COLOUR, 21)
        self.rig.clear()
        self.rig.control(self.pad, 'Note_%d' % M.MIXER_SOLO_NOTES[1]).send_value(127, force=True)
        self.assertEqual(self.rig.sent, [(NOTE_ON, M.MIXER_SOLO_NOTES[1] + M.MIXER_LED_OFFSET, 21)])
        self.song.tracks[0].solo = False
        self.assertEqual(self.rig.leds()[led], 0)

    def test_track_on_row_is_lit_while_not_muted(self):
        # Live's framework lights a mute button while the track IS muted
        # unless inverted feedback is asked for.
        led = M.MIXER_ON_NOTES[0] + M.MIXER_LED_OFFSET
        self.song.tracks[0].mute = False
        self.assertEqual(self.rig.leds()[led], M.MIXER_ON_COLOUR)
        self.song.tracks[0].mute = True
        self.assertEqual(self.rig.leds()[led], 0)

    def test_keyboard_feedback_is_routed_away(self):
        for notes, leds in ((M.KEYS_NOTES, M.KEYS_LEDS), (M.SETTINGS_NOTES, M.SETTINGS_LEDS)):
            for note, led in zip(notes, leds):
                self.rig.clear()
                self.rig.control(self.pad, 'Note_%d' % note).send_value(40, force=True)
                self.assertEqual(self.rig.sent, [(NOTE_ON, led, 40)])

    def test_no_ccs_on_port3(self):
        handle = self.rig.midi_map(self.pad)
        self.assertEqual([k for k in handle.forwarded if k[0] == 'cc'], [])
        self.assertEqual([k for k in handle.translations if k[0] == 'cc'], [])

    def test_each_port3_message_reaches_knobs_first(self):
        clip = self.song.tracks[0].clip_slots[3].put_clip()
        note = grid_note(3, 0)
        with fake_sibling('MVave_SMC_KNOBS', [Recorder(self.rig.events)]):
            self.rig.clear()
            self.rig.press(note)
        kinds = [e[0] for e in self.rig.events]
        self.assertEqual(kinds[0], 'port3_seen')
        self.assertEqual(self.rig.events[0][1], (NOTE_ON, note, 127))
        self.assertIn(('clip fire button', clip, True), self.rig.events)
        with fake_sibling('MVave_SMC_KNOBS', [Recorder(self.rig.events, raises=['port3_seen'])]):
            self.rig.clear()
            self.rig.release(note)
            self.rig.press(note)
        self.assertEqual(len(self.faults('KNOBS')), 1)
        self.assertIn(('clip fire button', clip, True), self.rig.events)


class ClipColours(PadCase, unittest.TestCase):

    def build(self, song):
        t0, t1 = song.tracks[0], song.tracks[1]
        t0.clip_slots[0].put_clip().set_state(playing=True)
        t0.clip_slots[1].put_clip()
        t0.clip_slots[2].put_clip().set_state(playing=True, recording=True)
        t0.clip_slots[3].put_clip().set_state(triggered=True)
        t1.clip_slots[0].set_state(triggered=True, record_on_start=True)

    def test_clip_state_colours(self):
        leds = self.rig.leds()
        expected = [(0, 0, 5), (1, 0, 15), (2, 0, 14), (3, 0, 21), (0, 1, 24), (1, 1, 0)]
        for row, col, colour in expected:
            self.assertEqual(leds[grid_led(row, col)], colour, (row, col))


class MissingColourSetter(PadCase, unittest.TestCase):
    load_on_setup = False

    def test_logged_once_and_launching_works(self):
        with removed(ClipSlotComponent, 'set_recording_value'):
            self.load()
        lines = [l for l in self.rig.log if 'set_recording_value' in l]
        self.assertEqual(len(lines), 1)
        clip = self.song.tracks[1].clip_slots[1].put_clip()
        self.rig.press(grid_note(1, 1))
        self.assertIn(('clip fire button', clip, True), self.rig.events)


# ------------------------------------------------------------------ pressing a pad

class PressingAPad(PadCase, unittest.TestCase):

    def slot(self, row=0, col=0):
        return self.song.tracks[col].clip_slots[row]

    def test_slot_with_a_clip_launches(self):
        clip = self.slot().put_clip()
        self.rig.press(grid_note(0, 0))
        self.assertIn(('clip fire button', clip, True), self.rig.events)

    def test_empty_midi_slot_makes_a_clip(self):
        for armed in (False, True):
            slot = self.slot(1 if armed else 0, 0)
            slot.canonical_parent.arm = armed
            self.rig.clear()
            self.rig.press(grid_note(1 if armed else 0, 0))
            self.assertEqual(self.rig.events_of('create clip'), [('create clip', slot, 4.0)])
            self.assertIs(self.song.view.highlighted_clip_slot, slot)
            self.assertIn(('show view', 'Detail/Clip'), self.rig.events)
            self.rig.release(grid_note(1 if armed else 0, 0))

    def test_bar_length_follows_the_signature(self):
        for col, (num, den) in enumerate(((3, 4), (6, 8))):
            self.song.signature_numerator, self.song.signature_denominator = num, den
            self.rig.tap(grid_note(0, col))
            self.assertEqual(self.slot(0, col).clip.length, 3.0)

    def test_the_release_is_swallowed_once(self):
        self.rig.press(grid_note(0, 0))
        clip = self.slot().clip
        self.rig.release(grid_note(0, 0))
        self.assertEqual(self.rig.events_of('clip fire button'), [])
        self.rig.press(grid_note(0, 0))
        self.rig.release(grid_note(0, 0))
        self.assertEqual(self.rig.events_of('clip fire button'),
                         [('clip fire button', clip, True), ('clip fire button', clip, False)])

    def test_a_lost_release_is_not_swallowed_later(self):
        # The release after a create never arrives (a preset switch while the
        # pad is held): the next press and release must behave normally.
        self.rig.press(grid_note(0, 0))
        clip = self.slot().clip
        self.rig.press(grid_note(0, 0))
        self.rig.release(grid_note(0, 0))
        self.assertEqual(self.rig.events_of('clip fire button'),
                         [('clip fire button', clip, True), ('clip fire button', clip, False)])

    def check_default_press(self, slot, note):
        track = slot.canonical_parent
        track.arm = False
        self.rig.clear()
        self.rig.press(note)
        self.assertEqual(self.rig.events_of('create clip'), [])
        self.assertIn(('stop track clips', track), self.rig.events)
        self.rig.release(note)
        track.arm = True
        self.rig.clear()
        self.rig.press(note)
        self.assertIn(('record into slot', slot), self.rig.events)
        self.assertIsNone(slot.clip)

    def test_empty_audio_slot_gets_lives_default(self):
        track = self.song.tracks[2]
        track.has_midi_input, track.has_audio_input = False, True
        self.check_default_press(self.slot(0, 2), grid_note(0, 2))

    def test_new_clip_length_zero(self):
        with patched(CLIPS, 'NEW_CLIP_BARS', 0):
            self.check_default_press(self.slot(0, 1), grid_note(0, 1))

    def test_create_raises_but_a_clip_appeared(self):
        slot = self.slot()
        slot.raise_after = True
        self.rig.press(grid_note(0, 0))
        self.assertIsNotNone(slot.clip)
        self.rig.release(grid_note(0, 0))
        self.assertEqual(self.rig.events_of('clip fire button'), [])
        self.assertEqual(self.rig.events_of('slot fire button'), [])

    def test_create_raises_and_nothing_appeared(self):
        slot = self.slot()
        slot.refuse = True
        self.rig.press(grid_note(0, 0))
        self.assertIsNone(slot.clip)
        self.assertIn(('slot fire button', slot, True), self.rig.events)
        self.assertIn(('stop track clips', slot.canonical_parent), self.rig.events)


# ------------------------------------------------------------------ buttons

class Buttons(PadCase, unittest.TestCase):

    def build(self, song):
        song.tracks[1].devices = [Live.Device('D%d' % n, events=song.events) for n in range(3)]
        for device in song.tracks[1].devices:
            device.canonical_parent = song.tracks[1]
        song.tracks[1].view.selected_device = song.tracks[1].devices[1]
        song.add_track('Return A', 'return')

    def test_play(self):
        self.rig.clear()
        self.rig.tap(M.PLAY_NOTE)
        self.assertTrue(self.song.is_playing)
        self.assertEqual(self.rig.leds()[M.PLAY_NOTE], 127)
        self.song.stop_playing()
        self.assertEqual(self.rig.leds()[M.PLAY_NOTE], 0)

    def test_stop_alone_stops_on_release(self):
        self.song.is_playing = True
        self.rig.press(M.STOP_NOTE)
        self.assertTrue(self.song.is_playing)
        self.rig.release(M.STOP_NOTE)
        self.assertFalse(self.song.is_playing)

    def test_stop_and_arrow_steps_devices(self):
        track = self.song.tracks[1]
        self.song.view.selected_track = track
        self.song.is_playing = True
        self.rig.press(M.STOP_NOTE)
        self.rig.tap(M.RIGHT_NOTE)
        self.rig.release(M.STOP_NOTE)
        self.assertIs(track.view.selected_device, track.devices[2])
        self.assertIs(self.pad._device_component.device(), track.devices[2])
        self.assertTrue(self.song.is_playing)
        self.assertEqual(self.song.view.selected_track, track)

    def test_arrows_alone_step_tracks(self):
        tracks = self.song.tracks
        self.song.view.selected_track = tracks[1]
        self.rig.tap(M.LEFT_NOTE)
        self.assertIs(self.song.view.selected_track, tracks[0])
        self.rig.tap(M.LEFT_NOTE)
        self.assertIs(self.song.view.selected_track, tracks[0])
        self.rig.tap(M.RIGHT_NOTE)
        self.assertIs(self.song.view.selected_track, tracks[1])
        self.song.view.selected_track = self.song.master_track
        self.rig.tap(M.RIGHT_NOTE)
        self.assertIs(self.song.view.selected_track, self.song.master_track)

    def test_stop_held_through_a_switch_is_let_go(self):
        self.song.view.selected_track = self.song.tracks[1]
        self.song.is_playing = True
        self.rig.press(M.STOP_NOTE)
        self.pad.preset_changed(2)
        self.rig.tap(M.RIGHT_NOTE)      # a fresh arrow: steps the track
        self.assertIs(self.song.view.selected_track, self.song.tracks[2])
        self.rig.tap(M.STOP_NOTE)       # a fresh Stop: stops on release
        self.assertFalse(self.song.is_playing)

    def test_record_on_preset1_or_unknown(self):
        for preset in (None, 0):
            if preset is not None:
                self.pad.preset_changed(preset)
            before = self.song.record_mode
            self.rig.tap(M.RECORD_NOTE)
            self.assertEqual(self.song.record_mode, not before)
            self.assertFalse(self.song.session_record)
            self.assertEqual(self.rig.leds()[M.RECORD_NOTE], 127 if not before else 0)

    def test_record_on_presets_3_and_4(self):
        for preset in (2, 3):
            self.pad.preset_changed(preset)
            before = self.song.session_record
            self.rig.tap(M.RECORD_NOTE)
            self.assertEqual(self.song.session_record, not before)
            self.assertFalse(self.song.record_mode)
            self.assertEqual(self.rig.leds()[M.RECORD_NOTE], 0 if before else 127)

    def test_record_led_follows_both_record_states(self):
        self.song.record_mode = True
        self.assertEqual(self.rig.leds()[M.RECORD_NOTE], 127)
        self.pad.preset_changed(2)
        self.assertEqual(self.rig.leds()[M.RECORD_NOTE], 0)
        self.song.session_record = True
        self.assertEqual(self.rig.leds()[M.RECORD_NOTE], 127)
        self.rig.clear()
        self.pad.refresh_state()
        self.assertEqual(self.rig.leds()[M.RECORD_NOTE], 127)


# ------------------------------------------------------------------ selected track, preset change, repaint, disconnect

class SelectedTrack(PadCase, unittest.TestCase):

    def build(self, song):
        song.tracks[1].devices = [Live.Device('A', events=song.events),
                                  Live.Device('B', events=song.events)]
        for device in song.tracks[1].devices:
            device.canonical_parent = song.tracks[1]

    def test_blue_hand_follows_the_track(self):
        track = self.song.tracks[1]
        self.song.view.selected_track = track
        self.assertIs(track.view.selected_device, track.devices[0])
        self.assertIs(self.pad._device_component.device(), track.devices[0])
        self.song.view.selected_track = self.song.tracks[2]
        self.assertIsNone(self.pad._device_component.device())

    def test_framework_fault_on_track_change(self):
        track = self.song.tracks[1]
        with hook('selected_track_raises'):
            self.song.view.selected_track = track
        self.assertEqual(len(self.faults('selected track: framework')), 1)
        self.assertIs(track.view.selected_device, track.devices[0])


class Repaint(PadCase, unittest.TestCase):

    def keys_leds(self, sent):
        return [m for m in sent if m[1] in M.KEYS_LEDS + M.SETTINGS_LEDS]

    def chords_leds(self, sent):
        return [m for m in sent if m[1] in M.CHORDS_LEDS + M.CHORDS_SETTINGS_LEDS]

    def test_only_the_layout_that_is_up_repaints_its_keyboard(self):
        keys, chords = self.pad.keys_mode, self.pad.chords_mode
        expected = {None: (keys, chords), 0: (), 1: (), 2: (keys,), 3: (chords,)}
        for preset in (None, 0, 1, 2, 3):
            self.assertEqual(KEYS.modes_to_repaint(preset, keys, chords), expected[preset])
            if preset is not None:
                self.pad.preset_changed(preset)
            self.rig.clear()
            self.pad.refresh_state()
            self.assertEqual(bool(self.keys_leds(self.rig.sent)), keys in expected[preset], preset)
            self.assertEqual(bool(self.chords_leds(self.rig.sent)), chords in expected[preset],
                             preset)

    def test_repaint_order(self):
        self.pad.play_intro(True)
        self.rig.tick(3)
        self.rig.clear()
        self.pad.refresh_state()
        sent = self.rig.sent
        record = [i for i, m in enumerate(sent) if m[1] == M.RECORD_NOTE]
        keys = [i for i, m in enumerate(sent) if m in self.keys_leds(sent) + self.chords_leds(sent)]
        grid = set(grid_led(r, c) for r in range(4) for c in range(4))
        framework = [i for i, m in enumerate(sent) if m[1] in grid and i < keys[0]]
        self.assertEqual(len(record), 1)
        self.assertTrue(framework)
        self.assertLess(max(keys), record[0])
        tail = sent[record[0] + 1:]
        frame = INTRO.frame(3, INTRO.grid_leds())
        self.assertEqual(dict((m[1], m[2]) for m in tail), frame)

    def test_no_parameter_feedback_on_port3(self):
        self.assertEqual(tuple(self.pad._device_component.parameter_controls), ())
        cc_controls = [c for c in self.pad.controls() if c.message_type() != 0]
        self.assertEqual(cc_controls, [])


class Construction(PadCase, unittest.TestCase):
    load_on_setup = False

    def test_repaint_before_construction_finishes(self):
        with hook('refresh_in_init'):
            self.load()
        self.assertIn(self.pad, PAD.MVave_SMC_PAD._active_instances)

    def test_a_keyboard_that_failed_to_build(self):
        with patched(PAD, 'KeysMode', Boom):
            self.load()
            self.assertIsNone(self.pad.keys_mode)
            self.assertIsNone(self.pad.chords_mode)
            for preset in (2, 3, 0, 2):
                self.pad.preset_changed(preset)
            self.pad.refresh_state()
            clip = self.song.tracks[0].clip_slots[0].put_clip()
            self.rig.press(grid_note(0, 0))
            self.assertIn(('clip fire button', clip, True), self.rig.events)
            self.pad.disconnect()
        self.assertEqual(len(self.faults('build keyboard')), 1)
        self.assertEqual(len(self.faults('build chord keyboard')), 1)
        self.assertEqual(len(self.faults()), 2)
        self.assertNotIn(self.pad, PAD.MVave_SMC_PAD._active_instances)


class Disconnect(PadCase, unittest.TestCase):
    load_on_setup = False

    def build(self, song):
        song.tracks[0].arm = True
        song.tracks[0].clip_slots[0].put_clip().set_state(playing=True)

    def test_disconnect_fully_built(self):
        self.assertEqual(live_listener_count(self.song), 0)
        pad = self.load()
        self.assertGreater(live_listener_count(self.song), 0)
        pad.preset_changed(3)
        self.rig.tick(2)
        pad.disconnect()
        self.assertEqual(live_listener_count(self.song), 0)
        self.assertNotIn(pad, PAD.MVave_SMC_PAD._active_instances)
        self.assertEqual(self.faults(), [])

    def test_disconnect_with_parts_missing(self):
        with patched(PAD, 'KeysMode', Boom):
            pad = self.load()
        pad.disconnect()
        self.assertEqual(live_listener_count(self.song), 0)
        self.assertNotIn(pad, PAD.MVave_SMC_PAD._active_instances)


if __name__ == '__main__':
    unittest.main()
