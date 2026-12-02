# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Preset 1: the clip grid (bank A) and the mixer under it (bank B).
#
# Built on _Framework's session and mixer. What is added on top:
#   - a slot that makes an empty clip when an empty MIDI slot is pressed, so the
#     step sequencer has something to edit without an open-ended recording;
#   - a session box that states its offsets and size as methods, which the
#     KNOBS script reads before moving it with set_offsets(track, scene);
#   - colour setup that copes with setters missing in some Live versions.
from _Framework.ClipSlotComponent import ClipSlotComponent
from _Framework.MixerComponent import MixerComponent
from _Framework.SceneComponent import SceneComponent
from _Framework.SessionComponent import SessionComponent

from .midi_layout import (CLIP_GRID_NOTES, SESSION_TRACKS, SESSION_SCENES, NEW_CLIP_BARS,
                       CLIP_PLAYING, CLIP_STOPPED, CLIP_RECORDING, CLIP_QUEUED_PLAY,
                       CLIP_QUEUED_RECORD, MIXER_ON_NOTES, MIXER_SOLO_NOTES,
                       MIXER_ARM_NOTES, MIXER_STOP_NOTES, MIXER_STOP_COLOUR,
                       MIXER_STOP_QUEUED_COLOUR)

# Setter name on the slot component -> colour.
SLOT_COLOURS = (
    ('set_started_value', CLIP_PLAYING),
    ('set_stopped_value', CLIP_STOPPED),
    ('set_recording_value', CLIP_RECORDING),
    ('set_triggered_to_play_value', CLIP_QUEUED_PLAY),
    ('set_triggered_to_record_value', CLIP_QUEUED_RECORD),
)

# Setter on the session component -> colour of the mixer's stop row.
STOP_COLOURS = (
    ('set_stop_track_clip_value', MIXER_STOP_COLOUR),
    ('set_stop_clip_triggered_value', MIXER_STOP_QUEUED_COLOUR),
)


def box_tracks(song):
    """The tracks the box and the mixer cover: visible tracks, then returns."""
    return tuple(song.visible_tracks) + tuple(song.return_tracks)


def new_clip_beats(song, bars):
    """Length in beats of a new clip of `bars` bars in the song's signature."""
    return float(bars) * song.signature_numerator * 4.0 / song.signature_denominator


class NewClipSlot(ClipSlotComponent):
    """A slot whose press on an empty MIDI slot creates a clip instead."""

    def __init__(self, *a, **k):
        super(NewClipSlot, self).__init__(*a, **k)
        self._host = None               # the surface, for logging
        self._swallow_release = False

    def attach(self, host):
        self._host = host

    def _do_launch_clip(self, value):
        if not value and self._swallow_release:
            # The press made a clip; its release must not launch it.
            self._swallow_release = False
            return
        if value:
            # A release that never came (a switch while the pad was held) is
            # not owed any more: only the release of this press can be eaten.
            self._swallow_release = False
        if value and self._wants_new_clip():
            if self._make_clip():
                self._swallow_release = True
                return
        super(NewClipSlot, self)._do_launch_clip(value)

    def _wants_new_clip(self):
        slot = self._clip_slot
        if NEW_CLIP_BARS <= 0 or slot is None:
            return False
        try:
            return not slot.has_clip and bool(slot.canonical_parent.has_midi_input)
        except Exception:
            self._report('clip grid: check slot')
            return False

    def _make_clip(self):
        """True when the slot holds a clip afterwards (the default press is skipped)."""
        slot = self._clip_slot
        try:
            song = self.song()
            slot.create_clip(new_clip_beats(song, NEW_CLIP_BARS))
            song.view.highlighted_clip_slot = slot
            import Live
            Live.Application.get_application().view.show_view('Detail/Clip')
            return True
        except Exception:
            self._report('clip grid: new clip')
        try:
            return bool(slot.has_clip)
        except Exception:
            return False

    def _report(self, label):
        host = self._host
        if host is not None:
            host._log_exception(label)


class GridScene(SceneComponent):
    clip_slot_component_type = NewClipSlot


class ClipGrid(SessionComponent):
    """The 4x4 session box. Its offsets and size are read by the KNOBS script."""
    scene_component_type = GridScene

    def __init__(self, *a, **k):
        super(ClipGrid, self).__init__(SESSION_TRACKS, SESSION_SCENES, *a, **k)

    def tracks_to_use(self):
        return box_tracks(self.song())

    # The KNOBS script's view of the box: methods, always.
    def width(self):
        return SESSION_TRACKS

    def height(self):
        return SESSION_SCENES

    def slots(self):
        for row in range(SESSION_SCENES):
            scene = self.scene(row)
            for col in range(SESSION_TRACKS):
                yield row, col, scene.clip_slot(col)


class BoxMixer(MixerComponent):
    """Four strips following the box; only mute, solo and arm are used."""

    def __init__(self, *a, **k):
        super(BoxMixer, self).__init__(SESSION_TRACKS, *a, **k)

    def tracks_to_use(self):
        return box_tracks(self.song())


def _apply_colours(target, setters, missing):
    for name, colour in setters:
        setter = getattr(target, name, None)
        if setter is None:
            missing.add(name)
        else:
            setter(colour)


def build_clip_launcher(host, note_map):
    """Session box on bank A, mixer on bank B. Returns (session, mixer).

    Runs inside the host's component_guard. Missing colour setters are logged
    once each through host._log_once."""
    session = ClipGrid()
    session.name = 'Clip_Grid'
    missing = set()
    for row, col, slot in session.slots():
        slot.attach(host)
        slot.set_launch_button(note_map[CLIP_GRID_NOTES[row][col]])
        _apply_colours(slot, SLOT_COLOURS, missing)
    for name in sorted(missing):
        host._log_once('clip slots have no %s; launching works without that colour' % name)
    if not hasattr(ClipSlotComponent, '_do_launch_clip'):
        host._log_once('clip slots have no _do_launch_clip; empty MIDI slots get the default press')

    mixer = BoxMixer()
    mixer.name = 'Box_Mixer'
    for col in range(SESSION_TRACKS):
        strip = mixer.channel_strip(col)
        # The framework lights a mute button while the track IS muted; the
        # Track on row is lit while it is not.
        invert = getattr(strip, 'set_invert_mute_feedback', None)
        if invert is not None:
            invert(True)
        else:
            host._log_once('channel strips have no set_invert_mute_feedback; '
                           'the Track on row is lit while muted')
        strip.set_mute_button(note_map[MIXER_ON_NOTES[col]])
        strip.set_solo_button(note_map[MIXER_SOLO_NOTES[col]])
        strip.set_arm_button(note_map[MIXER_ARM_NOTES[col]])
    session.set_mixer(mixer)

    missing = set()
    _apply_colours(session, STOP_COLOURS, missing)
    for name in sorted(missing):
        host._log_once('session has no %s; stop row colour left at default' % name)
    session.set_stop_track_clip_buttons(tuple(note_map[n] for n in MIXER_STOP_NOTES))
    return session, mixer
