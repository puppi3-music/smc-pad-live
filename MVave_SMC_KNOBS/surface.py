# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The KNOBS Control Surface (port 1 in and out). It owns the eight encoders,
# reads the controller's state (preset, PAD BANK, VELOCITY) and tells the PAD
# and STEPSEQ scripts about it, and passes port 1's plain MIDI to the armed
# track.
#
# Entry points for the other two scripts:
#   MVave_SMC_KNOBS._active_instances   live instances, first one is used
#   keys_changed(targets)               preset-3 key pad notes, PAD1 first
#   chords_changed(targets)             preset-4 chord roots, PAD1 first
#   port3_seen(midi_bytes)              every port-3 message, before its owner handles it
import Live
from _Framework.ControlSurface import ControlSurface
from _Framework.DeviceComponent import DeviceComponent

from . import settings as S
from . import siblings
from .device_slots import SlotMap, load_bank_table, component_device, pick_device, alive
from .encoders import decode, apply_click, moved_offset
from .fault_log import FaultLog
from .layouts import is_switch_hint
from .passthrough import PassThrough
from .state_watch import PollClock, StartupMove, Readings
from .sysex import (STATE_REQUEST, PRESET_OFFSET, BANK_OFFSET, state_write, read_state,
                    is_device_sysex)

SCRIPT_NAME = 'MVave_SMC_KNOBS'
# Raise by one in every change to this script, so the 'loaded' line in a
# user's Log.txt says which version they have installed.
SCRIPT_REVISION = 2
NOTE_ON, CC = 0x90, 0xB0
SYSEX_START = 0xF0
ENCODER_CC_SET = frozenset(S.ENCODER_CCS)
NO_DEVICE = 'no device to play: click a track to bind one'


def _object_key(obj):
    """A log-once key for a Live object: the object itself (two devices can
    share a name), or its id if it can't be hashed."""
    try:
        hash(obj)
        return obj
    except Exception:
        return id(obj)


def _span(numbers):
    return '%d-%d' % (min(numbers), max(numbers))


class MVave_SMC_KNOBS(ControlSurface):

    _active_instances = []

    def __init__(self, c_instance):
        # The framework's constructor can already call the track-change
        # handler, so everything it touches exists first.
        self._log = FaultLog(SCRIPT_NAME)
        self._ready = False
        self._device_component = None
        self._track_device = None
        self._passthrough = None
        self._firsts = set()
        table, key = load_bank_table()
        self._slots = SlotMap(table, key, S.SLOT_BANKS, S.SLOTS_PER_BANK)
        self._clock = PollClock(S.POLL_EVERY_TICKS, S.FAST_POLL_TICKS)
        self._move = StartupMove(S.STARTUP_PRESET, S.STARTUP_BANK, S.STARTUP_WRITE_LIMIT)
        self._readings = Readings()
        self._fed = {}              # sibling -> the instance last given a reading
        super(MVave_SMC_KNOBS, self).__init__(c_instance)
        self._log.attach(self.log_message)

        with self.component_guard():
            self._safely('build device component', self._build_device_component)
            self._safely('build pass-through', self._build_passthrough)

        MVave_SMC_KNOBS._active_instances.append(self)
        self._ready = True
        self._pull_targets()
        self._follow_track()
        if self._slots.using_table:
            banks = "Live's bank table (%d devices)" % self._slots.table_size()
        else:
            banks = 'parameter order only (no Live bank table)'
        self.log_message('%s: loaded (rev %d, nav CC %d/%d, macro CC %s, slot CC %s, slots by %s)' % (
            SCRIPT_NAME, SCRIPT_REVISION, S.NAV_TRACK_CC, S.NAV_SCENE_CC, _span(S.MACRO_CCS), _span(S.SLOT_CCS),
            banks))

    def _build_device_component(self):
        # Registered so Live draws the blue hand where the knobs write. It is
        # never given parameter controls: those take one bank of eight, and
        # some framework versions assert on the count.
        component = DeviceComponent()
        component.name = 'Knobs_Device'
        self.set_device_component(component)
        self._device_component = component

    def _build_passthrough(self):
        self._passthrough = PassThrough(
            self.request_rebuild_midi_map, S.PASS_CHANNEL, S.DRUM_NOTES, S.DRUM_CHANNELS,
            S.REPEAT_CHANNEL, S.KEYS_REPEAT_NOTES, S.CHORDS_REPEAT_NOTES)

    # ---------------------------------------------------------------- logging

    def _log_exception(self, label):
        try:
            self._log.exception(label)
        except Exception:
            pass

    def _log_once(self, text, key=None):
        try:
            self._log.once(text, key)
        except Exception:
            pass

    def _first(self, kind, text):
        """One line per session per kind: proves a path works without
        flooding the log (a knob turn is hundreds of messages)."""
        if kind in self._firsts:
            return
        self._firsts.add(kind)
        try:
            self.log_message('%s: %s' % (SCRIPT_NAME, text))
        except Exception:
            pass

    def _safely(self, label, fn, *a):
        try:
            return fn(*a)
        except Exception:
            self._log_exception(label)
            return None

    # ---------------------------------------------------------------- MIDI in

    def build_midi_map(self, midi_map_handle):
        super(MVave_SMC_KNOBS, self).build_midi_map(midi_map_handle)
        # Live forwards only the CCs a script asks for.
        handle = self._c_instance.handle()
        for cc in S.ENCODER_CCS:
            try:
                Live.MidiMap.forward_midi_cc(handle, midi_map_handle, S.ENCODER_CHANNEL, cc)
            except Exception:
                self._log_exception('forward CC %d' % cc)

    def receive_midi(self, midi_bytes):
        # An uncaught exception here would silently disable every encoder
        # until Live restarts.
        try:
            if self._handle(midi_bytes):
                return
        except Exception:
            self._log_exception('MIDI handler')
            return
        try:
            super(MVave_SMC_KNOBS, self).receive_midi(midi_bytes)
        except Exception:
            self._log_exception('MIDI handler: framework')

    def _handle(self, midi_bytes):
        """True if the message is this script's (consumed)."""
        if not midi_bytes:
            return False
        if midi_bytes[0] == SYSEX_START:
            if not is_device_sysex(midi_bytes):
                return False
            # A state reply is read; a preset dump or write OK is the device
            # talking, dropped quietly (the framework would log each one).
            state = read_state(midi_bytes)
            if state is not None:
                self._on_state(*state)
            return True
        if (len(midi_bytes) == 3 and midi_bytes[0] == (CC | S.ENCODER_CHANNEL)
                and midi_bytes[1] in ENCODER_CC_SET):
            self._layout_hint('cc', midi_bytes[1])
            self._encoder(midi_bytes[1], midi_bytes[2])
            return True
        return False

    def port3_seen(self, midi_bytes):
        """PAD and STEPSEQ hand over every port-3 message as a layout hint
        (layouts.py)."""
        try:
            if (len(midi_bytes) == 3 and (midi_bytes[0] & 0xF0) == NOTE_ON
                    and midi_bytes[2] > 0):
                self._layout_hint('note', midi_bytes[1])
        except Exception:
            self._log_exception('port-3 hint')

    # ---------------------------------------------------------------- encoders

    def _encoder(self, cc, value):
        steps = decode(value, S.ENCODER_SCHEME)
        if cc in (S.NAV_TRACK_CC, S.NAV_SCENE_CC):
            self._first('nav', 'first nav CC %d value %d' % (cc, value))
            if steps:
                self._move_box(cc == S.NAV_TRACK_CC, steps)
        elif cc in S.MACRO_CCS:
            macro = S.MACRO_CCS[cc]
            self._first('macro', 'first macro CC %d value %d -> macro %d' % (cc, value, macro))
            if steps:
                self._turn_macro(macro, steps)
        elif cc in S.SLOT_CCS:
            slot = cc - S.FIRST_SLOT_CC
            self._first('slot', 'first slot CC %d value %d -> slot %d' % (cc, value, slot + 1))
            if steps:
                self._turn_slot(slot, steps)

    def _target_device(self):
        """The device the knobs write to, asked for at the moment of the
        click: the component follows device clicks within a track, and a
        cached device can go stale or be deleted."""
        found, device = component_device(self._device_component)
        if not found:
            self._log_once('the device component cannot report its device; '
                           'the knobs follow track changes only and can go stale')
            device = self._track_device
        return device if alive(device) else None

    def _turn_macro(self, macro, steps):
        device = self._target_device()
        if device is None:
            self._log_once(NO_DEVICE)
            return
        parameters = device.parameters
        if macro >= len(parameters):
            self._log_once('%s has no macro %d' % (device.name, macro),
                           key=('macro', _object_key(device), macro))
            return
        apply_click(parameters[macro], steps, S.STEPS_PER_SWEEP)

    def _turn_slot(self, slot, steps):
        device = self._target_device()
        if device is None:
            self._log_once(NO_DEVICE)
            return
        index = self._slots.slots(device)[slot]
        if index is None:
            kind = device.class_name
            self._log_once('slot %d is empty on %s' % (slot + 1, kind), key=('slot', kind, slot))
            return
        apply_click(device.parameters[index], steps, S.STEPS_PER_SWEEP)

    def _move_box(self, across_tracks, steps):
        """Move the PAD script's session box. Looked up on
        every click: PAD may load after this script, or not at all."""
        pad, reason = siblings.find(siblings.PAD)
        if pad is None:
            if reason == siblings.IMPORT_FAILED:
                self._log_once('cannot import the PAD script; the session box knobs do nothing')
            else:
                self._log_once('no running PAD script found (pick it as a Control Surface in '
                               "Live's MIDI settings); the session box knobs are idle")
            return
        box = getattr(pad, 'session_box', None)
        if box is None:
            self._log_once('the PAD script has no session box')
            return
        try:
            track, scene = box.track_offset(), box.scene_offset()
            width, height = box.width(), box.height()
        except Exception:
            self._log_once("cannot read the session box's offsets or size")
            return
        if across_tracks:
            new_track = moved_offset(track, steps, len(self._box_tracks(box)), width)
            new_scene = scene
        else:
            new_track = track
            new_scene = moved_offset(scene, steps, len(self.song().scenes), height)
        if (new_track, new_scene) != (track, scene):
            box.set_offsets(new_track, new_scene)

    def _box_tracks(self, box):
        # The box's own track list (visible tracks and returns), so the knob
        # reaches every track the box can show.
        tracks_to_use = getattr(box, 'tracks_to_use', None)
        if callable(tracks_to_use):
            return tuple(tracks_to_use())
        song = self.song()
        return tuple(song.visible_tracks) + tuple(song.return_tracks)

    # ---------------------------------------------------------------- controller state

    def update_display(self):
        try:
            super(MVave_SMC_KNOBS, self).update_display()
        except Exception:
            self._log_exception('display tick: framework')
        try:
            if self._ready and self._clock.tick(urgent=not self._move.done):
                self._ask()
        except Exception:
            self._log_exception('state request')

    def _ask(self):
        try:
            self._send_midi(STATE_REQUEST)
        except Exception:
            self._log_exception('state request')

    def _layout_hint(self, kind, number):
        if is_switch_hint(kind, number, self._readings.layout) and self._clock.hint():
            self._ask()

    def _on_state(self, preset, bank, velocity):
        self._safely('late sibling', self._feed_newcomers)
        wrote = False
        if not self._move.done:
            wrote = self._startup_step(preset, bank)
        if not wrote:
            self._safely('preset/bank change', self._layout_read, (preset, bank))
        self._safely('VELOCITY change', self._velocity_read, velocity)

    def _startup_step(self, preset, bank):
        """One step of the startup move. True if a write went out."""
        write = self._move.on_reply(preset, bank)
        if write is None:
            if self._move.gave_up:
                self._log_once('the controller did not take the startup move after %d writes; '
                               'leaving it where it is' % S.STARTUP_WRITE_LIMIT)
            return False
        what, value = write
        offset = PRESET_OFFSET if what == 'preset' else BANK_OFFSET
        try:
            self._send_midi(state_write(offset, value))
        except Exception:
            self._log_exception('startup write')
        return True

    def _layout_read(self, layout):
        changed, first = self._readings.new_layout(layout)
        if not changed:
            return
        if not first:
            self._clock.start_fast()
        self._tell_layout(layout, first, (siblings.PAD, siblings.STEPSEQ))

    def _tell_layout(self, layout, intro, told):
        """Tell the siblings in `told` which preset is up, then repaint both."""
        preset = layout[0]
        pad = siblings.instance(siblings.PAD)
        seq = siblings.instance(siblings.STEPSEQ)
        if intro and pad is not None:
            self._safely('intro trigger', siblings.schedule, pad, S.CALL_DELAY_TICKS,
                         'play_intro', layout == S.INTRO_LAYOUT)
        shown = siblings.entry(seq, 'preset2_shown') if siblings.STEPSEQ in told else None
        if shown is not None:
            self._safely('tell STEPSEQ the preset', shown, preset == S.SEQUENCER_PRESET)
        if pad is not None and siblings.PAD in told:
            self._safely('tell PAD the preset', siblings.schedule, pad, S.CALL_DELAY_TICKS,
                         'preset_changed', preset)
        # The new layout's owner repaints last, so its LEDs win if the
        # other's land too; a tick apart so they don't reach the device as
        # one burst.
        order = (pad, seq) if layout == S.SEQUENCER_LAYOUT else (seq, pad)
        order = [script for script in order if script is not None]
        for delay, script in zip(S.REPAINT_DELAYS, order):
            self._safely('schedule repaint', siblings.schedule, script, delay, 'refresh_state')

    def _velocity_read(self, velocity):
        changed, first = self._readings.new_velocity(velocity)
        if not changed:
            return
        # The first reading after load is passed quietly: STEPSEQ uses it
        # but says nothing in the status bar.
        tell = siblings.entry(siblings.instance(siblings.STEPSEQ), 'velocity_setting_changed')
        if tell is not None:
            tell(velocity, first)

    def _feed_newcomers(self):
        """A sibling that loaded after the last reading never heard it, and
        an unchanged reading tells no one. So on each reply, before it is
        read, give any sibling not seen before the last reading: its preset
        entry, VELOCITY (quiet), and a repaint of both. No intro: PAD's own
        fallback starts it. A sibling seen before the first reading is only
        noted; that reading reaches it the usual way."""
        late = []
        for which in (siblings.PAD, siblings.STEPSEQ):
            script = siblings.instance(which)
            if script is not None and self._fed.get(which) is not script:
                self._fed[which] = script
                late.append(which)
        if not late or self._readings.layout is None:
            return
        self._tell_layout(self._readings.layout, False, late)
        if siblings.STEPSEQ in late and self._readings.velocity is not None:
            tell = siblings.entry(siblings.instance(siblings.STEPSEQ),
                                  'velocity_setting_changed')
            if tell is not None:
                self._safely('tell STEPSEQ the VELOCITY', tell, self._readings.velocity, True)

    # ---------------------------------------------------------------- note repeat targets

    def keys_changed(self, targets):
        self._retarget('keys', targets)

    def chords_changed(self, targets):
        self._retarget('chords', targets)

    def _retarget(self, which, targets):
        try:
            if self._passthrough is not None:
                self._passthrough.retarget(which, targets)
        except Exception:
            self._log_exception('retarget %s repeats' % which)

    def _pull_targets(self):
        """PAD may already be loaded: take its key and chord targets now. If
        it loads later, it pushes them itself."""
        pad = siblings.instance(siblings.PAD)
        if pad is None:
            return
        for attribute, which in (('keys_mode', 'keys'), ('chords_mode', 'chords')):
            try:
                mode = getattr(pad, attribute, None)
                if mode is not None:
                    self._retarget(which, mode.targets())
            except Exception:
                self._log_exception('target pull')

    # ---------------------------------------------------------------- selection

    def _on_selected_track_changed(self):
        # The framework's own handler is guarded on its own so a failure
        # there can't stop the knobs following the track.
        try:
            super(MVave_SMC_KNOBS, self)._on_selected_track_changed()
        except Exception:
            self._log_exception('track change: framework')
        self._follow_track()

    def _follow_track(self):
        try:
            song = self.song()
            track = song.view.selected_track
            device = pick_device(track) if alive(track) else None
            if device is not None:
                song.view.select_device(device)
            if self._device_component is not None:
                self._device_component.set_device(device)
            self._track_device = device
            if self._ready:
                self._first('device', 'first bound device: %s' % (
                    device.name if device is not None else 'None'))
        except Exception:
            self._log_exception('track change')

    # ---------------------------------------------------------------- teardown

    def disconnect(self):
        try:
            MVave_SMC_KNOBS._active_instances.remove(self)
        except ValueError:
            pass
        if self._passthrough is not None:
            try:
                self._passthrough.disconnect()
            except Exception:
                pass
            self._passthrough = None
        self._fed.clear()
        try:
            super(MVave_SMC_KNOBS, self).disconnect()
        except Exception:
            self._log_exception('disconnect')
