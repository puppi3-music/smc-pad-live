# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The KNOBS script, plus the PAD and STEPSEQ cases that run through it
# (preset changes, repaint, clip binding) and the encoder decoding.
#
# Most cases host KNOBS with stand-in PAD and STEPSEQ instances (`Sibling`)
# that record every call with the tick it lands on. The cross-script cases
# load the real three scripts on one rig.
import support  # noqa: F401  (first: puts the Live stand-ins on the path)
import sys
import types
import unittest
from collections import OrderedDict
from contextlib import contextmanager

import Live
from _Framework import core as framework

from support import Rig, fake_sibling, module, patched

S = module('MVave_SMC_KNOBS.settings')
KNOBS = module('MVave_SMC_KNOBS.surface')
SYSEX = module('MVave_SMC_KNOBS.sysex')
ENC = module('MVave_SMC_KNOBS.encoders')
SLOTS = module('MVave_SMC_KNOBS.device_slots')
LAYOUTS = module('MVave_SMC_KNOBS.layouts')
FAULTS = module('MVave_SMC_KNOBS.fault_log')
SIB = module('MVave_SMC_KNOBS.siblings')
M = module('MVave_SMC_PAD.midi_layout')
SEQ_S = module('MVave_SMC_STEPSEQ.settings')
PRESETS = module('make_presets')

CC = 0xB0
REPEAT_CHANNEL = 9          # note repeat arrives on channel 10
TRACK_CHANNEL = 1           # and goes to the track on channel 2


def hexbytes(text):
    return tuple(int(b, 16) for b in text.split())


# docs/HARDWARE.md 7.2, 7.4, 8.3: captured bytes.
REQUEST = hexbytes('F0 00 32 0D 41 00 00 00 02 00 00 00 00 40 01 00 00 6F 01 F7')
RECORDED_REPLY = hexbytes('F0 00 32 0D 21 01 00 00 02 00 00 00 00 40 01 00 00 78 00 48 21 00 00 00'
                          ' 01 00 02 04 00 00 20 0F F7')
CAPTURED_WRITES = {
    (0x0A, 0): hexbytes('F0 00 32 09 49 00 00 00 02 0A 00 00 00 10 00 00 00 00 60 03 F7'),
    (0x0A, 1): hexbytes('F0 00 32 09 49 00 00 00 02 0A 00 00 00 10 00 00 00 01 5E 03 F7'),
    (0x0B, 0): hexbytes('F0 00 32 09 49 00 00 00 02 0B 00 00 00 10 00 00 00 00 5E 03 F7'),
    (0x0B, 1): hexbytes('F0 00 32 09 49 00 00 00 02 0B 00 00 00 10 00 00 00 01 5C 03 F7'),
}
WRITE_OK = hexbytes('F0 00 32 01 08 00 00 00 00 7F 01 F7')
PRESET, BANK = 0x0A, 0x0B


# ------------------------------------------------- packing, written from docs/HARDWARE.md 8

def pack7(data):
    """The packet as one bit stream, least significant bits first, cut into
    7-bit bytes; a partial last group padded with zeros."""
    stream = 0
    for index, byte in enumerate(data):
        stream |= byte << (8 * index)
    count = (8 * len(data) + 6) // 7
    return [(stream >> (7 * index)) & 0x7F for index in range(count)]


def unpack7(data):
    stream = 0
    for index, byte in enumerate(data):
        stream |= (byte & 0x7F) << (7 * index)
    return [(stream >> (8 * index)) & 0xFF for index in range(7 * len(data) // 8)]


def checksum(payload):
    return ~sum(payload) & 0xFF


def to_message(packet):
    return tuple([0xF0] + pack7(packet) + [0xF7])


def write_message(offset, value):
    payload = [4, offset, 0, 0, 0, 1, 0, 0, value]
    return to_message([0x00, 0x59, 0x22, len(payload), 0, 0] + payload + [checksum(payload)])


def reply(preset, bank, velocity=1, other=None):
    """A state reply: the recorded one with its state bytes changed
    (docs/HARDWARE.md 7.1). `other` changes an unknown state byte."""
    packet = unpack7(RECORDED_REPLY[1:-1])
    packet[22], packet[24], packet[25] = velocity, preset, bank
    if other is not None:
        packet[20] = other
    packet[26] = checksum(packet[6:26])
    return to_message(packet)


# ------------------------------------------------- Live's bank table

TABLE_MODULE = SLOTS.TABLE_MODULE


@contextmanager
def bank_table(table):
    """Live's default bank definitions as `table`; None: this Live has none."""
    parts = TABLE_MODULE.split('.')
    names = ['.'.join(parts[:n]) for n in range(1, len(parts) + 1)]
    saved = dict((name, sys.modules.get(name)) for name in names)
    try:
        if table is None:
            sys.modules[TABLE_MODULE] = None        # import raises
        else:
            for name in names[:-1]:
                package = types.ModuleType(name)
                package.__path__ = []
                sys.modules[name] = package
            leaf = types.ModuleType(TABLE_MODULE)
            leaf.BANK_DEFINITIONS = table
            sys.modules[TABLE_MODULE] = leaf
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value


class Named(object):
    """A table entry that is an object, not a string."""

    def __init__(self, text):
        self._text = text

    def __str__(self):
        return self._text


SYNTH = 'TestSynth'
SYNTH_PARAMETERS = ['Device On', 'Volume', 'Cutoff', 'Resonance', 'Detune', 'Osc Pos', 'Drive']
TABLE = {
    SYNTH: OrderedDict([
        ('Filter', {'Parameters': ['Cutoff', 'Resonance', Named('Volume'), '', 'Missing']}),
        ('Osc', {'Parameters': ['Detune', 'Osc Pos']}),
        ('Unused', {'Parameters': ['Drive']}),
    ]),
}


# ------------------------------------------------- Live objects

def parameter(name, value=64.0, low=0.0, high=127.0, **k):
    return Live.DeviceParameter(name, value, low, high, **k)


def rack(name='Audio Effect Rack', macros=16, value=64.0, **k):
    """A rack: Device On, then its macros (0-127)."""
    parameters = [parameter('Device On', 1.0, 0.0, 1.0, quantized=True)]
    parameters += [parameter('Macro %d' % n, value, **k) for n in range(1, macros + 1)]
    return Live.Device(name, 'AudioEffectGroupDevice', parameters, chains=[Live.Chain()])


def synth(order=SYNTH_PARAMETERS):
    return Live.Device('Synth', SYNTH, [parameter(name) for name in order])


def put(track, *devices):
    """Replace the track's devices; none of them selected yet."""
    track.devices = list(devices)
    for device in devices:
        device.canonical_parent = track
    track.view.selected_device = None
    return devices[0] if devices else None


def values(device):
    return [p.value for p in device.parameters]


# ------------------------------------------------- stand-in siblings

class Sibling(object):
    """A stand-in PAD or STEPSEQ hosted on the rig: records each call the
    KNOBS script makes on it, with the tick it lands on, and runs what is
    scheduled on it in its own display ticks, as a surface does."""

    def __init__(self, case, name):
        self._case = case
        self._tasks = []
        self.name = name
        self.session_box = None
        self.keys_mode = None
        self.chords_mode = None

    def _note(self, what, *a):
        self._case.calls.append((self._case.now, self.name, what) + a)

    def schedule_message(self, delay, callback, parameter=None):
        self._tasks.append([max(1, int(delay)), callback, parameter])

    def update_display(self):
        due = []
        for task in list(self._tasks):
            task[0] -= 1
            if task[0] <= 0:
                self._tasks.remove(task)
                due.append(task)
        for _, callback, parameter in due:
            if not parameter:      # Live drops None, False, 0 and ''
                callback()
            else:
                callback(parameter)

    # the entry points; args recorded as given
    def refresh_state(self):
        self._note('refresh_state')

    def preset_changed(self, *a):
        self._note('preset_changed', *a)

    def play_intro(self, *a):
        self._note('play_intro', *a)

    def preset2_shown(self, *a):
        self._note('preset2_shown', *a)

    def velocity_setting_changed(self, *a):
        self._note('velocity_setting_changed', *a)

    # what the rig asks of a surface
    def build_midi_map(self, handle):
        pass

    def receive_midi(self, midi_bytes):
        pass

    def disconnect(self):
        pass


class Clock(object):
    """Ticks counted, state replies, and what the script sent."""

    def tick(self, count=1):
        for _ in range(count):
            self.now += 1
            self.rig.tick()

    def read(self, preset, bank, velocity=1, other=None):
        self.rig.sysex(reply(preset, bank, velocity, other), [self.knobs])

    def settle(self, preset=0, bank=0, velocity=1):
        """First reading (startup move done), scheduled calls run, output cleared."""
        self.read(preset, bank, velocity)
        self.tick(3)
        self.rig.clear()
        del self.calls[:]

    def requests(self):
        return sum(1 for m in self.rig.sent if m == REQUEST)

    def writes(self):
        return [m for m in self.rig.sent if m and m[0] == 0xF0 and m != REQUEST]

    def turn(self, cc, value=65, times=1):
        for _ in range(times):
            self.rig.send(CC, cc, value)

    def route(self, kind, channel, number):
        return self.rig.midi_map(self.knobs).route(kind, channel, number)


class KnobsCase(Clock):
    """KNOBS on a fresh rig, with stand-in siblings named in `siblings`.
    `startup` overrides the startup move's target; `table` installs Live's
    bank table (None: this Live has none)."""

    siblings = ('pad', 'seq')
    tracks = 4
    scenes = 4
    startup = (S.STARTUP_PRESET, S.STARTUP_BANK)
    table = None

    def setUp(self):
        self.rig = Rig(tracks=self.tracks, scenes=self.scenes)
        self.song = self.rig.song
        self.now = 0
        self.calls = []
        self.pad = Sibling(self, 'pad') if 'pad' in self.siblings else None
        self.seq = Sibling(self, 'seq') if 'seq' in self.siblings else None
        self.enter(fake_sibling('MVave_SMC_PAD', [self.pad] if self.pad else []))
        self.enter(fake_sibling('MVave_SMC_STEPSEQ', [self.seq] if self.seq else []))
        self.enter(bank_table(self.table))
        self.build(self.song)
        with patched(S, 'STARTUP_PRESET', self.startup[0]), \
                patched(S, 'STARTUP_BANK', self.startup[1]):
            self.knobs = self.rig.load('MVave_SMC_KNOBS')
        for script in (self.pad, self.seq):
            if script is not None:
                self.rig.surfaces.append(script)
        self.addCleanup(self.rig.close)

    def enter(self, context):
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def build(self, song):
        pass

    def rebind(self, track=None):
        """Click another track, then this one (default: track 1)."""
        track = track or self.song.tracks[0]
        others = [t for t in self.song.tracks if t is not track]
        self.song.view.selected_track = others[0]
        self.song.view.selected_track = track

    def calls_of(self, what, name=None):
        return [c for c in self.calls if c[2] == what and (name is None or c[1] == name)]

    def lines(self, text):
        return [line for line in self.rig.log if text in line]


# ------------------------------------------------------------------ decoding

class Decode(unittest.TestCase):

    def test_relative_decode(self):
        self.assertEqual([ENC.decode(v, 'offset64') for v in (65, 63, 64)], [1, -1, 0])

    def test_twos_complement_decode(self):
        self.assertEqual([ENC.decode(v, 'twos_complement') for v in (1, 127)], [1, -1])

    def test_hardware_scheme_is_the_setting(self):
        # docs/HARDWARE.md 6: the encoders are binary offset around 64.
        self.assertEqual(S.ENCODER_SCHEME, 'offset64')

    def test_same_decode_in_both_scripts(self):
        self.skipTest('open question: "same decode in both scripts" needs a STEPSEQ '
                      'decoder, and STEPSEQ has no encoder input')


# ------------------------------------------------------------------ encoders, macros

class Macros(KnobsCase, unittest.TestCase):

    def build(self, song):
        self.track = song.tracks[0]
        self.rack = put(self.track, rack())

    def test_forwarded(self):
        wanted = list(range(1, 19)) + list(range(21, 37))
        for cc in wanted:
            self.assertEqual(self.route('cc', 0, cc), ('script',), cc)
        for cc in (19, 20, 37):
            self.assertEqual(self.route('cc', 0, cc), ('nowhere',), cc)
        self.assertEqual(self.route('cc', 1, 1), ('nowhere',))

    def test_unowned_goes_to_the_framework(self):
        seen = []
        with patched(framework.ControlSurface, 'receive_midi', lambda s, m: seen.append(m)):
            for message in ((0x90, 60, 100), (0xB0, 19, 65), (0xB1, 3, 65),
                            (0xF0, 0x7E, 0x00, 0x06, 0x01, 0xF7)):
                self.knobs.receive_midi(message)
            self.knobs.receive_midi((0xB0, 3, 65))
        self.assertEqual(seen, [(0x90, 60, 100), (0xB0, 19, 65), (0xB1, 3, 65),
                                (0xF0, 0x7E, 0x00, 0x06, 0x01, 0xF7)])

    def test_macro_moves_by_one_unit(self):
        self.turn(3)
        self.assertEqual(self.rack.parameters[3].value, 65.0)
        self.turn(3, 63, times=2)
        self.assertEqual(self.rack.parameters[3].value, 63.0)
        self.assertEqual(values(self.rack)[4:], [64.0] * 13)

    def test_quantized_moves_one_value_per_click(self):
        self.rack.parameters[5] = parameter('Mode', 1, 0, 3, quantized=True)
        self.turn(5)
        self.assertEqual(self.rack.parameters[5].value, 2)

    def test_device_raises(self):
        self.rack.parameters[3] = parameter('Stuck', raises=True)
        self.turn(3)
        self.assertEqual(len(self.lines('MIDI handler failed')), 1)
        self.turn(5)
        self.assertEqual(self.rack.parameters[5].value, 65.0)

    def test_clamped(self):
        self.rack.parameters[2] = parameter('Top', 127.0)
        self.turn(2, times=3)
        self.assertEqual(self.rack.parameters[2].value, 127.0)
        self.rack.parameters[4] = parameter('Bottom', 0.0)
        self.turn(4, 63)
        self.assertEqual(self.rack.parameters[4].value, 0.0)
        self.assertEqual(self.lines('failed'), [])

    def test_disabled(self):
        self.rack.parameters[6] = parameter('Off', enabled=False)
        self.turn(6)
        self.assertEqual(self.rack.parameters[6].value, 64.0)

    def test_no_movement_writes_nothing(self):
        self.song.events[:] = []
        self.turn(3, 64)
        self.assertEqual(self.rig.events_of('parameter'), [])

    def test_fewer_macros(self):
        put(self.track, rack(macros=8))
        self.rebind()
        self.turn(12, times=3)
        self.assertEqual(self.lines('no macro 12'),
                         ['MVave_SMC_KNOBS: Audio Effect Rack has no macro 12'])
        self.assertEqual(self.lines('failed'), [])

    def test_same_named_devices_both_reported(self):
        put(self.track, rack('Rack', macros=8))
        other = self.song.tracks[1]
        put(other, rack('Rack', macros=8))
        self.rebind()
        self.turn(12)
        self.song.view.selected_track = other
        self.turn(12)
        self.assertEqual(len(self.lines('Rack has no macro 12')), 2)

    def test_no_device_is_a_real_answer(self):
        self.song.view.selected_track = self.song.tracks[1]
        self.turn(3, times=2)
        self.assertEqual(self.rack.parameters[3].value, 64.0)
        self.assertEqual(len(self.lines(KNOBS.NO_DEVICE)), 1)

    def test_follows_the_component_within_a_track(self):
        second = rack('Second')
        put(self.track, self.rack, second)
        component = [c for c in self.knobs.components()
                     if isinstance(c, framework.DeviceComponent)][0]
        component.set_device(second)        # the framework follows a device click
        self.turn(3)
        self.assertEqual(second.parameters[3].value, 65.0)
        self.assertEqual(self.rack.parameters[3].value, 64.0)

    def test_rebind_on_track_change(self):
        other = put(self.song.tracks[1], rack('Other'))
        self.song.view.selected_track = self.song.tracks[1]
        self.turn(3)
        self.assertEqual(other.parameters[3].value, 65.0)
        self.assertEqual(self.rack.parameters[3].value, 64.0)
        self.assertIn(('select device', other), self.rig.events)

    def test_nav_ccs_distinct(self):
        self.assertEqual((S.NAV_TRACK_CC, S.NAV_SCENE_CC), (17, 18))
        self.assertNotEqual(S.NAV_TRACK_CC, S.NAV_SCENE_CC)

    def test_macro_map(self):
        self.assertEqual(S.MACRO_CCS, dict((n, n) for n in range(1, 17)))
        others = set([S.NAV_TRACK_CC, S.NAV_SCENE_CC]) | set(S.SLOT_CCS)
        self.assertFalse(set(S.MACRO_CCS) & others)
        self.assertEqual(sorted(S.ENCODER_CCS), sorted(set(S.ENCODER_CCS)))


class NoGetter(framework.ControlSurfaceComponent):
    """A device component that can't say which device it holds."""

    def set_device(self, device):
        self.held = device


class DeviceLookup(unittest.TestCase):

    def test_every_spelling(self):
        device = object()

        class Method(object):
            def device(self):
                return device

        class Attribute(object):
            pass

        class Private(object):
            pass

        attribute, private = Attribute(), Private()
        attribute.device = device
        private._device = device
        for component in (Method(), attribute, private):
            self.assertEqual(SLOTS.component_device(component), (True, device))
        self.assertEqual(SLOTS.component_device(NoGetter.__new__(NoGetter)), (False, None))
        self.assertEqual(SLOTS.component_device(None), (False, None))


class AbsentGetter(Macros):

    def setUp(self):
        with patched(KNOBS, 'DeviceComponent', NoGetter):
            super(AbsentGetter, self).setUp()

    def test_falls_back_and_logs(self):
        self.turn(3, times=2)
        self.assertEqual(self.rack.parameters[3].value, 66.0)
        self.assertEqual(len(self.lines('cannot report its device')), 1)

    # Inherited cases that need a component reporting its device.
    test_follows_the_component_within_a_track = None
    test_no_device_is_a_real_answer = None


class LatchCap(unittest.TestCase):

    def test_once_lines_stop_at_the_cap(self):
        lines = []
        log = FAULTS.FaultLog('X', lines.append)
        for n in range(50):
            log.once('note %d' % n)
        self.assertEqual(FAULTS.LIMIT, 32)
        self.assertEqual(len(lines), 32)

    def test_faults_stop_at_the_cap(self):
        lines = []
        log = FAULTS.FaultLog('X', lines.append)
        for n in range(50):
            try:
                raise ValueError(n)
            except ValueError:
                log.exception('place')
        self.assertEqual(len(lines), 33)
        self.assertIn('logging no more', lines[-1])

    def test_lines_before_attach_are_kept(self):
        # The framework's constructor can call a handler before Live's log is
        # attached; that fault is latched, so it must not be lost.
        for package in ('MVave_SMC_PAD', 'MVave_SMC_STEPSEQ', 'MVave_SMC_KNOBS'):
            faults = module(package + '.fault_log')
            log = faults.FaultLog('X')
            try:
                raise ValueError('early')
            except ValueError:
                log.exception('constructor')
            log.once('early note')
            lines = []
            log.attach(lines.append)
            self.assertEqual(len(lines), 2, package)
            self.assertIn('constructor failed', lines[0])
            self.assertEqual(lines[1], 'X: early note')


# ------------------------------------------------------------------ session box

class SessionBox(unittest.TestCase, Clock):
    """The real PAD's session box: 4 x 4 on an 8 x 8 song."""

    def setUp(self):
        self.rig = Rig(tracks=8, scenes=8)
        self.pad = self.rig.load('MVave_SMC_PAD')
        self.knobs = self.rig.load('MVave_SMC_KNOBS')
        self.box = self.pad.session_box
        self.addCleanup(self.rig.close)

    def offsets(self):
        return self.box.track_offset(), self.box.scene_offset()

    def test_one_click_each_way(self):
        self.turn(17)
        self.assertEqual(self.offsets(), (1, 0))
        self.turn(18)
        self.assertEqual(self.offsets(), (1, 1))
        self.turn(17, 63)
        self.turn(18, 63)
        self.assertEqual(self.offsets(), (0, 0))

    def test_never_below_zero_or_past_the_end(self):
        self.turn(17, 63, times=3)
        self.turn(18, 63, times=3)
        self.assertEqual(self.offsets(), (0, 0))
        self.turn(17, times=10)
        self.turn(18, times=10)
        self.assertEqual(self.offsets(), (4, 4))
        self.assertEqual([line for line in self.rig.log if 'failed' in line], [])


class NoPad(KnobsCase, unittest.TestCase):

    siblings = ()

    def test_box_knobs_do_nothing_and_say_so_once(self):
        self.turn(17, times=3)
        self.assertEqual(len(self.lines('no running PAD script found')), 1)
        self.assertEqual(self.lines('failed'), [])


# ------------------------------------------------------------------ banks (presets 3/4)

class Banks(KnobsCase, unittest.TestCase):

    table = TABLE

    def build(self, song):
        self.track = song.tracks[0]
        self.synth = put(self.track, synth())

    def param(self, device, name):
        for p in device.parameters:
            if p.name == name:
                return p
        raise KeyError(name)

    def moved(self, device):
        return [p.name for p in device.parameters if p.value != 64.0]

    def test_bank_one_by_name(self):
        self.turn(21)
        self.assertEqual(self.moved(self.synth), ['Cutoff'])
        self.turn(23)       # a table entry that is an object, compared as text
        self.assertEqual(self.moved(self.synth), ['Volume', 'Cutoff'])

    def test_knob_bank_two_is_lives_second_bank(self):
        self.turn(29)
        self.turn(30)
        self.assertEqual(self.moved(self.synth), ['Detune', 'Osc Pos'])

    def test_by_original_name(self):
        cutoff = self.param(self.synth, 'Cutoff')
        cutoff.original_name = 'Cutoff'
        cutoff.name = 'My Filter'
        self.rebind()
        self.turn(21)
        self.assertEqual(cutoff.value, 65.0)

    def test_empty_slot(self):
        for cc in (24, 25, 28, 31, 36):     # '', no match, padding, padding, bank 3 unused
            self.turn(cc, times=2)
        self.assertEqual(self.moved(self.synth), [])
        self.assertEqual(len(self.lines('slot 4 is empty on TestSynth')), 1)
        self.assertEqual(len(self.lines('slot 5 is empty on TestSynth')), 1)
        self.assertEqual(self.lines('failed'), [])

    def test_no_table_entry_plays_in_order(self):
        device = put(self.track, rack('Rack', macros=8))
        self.rebind()
        self.turn(21)
        self.turn(28)
        self.assertEqual(values(device)[1:], [65.0] + [64.0] * 6 + [65.0])
        self.turn(29, times=2)      # slot 9: past the last parameter
        self.assertEqual(len(self.lines('slot 9 is empty')), 1)

    def test_rebind(self):
        reordered = list(reversed(SYNTH_PARAMETERS[1:]))
        other = put(self.song.tracks[1], synth(['Device On'] + reordered))
        self.song.view.selected_track = self.song.tracks[1]
        self.turn(21)
        self.assertEqual(self.moved(other), ['Cutoff'])
        self.assertEqual(self.moved(self.synth), [])

    def test_load_line_names_the_table(self):
        self.assertEqual(len(self.lines("slots by Live's bank table (1 devices)")), 1)


class NoBankTable(Banks):

    table = None

    def test_parameters_in_order(self):
        self.turn(21)
        self.turn(26)
        self.assertEqual(self.moved(self.synth), ['Volume', 'Drive'])
        self.assertEqual(len(self.lines('slots by parameter order only')), 1)

    # Inherited cases that need the table.
    test_bank_one_by_name = None
    test_knob_bank_two_is_lives_second_bank = None
    test_by_original_name = None
    test_empty_slot = None
    test_rebind = None
    test_load_line_names_the_table = None


# ------------------------------------------------------------------ controller state

class StateMessages(unittest.TestCase):

    def test_reply_shape(self):
        self.assertEqual(len(RECORDED_REPLY), 33)
        self.assertEqual(RECORDED_REPLY[:6], hexbytes('F0 00 32 0D 21 01'))
        self.assertEqual(SYSEX.read_state(RECORDED_REPLY), (0, 0, 1))
        self.assertEqual(SYSEX.read_state(reply(3, 1, 2)), (3, 1, 2))
        self.assertIsNone(SYSEX.read_state(WRITE_OK))
        self.assertIsNone(SYSEX.read_state(RECORDED_REPLY[:-2] + (0xF7,)))

    def test_the_request(self):
        self.assertEqual(SYSEX.STATE_REQUEST, REQUEST)

    def test_unpack(self):
        # docs/HARDWARE.md 8.3: the request's packet, the reply's checksummed read, OK.
        self.assertEqual(SYSEX.unpack(REQUEST[1:-1]),
                         list(hexbytes('00 59 23 08 00 00 04 00 00 00 00 0C 00 00 EF')))
        packet = SYSEX.unpack(RECORDED_REPLY[1:-1])
        self.assertEqual(len(packet), 27)
        self.assertEqual(packet[:14], list(hexbytes('00 59 23 14 00 00 04 00 00 00 00 0C 00 00')))
        self.assertEqual(packet[14:26], list(hexbytes('78 00 32 04 00 00 02 00 01 01 00 00')))
        self.assertEqual(packet[26], checksum(packet[6:26]))
        self.assertEqual(SYSEX.unpack(WRITE_OK[1:-1]), list(hexbytes('00 59 00 01 00 00 00 FF')))
        self.assertEqual(SYSEX.pack(packet), list(RECORDED_REPLY[1:-1]))

    def test_test_packing_matches_the_captures(self):
        # The suite's own packing (used to build replies) against docs/HARDWARE.md.
        self.assertEqual(to_message(unpack7(REQUEST[1:-1])), REQUEST)
        self.assertEqual(reply(0, 0, 1), RECORDED_REPLY)
        for (offset, value), message in CAPTURED_WRITES.items():
            self.assertEqual(write_message(offset, value), message)


class Polling(KnobsCase, unittest.TestCase):

    def test_request_sent_as_captured(self):
        self.rig.clear()
        self.tick()
        self.assertEqual(self.rig.sent, [REQUEST])

    def test_every_tick_until_the_startup_move_is_done(self):
        self.rig.clear()
        self.tick(6)
        self.assertEqual(self.requests(), 6)

    def test_first_reading_is_not_a_switch(self):
        self.settle()
        self.tick(10)
        self.assertEqual(self.requests(), 5)

    def test_every_tick_for_40_ticks_after_a_switch(self):
        self.settle()
        self.read(2, 0)
        self.tick(40)
        self.assertEqual(self.requests(), 40)
        self.rig.clear()
        self.tick(10)
        self.assertEqual(self.requests(), 5)

    def test_failed_send_is_logged(self):
        def broken(message):
            raise RuntimeError('port gone')
        with patched(self.knobs._c_instance, 'send_midi', broken):
            self.tick()
        self.assertTrue(self.lines('state request failed'))


class Hints(KnobsCase, unittest.TestCase):

    def setUp(self):
        super(Hints, self).setUp()
        self.settle()               # layout (0, 0)

    def seen(self, *notes, **k):
        velocity = k.get('velocity', 127)
        for note in notes:
            self.knobs.port3_seen((0x90, note, velocity))
        return self.requests()

    def test_a_press_from_the_current_layout(self):
        self.assertEqual(self.seen(1, 16), 0)

    def test_a_press_from_another_asks_at_once(self):
        self.assertEqual(self.seen(101), 1)

    def test_several_after_a_switch_ask_once(self):
        self.assertEqual(self.seen(101, 102, 103, 104), 1)

    def test_releases(self):
        self.assertEqual(self.seen(101, velocity=0), 0)
        self.knobs.port3_seen((0x80, 101, 64))
        self.assertEqual(self.requests(), 0)

    def test_a_number_several_layouts_send(self):
        self.assertEqual(self.seen(17, 21), 0)

    def test_a_number_not_in_the_table(self):
        self.assertEqual(self.seen(0, 123, 127), 0)

    def test_port1_cc_is_a_source(self):
        self.turn(21)
        self.assertEqual(self.requests(), 1)
        self.turn(5)                # sent by (0, 0)
        self.assertEqual(self.requests(), 1)


class FirstHints(KnobsCase, unittest.TestCase):

    def test_no_hint_before_the_first_reading(self):
        self.rig.clear()
        self.knobs.port3_seen((0x90, 101, 127))
        self.turn(21)
        self.assertEqual(self.requests(), 0)


class HintTable(unittest.TestCase):

    def test_notes_match_the_pad_and_stepseq_maps(self):
        both = lambda p: [(p, 0), (p, 1)]
        wanted = {}

        def add(notes, layouts):
            for note in notes:
                wanted.setdefault(note, set()).update(layouts)

        add([n for row in M.CLIP_GRID_NOTES for n in row], [(0, 0)])
        add(M.MIXER_ON_NOTES + M.MIXER_SOLO_NOTES + M.MIXER_ARM_NOTES + M.MIXER_STOP_NOTES,
            [(0, 1)])
        add([n for row in M.STEPNOTEMAP for n in row], [(1, 0)])
        add(SEQ_S.STEP_PAD_NOTES, [(1, 0)])
        add(SEQ_S.BUTTON_NOTES, both(1))
        add((M.SEQ_PLAY_NOTE, M.SEQ_STOP_NOTE, M.SEQ_RECORD_NOTE, M.SEQ_LEFT_NOTE,
             M.SEQ_RIGHT_NOTE), both(1))
        add(M.KEYS_NOTES, [(2, 0)])
        add(M.SETTINGS_NOTES, [(2, 1)])
        add(M.CHORDS_NOTES, [(3, 0)])
        add(M.CHORDS_SETTINGS_NOTES, [(3, 1)])
        add((M.PLAY_NOTE, M.STOP_NOTE, M.RECORD_NOTE, M.LEFT_NOTE, M.RIGHT_NOTE),
            both(0) + both(2) + both(3))
        table = dict((number, set(layouts)) for (kind, number), layouts in LAYOUTS.SENDERS.items()
                     if kind == 'note')
        self.assertEqual(table, wanted)

    def test_ccs_match_the_encoder_map(self):
        per_preset = {
            0: M.ENCODER_CCS_P12_BANK1 + M.ENCODER_CCS_P1_BANK2,
            1: M.ENCODER_CCS_P12_BANK1 + M.ENCODER_CCS_P2_BANK2,
            2: M.ENCODER_CCS_P34_BANK1 + M.ENCODER_CCS_P34_BANK2,
            3: M.ENCODER_CCS_P34_BANK1 + M.ENCODER_CCS_P34_BANK2,
        }
        wanted = {}
        for preset, ccs in per_preset.items():
            for cc in ccs:
                wanted.setdefault(cc, set()).update([(preset, 0), (preset, 1)])
        table = dict((number, set(layouts)) for (kind, number), layouts in LAYOUTS.SENDERS.items()
                     if kind == 'cc')
        self.assertEqual(table, wanted)
        self.assertEqual(set(S.ENCODER_CCS), set(wanted))


class Telling(KnobsCase, unittest.TestCase):

    def refreshes(self):
        return [(c[0], c[1]) for c in self.calls_of('refresh_state')]

    def test_velocity(self):
        self.read(0, 0, velocity=1)
        self.read(0, 0, velocity=1)
        self.read(0, 0, velocity=3)
        self.assertEqual(self.calls_of('velocity_setting_changed'),
                         [(0, 'seq', 'velocity_setting_changed', 1, True),
                          (0, 'seq', 'velocity_setting_changed', 3, False)])

    def test_velocity_read_even_when_the_move_writes(self):
        self.read(2, 0, velocity=2)
        self.assertEqual(len(self.writes()), 1)
        self.assertEqual(self.calls_of('velocity_setting_changed'),
                         [(0, 'seq', 'velocity_setting_changed', 2, True)])

    def test_first_reading_paints(self):
        self.read(0, 0)
        self.tick(3)
        self.assertEqual(self.refreshes(), [(1, 'seq'), (2, 'pad')])

    def test_owner_last(self):
        self.settle()
        self.now = 0
        self.read(1, 0)             # preset 2 bank A: STEPSEQ's
        self.tick(3)
        self.assertEqual(self.refreshes(), [(1, 'pad'), (2, 'seq')])
        del self.calls[:]
        self.now = 0
        self.read(1, 1)             # anything else: PAD's
        self.tick(3)
        self.assertEqual(self.refreshes(), [(1, 'seq'), (2, 'pad')])

    def test_outside_preset_and_bank(self):
        self.settle()
        self.read(0, 0, other=0x55)
        self.read(0, 0, velocity=1, other=0x56)
        self.tick(3)
        self.assertEqual(self.calls, [])

    def test_repeated_identical_replies(self):
        self.settle()
        self.read(2, 0)
        self.tick(3)
        del self.calls[:]
        for _ in range(3):
            self.read(2, 0)
        self.tick(3)
        self.assertEqual(self.calls, [])

    def test_device_sysex_quiet(self):
        self.rig.clear()
        seen = []
        dump = (0xF0, 0x00, 0x32) + (0x10,) * 1170 + (0xF7,)
        with patched(framework.ControlSurface, 'receive_midi', lambda s, m: seen.append(m)):
            self.rig.sysex(WRITE_OK, [self.knobs])
            self.rig.sysex(dump, [self.knobs])
        self.assertEqual(seen, [])
        self.assertEqual(self.rig.log, [])
        self.assertEqual(self.calls, [])


class NoSequencer(KnobsCase, unittest.TestCase):

    siblings = ('pad',)

    def test_pad_still_repaints(self):
        self.settle()
        self.read(1, 0)
        self.tick(3)
        self.assertEqual([(c[0], c[1]) for c in self.calls_of('refresh_state')], [(4, 'pad')])
        self.assertEqual(self.calls_of('preset_changed'), [(4, 'pad', 'preset_changed', 1)])
        self.assertEqual(self.lines('failed'), [])


class LateSiblings(KnobsCase, unittest.TestCase):
    """A sibling that loads after a reading gets that reading on the next
    reply, even though the reading hasn't changed: preset entry, VELOCITY
    (quiet), a repaint of both. Never the intro."""

    siblings = ()

    def arrive(self, name):
        script = Sibling(self, name)
        package = 'MVave_SMC_PAD' if name == 'pad' else 'MVave_SMC_STEPSEQ'
        cls = getattr(sys.modules[package + '.surface'], package)
        cls._active_instances[:] = [script]
        self.rig.surfaces.append(script)
        return script

    def again(self, preset, bank, velocity=1):
        """The same reading once more, from tick 0, scheduled calls run."""
        self.now = 0
        self.read(preset, bank, velocity)
        self.tick(3)

    def test_stepseq(self):
        self.pad = self.arrive('pad')
        self.settle()
        self.read(1, 0, velocity=2)         # preset 2 bank A, STEPSEQ's layout
        self.tick(3)
        del self.calls[:]
        self.seq = self.arrive('seq')
        self.again(1, 0, velocity=2)
        self.assertEqual(self.calls_of('preset2_shown'), [(0, 'seq', 'preset2_shown', True)])
        self.assertEqual(self.calls_of('velocity_setting_changed'),
                         [(0, 'seq', 'velocity_setting_changed', 2, True)])
        self.assertEqual([(c[0], c[1]) for c in self.calls_of('refresh_state')],
                         [(1, 'pad'), (2, 'seq')])
        self.assertEqual(self.calls_of('preset_changed'), [])
        self.assertEqual(self.calls_of('play_intro'), [])

    def test_pad(self):
        self.seq = self.arrive('seq')
        self.settle()
        self.pad = self.arrive('pad')
        self.again(0, 0)
        self.assertEqual(self.calls_of('preset_changed'), [(1, 'pad', 'preset_changed', 0)])
        self.assertEqual(self.calls_of('play_intro'), [])
        self.assertEqual(self.calls_of('preset2_shown'), [])
        self.assertEqual(self.calls_of('velocity_setting_changed'), [])
        self.assertEqual([(c[0], c[1]) for c in self.calls_of('refresh_state')],
                         [(1, 'seq'), (2, 'pad')])

    def test_once_per_instance(self):
        self.settle()
        self.pad = self.arrive('pad')
        self.again(0, 0)
        del self.calls[:]
        self.again(0, 0)
        self.assertEqual(self.calls, [])
        self.pad = self.arrive('pad')       # reloaded: a new instance
        self.again(0, 0)
        self.assertEqual(self.calls_of('preset_changed'), [(1, 'pad', 'preset_changed', 0)])

    def test_before_the_first_reading(self):
        self.pad = self.arrive('pad')
        self.seq = self.arrive('seq')
        self.read(0, 0, velocity=1)
        self.tick(3)
        self.assertEqual(len(self.calls_of('preset_changed')), 1)
        self.assertEqual(len(self.calls_of('play_intro')), 1)
        self.assertEqual(len(self.calls_of('velocity_setting_changed')), 1)
        self.assertEqual(len(self.calls_of('refresh_state')), 2)

    def test_none_loaded(self):
        self.settle()
        self.again(0, 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.lines('failed'), [])


# ------------------------------------------------------------------ startup move, intro

class StartupWrites(unittest.TestCase):

    def test_writes_match_the_captures(self):
        for (offset, value), message in CAPTURED_WRITES.items():
            self.assertEqual(SYSEX.state_write(offset, value), message)

    def test_presets_3_and_4_by_the_rule(self):
        for value in (2, 3):
            self.assertEqual(SYSEX.state_write(PRESET, value), write_message(PRESET, value))

    def test_default_target(self):
        self.assertEqual((S.STARTUP_PRESET, S.STARTUP_BANK), (0, 0))
        self.assertEqual(S.STARTUP_WRITE_LIMIT, 4)


class StartupMove(KnobsCase, unittest.TestCase):

    def intro(self):
        return self.calls_of('play_intro')

    def test_already_there(self):
        self.read(0, 0)
        self.assertEqual(self.writes(), [])

    def test_other_preset(self):
        expected = []
        for preset, bank, write in ((2, 1, (PRESET, 0)), (2, 1, (PRESET, 0)),
                                    (0, 1, (BANK, 0)), (0, 0, None)):
            self.read(preset, bank)
            if write is not None:
                expected.append(CAPTURED_WRITES[write])
            self.assertEqual(self.writes(), expected)

    def test_bank_b(self):
        self.read(0, 1)
        self.assertEqual(self.writes(), [CAPTURED_WRITES[(BANK, 0)]])

    def test_later_switches_left_alone(self):
        self.settle()
        self.read(3, 1)
        self.read(2, 0)
        self.assertEqual(self.writes(), [])

    def test_ignored_writes(self):
        for _ in range(7):
            self.read(2, 0)
        self.assertEqual(self.writes(), [CAPTURED_WRITES[(PRESET, 0)]] * 4)
        self.assertEqual(len(self.lines('did not take the startup move')), 1)

    def test_intro_on_preset_1_a(self):
        self.read(0, 0)
        self.assertEqual(self.intro(), [])
        self.tick()
        self.assertEqual(self.intro(), [(1, 'pad', 'play_intro', True)])

    def test_only_the_first_reading_counts(self):
        self.settle()
        self.read(1, 0)
        self.read(0, 0)
        self.tick(3)
        self.assertEqual(self.intro(), [])

    def test_no_trigger_until_the_move_has_landed(self):
        self.read(2, 0)
        self.tick(3)
        self.assertEqual(self.intro(), [])
        self.assertEqual(self.calls_of('preset_changed'), [])
        self.read(0, 0)
        self.tick()
        self.assertEqual(self.intro(), [(4, 'pad', 'play_intro', True)])


class LeaveAlone(KnobsCase, unittest.TestCase):

    startup = (None, None)

    def test_no_write(self):
        self.read(2, 1)
        self.read(3, 0)
        self.assertEqual(self.writes(), [])

    def test_any_other_layout_skips_the_intro(self):
        self.read(2, 1)
        self.tick()
        # False arrives as an argument, not dropped.
        self.assertEqual(self.calls_of('play_intro'), [(1, 'pad', 'play_intro', False)])

    def test_preset_0_arrives_as_an_argument(self):
        self.read(0, 1)
        self.tick()
        self.assertEqual(self.calls_of('preset_changed'), [(1, 'pad', 'preset_changed', 0)])


# ------------------------------------------------------------------ pass-through

class PassThrough(KnobsCase, unittest.TestCase):

    siblings = ()

    def test_drum_pads(self):
        for channel in (9, 0):
            for note in range(36, 52):
                self.assertEqual(self.route('note', channel, note), ('track', TRACK_CHANNEL, note))
        self.rig.send(0x99, 40, 33)
        self.assertIn(('track note', TRACK_CHANNEL, 40, 33), self.rig.events)

    def test_preset_3_knobs_are_the_scripts(self):
        for cc in range(21, 37):
            self.assertEqual(self.route('cc', 0, cc), ('script',))

    def test_repeats_wait_for_targets(self):
        for note in list(range(85, 101)) + list(range(65, 81)):
            self.assertEqual(self.route('note', REPEAT_CHANNEL, note), ('nowhere',), note)

    def check_retarget(self, entry, first):
        targets = [48 + n for n in range(16)]
        targets[3] = None
        self.rig.midi_map(self.knobs)
        entry(targets)
        self.assertTrue(self.rig.map_dirty)
        for index in range(16):
            route = self.route('note', REPEAT_CHANNEL, first + index)
            if targets[index] is None:
                self.assertEqual(route, ('nowhere',))
            else:
                self.assertEqual(route, ('track', TRACK_CHANNEL, targets[index]))
        targets[0] = None
        entry(targets)
        self.assertEqual(self.route('note', REPEAT_CHANNEL, first), ('nowhere',))
        entry(None)
        self.assertEqual(self.route('note', REPEAT_CHANNEL, first + 1), ('nowhere',))

    def test_retarget_keys(self):
        self.check_retarget(self.knobs.keys_changed, 85)
        self.assertEqual(self.route('note', REPEAT_CHANNEL, 65), ('nowhere',))

    def test_retarget_chords(self):
        self.check_retarget(self.knobs.chords_changed, 65)
        self.assertEqual(self.route('note', REPEAT_CHANNEL, 85), ('nowhere',))

    def test_tables_agree(self):
        self.assertEqual(S.DRUM_NOTES, M.DRUM_NOTES)
        self.assertEqual(S.DRUM_NOTES, tuple(range(PRESETS.DRUM_BOTTOM_LEFT,
                                                   PRESETS.DRUM_BOTTOM_LEFT + 16)))
        self.assertEqual(S.DRUM_CHANNELS, M.DRUM_CHANNELS)
        self.assertEqual(S.KEYS_REPEAT_NOTES, M.KEYS_NOTES)
        self.assertEqual(S.KEYS_REPEAT_NOTES,
                         tuple(range(PRESETS.KEYS_PAD1, PRESETS.KEYS_PAD1 + 16)))
        self.assertEqual(S.CHORDS_REPEAT_NOTES, M.CHORDS_NOTES)
        self.assertEqual(S.CHORDS_REPEAT_NOTES, PRESETS.CHORDS_NOTES)
        self.assertEqual(S.PASS_CHANNEL, M.KEYS_CHANNEL)


# ------------------------------------------------------------------ the three scripts together

class Together(unittest.TestCase, Clock):
    """The real PAD, STEPSEQ and KNOBS on one rig, loaded in that order."""

    def setUp(self):
        self.rig = Rig()
        self.song = self.rig.song
        self.now = 0
        self.calls = []
        self.pad = self.rig.load('MVave_SMC_PAD')
        self.seq = self.rig.load('MVave_SMC_STEPSEQ')
        self.knobs = self.rig.load('MVave_SMC_KNOBS')
        self.addCleanup(self.rig.close)

    def spy(self, script, name):
        """Record calls to script.name, still running it."""
        seen = []
        original = getattr(script, name)

        def spied(*a):
            seen.append((self.now,) + a)
            return original(*a)
        context = patched(script, name, spied)
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return seen

    def repeat_routes(self, first):
        return [self.route('note', REPEAT_CHANNEL, first + n) for n in range(16)]

    def expected_routes(self, targets):
        return [('nowhere',) if t is None else ('track', TRACK_CHANNEL, t) for t in targets]

    # 2.4
    def test_pad_is_told_which_preset_is_up(self):
        seen = self.spy(self.pad, 'preset_changed')
        self.read(0, 0)
        for preset in (1, 2, 3, 0):
            self.tick(3)
            before = len(seen)
            self.read(preset, 0)
            self.assertEqual(len(seen), before)         # not called directly
            self.tick()
            self.assertEqual(seen[before:], [(self.now, preset)])
        self.assertEqual([s[1] for s in seen], [0, 1, 2, 3, 0])

    # 2.4
    def test_chord_repeats_follow_the_chord_pads(self):
        self.read(0, 0)
        self.read(3, 0)
        self.tick(3)
        before = self.pad.chords_mode.targets()
        self.assertEqual(self.repeat_routes(65), self.expected_routes(before))
        self.song.root_note = 5
        self.tick(2)
        after = self.pad.chords_mode.targets()
        self.assertNotEqual(after, before)
        self.assertEqual(self.repeat_routes(65), self.expected_routes(after))

    # 4.4
    def test_key_change_on_the_controller(self):
        before = self.pad.keys_mode.targets()
        self.assertEqual(self.repeat_routes(85), self.expected_routes(before))
        self.rig.tap(M.SETTINGS_NOTES[7])       # root pad G
        self.tick(2)
        after = self.pad.keys_mode.targets()
        self.assertNotEqual(after, before)
        self.assertEqual(self.repeat_routes(85), self.expected_routes(after))

    # 3.4
    def test_only_preset_2_counts(self):
        seen = self.spy(self.seq, 'preset2_shown')
        for preset, bank in ((0, 0), (1, 0), (2, 0), (3, 0), (1, 1), (0, 1)):
            self.read(preset, bank)
            self.tick(3)
        self.assertEqual([s[1] for s in seen], [False, True, False, False, True, False])

    # 4.2
    def test_finds_the_sequencer(self):
        self.assertIs(SIB.instance(SIB.STEPSEQ), self.seq)
        self.assertIs(SIB.instance(SIB.PAD), self.pad)

    # 4.2
    def test_hints_from_pad_and_stepseq(self):
        self.read(0, 0)
        self.tick(3)
        self.rig.clear()
        self.rig.press(SEQ_S.STEP_PAD_NOTES[0])     # STEPSEQ's pad, from (0, 0)
        self.assertEqual(self.requests(), 1)
        self.read(1, 0)
        self.tick()
        self.rig.clear()
        self.rig.press(M.CLIP_GRID_NOTES[0][0])         # PAD's clip pad, from (1, 0)
        self.assertEqual(self.requests(), 1)


if __name__ == '__main__':
    unittest.main()
