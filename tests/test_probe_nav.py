# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The probe tool (run without a device) and the carried-over device
# navigation.
import support  # noqa: F401  (first: puts the Live stand-ins on the path)
import contextlib
import io
import unittest

import Live

import probe
from MVave_SMC_PAD import DeviceNav

OUTPUTS = ['SMC-PAD 1', 'SINCO Port 3 MIDIOUT3', 'IAC Driver Bus 1']
INPUTS = ['SMC-PAD Private', 'SINCO Port 3 MIDIIN3', 'Other Synth']


def usage_error(argv):
    """The stderr text of a usage error (exit 2), or fail."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try:
            probe.parse_args(argv)
        except SystemExit as stop:
            if stop.code == 2:
                return err.getvalue()
            raise AssertionError('exit %r, not a usage error' % stop.code)
    raise AssertionError('%r parsed without error' % (argv,))


# ------------------------------------------------------------------- probe tool

class ProbeArguments(unittest.TestCase):

    def test_one_mode(self):
        usage_error([])
        usage_error(['--light', '--clear'])

    def test_range_checks(self):
        flags = {'--channel': (1, 16), '--lo': (0, 127), '--hi': (0, 127),
                 '--velocity': (0, 127), '--step': (1, 128), '--seconds': (1, 86400),
                 '--banks': (1, 16), '--count': (1, 64), '--note': (0, 127)}
        for flag, (low, high) in flags.items():
            for bad in (low - 1, high + 1):
                text = usage_error(['--clear', flag, str(bad)])
                self.assertIn(flag, text)
                self.assertIn('%d to %d' % (low, high), text)
            probe.parse_args(['--clear', flag, str(low)])
            probe.parse_args(['--clear', flag, str(high)])

    def test_hold_time(self):
        for bad in ('nan', 'inf', '-inf', '-1', 'soon'):
            self.assertIn('--hold', usage_error(['--light', '--hold', bad]))
        self.assertEqual(probe.parse_args(['--light', '--hold', '0.5']).hold, 0.5)

    def test_channel_conversion(self):
        self.assertEqual(probe.parse_args(['--clear', '--channel', '16']).channel, 15)
        self.assertEqual(probe.parse_args(['--clear', '--channel', '1']).channel, 0)

    def test_low_above_high(self):
        for mode in ('--light', '--sweep'):
            usage_error([mode, '--lo', '60', '--hi', '40'])
        args = probe.parse_args(['--clear', '--lo', '60', '--hi', '40'])
        self.assertEqual((args.lo, args.hi), (60, 40))

    def test_velocities(self):
        coarse = probe.parse_args(['--colours', '--velocities', 'coarse']).velocities
        self.assertEqual(len(coarse), 21)
        self.assertEqual(coarse, list(probe.COARSE))
        self.assertEqual(probe.parse_args(['--colours', '--velocities', 'all']).velocities,
                         list(range(1, 128)))
        self.assertEqual(probe.parse_args(['--colours', '--velocities', '1,64,127']).velocities,
                         [1, 64, 127])
        usage_error(['--colours', '--velocities', '1,200'])


class ProbePorts(unittest.TestCase):

    def refused(self, *a, **k):
        with self.assertRaises(probe.ProbeExit) as caught:
            probe.match_ports(*a, **k)
        return str(caught.exception)

    def test_substring_match_ignores_case(self):
        self.assertEqual(probe.match_ports(OUTPUTS, 'sinco port 3', 'output'),
                         ['SINCO Port 3 MIDIOUT3'])
        self.assertEqual(probe.match_ports(INPUTS, 'MIDIin3', 'input'), ['SINCO Port 3 MIDIIN3'])

    def test_exactly_one(self):
        text = self.refused(['SMC-PAD 1', 'SMC-PAD 2', 'Other'], 'smc-pad', 'output')
        self.assertIn('SMC-PAD 1', text)
        self.assertIn('SMC-PAD 2', text)
        self.assertIn('exactly one', text)
        text = self.refused(OUTPUTS, 'nothing here', 'output')
        for name in OUTPUTS:
            self.assertIn(name, text)

    def test_listen_takes_all(self):
        names = ['SMC a', 'SMC b', 'SMC c', 'Other']
        self.assertEqual(probe.match_ports(names, 'smc', 'input', take_all=True), names[:3])

    def test_missing_port(self):
        text = self.refused(INPUTS, None, 'input')
        self.assertIn('--port', text)
        for name in INPUTS:
            self.assertIn(name, text)
        self.assertIn('input', text)

    def test_no_ports(self):
        self.assertIn('plugged in and awake?', self.refused([], 'smc', 'output'))

    def test_bare_number(self):
        text = self.refused(OUTPUTS, '1', 'output')
        for name in OUTPUTS:
            self.assertIn(name, text)

    def test_second_port(self):
        with self.assertRaises(probe.ProbeExit):
            probe.match_second(INPUTS, 'midiin3', 'SINCO Port 3 MIDIIN3')
        with self.assertRaises(probe.ProbeExit):
            probe.match_second(['SMC a', 'SMC b'], 'smc', 'SMC a')
        self.assertEqual(probe.match_second(INPUTS, 'private', 'SINCO Port 3 MIDIIN3'),
                         'SMC-PAD Private')


class ProbeOutput(unittest.TestCase):

    def clock(self):
        now = [0.0]

        def clock():
            return now[0]

        def sleep(seconds):
            now[0] += seconds
        return clock, sleep

    def test_off_is_velocity_0(self):
        sent = []
        out = probe.Output(lambda c, n, v: sent.append((c, n, v)), *self.clock())
        out.off(3, [10, 11, 12])
        self.assertEqual(sent, [(3, 10, 0), (3, 11, 0), (3, 12, 0)])

    def test_paced(self):
        clock, sleep = self.clock()
        times = []
        out = probe.Output(lambda c, n, v: times.append(clock()), clock, sleep)
        out.notes(0, range(20), 127)
        gaps = [b - a for a, b in zip(times, times[1:])]
        self.assertTrue(all(gap >= 0.002 - 1e-12 for gap in gaps), gaps)
        self.assertGreaterEqual(probe.SEND_GAP, 0.002)


# ------------------------------------------------------------------- device navigation

def device(name, **k):
    return Live.Device(name, **k)


class DeviceNavigation(unittest.TestCase):

    def track_with_rack(self, selected=True):
        inner = [device('Sampler'), device('Saturator')]
        rack = Live.drum_rack(loaded={36: ('Kick', inner)})
        if selected:
            rack.view.selected_drum_pad = rack.drum_pads[36]
        track = Live.Track('Drums', devices=[device('Arp'), rack, device('Reverb')])
        return track, rack, inner

    def test_drum_after_its_rack(self):
        track, rack, inner = self.track_with_rack()
        names = [d.name for d in DeviceNav.device_list(track)]
        self.assertEqual(names, ['Arp', 'Drum Rack', 'Sampler', 'Saturator', 'Reverb'])

    def test_no_pad_selected(self):
        track, rack, inner = self.track_with_rack(selected=False)
        self.assertEqual(DeviceNav.device_list(track), track.devices)

    def test_ends(self):
        items = ['a', 'b', 'c']
        self.assertEqual(DeviceNav.step(items, 'a', -1), 'a')
        self.assertEqual(DeviceNav.step(items, 'c', 1), 'c')
        self.assertEqual(DeviceNav.step(items, 'b', 1), 'c')
        self.assertIsNone(DeviceNav.step([], 'a', 1))

    def test_unknown_current(self):
        self.assertEqual(DeviceNav.step(['a', 'b', 'c'], 'z', 1), 'a')

    def test_track_order(self):
        song = Live.make_song(tracks=2, scenes=1)
        ret = song.add_track('Return A', 'return')
        self.assertEqual(DeviceNav.track_list(song), song.tracks + [ret, song.master_track])


if __name__ == '__main__':
    unittest.main()
