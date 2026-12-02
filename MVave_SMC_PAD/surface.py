# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The PAD Control Surface (port 3): clip grid and mixer on preset 1, the
# buttons on presets 1, 3 and 4, and the host of the keyboard, chord and intro
# classes (KeysMode, ChordDevices, StartupIntro). Besides the framework's own
# methods, those classes call _log_exception(label), which must never raise,
# and refresh_state(), which must repaint every LED for the current preset.
#
# Entry points for the KNOBS script:
#   MVave_SMC_PAD._active_instances   live instances, first one is used
#   session_box                       track_offset(), scene_offset(), width(),
#                                     height(), set_offsets(track, scene)
#   keys_mode, chords_mode            KeysMode or None; targets()
#   preset_changed(preset)            preset now up, 0-3
#   play_intro(show)                  first status reading
#   refresh_state()                   repaint everything
# And this script calls MVave_SMC_KNOBS's port3_seen(midi_bytes) with every
# message it receives, before handling it.
from functools import partial

from _Framework.ControlSurface import ControlSurface
from _Framework.DeviceComponent import DeviceComponent

from .button_row import ButtonRow, pick_device
from .ChordDevices import ChordDevices
from .clip_launcher import build_clip_launcher
from .fault_log import FaultLog
from .KeysMode import KeysMode, modes_to_repaint
from .midi_layout import CHORDS_PRESET, INTRO_FALLBACK_TICKS
from .pad_controls import build_note_map
from .StartupIntro import StartupIntro

SCRIPT_NAME = 'MVave_SMC_PAD'
# Raise by one in every change to this script, so the 'loaded' line in a
# user's Log.txt says which version they have installed.
SCRIPT_REVISION = 2


def _knobs_instance():
    """The first live KNOBS script, or None if it isn't loaded."""
    try:
        module = __import__('MVave_SMC_KNOBS.surface', fromlist=['MVave_SMC_KNOBS'])
        instances = getattr(module.MVave_SMC_KNOBS, '_active_instances', None) or []
        return instances[0] if instances else None
    except Exception:
        return None


class MVave_SMC_PAD(ControlSurface):

    _active_instances = []

    def __init__(self, c_instance):
        # The framework's constructor can already call the selected-track
        # handler and refresh_state, so everything they touch exists first.
        self._log = FaultLog(SCRIPT_NAME)
        self._intro = StartupIntro(self)
        self._preset = None
        self._note_map = None
        self._buttons = None
        self._device = None
        self.session_box = None
        self.keys_mode = None
        self.chords_mode = None
        self._chord_devices = None
        super(MVave_SMC_PAD, self).__init__(c_instance)
        self._log.attach(self.log_message)

        with self.component_guard():
            self._note_map = build_note_map()
            self.session_box, self._mixer = build_clip_launcher(self, self._note_map)
            self.set_highlighting_session_component(self.session_box)
            self._buttons = ButtonRow(self, self._note_map)
            self._device = self._make_blue_hand()
            self._build_keyboards()

        MVave_SMC_PAD._active_instances.append(self)
        self.schedule_message(INTRO_FALLBACK_TICKS, partial(self.play_intro, True))
        self._follow_selected_track()
        self.log_message('%s: loaded (rev %d, keys %s, chords %s)' % (
            SCRIPT_NAME, SCRIPT_REVISION, 'on' if self.keys_mode else 'off',
            'on' if self.chords_mode else 'off'))

    def _build_keyboards(self):
        # Two separate steps: a Live without the scale API costs presets 3/4,
        # never the clip launcher.
        try:
            self.keys_mode = KeysMode(self, self._note_map)
        except Exception:
            self.keys_mode = None
            self._log_exception('build keyboard')
        try:
            self.chords_mode = KeysMode(self, self._note_map, chords=True)
            self._chord_devices = ChordDevices(self)
        except Exception:
            self._log_exception('build chord keyboard')
            self._close(self.chords_mode)
            self._close(self._chord_devices)
            self.chords_mode = None
            self._chord_devices = None

    def _make_blue_hand(self):
        """The device component Live draws as the blue hand."""
        hand = DeviceComponent()
        self.set_device_component(hand)
        hand.name = 'Device'
        return hand

    # ---------------------------------------------------------------- logging

    def _log_exception(self, label):
        """Log the exception being handled, latched (fault_log). Never raises."""
        try:
            self._log.exception(label)
        except Exception:
            pass

    def _log_once(self, text):
        try:
            self._log.once(text)
        except Exception:
            pass

    @staticmethod
    def _close(part):
        """Disconnect `part` if it was built; ignore anything it raises."""
        close = getattr(part, 'disconnect', None)
        if close is None:
            return
        try:
            close()
        except Exception:
            pass

    # ---------------------------------------------------------------- MIDI in

    def receive_midi(self, midi_bytes):
        knobs = _knobs_instance()
        if knobs is not None:
            try:
                knobs.port3_seen(midi_bytes)
            except Exception:
                self._log_exception('hand port-3 message to KNOBS')
        try:
            super(MVave_SMC_PAD, self).receive_midi(midi_bytes)
        except Exception:
            self._log_exception('receive_midi')

    # ---------------------------------------------------------------- KNOBS entry points

    def preset_changed(self, preset):
        """KNOBS saw preset `preset` (0-3) come up."""
        was_chords = self._preset == CHORDS_PRESET
        try:
            self._preset = preset
            if self._buttons is not None:
                self._buttons.set_preset(preset)
        except Exception:
            self._log_exception('preset change')
        try:
            chords = self._chord_devices
            if chords is not None:
                chords.set_active(preset == CHORDS_PRESET)
                if preset == CHORDS_PRESET and not was_chords and chords.problem:
                    self.show_message('SMC-PAD chords: ' + chords.problem)
        except Exception:
            self._log_exception('preset change: chord devices')

    def play_intro(self, show=True):
        try:
            self._intro.play(show)
        except Exception:
            self._log_exception('play intro')

    def refresh_state(self):
        # Every repaint resends everything: the device keeps stale colours
        # across a layout switch. Parts may not be built yet.
        try:
            super(MVave_SMC_PAD, self).refresh_state()
        except Exception:
            self._log_exception('repaint: framework')
        try:
            modes = modes_to_repaint(self._preset, self.keys_mode, self.chords_mode)
        except Exception:
            modes = ()
            self._log_exception('repaint: pick keyboards')
        for mode in modes:
            try:
                mode.repaint()
            except Exception:
                self._log_exception('repaint: keyboard')
        try:
            if self._buttons is not None:
                self._buttons.update_record_led()
        except Exception:
            self._log_exception('repaint: record LED')
        try:
            self._intro.repaint()
        except Exception:
            self._log_exception('repaint: intro')

    # ---------------------------------------------------------------- selection

    def _on_selected_track_changed(self):
        try:
            super(MVave_SMC_PAD, self)._on_selected_track_changed()
        except Exception:
            self._log_exception('selected track: framework')
        self._follow_selected_track()

    def _follow_selected_track(self):
        """Point the blue hand at the new track's device."""
        try:
            track = self.song().view.selected_track
            device = pick_device(track) if track is not None else None
            self.show_device(device)
        except Exception:
            self._log_exception('selected track: follow device')

    def show_device(self, device):
        """Select `device` in Live (if any) and move the blue hand onto it."""
        if device is not None:
            self.song().view.select_device(device)
        if self._device is not None:
            self._device.set_device(device)

    # ---------------------------------------------------------------- teardown

    def disconnect(self):
        parts = (self._intro, self._buttons, self.keys_mode, self.chords_mode,
                 self._chord_devices)
        for part in parts:
            self._close(part)
        live = MVave_SMC_PAD._active_instances
        if self in live:
            live.remove(self)
        box = self.session_box
        if box is not None:
            try:
                if getattr(box, '_is_linked', lambda: False)():
                    box._unlink()
            except Exception:
                pass
        try:
            super(MVave_SMC_PAD, self).disconnect()
        except Exception:
            self._log_exception('disconnect')
