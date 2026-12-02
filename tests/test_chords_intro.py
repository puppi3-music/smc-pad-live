# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Chord devices on preset 4 and the startup intro, driven through the PAD
# script.
import support  # noqa: F401  (first: puts the Live stand-ins on the path)
import unittest

import Live

from support import PadCase, live_listener_count, module, patched

M = module('MVave_SMC_PAD.midi_layout')
CHORDS = module('MVave_SMC_PAD.ChordDevices')
INTRO = module('MVave_SMC_PAD.StartupIntro')

PALETTE = frozenset(range(126))
GRID_LEDS = frozenset(n + M.PAD_LED_OFFSET for row in M.CLIP_GRID_NOTES for n in row)
PAD1_LED = M.CLIP_GRID_NOTES[-1][0] + M.PAD_LED_OFFSET     # bottom-left


def param(device, name):
    for p in device.parameters:
        if p.name == name:
            return p
    raise KeyError(name)


def chord_on(device):
    p = param(device, 'Device On')
    return p.value == p.max


def tagged_chord(events, on, shifts=(1, 3)):
    device = Live.chord_device(events, on=on)
    device.name = CHORDS.CHORDS_TAG
    param(device, 'Use Current Scale').value = 1.0
    for n, steps in enumerate(shifts):
        param(device, 'Shift%d Scale Degrees' % (n + 1)).value = steps
    return device


# ------------------------------------------------------------------ Chord devices

class ChordDeviceCase(PadCase):

    def build(self, song):
        self.instrument = Live.Device('Instrument', 'InstrumentGroupDevice', events=song.events)
        track = song.tracks[0]
        track.devices = [self.instrument]
        self.instrument.canonical_parent = track
        track.arm = True

    def track(self, n=0):
        return self.song.tracks[n]

    def preset(self, preset):
        self.pad.preset_changed(preset)
        self.rig.tick(2)


class AddingChords(ChordDeviceCase, unittest.TestCase):

    def test_idle_off_preset_4(self):
        for preset in (0, 1, 2):
            self.preset(preset)
        self.assertEqual(self.rig.events_of('insert device'), [])

    def test_added_on_preset_4(self):
        self.preset(3)
        devices = self.track().devices
        self.assertEqual(len(devices), 2)
        chord, instrument = devices
        self.assertIs(instrument, self.instrument)
        self.assertEqual(chord.class_name, 'MidiChord')
        self.assertEqual(chord.name, CHORDS.CHORDS_TAG)
        self.assertEqual(param(chord, 'Use Current Scale').value, 1.0)
        for n, steps in enumerate(M.CHORDS_SHIFTS):
            self.assertEqual(param(chord, 'Shift%d Scale Degrees' % (n + 1)).value, steps)
        self.assertTrue(chord_on(chord))

    def test_switched_with_the_preset(self):
        self.preset(3)
        chord = self.track().devices[0]
        self.preset(0)
        self.assertFalse(chord_on(chord))
        self.preset(3)
        self.assertTrue(chord_on(chord))
        self.assertEqual(len(self.rig.events_of('insert device')), 1)

    def test_armed_later(self):
        self.preset(3)
        self.track(1).arm = True
        self.rig.tick(2)
        self.assertEqual(self.track(1).devices[0].class_name, 'MidiChord')
        self.track(2).current_monitoring_state = 0      # In
        self.rig.tick(2)
        self.assertEqual(self.track(2).devices[0].class_name, 'MidiChord')
        self.preset(0)
        self.rig.clear()
        self.track(3).arm = True
        self.rig.tick(2)
        self.assertEqual(self.rig.events_of('insert device'), [])

    def test_no_scale_degrees(self):
        self.track().chord_has_scale = False
        self.preset(3)
        chord = self.track().devices[0]
        self.assertEqual([p.name for p in chord.parameters], ['Device On'])
        self.assertIn('Use Current Scale', self.rig.status[-1])

    def test_disconnect(self):
        self.preset(3)
        self.pad.disconnect()
        self.assertEqual(self.song.view.listener_count('selected_track'), 0)
        for track in self.song.tracks:
            self.assertEqual(track.listener_count('arm'), 0)
            self.assertEqual(track.listener_count('current_monitoring_state'), 0)
        self.assertEqual(live_listener_count(self.song), 0)


class NoInsertApi(ChordDeviceCase, unittest.TestCase):
    load_on_setup = False

    def test_no_insert_api(self):
        track = self.track()
        del track.insert_device
        self.load()
        self.preset(3)
        self.assertEqual(self.rig.events_of('insert device'), [])
        self.assertTrue(self.rig.status)
        self.assertTrue(self.rig.status[-1].startswith('SMC-PAD chords: '))
        # The message asks the user to add a Chord device by hand.
        self.assertIn("put Live's Chord device on the track", self.rig.status[-1])


class ExistingChords(ChordDeviceCase, unittest.TestCase):
    load_on_setup = False

    def add_first(self, device, n=0):
        track = self.track(n)
        track.devices = [device] + list(track.devices)
        device.canonical_parent = track
        self.rig.clear()

    def test_an_existing_device_keeps_its_shape(self):
        chord = tagged_chord(self.song.events, on=False, shifts=(1, 3))
        self.add_first(chord)
        self.load()
        self.preset(3)
        self.assertTrue(chord_on(chord))
        self.assertEqual(param(chord, 'Shift1 Scale Degrees').value, 1)
        self.assertEqual(param(chord, 'Shift2 Scale Degrees').value, 3)
        self.assertEqual(self.rig.events_of('insert device'), [])
        self.preset(0)
        self.assertFalse(chord_on(chord))

    def test_reloaded_set(self):
        chord = tagged_chord(self.song.events, on=True)
        self.add_first(chord, 1)            # not armed: no pad reaches it
        self.load()
        self.preset(0)
        self.assertFalse(chord_on(chord))

    def check_users_chord(self, on):
        chord = Live.chord_device(self.song.events, on=on)     # untagged
        self.add_first(chord)
        self.load()
        self.preset(3)
        self.preset(0)
        self.assertEqual([e for e in self.rig.events if e[0] == 'parameter'], [])
        self.assertEqual(chord_on(chord), on)

    def test_users_own_chord_on(self):
        self.check_users_chord(True)

    # Decided (2026-12): a Chord the user added and switched off is switched on
    # while preset 4 is up and off again after, as the user guide says ("or
    # switches on, if the track already has one"). Its settings are not touched.
    def test_users_own_chord_off(self):
        chord = Live.chord_device(self.song.events, on=False)  # untagged
        self.add_first(chord)
        self.load()
        self.preset(3)
        self.assertTrue(chord_on(chord))
        self.preset(0)
        self.assertFalse(chord_on(chord))
        self.assertEqual(self.rig.events_of('insert device'), [])


# ------------------------------------------------------------------ startup intro

def in_flag_order(colours):
    """True if colours (bottom row up) can be read as stripes of INTRO_FLAG
    in order; the flag repeats colours, so match greedily."""
    at = 0
    for colour in colours:
        while at < len(M.INTRO_FLAG) and M.INTRO_FLAG[at] != colour:
            at += 1
        if at == len(M.INTRO_FLAG):
            return False
    return True


class IntroCase(PadCase):

    def start(self):
        self.rig.clear()
        self.pad.play_intro(True)

    def grid(self, leds):
        """(row from bottom, col) -> colour for one LED state."""
        return dict(((r, c), leds.get(led, 0)) for led, r, c in INTRO.grid_leds())


class Intro(IntroCase, unittest.TestCase):

    def test_uses_the_clip_grids_leds(self):
        self.start()
        self.rig.tick(30)
        self.assertTrue(self.rig.sent)
        self.assertEqual(set(m[1] for m in self.rig.sent) - GRID_LEDS, set())
        pads = INTRO.grid_leds()
        self.assertIn((PAD1_LED, 0, 0), pads)

    def test_flag_is_the_default(self):
        self.assertEqual(M.INTRO_STYLE, 'flag')

    def test_flag_unfurls_and_waves(self):
        self.start()
        first = self.grid(self.rig.leds())
        for (row, col), colour in first.items():
            self.assertEqual(colour != 0, col == 0, (row, col))
        seen = set()
        shown = []
        for step in range(M.INTRO_SHOW_TICKS):
            frame = INTRO.frame(step, INTRO.grid_leds())
            cells = self.grid(frame)
            shown.append(cells)
            for col in range(4):
                if col > step:
                    continue
                self.assertTrue(in_flag_order([cells[(row, col)] for row in range(4)]),
                                (step, col))
                seen |= set(cells[(row, col)] for row in range(4))
        self.assertEqual(seen, set(M.INTRO_FLAG))
        self.assertNotEqual(shown[4], shown[4 + M.INTRO_WAVE_TICKS // 2])   # it waves

    def test_rainbow(self):
        with patched(INTRO, 'INTRO_STYLE', 'rainbow'):
            self.start()
            first = self.grid(self.rig.leds())
            self.assertEqual([k for k, v in first.items() if v], [(0, 0)])
            pad1 = []
            for step in range(len(M.INTRO_RAINBOW)):
                cells = self.grid(INTRO.frame(step, INTRO.grid_leds()))
                lit = set(k for k, v in cells.items() if v)
                self.assertEqual(lit, set((r, c) for r in range(4) for c in range(4)
                                          if r + c <= step))
                pad1.append(cells[(0, 0)])
        self.assertEqual(pad1, list(M.INTRO_RAINBOW))
        self.assertEqual(len(set(M.INTRO_RAINBOW)), len(M.INTRO_RAINBOW))

    def test_colours_in_palette(self):
        for style in ('flag', 'rainbow'):
            with patched(INTRO, 'INTRO_STYLE', style):
                for step in range(M.INTRO_SHOW_TICKS + M.INTRO_FLASH_TICKS):
                    for colour in INTRO.frame(step, INTRO.grid_leds()).values():
                        self.assertIn(colour, PALETTE)

    def test_length(self):
        self.start()
        self.rig.tick(M.INTRO_SHOW_TICKS + 1)       # the show, then the first tail frame
        self.assertTrue(self.pad._intro.playing)
        self.rig.clear()
        self.rig.tick(M.INTRO_FLASH_TICKS - 2)
        self.assertTrue(self.pad._intro.playing)
        self.assertTrue(self.rig.sent)
        self.assertEqual(set(m[1] for m in self.rig.sent), {PAD1_LED})   # only pad 1 flashes
        self.rig.tick()
        self.assertFalse(self.pad._intro.playing)
        self.assertEqual(M.INTRO_SHOW_TICKS, 50)    # 5 s at Live's 100 ms tick
        self.assertEqual(M.INTRO_FLASH_TICKS, 20)   # 2 s

    def test_hands_back(self):
        clip = self.song.tracks[0].clip_slots[0].put_clip()
        clip.set_state(playing=True)
        self.start()
        self.rig.tick(M.INTRO_SHOW_TICKS + M.INTRO_FLASH_TICKS)
        self.assertFalse(self.pad._intro.playing)
        led = M.CLIP_GRID_NOTES[0][0] + M.PAD_LED_OFFSET
        self.assertEqual(self.rig.leds()[led], M.CLIP_PLAYING)

    def test_diff_between_ticks(self):
        self.start()
        state = self.rig.leds()
        for _ in range(M.INTRO_SHOW_TICKS - 1):
            del self.rig.sent[:]
            self.rig.tick()
            for led, colour in self.rig.leds().items():
                self.assertNotEqual(state.get(led), colour, led)
                state[led] = colour

    def test_once_only(self):
        self.start()
        self.rig.tick(M.INTRO_SHOW_TICKS + M.INTRO_FLASH_TICKS + 1)
        self.rig.clear()
        self.pad.play_intro(True)
        self.rig.tick(5)
        self.assertEqual(self.rig.sent, [])

    def test_skipped_elsewhere(self):
        self.pad.play_intro(False)
        self.rig.clear()
        self.rig.tick(M.INTRO_FALLBACK_TICKS + 5)
        self.assertEqual(self.rig.sent, [])
        self.assertFalse(self.pad._intro.playing)

    def test_fallback_plays_it(self):
        self.rig.clear()
        self.rig.tick(M.INTRO_FALLBACK_TICKS)
        self.assertTrue(self.pad._intro.playing)

    def test_repaint_during_the_intro(self):
        self.start()
        self.rig.tick(5)
        self.rig.clear()
        self.pad.refresh_state()
        frame = INTRO.frame(5, INTRO.grid_leds())
        leds = self.rig.leds()
        for led, colour in frame.items():
            self.assertEqual(leds[led], colour, led)

    def test_disconnect_mid_run(self):
        self.start()
        self.rig.tick(3)
        self.assertGreater(self.pad.pending_tasks(), 0)
        self.pad.disconnect()
        self.rig.clear()
        for _ in range(10):
            self.pad.update_display()
        self.assertEqual(self.rig.sent, [])


class IntroDisabled(IntroCase, unittest.TestCase):
    load_on_setup = False

    def test_disabled(self):
        with patched(INTRO, 'INTRO_ENABLED', False):
            self.load()
        self.rig.clear()
        self.pad.play_intro(True)
        self.rig.tick(M.INTRO_FALLBACK_TICKS + 10)
        self.assertEqual(self.rig.sent, [])


if __name__ == '__main__':
    unittest.main()
