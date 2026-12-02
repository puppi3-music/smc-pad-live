# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The step sequencer (MVave_SMC_STEPSEQ).
import support  # noqa: F401  (first: puts the Live stand-ins on the path)
import unittest

import Live
from _Framework import core as framework

from support import NOTE_ON, Rig, live_listener_count, module, patched

S = module('MVave_SMC_STEPSEQ.settings')
SEQ = module('MVave_SMC_STEPSEQ.surface')
STEPS = module('MVave_SMC_STEPSEQ.steps')
DRUMS = module('MVave_SMC_STEPSEQ.drums')
LEDS = module('MVave_SMC_STEPSEQ.leds')

PLAY, STOP, MOD, LEFT, RIGHT = S.BUTTON_NOTES
KICK = DRUMS.colour_of_pitch(36)
SNARE = DRUMS.colour_of_pitch(38)
AMBER, WHITE = S.PLAYHEAD_EMPTY, S.PLAYHEAD_NOTE


def kind_colour(kind):
    for name, colour, _, _ in DRUMS.KINDS:
        if name == kind:
            return colour
    raise KeyError(kind)


class StepCase(object):
    """Hosts STEPSEQ on a fresh rig. Track 1 holds a 16-step MIDI clip in
    scene 1 (`self.clip`), selected and so bound, unless `bound` is False."""

    clip_beats = 4.0
    bound = True

    def setUp(self):
        self.rig = Rig()
        self.song = self.rig.song
        self.track = self.song.tracks[0]
        self.clip = self.track.clip_slots[0].put_clip(self.clip_beats)
        self.build(self.song)
        if self.bound:
            self.song.view.detail_clip = self.clip
        self.seq = self.rig.load('MVave_SMC_STEPSEQ')
        self.addCleanup(self.rig.close)

    def build(self, song):
        pass

    # -- input
    def pad(self, index):
        self.rig.tap(S.STEP_PAD_NOTES[index])

    def button(self, note):
        self.rig.tap(note)

    def hold(self, note):
        self.rig.press(note)

    def let_go(self, note):
        self.rig.release(note)

    def with_mod(self, fn, *a):
        self.hold(MOD)
        fn(*a)
        self.let_go(MOD)

    # -- clip
    def loop(self, steps, start=0.0):
        self.clip.loop_start = start
        self.clip.loop_end = start + steps * 0.25
        self.clip.end_marker = max(self.clip.end_marker, self.clip.loop_end)

    def play_at(self, step, clip=None):
        clip = clip or self.clip
        if not clip.is_playing:
            clip.set_state(playing=True)
        clip.playing_position = clip.loop_start + step * 0.25

    def select(self, clip):
        self.song.view.detail_clip = clip

    def other_clip(self, scene=1, track=0, **k):
        return self.song.tracks[track].clip_slots[scene].put_clip(4.0, **k)

    # -- output
    def pads(self):
        """Pad index -> last colour sent."""
        leds = self.rig.leds()
        return dict((i, leds.get(note + S.STEP_LED_OFFSET))
                    for i, note in enumerate(S.STEP_PAD_NOTES))

    def lit(self):
        return dict((i, c) for i, c in self.pads().items() if c)

    def led(self, note):
        return self.rig.leds().get(note)

    def said(self, text):
        return any(text in line for line in self.rig.status)

    def faults(self, text=''):
        return [line for line in self.rig.log if 'failed' in line and text in line]


def rack_track(song, track, loaded):
    rack = Live.drum_rack(events=song.events, loaded=loaded)
    track.devices = [rack]
    rack.canonical_parent = track
    return rack


# ------------------------------------------------------------------ pure helpers

class PureHelpers(unittest.TestCase):

    def test_time_to_step_floors(self):
        self.assertEqual(STEPS.to_step(0.25 - 1e-6, 0.0), 0)
        self.assertEqual(STEPS.to_step(0.49, 0.0), 1)

    def test_relative_to_loop_start(self):
        self.assertEqual(STEPS.to_step(1.25, 1.0), 1)

    def test_float_error(self):
        time = sum([0.35] * 45)
        self.assertLess(time, 15.75)            # a hair under the step-63 boundary
        self.assertEqual(STEPS.to_step(time, 0.0), 63)

    def test_lane_for_a_pad(self):
        for row in range(4):
            for col in range(4):
                self.assertEqual(STEPS.picker_pitch(36, row, col), 36 + (3 - row) * 4 + col)
        self.assertEqual(STEPS.picker_pitch(36, 3, 0), 36)     # lowest bottom-left

    # Relative and two's-complement decoding: STEPSEQ has no encoder input
    # of its own; the decoder lives in KNOBS and is tested in test_knobs.


# ------------------------------------------------------------------ writing steps

class WritingSteps(StepCase, unittest.TestCase):

    def test_a_press_writes_a_16th(self):
        self.pad(5)
        self.assertEqual(self.clip.note_list(), [(36, 1.25, 0.25, 127)])

    def test_twice_removes(self):
        self.pad(5)
        self.pad(5)
        self.assertEqual(self.clip.note_list(), [])

    def test_release_writes_nothing(self):
        self.rig.release(S.STEP_PAD_NOTES[5])
        self.rig.send(0x80, S.STEP_PAD_NOTES[5], 0)
        self.assertEqual(self.clip.note_list(), [])

    def test_past_the_loop_end_refused(self):
        self.loop(12)
        self.pad(12)
        self.assertEqual(self.clip.note_list(), [])

    def test_off_grid_note_cleared(self):
        self.clip.add_note(36, 1.25 + 0.03)
        self.pad(5)
        self.assertEqual(self.clip.note_list(), [])

    def test_new_step_velocity_before_setting(self):
        self.pad(0)
        self.assertEqual(self.clip.note_list()[0][3], 127)

    def test_velocity_setting(self):
        for setting, velocity in enumerate((40, 70, 100, 127)):
            self.seq.velocity_setting_changed(setting)
            self.pad(setting)
            self.assertEqual(self.clip.note_list()[-1][3], velocity, setting)

    def test_written_steps_keep_theirs(self):
        self.seq.velocity_setting_changed(0)
        self.pad(0)
        self.seq.velocity_setting_changed(3)
        self.assertEqual(self.clip.note_list(), [(36, 0.0, 0.25, 40)])

    def test_velocity_message(self):
        self.seq.velocity_setting_changed(1)
        self.assertEqual(self.rig.status[-1], 'velocity 70 (VELOCITY 2)')

    def test_quiet_when_away_or_first(self):
        self.seq.velocity_setting_changed(1, True)
        self.seq.preset2_shown(False)
        self.seq.velocity_setting_changed(2)
        self.assertFalse(self.said('velocity'))
        self.seq.preset2_shown(True)
        self.pad(0)
        self.assertEqual(self.clip.note_list()[0][3], 100)

    def test_no_clip_no_new_clip(self):
        self.select(None)
        with patched(S, 'NEW_CLIP_BARS', 0):
            self.pad(0)
        self.assertEqual(self.rig.events_of('create clip'), [])
        self.assertEqual(self.clip.note_list(), [])

    def test_mouse_edits_light_pads(self):
        self.clip.add_note(36, 0.5)
        self.assertEqual(self.pads()[2], KICK)


# ------------------------------------------------------------------ new clip on a press

class NewClipOnPress(StepCase, unittest.TestCase):

    bound = False

    def build(self, song):
        self.track.clip_slots[0].clip = None        # empty highlighted slot
        self.slot = self.track.clip_slots[0]

    def test_empty_slot(self):
        self.pad(0)
        clip = self.slot.clip
        self.assertEqual(self.rig.events_of('create clip'), [('create clip', self.slot, 4.0)])
        self.assertIs(self.song.view.detail_clip, clip)
        self.assertEqual(clip.note_list(), [(36, 0.0, 0.25, 127)])
        self.assertEqual(self.rig.events_of('clip fire') + self.rig.events_of('slot fire'), [])
        self.assertTrue(self.said('1 bar'))
        self.assertTrue(self.said(self.track.name))

    def test_next_press_uses_it(self):
        self.pad(0)
        self.pad(1)
        self.assertEqual(len(self.rig.events_of('create clip')), 1)
        self.assertEqual(len(self.slot.clip.note_list()), 2)

    def test_signature(self):
        self.song.signature_numerator = 7
        self.song.signature_denominator = 8
        self.pad(0)
        self.assertEqual(self.rig.events_of('create clip')[0][2], 3.5)

    def test_existing_midi_clip_picked_up(self):
        clip = self.slot.put_clip(8.0)
        self.pad(0)
        self.assertEqual(self.rig.events_of('create clip'), [])
        self.assertIs(self.slot.clip, clip)
        self.assertEqual(clip.note_list(), [(36, 0.0, 0.25, 127)])

    def test_audio_clip_in_slot(self):
        self.slot.put_clip(4.0, midi=False)
        self.pad(0)
        self.assertTrue(self.said('audio clip'))
        self.assertEqual(self.rig.events_of('create clip'), [])

    def test_wrong_track_kind(self):
        for kind in ('audio', 'group'):
            track = self.song.add_track(kind=kind)
            self.song.view.selected_track = track
            self.rig.clear()
            self.pad(0)
            self.assertIn('select a MIDI track', self.rig.status, kind)
            self.assertEqual(self.rig.events_of('create clip'), [], kind)

    def test_no_slot(self):
        for track in (self.song.add_track(kind='return'), self.song.master_track):
            self.song.view.selected_track = track
            self.pad(0)
        self.assertEqual(self.rig.events_of('create clip'), [])
        self.assertEqual(self.faults(), [])

    def test_live_refuses(self):
        self.slot.refuse = True
        self.pad(0)
        self.assertIn('Live would not make a clip here', self.rig.status)
        self.assertEqual(self.faults(), [])

    def test_mod_and_pad_picks_a_lane(self):
        self.with_mod(self.pad, 13)
        self.assertEqual(self.rig.events_of('create clip'), [])
        self.assertTrue(self.said('Lane C#1 (37)'))

    def test_off(self):
        with patched(S, 'NEW_CLIP_BARS', 0):
            self.pad(0)
        self.assertEqual(self.rig.events_of('create clip'), [])

    def test_already_bound(self):
        clip = self.other_clip(scene=2)
        self.select(clip)
        self.pad(0)
        self.assertEqual(self.rig.events_of('create clip'), [])
        self.assertEqual(len(clip.note_list()), 1)


# ------------------------------------------------------------------ binding and lifecycle

class Binding(StepCase, unittest.TestCase):

    def test_rebinds_on_selection(self):
        other = self.other_clip()
        self.assertGreater(self.clip.listener_count(), 0)
        self.select(other)
        self.assertEqual(self.clip.listener_count(), 0)
        for prop in ('notes', 'playing_position', 'playing_status', 'loop_start', 'loop_end'):
            self.assertEqual(other.listener_count(prop), 1, prop)
        self.pad(0)
        self.assertEqual(len(other.note_list()), 1)

    def test_deleted_clip(self):
        other = self.other_clip()
        self.clip.delete()
        self.seq.refresh_state()
        self.select(other)
        self.seq.refresh_state()
        self.pad(0)
        self.assertEqual(len(other.note_list()), 1)
        self.assertEqual(self.faults(), [])

    def test_deleted_then_repaint_binds_the_selection(self):
        self.clip.delete()
        self.song.view.__dict__['detail_clip'] = None     # Live drops it silently
        self.seq.refresh_state()
        self.assertEqual(self.faults(), [])

    def test_audio_clip_not_bound(self):
        audio = self.other_clip(midi=False)
        self.select(audio)
        self.assertEqual(audio.listener_count(), 0)
        self.assertEqual(self.clip.listener_count(), 0)

    def test_pre_live_11_clip_refused(self):
        old = self.other_clip(note_api=False)
        self.select(old)
        self.assertEqual(old.listener_count(), 0)
        self.assertTrue(any('extended note API' in line for line in self.rig.log))

    def test_missing_loop_listener(self):
        clips = [self.other_clip(scene=1), self.other_clip(scene=2)]
        for clip in clips:
            clip._listenable.discard('loop_start')
            self.select(clip)
            self.pad(0)
            self.assertEqual(len(clip.note_list()), 1)
        lines = [l for l in self.rig.log if 'loop_start listener' in l]
        self.assertEqual(len(lines), 1)

    def test_loop_brace_drag_clamps_the_page(self):
        self.loop(64)
        for _ in range(3):
            self.button(RIGHT)
        self.loop(32)
        self.pad(0)
        self.assertEqual(self.clip.note_list(), [(36, 4.0, 0.25, 127)])

    def test_shortened_under_the_playhead(self):
        self.loop(64)
        self.play_at(40)                    # follows to page 3
        self.button(LEFT)
        self.button(LEFT)                   # paged away: following paused
        self.loop(32)                       # the playing step is gone
        self.assertNotIn(AMBER, self.pads().values())
        self.rig.clear()
        self.play_at(20)
        self.assertTrue(self.said('Steps 17-32 of 32'))

    def test_front_of_the_loop(self):
        self.clip.add_note(36, 1.0)
        self.assertEqual(self.lit(), {4: KICK})
        self.clip.loop_start = 1.0
        self.assertEqual(self.lit(), {0: KICK})

    def test_disconnect(self):
        self.rig.clear()
        self.seq.disconnect()
        self.assertEqual(live_listener_count(self.song), 0)
        self.assertEqual(self.clip.listener_count(), 0)
        offs = set(self.rig.sent)
        for note in S.STEP_PAD_NOTES:
            self.assertIn((NOTE_ON, note + S.STEP_LED_OFFSET, 0), offs)
        for note in S.BUTTON_NOTES:
            self.assertIn((NOTE_ON, note, 0), offs)
        self.assertNotIn(self.seq, SEQ.MVave_SMC_STEPSEQ._active_instances)
        self.seq.disconnect()

    def test_pinned_when_away(self):
        other = self.other_clip()
        self.seq.preset2_shown(False)
        self.select(other)
        self.assertEqual(other.listener_count(), 0)
        self.assertGreater(self.clip.listener_count(), 0)

    def test_back_on_preset_2(self):
        other, third = self.other_clip(), self.other_clip(scene=2)
        self.seq.preset2_shown(False)
        self.select(other)
        self.seq.preset2_shown(True)
        self.assertTrue(self.said('still on'))
        self.assertGreater(self.clip.listener_count(), 0)
        self.select(third)
        self.assertGreater(third.listener_count(), 0)
        self.assertEqual(self.clip.listener_count(), 0)

    def test_back_same_clip(self):
        self.seq.preset2_shown(False)
        self.seq.preset2_shown(True)
        self.assertEqual(self.rig.status, [])

    def test_deleted_while_away(self):
        other = self.other_clip()
        self.seq.preset2_shown(False)
        self.select(other)
        self.clip.delete()
        self.seq.preset2_shown(True)
        self.assertGreater(other.listener_count(), 0)

    def test_deleted_while_away_then_selection(self):
        other = self.other_clip()
        self.seq.preset2_shown(False)
        self.clip.delete()
        self.select(other)
        self.assertGreater(other.listener_count(), 0)

    def test_startup_velocity_while_away(self):
        self.seq.preset2_shown(False)
        self.seq.velocity_setting_changed(1, quiet=True)
        self.assertEqual(self.rig.status, [])
        self.seq.preset2_shown(True)
        self.pad(0)
        self.assertEqual(self.clip.note_list()[0][3], 70)

    def test_switch_releases_mod_and_stop(self):
        self.hold(MOD)
        self.hold(STOP)
        self.seq.preset2_shown(False)
        self.seq.preset2_shown(True)
        self.let_go(STOP)                   # a stray release: no view switch
        self.pad(0)                         # writes, not picks
        self.assertEqual(len(self.clip.note_list()), 1)
        self.assertFalse(self.led(STOP))
        self.assertFalse(self.led(MOD))

    def test_no_leds_while_away(self):
        self.play_at(0)
        self.seq.preset2_shown(False)
        self.rig.clear()
        self.play_at(1)
        self.play_at(2)
        self.clip.set_state(playing=False)
        self.assertEqual(self.rig.sent, [])


# ------------------------------------------------------------------ rendering

class Rendering(StepCase, unittest.TestCase):

    def test_focus_lights_the_lane(self):
        self.clip.add_note(36, 0.0)
        self.clip.add_note(36, 1.25)
        self.assertEqual(self.lit(), {0: KICK, 5: KICK})

    def test_other_lanes_hidden(self):
        self.clip.add_note(38, 0.5)
        self.assertEqual(self.lit(), {})

    def test_diffed(self):
        self.rig.clear()
        self.clip.add_note(36, 0.5)
        self.assertEqual(self.rig.sent, [(NOTE_ON, S.STEP_PAD_NOTES[2] + S.STEP_LED_OFFSET, KICK)])

    def test_note_on_only(self):
        self.clip.add_note(36, 0.5)
        self.pad(2)
        self.seq.disconnect()
        self.assertTrue(all(m[0] == NOTE_ON for m in self.rig.sent))

    def test_past_the_loop_dark(self):
        self.clip.add_note(36, 2.75)        # step 11
        self.loop(10)
        self.clip.add_note(36, 2.5)         # step 10
        self.seq.refresh_state()
        self.assertEqual(self.lit(), {})
        self.assertTrue(all(self.pads()[i] == 0 for i in range(10, 16)))
        self.button(STOP)                   # overview: steps 8-11 on page 2
        self.button(RIGHT)
        self.button(RIGHT)
        self.assertEqual(self.lit(), {})

    def test_count_agrees_with_writing(self):
        self.clip.loop_end = 3.1            # 12.4 steps: 13 counted
        self.pad(12)
        self.pad(13)
        self.assertEqual(self.clip.note_list(), [(36, 3.0, 0.25, 127)])
        self.assertEqual(self.lit(), {12: KICK})

    def test_beat_markers_do_not_break_the_gate(self):
        with patched(S, 'BEAT_MARKER', 21):
            self.loop(10)
            self.clip.add_note(36, 1.0)     # on the step-4 marker
            self.seq.refresh_state()
            self.assertEqual(self.lit(), {0: 21, 4: KICK, 8: 21})
            self.button(STOP)
            self.assertNotIn(21, self.pads().values())

    def test_whole_loop_last_step(self):
        self.clip.add_note(36, 3.75)
        self.assertEqual(self.lit(), {15: KICK})

    def test_disconnect_clears(self):
        for start in (0.0, 1.0, 2.0):
            self.clip.add_note(36, start)
        self.seq.disconnect()
        self.assertEqual(self.lit(), {})
        self.assertEqual(len(self.pads()), 16)

    def test_offset_loop(self):
        self.loop(16, start=2.0)
        self.pad(0)                                         # write
        self.assertEqual(self.clip.note_list(), [(36, 2.0, 0.25, 127)])
        self.pad(15)                                        # count
        self.assertEqual(self.clip.note_list()[-1][1], 5.75)
        self.clip.add_note(36, 2.5)                         # draw
        self.assertEqual(self.lit(), {0: KICK, 2: KICK, 15: KICK})
        self.play_at(1)                                     # playhead
        self.assertEqual(self.pads()[1], AMBER)
        self.button(STOP)                                   # overview
        self.assertEqual(self.pads()[12], KICK)
        self.assertEqual(self.pads()[13], AMBER)
        self.with_mod(self.button, RIGHT)                   # length
        self.assertEqual(self.clip.loop_end, 2.0 + 32 * 0.25)


# ------------------------------------------------------------------ playhead and following

class Playhead(StepCase, unittest.TestCase):

    def test_marks_the_step(self):
        self.clip.add_note(36, 0.75)
        self.play_at(2)
        self.assertEqual(self.pads()[2], AMBER)
        self.play_at(3)
        self.assertEqual(self.pads()[3], WHITE)
        self.assertEqual(self.pads()[2], 0)

    def test_same_step_sends_nothing(self):
        self.play_at(2)
        self.rig.clear()
        self.clip.playing_position = 0.6
        self.assertEqual(self.rig.sent, [])

    def test_follows(self):
        self.loop(64)
        self.play_at(15)
        self.rig.clear()
        self.play_at(16)
        self.assertEqual(self.rig.status, ['Steps 17-32 of 64 - page 2/4 - C1'])
        self.assertEqual(self.pads()[0], AMBER)

    def test_follows_in_overview(self):
        self.loop(64)
        self.button(STOP)
        self.rig.clear()
        self.play_at(20)
        self.assertEqual(self.rig.status, ['Overview - steps 21-24 of 64 - lanes C1-D#1'])

    def test_sliver_step_not_followed(self):
        self.clip.loop_end = 4.1
        self.play_at(15)
        self.rig.clear()
        self.play_at(16)
        self.assertEqual(self.rig.status, [])
        self.clip.loop_end = 4.125           # half the last step inside
        self.play_at(15)
        self.rig.clear()
        self.play_at(16)
        self.assertTrue(self.said('Steps 17-17 of 17'))

    def test_paging_pauses_then_resumes(self):
        self.loop(64)
        self.play_at(2)
        self.button(RIGHT)
        self.play_at(3)
        self.assertNotIn(AMBER, self.pads().values())        # view stayed on page 2
        self.button(LEFT)                                    # back onto the playing page
        self.rig.clear()
        self.play_at(16)
        self.assertTrue(self.said('Steps 17-32'))

    def test_peek_holds_until_the_wrap(self):
        for resume, expected in ((True, True), (False, False)):
            with patched(S, 'RESUME_ON_WRAP', resume):
                self.loop(32)
                self.play_at(1)
                self.button(RIGHT)
                self.play_at(10)
                self.play_at(20)
                self.rig.clear()
                self.play_at(2)                              # wrapped
                self.assertEqual(self.said('Steps 1-16'), expected, resume)
                self.clip.set_state(playing=False)
                self.button(LEFT)

    def test_stopped_transport(self):
        self.loop(64)
        self.button(RIGHT)
        self.rig.clear()
        self.play_at(40)
        self.assertTrue(self.said('Steps 33-48'))

    def test_stop_restores(self):
        self.loop(64)
        self.play_at(2)
        self.button(RIGHT)
        self.button(LEFT)
        self.button(LEFT)
        self.button(RIGHT)                                   # paused, playhead on page 1
        self.clip.set_state(playing=False)
        self.button(LEFT)
        self.assertNotIn(AMBER, self.pads().values())
        self.button(RIGHT)
        self.rig.clear()
        self.play_at(40)
        self.assertTrue(self.said('Steps 33-48'))

    def test_other_page_not_drawn(self):
        self.loop(64)
        self.play_at(2)
        self.button(RIGHT)
        self.seq.refresh_state()
        self.assertNotIn(AMBER, self.pads().values())
        self.assertNotIn(WHITE, self.pads().values())


# ------------------------------------------------------------------ navigation, lanes, views

class Navigation(StepCase, unittest.TestCase):

    def build(self, song):
        self.loop(64)

    def test_paging(self):
        self.button(RIGHT)
        self.assertEqual(self.rig.status[-1], 'Steps 17-32 of 64 - page 2/4 - C1')
        for _ in range(4):
            self.button(RIGHT)
        self.assertEqual(self.rig.status[-1], 'Steps 49-64 of 64 - page 4/4 - C1')
        self.assertEqual(len(self.rig.status), 3)
        for _ in range(5):
            self.button(LEFT)
        self.assertEqual(self.rig.status[-1], 'Steps 1-16 of 64 - page 1/4 - C1')
        self.assertEqual(len(self.rig.status), 6)

    def test_mod_and_pad_picks_a_lane(self):
        self.hold(MOD)
        self.pad(13)
        self.assertEqual(self.pads()[13], S.PICKER_LANE)
        self.assertNotEqual(self.pads()[12], S.PICKER_LANE)
        self.let_go(MOD)
        self.assertEqual(self.clip.note_list(), [])
        self.pad(0)
        self.assertEqual(self.clip.note_list()[0][0], 37)

    def test_status_names_the_lane(self):
        rack_track(self.song, self.track, {36: ('Kick', [])})
        self.hold(MOD)
        self.assertEqual(self.rig.status[-1], 'Lane C1 (36) Kick - MOD + pad picks C1-D#2')


class Picker(StepCase, unittest.TestCase):

    def build(self, song):
        self.rack = rack_track(song, self.track, {36: ('Kick', []), 38: ('Snare', [])})

    def test_picker_shown_while_mod_held(self):
        self.play_at(2)
        self.hold(MOD)
        pads = self.pads()
        self.assertEqual(pads[12], S.PICKER_LANE)           # 36, the lane
        self.assertEqual(pads[14], SNARE)                   # 38, loaded
        self.assertEqual(pads[13], 0)                       # 37, empty
        self.assertNotIn(AMBER, pads.values())
        self.let_go(MOD)
        self.assertEqual(self.pads()[2], AMBER)

    def test_rack_inside_a_rack(self):
        outer = Live.Device('Instrument Rack', 'InstrumentGroupDevice',
                            chains=[Live.Chain('c', [self.rack])])
        self.track.devices = [outer]
        self.hold(MOD)
        self.assertEqual(self.pads()[14], SNARE)

    def test_clips_track_not_the_selection(self):
        self.song.view.selected_track = self.song.tracks[1]
        self.hold(MOD)
        self.assertEqual(self.pads()[14], SNARE)

    def bases(self):
        """Picker bases named in the status bar so far."""
        out = []
        for line in self.rig.status:
            if 'picks' in line:
                out.append(line.split('picks ')[1].split('-')[0])
        return out

    def bank(self, direction, times=1):
        self.hold(MOD)
        self.hold(STOP)
        for _ in range(times):
            self.button(RIGHT if direction > 0 else LEFT)
        self.let_go(STOP)
        self.let_go(MOD)

    def test_picker_banking(self):
        self.track.devices[0].drum_pads[70].chains = [Live.Chain('Clap')]
        self.bank(+1)
        self.assertEqual(self.bases()[-1], STEPS.pitch_name(68))    # 52-67 skipped
        self.rig.clear()
        self.bank(+1)
        self.assertEqual(self.rig.status[-1], 'No more drums above B4')
        self.bank(-1)
        self.assertEqual(self.bases()[-1], 'C1')
        self.rig.clear()
        self.bank(-1)
        self.assertEqual(self.rig.status[-1], 'No more drums below C1')

    def test_lane_or_notes_keep_a_bank_reachable(self):
        self.clip.add_note(100, 0.0)
        self.bank(+1)
        self.assertEqual(self.bases()[-1], STEPS.pitch_name(100))

    def test_picker_follows_its_bank(self):
        self.clip.add_note(52, 0.0)
        self.bank(+1)
        self.with_mod(self.pad, 12)
        self.assertTrue(self.said('Lane E2 (52)'))


class BanksWithoutRack(StepCase, unittest.TestCase):

    def bank(self, direction):
        self.hold(MOD)
        self.hold(STOP)
        self.button(RIGHT if direction > 0 else LEFT)
        self.let_go(STOP)
        self.let_go(MOD)
        return self.rig.status[-1]

    def test_every_bank_reachable_and_series(self):
        name = STEPS.pitch_name

        def picks(base):
            return 'picks %s-%s' % (name(base), name(base + 15))
        down = [self.bank(-1) for _ in range(4)]
        for line, base in zip(down, (20, 4, 0)):
            self.assertTrue(line.endswith(picks(base)), line)
        self.assertTrue(down[3].startswith('No more drums below'))
        up = [self.bank(+1) for _ in range(9)]
        for line, base in zip(up, (4, 20, 36, 52, 68, 84, 100, 112)):
            self.assertTrue(line.endswith(picks(base)), line)
        self.assertTrue(up[8].startswith('No more drums above'))


class LengthAndButtons(StepCase, unittest.TestCase):

    def test_overview_scrolls_to_the_pick(self):
        self.clip.add_note(37, 0.0)
        self.button(STOP)
        self.with_mod(self.pad, 13)                         # 37
        self.assertEqual(self.lit(), {12: DRUMS.colour_of_pitch(37)})

    def test_overview_opens_on_a_pick_made_in_focus(self):
        # The guide: Stop shows the drum you picked as the bottom row, even
        # when it was picked in the 16-step view.
        self.clip.add_note(42, 0.0)
        self.with_mod(self.pad, 10)                         # 42, F#1
        self.button(STOP)
        self.assertEqual(self.lit(), {12: DRUMS.colour_of_pitch(42)})

    def test_clip_length(self):
        self.loop(20)
        self.with_mod(self.button, RIGHT)
        self.assertEqual(self.clip.loop_end, 8.0)
        self.with_mod(self.button, LEFT)
        self.assertEqual(self.clip.loop_end, 4.0)
        self.loop(20)
        self.with_mod(self.button, LEFT)
        self.assertEqual(self.clip.loop_end, 4.0)
        self.rig.clear()
        self.with_mod(self.button, LEFT)
        self.assertEqual(self.clip.loop_end, 4.0)
        self.assertEqual(self.rig.status[-1], 'Clip is 1 bar, the shortest')
        self.loop(256)
        self.rig.clear()
        self.with_mod(self.button, RIGHT)
        self.assertEqual(self.clip.loop_end, 64.0)
        self.assertEqual(self.rig.status[-1], 'Clip is 16 bars, the longest')

    def test_end_marker_order(self):
        broken = []

        def check():
            if self.clip.end_marker < self.clip.loop_end:
                broken.append((self.clip.loop_end, self.clip.end_marker))
        self.clip.add_loop_end_listener(check)
        self.clip.add_end_marker_listener(check)
        for arrow in (RIGHT, RIGHT, LEFT, LEFT, LEFT):
            self.with_mod(self.button, arrow)
        self.assertEqual(self.clip.loop_end, 4.0)
        self.assertEqual(broken, [])
        self.clip.remove_loop_end_listener(check)
        self.clip.remove_end_marker_listener(check)

    def test_mod_arrows_dont_page(self):
        self.loop(64)
        self.with_mod(self.button, RIGHT)
        self.pad(0)
        self.assertEqual(self.clip.note_list()[0][1], 0.0)

    def test_stop_and_arrow(self):
        self.loop(64)
        self.hold(STOP)
        self.button(RIGHT)
        self.let_go(STOP)
        self.assertFalse(self.led(STOP))
        self.pad(0)
        self.assertEqual(self.clip.note_list()[0][1], 0.0)
        self.button(STOP)
        self.assertEqual(self.led(STOP), S.BUTTON_ON)

    def test_device_stepping(self):
        simpler = Live.Device('Simpler', 'OriginalSimpler')
        eq = Live.Device('EQ Eight', 'Eq8')
        rack = Live.drum_rack(loaded={36: ('Kick', [simpler])})
        self.track.devices = [rack, eq]
        rack.canonical_parent = eq.canonical_parent = self.track
        self.with_mod(self.pad, 12)                         # picks 36
        self.assertIs(rack.view.selected_drum_pad, rack.drum_pads[36])
        picked = []
        self.hold(STOP)
        for arrow in (RIGHT, RIGHT, RIGHT, RIGHT, LEFT, LEFT, LEFT):
            self.button(arrow)
            picked.append(self.track.view.selected_device)
        self.let_go(STOP)
        self.assertEqual(picked, [rack, simpler, eq, eq, simpler, rack, rack])
        self.assertFalse(self.led(STOP))

    def test_overview_layout(self):
        self.loop(64)
        self.clip.add_note(36, 0.0)
        self.clip.add_note(39, 0.75)
        self.button(STOP)
        self.assertEqual(self.lit(), {12: KICK, 3: DRUMS.colour_of_pitch(39)})
        self.play_at(1)
        for row in range(4):
            self.assertEqual(self.pads()[row * 4 + 1], AMBER)
        self.play_at(0)
        self.assertEqual(self.pads()[12], WHITE)
        self.assertEqual(self.pads()[0], AMBER)

    def test_overview_pages_of_four(self):
        self.loop(64)
        self.button(STOP)
        self.button(RIGHT)
        self.assertEqual(self.rig.status[-1], 'Overview - steps 5-8 of 64 - lanes C1-D#1')

    def test_view_switch(self):
        self.loop(64)
        self.button(RIGHT)
        self.button(STOP)
        self.assertEqual(self.rig.status[-1], 'Overview - steps 17-20 of 64 - lanes C1-D#1')
        self.button(STOP)
        self.assertEqual(self.rig.status[-1], 'Steps 17-32 of 64 - page 2/4 - C1')


# ------------------------------------------------------------------ play and button LEDs

class PlayAndLeds(StepCase, unittest.TestCase):

    def test_play_launches(self):
        self.button(PLAY)
        self.assertEqual(self.rig.events_of('clip fire'), [('clip fire', self.clip)])

    def test_play_stops(self):
        for state in ({'playing': True}, {'triggered': True}):
            self.clip.set_state(**state)
            self.rig.clear()
            self.button(PLAY)
            self.assertEqual(self.rig.events_of('clip stop'), [('clip stop', self.clip)], state)

    def test_mod_and_play(self):
        self.clip.set_state(playing=True)
        self.rig.clear()
        self.with_mod(self.button, PLAY)
        self.assertTrue(self.song.is_playing)
        self.assertEqual(self.rig.events_of('clip stop') + self.rig.events_of('clip fire'), [])

    def test_no_clip_or_arrangement_clip(self):
        for clip in (None, Live.arrangement_clip(self.track)):
            self.select(clip)
            self.song.is_playing = False
            self.rig.clear()
            self.button(PLAY)
            self.assertTrue(self.song.is_playing, clip)
            self.assertEqual(self.rig.events_of('clip fire'), [], clip)

    def test_play_led(self):
        self.button(PLAY)
        self.clip.set_state(triggered=True)                 # Live queues it
        self.assertEqual(self.led(PLAY), S.BUTTON_ON)
        self.clip.set_state(playing=True)
        self.assertEqual(self.led(PLAY), S.BUTTON_ON)
        self.clip.set_state()                               # stopped with the mouse
        self.assertEqual(self.led(PLAY), 0)
        self.select(None)
        self.song.is_playing = True
        self.assertEqual(self.led(PLAY), S.BUTTON_ON)
        self.song.is_playing = False
        self.assertEqual(self.led(PLAY), 0)

    def test_view_led(self):
        self.button(STOP)
        self.assertEqual(self.led(STOP), S.BUTTON_ON)

    def test_mod_led(self):
        self.hold(MOD)
        self.assertEqual(self.led(MOD), S.BUTTON_ON)
        self.let_go(MOD)
        self.assertEqual(self.led(MOD), 0)

    def arrows(self):
        return self.led(LEFT), self.led(RIGHT)

    def test_arrow_leds(self):
        self.assertEqual(self.arrows(), (0, 0))             # one page
        self.loop(64)
        self.seq.refresh_state()
        self.assertEqual(self.arrows(), (0, S.BUTTON_ON))
        self.button(RIGHT)
        self.assertEqual(self.arrows(), (S.BUTTON_ON, S.BUTTON_ON))
        self.button(STOP)                                   # overview page 4 of 16
        self.assertEqual(self.arrows(), (S.BUTTON_ON, S.BUTTON_ON))
        self.loop(4)
        self.assertEqual(self.arrows(), (0, 0))
        self.hold(MOD)
        self.hold(STOP)                                     # banks, no rack: both ways
        self.assertEqual(self.arrows(), (S.BUTTON_ON, S.BUTTON_ON))

    def test_diffed(self):
        self.rig.clear()
        self.clip.notify('notes')
        self.clip.notify('notes')
        self.assertEqual(self.rig.sent, [])
        self.seq.refresh_state()
        self.assertEqual(len(self.rig.sent), 21)

    def test_switches(self):
        with patched(LEDS, 'BUTTON_LEDS', False):
            self.rig.clear()
            self.seq.refresh_state()
            self.assertFalse(any(m[1] in S.BUTTON_NOTES for m in self.rig.sent))
        with patched(LEDS, 'ARROW_LEDS', False):
            self.rig.clear()
            self.seq.refresh_state()
            notes = set(m[1] for m in self.rig.sent)
            self.assertNotIn(LEFT, notes)
            self.assertNotIn(RIGHT, notes)
            self.assertIn(PLAY, notes)

    def test_all_off_clears_buttons(self):
        self.button(STOP)
        self.seq.disconnect()
        for note in S.BUTTON_NOTES:
            self.assertEqual(self.led(note), 0)

    def test_transport_listener_removed_on_disconnect(self):
        self.seq.disconnect()
        self.assertEqual(self.song.listener_count('is_playing'), 0)


# ------------------------------------------------------------------ drum colours

class DrumColours(unittest.TestCase):

    def kinds(self, names):
        return [DRUMS.kind_of_name(n) for n in names]

    def test_names_decide(self):
        rack = Live.drum_rack(loaded={38: ('Kick 2', []), 40: ('Zorblax', [])})
        kit = DRUMS.Kit(rack)
        self.assertEqual(kit.colour(38), KICK)
        self.assertEqual(kit.colour(40), DRUMS.OTHER_COLOUR)
        self.assertNotEqual(kit.colour(40), DRUMS.colour_of_pitch(40))

    def test_lives_own_kit_names(self):
        names = ['Kick 909', 'Snare 909', 'Clap 909', 'Rim 909', 'Hihat Closed 909',
                 'Hihat Open 909', 'Crash 909', 'Ride 909', 'Tom Low 909']
        self.assertEqual(self.kinds(names), ['kick', 'snare', 'snare', 'snare', 'hats', 'hats',
                                             'cymbals', 'cymbals', 'toms'])

    def test_word_starts(self):
        self.assertEqual(self.kinds(['Bass Drum', 'Rimshot']), ['kick', 'snare'])
        self.assertNotEqual(DRUMS.kind_of_name('Shatter'), 'hats')
        self.assertNotEqual(DRUMS.kind_of_name('Perc Atom'), 'toms')

    def test_hat_short_forms(self):
        self.assertEqual(self.kinds(['hh', 'HHC', 'hho 2', 'CH']), ['hats'] * 4)

    def test_short_keys_whole_only(self):
        self.assertNotEqual(DRUMS.kind_of_name('Abdomen'), 'kick')
        self.assertNotEqual(DRUMS.kind_of_name('Taffx'), 'effects')

    def test_order_wins(self):
        self.assertEqual(self.kinds(['Kick Loop', 'Shaker FX', 'Synth Perc']),
                         ['kick', 'hand percussion', 'pitched'])

    def test_gm_fallback(self):
        kit = DRUMS.Kit(None)
        empty = DRUMS.Kit(Live.drum_rack())
        for pitch, kind in ((36, 'kick'), (38, 'snare'), (42, 'hats')):
            self.assertEqual(kit.colour(pitch), kind_colour(kind))
            self.assertEqual(empty.colour(pitch), kind_colour(kind))

    def test_other_kinds(self):
        names = ['Tambourine', 'Vox Hey', 'Conga Hi', 'Break 174', 'Impact', 'Piano Stab']
        self.assertEqual(self.kinds(names), ['hand percussion', 'vocals', 'toms', 'loops',
                                             'effects', 'pitched'])

    def test_distinct_colours(self):
        colours = [entry[1] for entry in DRUMS.KINDS] + [DRUMS.OTHER_COLOUR]
        self.assertEqual(len(colours), len(set(colours)))
        self.assertNotIn(S.PLAYHEAD_EMPTY, colours)
        self.assertNotIn(S.PLAYHEAD_NOTE, colours)


class DrumColoursOnPads(StepCase, unittest.TestCase):

    def build(self, song):
        rack_track(song, self.track, {36: ('Snare Fat', []), 38: ('Snare', [])})

    def test_focus_and_overview(self):
        self.clip.add_note(36, 0.0)
        self.assertEqual(self.lit(), {0: SNARE})
        self.button(STOP)
        self.assertEqual(self.lit(), {12: SNARE})
        self.track.devices = []
        self.seq.refresh_state()
        self.assertEqual(self.lit(), {12: KICK})

    def test_playhead_over_colour(self):
        self.clip.add_note(36, 0.0)
        self.play_at(0)
        self.assertEqual(self.pads()[0], WHITE)

    def test_picker_flash(self):
        self.clip.add_note(38, 0.5)
        self.hold(MOD)
        self.play_at(1)
        self.assertEqual(self.pads()[14], SNARE)
        self.play_at(2)
        self.assertEqual(self.pads()[14], S.PICKER_LANE)
        self.play_at(3)
        self.assertEqual(self.pads()[14], SNARE)
        self.let_go(MOD)
        self.clip.set_state(playing=False)
        with patched(S, 'PICKER_FLASH', False):
            self.hold(MOD)
            self.play_at(2)
            self.assertEqual(self.pads()[14], SNARE)

    def test_status_bar_texts(self):
        self.loop(64)
        self.pad(4)
        self.assertEqual(self.rig.status[-1], 'Snare Fat (C1) step 5/64 on')
        self.button(RIGHT)
        self.assertEqual(self.rig.status[-1], 'Steps 17-32 of 64 - page 2/4 - Snare Fat (C1)')
        self.button(STOP)
        self.assertEqual(self.rig.status[-1], 'Overview - steps 17-20 of 64 - lanes C1-D#1')
        self.button(STOP)
        self.rig.clear()
        with patched(S, 'STEP_MESSAGES', False):
            self.pad(4)
        with patched(S, 'PAGE_MESSAGES', False):
            self.button(RIGHT)
            self.button(STOP)
            self.play_at(63)
        self.assertEqual(self.rig.status, [])


# ------------------------------------------------------------------ MIDI plumbing and errors

class Plumbing(StepCase, unittest.TestCase):

    def test_every_control_forwarded(self):
        handle = self.rig.midi_map(self.seq)
        for note in S.STEP_PAD_NOTES + S.BUTTON_NOTES:
            self.assertEqual(handle.route('note', S.CONTROL_CHANNEL, note), ('script',), note)

    def test_unowned_midi_goes_to_the_framework(self):
        seen = []
        with patched(framework.ControlSurface, 'receive_midi',
                     lambda surface, midi: seen.append(tuple(midi))):
            self.seq.receive_midi((0xB0, 20, 5))
            self.seq.receive_midi((0x91, 101, 127))
        self.assertEqual(seen, [(0xB0, 20, 5), (0x91, 101, 127)])

    def test_unmapped_logged_once(self):
        for _ in range(2):
            self.seq.receive_midi((0xB0, 20, 5))
        self.assertEqual(len([l for l in self.rig.log if 'unowned' in l]), 1)

    def boom(self, text='boom'):
        def fail(*a):
            raise RuntimeError(text)
        return fail

    def test_callback_fault(self):
        with patched(self.seq._link, 'toggle', self.boom()):
            self.pad(0)
        self.assertEqual(len(self.faults('write step')), 1)
        self.pad(0)
        self.assertEqual(len(self.clip.note_list()), 1)

    def test_latch(self):
        with patched(self.seq._link, 'toggle', self.boom('one')):
            self.pad(0)
            self.pad(1)
        self.assertEqual(len(self.faults('write step')), 1)
        with patched(self.seq._link, 'toggle', self.boom('two')):
            self.pad(0)
        self.assertEqual(len(self.faults('write step')), 2)

    def test_cap(self):
        for n in range(40):
            with patched(self.seq._link, 'toggle', self.boom('fault %d' % n)):
                self.pad(0)
        self.assertEqual(len(self.faults('write step')), 32)
        for n in range(40):
            self.seq.receive_midi((0xB0, n, 1))
        self.assertEqual(len([l for l in self.rig.log if 'unowned' in l]), 32)


if __name__ == '__main__':
    unittest.main()
