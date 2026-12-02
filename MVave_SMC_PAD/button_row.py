# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The five buttons above the grid on presets 1, 3 and 4, and the track/device
# selection they drive.
#
#   Play    Live's transport Play (the framework's transport component).
#   Stop    a modifier: held + arrow steps devices; released unused stops Live.
#   Record  Session Record on presets 3/4, Arrangement record otherwise.
#   < >     previous / next track; with Stop held, previous / next device.
from _Framework.TransportComponent import TransportComponent

from .DeviceNav import device_list, track_list, step
from .midi_layout import (PLAY_NOTE, STOP_NOTE, RECORD_NOTE, LEFT_NOTE, RIGHT_NOTE,
                       SESSION_RECORD_PRESETS)


def pick_device(track):
    """The track's selected device, else its first device, else None."""
    chosen = track.view.selected_device
    if chosen is not None:
        return chosen
    devices = list(track.devices)
    return devices[0] if devices else None


class ButtonRow(object):

    def __init__(self, host, note_map):
        self._host = host
        self._preset = None
        self._stop_held = False
        self._stop_used = False
        self._listeners = []        # (button, listener)
        self._song_listeners = []   # (add/remove name stem, listener)

        self.transport = TransportComponent()
        self.transport.name = 'Transport'
        self.transport.set_play_button(note_map[PLAY_NOTE])

        self._record = note_map[RECORD_NOTE]
        self._listen(note_map[STOP_NOTE], self._on_stop)
        self._listen(self._record, self._on_record)
        self._listen(note_map[LEFT_NOTE], self._arrow(-1))
        self._listen(note_map[RIGHT_NOTE], self._arrow(1))

        song = host.song()
        for stem in ('record_mode', 'session_record'):
            listener = self._guarded('record state', self.update_record_led)
            getattr(song, 'add_%s_listener' % stem)(listener)
            self._song_listeners.append((stem, listener))

    # ------------------------------------------------------------ wiring

    def _guarded(self, label, fn):
        def run(*a):
            try:
                fn(*a)
            except Exception:
                self._host._log_exception(label)
        return run

    def _listen(self, button, fn):
        listener = self._guarded('button %d' % button.message_identifier(), fn)
        button.add_value_listener(listener)
        self._listeners.append((button, listener))

    def disconnect(self):
        for button, listener in self._listeners:
            try:
                button.remove_value_listener(listener)
            except Exception:
                pass
        self._listeners = []
        try:
            song = self._host.song()
        except Exception:
            song = None
        for stem, listener in self._song_listeners:
            try:
                getattr(song, 'remove_%s_listener' % stem)(listener)
            except Exception:
                pass
        self._song_listeners = []

    # ------------------------------------------------------------ preset

    def set_preset(self, preset):
        """A new preset is up: forget a Stop hold (its release comes on another
        note) and show the matching record state."""
        self._preset = preset
        self._stop_held = False
        self._stop_used = False
        self.update_record_led()

    def _session_record_mode(self):
        return self._preset in SESSION_RECORD_PRESETS

    # ------------------------------------------------------------ Record

    def _on_record(self, value):
        if not value:
            return
        song = self._host.song()
        if self._session_record_mode():
            song.session_record = not song.session_record
        else:
            song.record_mode = not song.record_mode

    def update_record_led(self):
        song = self._host.song()
        on = song.session_record if self._session_record_mode() else song.record_mode
        self._record.send_value(127 if on else 0, force=True)

    # ------------------------------------------------------------ Stop

    def _on_stop(self, value):
        if value:
            self._stop_held = True
            self._stop_used = False
            return
        if self._stop_held and not self._stop_used:
            self._host.song().stop_playing()
        self._stop_held = False
        self._stop_used = False

    # ------------------------------------------------------------ arrows

    def _arrow(self, delta):
        def pressed(value):
            if not value:
                return
            if self._stop_held:
                self._stop_used = True
                self._step_device(delta)
            else:
                self._step_track(delta)
        return pressed

    def _step_track(self, delta):
        song = self._host.song()
        target = step(track_list(song), song.view.selected_track, delta)
        if target is not None:
            song.view.selected_track = target

    def _step_device(self, delta):
        song = self._host.song()
        track = song.view.selected_track
        target = step(device_list(track), track.view.selected_device, delta)
        if target is not None:
            self._host.show_device(target)
