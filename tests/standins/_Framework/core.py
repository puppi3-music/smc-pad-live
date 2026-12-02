# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Stand-in for the parts of Ableton's _Framework the scripts use, for the test
# suite only. Written from the framework's public behaviour, kept as small as
# the test cases need:
#   - controls and components made inside a surface's component_guard belong
#     to that surface (controls get its MIDI map and send path, components its
#     song);
#   - a control sends a value only when it differs from the last one sent,
#     unless forced; refresh_state clears that cache and updates every
#     component;
#   - schedule_message(ticks, fn, parameter) runs fn(parameter) after that
#     many update_display ticks, or fn() when parameter is falsy (Live drops
#     None, False, 0 and '' alike).
# Module names under _Framework/ re-export from here.
from contextlib import contextmanager

import Live

MIDI_NOTE_TYPE = 0
MIDI_CC_TYPE = 1
MIDI_PB_TYPE = 2

_guard_stack = []        # surfaces inside component_guard, innermost last


def _owner():
    return _guard_stack[-1] if _guard_stack else None


class Hooks(object):
    """Switches tests flip to make the framework misbehave the way Live's can."""
    refresh_in_init = False        # the base constructor calls refresh_state
    selected_track_raises = False  # the base selected-track handler raises


# ---------------------------------------------------------------- controls

class InputControlElement(object):

    def __init__(self, msg_type, channel, identifier, *a, **k):
        self._msg_type = msg_type
        self._original_channel = channel
        self._original_identifier = identifier
        self._msg_channel = channel
        self._msg_identifier = identifier
        self._value_listeners = []
        self._last_sent = None
        self.name = ''
        self.suppress_script_forwarding = False
        self._surface = _owner()
        if self._surface is not None:
            self._surface._register_control(self)

    def message_type(self):
        return self._msg_type

    def message_channel(self):
        return self._msg_channel

    def message_identifier(self):
        return self._msg_identifier

    def original_identifier(self):
        return self._original_identifier

    def set_identifier(self, identifier):
        self._msg_identifier = identifier

    def set_channel(self, channel):
        self._msg_channel = channel

    def use_default_message(self):
        self._msg_identifier = self._original_identifier
        self._msg_channel = self._original_channel

    def add_value_listener(self, fn, identify_sender=False):
        if fn in self._value_listeners:
            raise AssertionError('value listener added twice')
        self._value_listeners.append(fn)

    def remove_value_listener(self, fn):
        if fn not in self._value_listeners:
            raise AssertionError('value listener not connected')
        self._value_listeners.remove(fn)

    def value_has_listener(self, fn):
        return fn in self._value_listeners

    def receive_value(self, value):
        for fn in list(self._value_listeners):
            fn(value)

    def send_value(self, value, force=False):
        if force or value != self._last_sent:
            self._last_sent = value
            self._do_send_value(value)

    def _do_send_value(self, value):
        status = 0x90 if self._msg_type == MIDI_NOTE_TYPE else 0xB0
        self.send_midi((status | self._original_channel, self._original_identifier, value))

    def send_midi(self, message):
        if self._surface is not None:
            return self._surface._send_midi(message)
        return False

    def clear_send_cache(self):
        self._last_sent = None

    def install_connections(self, handle):
        kind = 'note' if self._msg_type == MIDI_NOTE_TYPE else 'cc'
        key = (kind, self._original_channel, self._original_identifier)
        if (self._msg_channel, self._msg_identifier) != key[1:]:
            handle.translations[key] = (self._msg_channel, self._msg_identifier)
        elif not self.suppress_script_forwarding:
            handle.forwarded.add(key)


class ButtonElement(InputControlElement):

    def __init__(self, is_momentary, msg_type, channel, identifier, *a, **k):
        super(ButtonElement, self).__init__(msg_type, channel, identifier, *a, **k)
        self._is_momentary = bool(is_momentary)
        self._pressed = False

    def is_momentary(self):
        return self._is_momentary

    def is_pressed(self):
        return self._pressed

    def receive_value(self, value):
        self._pressed = bool(value)
        super(ButtonElement, self).receive_value(value)

    def turn_on(self):
        self.send_value(127)

    def turn_off(self):
        self.send_value(0)

    def set_light(self, value):
        if value is True:
            self.turn_on()
        elif value is False or value is None:
            self.turn_off()
        else:
            self.send_value(value)


# -------------------------------------------------------------- components

class ControlSurfaceComponent(object):

    def __init__(self, *a, **k):
        self.name = ''
        self._enabled = True
        self._surface = _owner() or (ControlSurface.instances[-1] if ControlSurface.instances
                                     else None)
        if self._surface is not None:
            self._surface._register_component(self)

    def song(self):
        return self._surface.song()

    def application(self):
        return Live.Application.get_application()

    def is_enabled(self):
        return self._enabled

    def set_enabled(self, enabled):
        self._enabled = bool(enabled)
        self.update()

    def update(self):
        pass

    def disconnect(self):
        pass


class _Subject(object):
    """Listens to props on one Live object at a time."""

    def __init__(self, fn, props):
        self._fn = fn
        self._props = props
        self._subject = None

    def set(self, subject):
        if self._subject is not None:
            for prop in self._props:
                try:
                    getattr(self._subject, 'remove_%s_listener' % prop)(self._fn)
                except Exception:
                    pass
        self._subject = subject
        if subject is not None:
            for prop in self._props:
                add = getattr(subject, 'add_%s_listener' % prop, None)
                if add is not None:
                    add(self._fn)


class _ButtonSlot(object):
    """A button connected to a component's value handler."""

    def __init__(self, fn):
        self._fn = fn
        self.button = None

    def set(self, button):
        if self.button is not None:
            self.button.remove_value_listener(self._fn)
        self.button = button
        if button is not None:
            button.add_value_listener(self._fn)


class ClipSlotComponent(ControlSurfaceComponent):

    def __init__(self, *a, **k):
        super(ClipSlotComponent, self).__init__(*a, **k)
        self._clip_slot = None
        self._launch = _ButtonSlot(self._launch_button_value)
        self._slot_subject = _Subject(self._on_slot_changed, ('has_clip', 'playing_status'))
        self._clip_subject = _Subject(self.update, ('playing_status',))
        self._started_value = 127
        self._stopped_value = 0
        self._recording_value = 127
        self._triggered_to_play_value = 127
        self._triggered_to_record_value = 127

    def set_clip_slot(self, slot):
        self._clip_slot = slot
        self._slot_subject.set(slot)
        self._clip_subject.set(slot.clip if slot is not None else None)
        self.update()

    def clip_slot(self):
        return self._clip_slot

    def _on_slot_changed(self):
        slot = self._clip_slot
        self._clip_subject.set(slot.clip if slot is not None else None)
        self.update()

    def set_launch_button(self, button):
        self._launch.set(button)
        self.update()

    def set_started_value(self, value):
        self._started_value = value

    def set_stopped_value(self, value):
        self._stopped_value = value

    def set_recording_value(self, value):
        self._recording_value = value

    def set_triggered_to_play_value(self, value):
        self._triggered_to_play_value = value

    def set_triggered_to_record_value(self, value):
        self._triggered_to_record_value = value

    def has_clip(self):
        return self._clip_slot is not None and self._clip_slot.has_clip

    def _launch_button_value(self, value):
        if self.is_enabled():
            self._do_launch_clip(value)

    def _do_launch_clip(self, value):
        button = self._launch.button
        target = self._clip_slot.clip if self.has_clip() else self._clip_slot
        if button is None or button.is_momentary():
            target.set_fire_button_state(value != 0)
        elif value:
            target.fire()
        if value and self.has_clip() and self.song().select_on_launch:
            self.song().view.highlighted_clip_slot = self._clip_slot

    def _feedback_value(self):
        slot = self._clip_slot
        if slot is None:
            return None
        thing = slot.clip if self.has_clip() else slot
        if thing.is_triggered:
            if thing.will_record_on_start:
                return self._triggered_to_record_value
            return self._triggered_to_play_value
        if thing.is_playing:
            return self._recording_value if thing.is_recording else self._started_value
        if self.has_clip():
            return self._stopped_value
        return None

    def update(self):
        button = self._launch.button
        if button is None or not self.is_enabled():
            return
        value = self._feedback_value()
        if value is None:
            button.turn_off()
        else:
            button.send_value(value)

    def disconnect(self):
        self._launch.set(None)
        self._slot_subject.set(None)
        self._clip_subject.set(None)


class SceneComponent(ControlSurfaceComponent):
    clip_slot_component_type = ClipSlotComponent

    def __init__(self, num_slots=0, *a, **k):
        super(SceneComponent, self).__init__(*a, **k)
        self._slots = [self.clip_slot_component_type() for _ in range(num_slots)]

    def clip_slot(self, index):
        return self._slots[index]


class ChannelStripComponent(ControlSurfaceComponent):

    def __init__(self, *a, **k):
        super(ChannelStripComponent, self).__init__(*a, **k)
        self._track = None
        self._subject = _Subject(self.update, ('mute', 'solo', 'arm'))
        self._mute = _ButtonSlot(self._toggle('mute'))
        self._solo = _ButtonSlot(self._toggle('solo'))
        self._arm = _ButtonSlot(self._toggle('arm'))
        # As in Live's _Framework: the mute button is lit while the track IS
        # muted unless the script asks for inverted ("track on") feedback.
        self._invert_mute_feedback = False

    def set_invert_mute_feedback(self, invert_feedback):
        self._invert_mute_feedback = bool(invert_feedback)
        self.update()

    def _toggle(self, prop):
        def pressed(value):
            track = self._track
            if not value or track is None:
                return
            if prop == 'arm' and not track.can_be_armed:
                return
            setattr(track, prop, not getattr(track, prop))
        return pressed

    def set_track(self, track):
        self._track = track
        self._subject.set(track)
        self.update()

    def set_mute_button(self, button):
        self._mute.set(button)
        self.update()

    def set_solo_button(self, button):
        self._solo.set(button)
        self.update()

    def set_arm_button(self, button):
        self._arm.set(button)
        self.update()

    def update(self):
        track = self._track
        states = (
            (self._mute.button, track is not None
             and track.mute != self._invert_mute_feedback),
            (self._solo.button, track is not None and track.solo),
            (self._arm.button, track is not None and track.can_be_armed and track.arm),
        )
        for button, on in states:
            if button is not None:
                button.turn_on() if on else button.turn_off()

    def disconnect(self):
        self._subject.set(None)
        for slot in (self._mute, self._solo, self._arm):
            slot.set(None)


class MixerComponent(ControlSurfaceComponent):

    def __init__(self, num_tracks=0, *a, **k):
        super(MixerComponent, self).__init__(*a, **k)
        self._strips = [ChannelStripComponent() for _ in range(num_tracks)]
        self._offset = 0
        self._reassign()

    def tracks_to_use(self):
        return tuple(self.song().visible_tracks) + tuple(self.song().return_tracks)

    def channel_strip(self, index):
        return self._strips[index]

    def set_track_offset(self, offset):
        self._offset = offset
        self._reassign()

    def _reassign(self):
        tracks = self.tracks_to_use()
        for index, strip in enumerate(self._strips):
            at = self._offset + index
            strip.set_track(tracks[at] if at < len(tracks) else None)


class SessionComponent(ControlSurfaceComponent):
    scene_component_type = SceneComponent

    def __init__(self, num_tracks=0, num_scenes=0, *a, **k):
        super(SessionComponent, self).__init__(*a, **k)
        self._num_tracks = num_tracks
        self._scenes = [self.scene_component_type(num_tracks) for _ in range(num_scenes)]
        self._track_offset = 0
        self._scene_offset = 0
        self._mixer = None
        self._linked = False
        self._stop_buttons = []
        self._stop_track_clip_value = 127
        self._stop_clip_triggered_value = 127
        self._reassign()

    def tracks_to_use(self):
        return self.song().visible_tracks

    def scene(self, index):
        return self._scenes[index]

    def track_offset(self):
        return self._track_offset

    def scene_offset(self):
        return self._scene_offset

    def width(self):
        return self._num_tracks

    def height(self):
        return len(self._scenes)

    def set_offsets(self, track_offset, scene_offset):
        assert track_offset >= 0 and scene_offset >= 0
        self._track_offset = track_offset
        self._scene_offset = scene_offset
        self._reassign()

    def set_mixer(self, mixer):
        self._mixer = mixer
        if mixer is not None:
            mixer.set_track_offset(self._track_offset)

    def _reassign(self):
        tracks = list(self.tracks_to_use())
        song = self.song()
        for row, scene in enumerate(self._scenes):
            scene_index = self._scene_offset + row
            for col in range(self._num_tracks):
                at = self._track_offset + col
                slot = None
                if at < len(tracks) and scene_index < len(tracks[at].clip_slots):
                    slot = tracks[at].clip_slots[scene_index]
                scene.clip_slot(col).set_clip_slot(slot)
        if self._mixer is not None:
            self._mixer.set_track_offset(self._track_offset)
        if song is not None:
            self.update()

    def set_stop_track_clip_value(self, value):
        self._stop_track_clip_value = value

    def set_stop_clip_triggered_value(self, value):
        self._stop_clip_triggered_value = value

    def set_stop_track_clip_buttons(self, buttons):
        for slot in self._stop_buttons:
            slot.set(None)
        self._stop_buttons = []
        for index, button in enumerate(buttons or ()):
            slot = _ButtonSlot(self._stop_pressed(index))
            slot.set(button)
            self._stop_buttons.append(slot)
        self.update()

    def _stop_pressed(self, index):
        def pressed(value):
            tracks = list(self.tracks_to_use())
            at = self._track_offset + index
            if value and at < len(tracks):
                tracks[at].stop_all_clips()
        return pressed

    def update(self):
        tracks = list(self.tracks_to_use())
        for index, slot in enumerate(self._stop_buttons):
            if slot.button is None:
                continue
            at = self._track_offset + index
            track = tracks[at] if at < len(tracks) else None
            if track is not None and track.fired_slot_index == -2:
                slot.button.send_value(self._stop_clip_triggered_value)
            elif track is not None and track.playing_slot_index >= 0:
                slot.button.send_value(self._stop_track_clip_value)
            else:
                slot.button.turn_off()

    def _link(self):
        self._linked = True

    def _is_linked(self):
        return self._linked

    def _unlink(self):
        self._linked = False


class TransportComponent(ControlSurfaceComponent):

    def __init__(self, *a, **k):
        super(TransportComponent, self).__init__(*a, **k)
        self._play = _ButtonSlot(self._play_value)
        self._song_subject = _Subject(self.update, ('is_playing',))
        self._song_subject.set(self.song())

    def set_play_button(self, button):
        self._play.set(button)
        self.update()

    def _play_value(self, value):
        if value:
            self.song().start_playing()

    def update(self):
        button = self._play.button
        if button is not None:
            button.turn_on() if self.song().is_playing else button.turn_off()

    def disconnect(self):
        self._song_subject.set(None)
        self._play.set(None)


class DeviceComponent(ControlSurfaceComponent):
    """Holds the device the blue hand is on. `device()` reads it (tests)."""

    def __init__(self, *a, **k):
        super(DeviceComponent, self).__init__(*a, **k)
        self._device = None
        self.parameter_controls = ()

    def set_device(self, device):
        self._device = device

    def device(self):
        return self._device

    def set_parameter_controls(self, controls):
        self.parameter_controls = tuple(controls or ())


# ----------------------------------------------------------------- surface

class ControlSurface(object):
    instances = []          # every surface not yet disconnected

    def __init__(self, c_instance, *a, **k):
        self._c_instance = c_instance
        self._controls = []
        self._components = []
        self._tasks = []
        self._forwarding = {}
        self._device_component = None
        self._highlighting_session = None
        ControlSurface.instances.append(self)
        self.song().view.add_selected_track_listener(self._on_selected_track_changed)
        if Hooks.refresh_in_init:
            self.refresh_state()

    # -- Live's side
    def song(self):
        return self._c_instance.song()

    def application(self):
        return Live.Application.get_application()

    def log_message(self, *message):
        self._c_instance.log_message(' '.join(str(m) for m in message))

    def show_message(self, text):
        self._c_instance.show_message(text)

    def request_rebuild_midi_map(self):
        self._c_instance.request_rebuild_midi_map()

    def _send_midi(self, midi_bytes, optimized=None):
        self._c_instance.send_midi(tuple(midi_bytes))
        return True

    def instance_identifier(self):
        return id(self)

    # -- registration
    @contextmanager
    def component_guard(self):
        _guard_stack.append(self)
        try:
            yield
        finally:
            _guard_stack.pop()

    def _register_control(self, control):
        self._controls.append(control)

    def _register_component(self, component):
        self._components.append(component)

    def controls(self):
        """Every control registered with this surface (tests)."""
        return list(self._controls)

    def components(self):
        return list(self._components)

    # -- scheduling
    def schedule_message(self, delay_in_ticks, callback, parameter=None):
        self._tasks.append([max(1, int(delay_in_ticks)), callback, parameter])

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

    def pending_tasks(self):
        return len(self._tasks)

    # -- MIDI
    def build_midi_map(self, midi_map_handle):
        self._forwarding = {}
        for control in self._controls:
            control.install_connections(midi_map_handle)
            kind = 'note' if control.message_type() == MIDI_NOTE_TYPE else 'cc'
            key = (kind, control._original_channel, control._original_identifier)
            if key in midi_map_handle.forwarded:
                self._forwarding[key] = control

    def receive_midi(self, midi_bytes):
        status, number, value = midi_bytes[0], midi_bytes[1], midi_bytes[2]
        kind = {0x90: 'note', 0x80: 'note', 0xB0: 'cc'}.get(status & 0xF0)
        if kind is None:
            return
        if (status & 0xF0) == 0x80:
            value = 0
        control = self._forwarding.get((kind, status & 0x0F, number))
        if control is not None:
            control.receive_value(value)

    # -- painting
    def refresh_state(self):
        for control in self._controls:
            control.clear_send_cache()
        for component in self._components:
            component.update()

    def update(self):
        for component in self._components:
            component.update()

    def set_highlighting_session_component(self, session):
        self._highlighting_session = session
        if session is not None:
            session._link()

    def set_device_component(self, device_component):
        self._device_component = device_component

    def _on_selected_track_changed(self):
        if Hooks.selected_track_raises:
            raise RuntimeError('framework selected-track handler failed')
        if self._device_component is not None:
            track = self.song().view.selected_track
            self._device_component.set_device(
                track.view.selected_device if track is not None else None)

    def disconnect(self):
        try:
            self.song().view.remove_selected_track_listener(self._on_selected_track_changed)
        except Exception:
            pass
        for component in self._components:
            component.disconnect()
        if self in ControlSurface.instances:
            ControlSurface.instances.remove(self)
