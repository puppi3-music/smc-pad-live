# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The step sequencer Control Surface (port 3, preset 2 bank A).
# Three rules shape this file: the clip is the
# only state, every edit goes through one toggle (ClipLink.toggle), and only
# listeners draw; input writes and returns.
#
# Entry points for the KNOBS script:
#   MVave_SMC_STEPSEQ._active_instances       live instances, first one is used
#   preset2_shown(up)                         preset 2 came up / went away
#   velocity_setting_changed(setting, quiet)  VELOCITY 0-3
#   refresh_state()                           repaint everything
# And this script calls MVave_SMC_KNOBS's port3_seen(midi_bytes) with every
# message it receives, before handling it.
import Live
from _Framework.ControlSurface import ControlSurface

from . import settings as S
from .clip_link import ClipLink, alive, has_note_api, clip_track, is_launchable, describe
from .drums import find_drum_rack, Kit, device_list, step_device
from .fault_log import FaultLog
from .leds import Leds
from .render import read_focus, read_overview, read_picker, bank_usable, overlay, Frame
from .steps import (to_step, step_count, true_step_count, worth_following, page_size,
                    page_count, clamp_page, page_of, switch_page, picker_pitch,
                    clamp_window, bank_base, next_bank, longer_steps, shorter_steps,
                    bars_text, pitch_name)

SCRIPT_NAME = 'MVave_SMC_STEPSEQ'
# Raise by one in every change to this script, so the 'loaded' line in a
# user's Log.txt says which version they have installed.
SCRIPT_REVISION = 2
NOTE_ON, NOTE_OFF = 0x90, 0x80


def _knobs_instance():
    """The first live KNOBS script, or None if it isn't loaded."""
    try:
        module = __import__('MVave_SMC_KNOBS.surface', fromlist=['MVave_SMC_KNOBS'])
        instances = getattr(module.MVave_SMC_KNOBS, '_active_instances', None) or []
        return instances[0] if instances else None
    except Exception:
        return None


class MVave_SMC_STEPSEQ(ControlSurface):

    _active_instances = []

    def __init__(self, c_instance):
        # Live may repaint from inside the framework's constructor: every
        # attribute exists first, and no Live API is touched until after it.
        self._ready = False
        self._log = FaultLog(SCRIPT_NAME)
        self._link = ClipLink(self._on_notes, self._on_playing, self._on_status,
                              self._on_loop, self._log_once)
        self._leds = Leds(self._send_led)
        self._frame = Frame()
        self._overview = False
        self._page = 0
        self._lane = S.START_LANE
        self._window = clamp_window(S.START_LANE)
        self._bank = 0
        self._bank_ok = (False, False)      # (down, up) in the picker banks mode
        self._mod = False
        self._stop = False
        self._stop_spent = False            # an arrow or MOD was used while Stop was held
        self._pinned = False
        self._velocity_setting = None
        self._play_step = None
        self._following = True
        self._rack = None
        self._last_kit = None              # the Kit the last draw read
        self._song_listeners = []
        self._seen_unowned = set()
        super(MVave_SMC_STEPSEQ, self).__init__(c_instance)
        self._log.attach(self.log_message)
        self._safely('construction', self._start)

    def _start(self):
        song = self.song()
        for owner, name, callback in ((song.view, 'selected_track', self._on_selection),
                                      (song.view, 'detail_clip', self._on_selection),
                                      (song, 'is_playing', self._on_transport)):
            getattr(owner, 'add_%s_listener' % name)(callback)
            self._song_listeners.append((owner, name, callback))
        MVave_SMC_STEPSEQ._active_instances.append(self)
        self._ready = True
        self.log_message('%s: loaded (rev %d, step pads %d-%d, buttons %s)' % (
            SCRIPT_NAME, SCRIPT_REVISION, S.STEP_PAD_NOTES[0], S.STEP_PAD_NOTES[-1],
            ', '.join(str(n) for n in S.BUTTON_NOTES)))
        self._bind(self._selected_midi_clip())

    # ---------------------------------------------------------------- logging

    def _log_exception(self, label):
        try:
            self._log.exception(label)
        except Exception:
            pass

    def _log_once(self, text):
        try:
            self._log.once(text)
        except Exception:
            pass

    def _safely(self, label, fn, *a):
        try:
            return fn(*a)
        except Exception:
            self._log_exception(label)
            return None

    def _say(self, text):
        try:
            self.show_message(text)
        except Exception:
            self._log_exception('status bar')

    def _send_led(self, message):
        self._send_midi(message)

    # ---------------------------------------------------------------- MIDI

    def build_midi_map(self, midi_map_handle):
        super(MVave_SMC_STEPSEQ, self).build_midi_map(midi_map_handle)
        handle = self._c_instance.handle()
        for note in S.STEP_PAD_NOTES + S.BUTTON_NOTES:
            try:
                Live.MidiMap.forward_midi_note(handle, midi_map_handle, S.CONTROL_CHANNEL, note)
            except Exception:
                self._log_exception('forward note %d' % note)

    def receive_midi(self, midi_bytes):
        knobs = _knobs_instance()
        if knobs is not None:
            try:
                knobs.port3_seen(midi_bytes)
            except Exception:
                self._log_exception('hand port-3 message to KNOBS')
        try:
            if self._handle_owned(midi_bytes):
                return
        except Exception:
            self._log_exception('handle note %r' % (tuple(midi_bytes),))
            return
        if len(midi_bytes) == 3:
            key = (midi_bytes[0], midi_bytes[1])
            if key not in self._seen_unowned and len(self._seen_unowned) < 32:
                self._seen_unowned.add(key)
                self.log_message('%s: passing on unowned message %r' % (
                    SCRIPT_NAME, tuple(midi_bytes)))
        try:
            super(MVave_SMC_STEPSEQ, self).receive_midi(midi_bytes)
        except Exception:
            self._log_exception('receive_midi')

    def _handle_owned(self, midi_bytes):
        """Handle a step pad or button note. False if not ours."""
        if len(midi_bytes) != 3 or (midi_bytes[0] & 0x0F) != S.CONTROL_CHANNEL:
            return False
        kind, note, velocity = midi_bytes[0] & 0xF0, midi_bytes[1], midi_bytes[2]
        if kind not in (NOTE_ON, NOTE_OFF):
            return False
        pressed = kind == NOTE_ON and velocity > 0
        if note in S.STEP_PAD_NOTES:
            if pressed and self._ready:
                self._pad_pressed(S.STEP_PAD_NOTES.index(note))
            return True
        if note in S.BUTTON_NOTES:
            if self._ready:
                self._button(note, pressed)
            return True
        return False

    # ---------------------------------------------------------------- binding

    def _selected_midi_clip(self):
        clip = self.song().view.detail_clip
        if alive(clip) and clip.is_midi_clip:
            return clip
        return None

    def _bind(self, clip):
        """Make `clip` the bound clip (None unbinds), then clamp and draw."""
        old = self._link.clip
        if clip is not None and not has_note_api(clip):
            self._log_once('%s: this Live has no extended note API (Live 11 or newer '
                           'needed); no clip is bound' % SCRIPT_NAME)
            clip = None
        if clip is not None and alive(old) and clip == old:
            return
        try:
            self._link.attach(clip)
        except Exception:
            self._log_exception('bind clip')
            self._link.detach()
            clip = None
        self._play_step = None
        self._following = True
        if clip is not None:
            self.log_message('%s: editing %s' % (SCRIPT_NAME, describe(clip)))
        elif old is not None:
            self.log_message('%s: no clip' % SCRIPT_NAME)
        self._clamp_page()
        self._draw()

    def _on_selection(self):
        self._safely('selection change', self._follow_selection)

    def _follow_selection(self):
        if self._pinned and alive(self._link.clip):
            return
        self._bind(self._selected_midi_clip())

    # ---------------------------------------------------------------- KNOBS entry points

    def preset2_shown(self, up):
        """Preset 2 came up (`up` True) or went away (spec 4.2)."""
        self._safely('preset 2 %s' % ('up' if up else 'away'), self._preset2, bool(up))

    def _preset2(self, up):
        clip = self._link.clip
        if not up:
            if self._pinned:
                return
            self._pinned = True
            self._mod = False           # their releases arrive on another preset's notes
            self._stop = False
            self._stop_spent = False
            if alive(clip):
                self.log_message('%s: preset 2 away, keeping %s' % (SCRIPT_NAME, describe(clip)))
            return
        if not self._pinned:
            return
        self._pinned = False
        if not alive(clip):
            self._bind(self._selected_midi_clip())
            return
        selected = self._selected_midi_clip()
        if selected is not None and selected != clip:
            self._say('Step pads still on %s - select a clip to switch' % describe(clip))

    def velocity_setting_changed(self, setting, quiet=False):
        self._safely('VELOCITY setting', self._velocity, setting, quiet)

    def _velocity(self, setting, quiet):
        setting = max(0, min(3, int(setting)))
        if setting == self._velocity_setting:
            return
        self._velocity_setting = setting
        if not quiet and not self._pinned:
            self._say('velocity %d (VELOCITY %d)' % (S.VELOCITIES[setting], setting + 1))

    def _new_velocity(self):
        if self._velocity_setting is None:
            return S.DEFAULT_VELOCITY
        return S.VELOCITIES[self._velocity_setting]

    def refresh_state(self):
        try:
            super(MVave_SMC_STEPSEQ, self).refresh_state()
        except Exception:
            self._log_exception('repaint: framework')
        if not self._ready:
            return
        self._leds.forget()
        self._safely('repaint', self._repaint_after_switch)

    def _repaint_after_switch(self):
        if self._link.clip is not None and not alive(self._link.clip):
            self._bind(self._selected_midi_clip())
            return
        self._draw()

    # ---------------------------------------------------------------- clip listeners

    def _on_notes(self):
        self._safely('notes changed', self._draw)

    def _on_loop(self):
        self._safely('loop changed', self._loop_changed)

    def _loop_changed(self):
        count = self._count()
        if self._play_step is not None and self._play_step >= count:
            self._play_step = None
            self._following = True
        self._clamp_page()
        self._draw()

    def _on_playing(self):
        self._safely('playhead', self._playhead_moved)

    def _on_status(self):
        self._safely('playing status', self._playhead_moved)
        if not self._pinned:
            self._safely('playing status: buttons', self._paint_buttons)

    def _on_transport(self):
        if not self._pinned:
            self._safely('transport', self._paint_buttons)

    def _playing_step(self):
        clip = self._link.clip
        if not alive(clip) or not clip.is_playing:
            return None
        start, end = self._link.loop()
        step = to_step(clip.playing_position, start)
        return step if 0 <= step < self._count() else None

    def _playhead_moved(self):
        step = self._playing_step()
        if step == self._play_step:
            return
        previous = self._play_step
        self._play_step = step
        if step is None:
            self._following = True
        elif (S.RESUME_ON_WRAP and not self._following and previous is not None
              and step < previous):
            self._following = True
        if self._pinned:
            return
        if (S.FOLLOW_PLAYHEAD and self._following and step is not None
                and self._worth_following(step) and not self._visible(step)):
            self._page = page_of(step, self._overview)
            self._draw()
            self._announce_page()
        else:
            self._paint()

    def _worth_following(self, step):
        start, end = self._link.loop()
        return worth_following(step, start, end)

    def _visible(self, step):
        return page_of(step, self._overview) == self._page

    # ---------------------------------------------------------------- pages

    def _count(self):
        if self._link.clip is None:
            return 0
        start, end = self._link.loop()
        return step_count(start, end)

    def _clamp_page(self):
        self._page = clamp_page(self._page, self._count(), self._overview)

    def _move_page(self, direction):
        count = self._count()
        page = clamp_page(self._page + direction, count, self._overview)
        if page == self._page:
            return
        self._page = page
        if self._play_step is not None:
            self._following = self._visible(self._play_step)
        self._draw()
        self._announce_page()

    def _switch_view(self):
        self._overview = not self._overview
        self._page = switch_page(self._page, self._overview)
        self._clamp_page()
        self._draw()
        self._announce_page()

    def _announce_page(self):
        if not S.PAGE_MESSAGES or self._link.clip is None or self._mod:
            return
        count = self._count()
        size = page_size(self._overview)
        first = self._page * size
        last = min(first + size, count)
        if self._overview:
            self._say('Overview - steps %d-%d of %d - lanes %s-%s' % (
                first + 1, last, count, pitch_name(self._window),
                pitch_name(self._window + 3)))
        else:
            self._say('Steps %d-%d of %d - page %d/%d - %s' % (
                first + 1, last, count, self._page + 1, page_count(count, False),
                (self._last_kit or self._kit()).label(self._lane)))

    # ---------------------------------------------------------------- drums

    def _kit_track(self):
        clip = self._link.clip
        if alive(clip):
            return clip_track(clip)
        return self.song().view.selected_track

    def _kit(self):
        rack = find_drum_rack(self._kit_track())
        if rack != self._rack:
            self._rack = rack
            self.log_message('%s: drum rack %s' % (
                SCRIPT_NAME, '"%s"' % rack.name if rack is not None else 'none'))
        return Kit(rack)

    def _picker_base(self):
        return bank_base(S.PICKER_BASE, self._bank)

    def _announce_lane(self, kit):
        base = self._picker_base()
        name = kit.pad_name(self._lane)
        self._say('Lane %s (%d)%s - MOD + pad picks %s-%s' % (
            pitch_name(self._lane), self._lane, ' ' + name if name else '',
            pitch_name(base), pitch_name(base + 15)))

    # ---------------------------------------------------------------- drawing

    def _draw(self):
        """Read the clip into a frame, then paint. Nothing while pinned."""
        if self._pinned or not self._ready:
            return
        kit = self._last_kit = self._kit()
        count = self._count()
        if self._mod:
            self._frame = read_picker(self._link, kit, self._picker_base(), self._lane, count)
            usable = bank_usable(kit, self._frame.pitches_with_notes, self._lane)
            self._bank_ok = tuple(
                next_bank(S.PICKER_BASE, self._bank, d, usable) is not None for d in (-1, 1))
        elif self._overview:
            self._frame = read_overview(self._link, kit, self._page, self._window, count)
        else:
            self._frame = read_focus(self._link, kit, self._page, self._lane, count)
        self._paint()

    def _paint(self):
        if self._pinned or not self._ready:
            return
        self._leds.pads(overlay(self._frame, self._mod, self._overview, self._page,
                                self._play_step))
        self._paint_buttons()

    def _paint_buttons(self):
        if self._pinned or not self._ready:
            return
        clip = self._link.clip
        if is_launchable(clip):
            playing = bool(clip.is_playing or clip.is_triggered)
        else:
            playing = bool(self.song().is_playing)
        left, right = self._arrows_lit()
        self._leds.buttons({S.PLAY_NOTE: playing, S.STOP_NOTE: self._overview,
                            S.MOD_NOTE: self._mod, S.LEFT_NOTE: left, S.RIGHT_NOTE: right})

    def _arrows_lit(self):
        if self._mod and self._stop:
            return self._bank_ok
        if self._link.clip is None:
            return False, False
        if self._mod:
            start, end = self._link.loop()
            steps = true_step_count(start, end)
            return shorter_steps(steps) is not None, longer_steps(steps) is not None
        if self._stop:
            track = self.song().view.selected_track
            devices = device_list(track)
            current = track.view.selected_device
            return tuple(bool(devices) and step_device(devices, current, d) != current
                         for d in (-1, 1))
        pages = page_count(self._count(), self._overview)
        return self._page > 0, self._page < pages - 1

    # ---------------------------------------------------------------- pads

    def _pad_pressed(self, pad):
        row, col = divmod(pad, 4)
        if self._mod:
            self._safely('pick lane', self._pick_lane, picker_pitch(self._picker_base(), row, col))
            return
        if self._link.clip is None and not self._safely('get a clip', self._get_clip):
            return
        if self._overview:
            pitch, step = self._window + (3 - row), self._page * 4 + col
        else:
            pitch, step = self._lane, self._page * 16 + pad
        self._safely('write step', self._write_step, pitch, step)

    def _write_step(self, pitch, step):
        if self._link.clip is None or not 0 <= pitch <= 127:
            return
        count = self._count()
        if not 0 <= step < count:
            return
        added = self._link.toggle(pitch, step, self._new_velocity())
        if S.STEP_MESSAGES:
            self._say('%s step %d/%d %s' % (self._kit().label(pitch), step + 1, count,
                                            'on' if added else 'off'))

    def _pick_lane(self, pitch):
        self._lane = pitch
        kit = self._kit()
        pad = kit.pad(pitch)
        if kit.rack is not None and pad is not None:
            kit.rack.view.selected_drum_pad = pad
        # In either view: the overview always opens with the picked drum on
        # its bottom row (the user guide promises this for Stop).
        self._window = clamp_window(pitch)
        self._announce_lane(kit)
        self._draw()

    def _get_clip(self):
        """Pick up or make a clip in the selected track's highlighted slot and
        bind it (spec 5.2). True if a clip is now bound."""
        if S.NEW_CLIP_BARS <= 0:
            return False
        song = self.song()
        track = song.view.selected_track
        if (track is None or track not in list(song.tracks) or not track.has_midi_input
                or track.is_foldable):
            self._say('select a MIDI track')
            return False
        slot = track.clip_slots[list(song.scenes).index(song.view.selected_scene)]
        made = False
        if slot.has_clip:
            if not slot.clip.is_midi_clip:
                self._say('This slot holds an audio clip')
                return False
        else:
            beats = S.NEW_CLIP_BARS * song.signature_numerator * 4.0 / song.signature_denominator
            try:
                slot.create_clip(beats)
            except Exception:
                pass
            if not slot.has_clip:
                self._say('Live would not make a clip here')
                return False
            made = True
        clip = slot.clip
        song.view.highlighted_clip_slot = slot
        song.view.detail_clip = clip
        self._bind(clip)
        self._safely('show clip view', self.application().view.show_view, 'Detail/Clip')
        self.log_message('%s: %s %s' % (SCRIPT_NAME, 'made' if made else 'picked up',
                                        describe(clip)))
        if made:
            self._say('New %s clip on %s' % (bars_text(S.NEW_CLIP_BARS * 16), track.name))
        return self._link.clip is not None

    # ---------------------------------------------------------------- buttons

    def _button(self, note, pressed):
        if note == S.MOD_NOTE:
            self._safely('MOD', self._mod_button, pressed)
        elif note == S.STOP_NOTE:
            self._safely('Stop', self._stop_button, pressed)
        elif not pressed:
            return
        elif note == S.PLAY_NOTE:
            self._safely('Play', self._play_button)
        elif note in (S.LEFT_NOTE, S.RIGHT_NOTE):
            self._safely('arrow', self._arrow, -1 if note == S.LEFT_NOTE else 1)

    def _mod_button(self, pressed):
        if pressed == self._mod:
            return
        self._mod = pressed
        if pressed and self._stop:
            self._stop_spent = True
        self._draw()
        if pressed:
            self._announce_lane(self._last_kit or self._kit())

    def _stop_button(self, pressed):
        if pressed:
            self._stop = True
            self._stop_spent = self._mod
            self._paint_buttons()
            return
        if not self._stop:
            return
        self._stop = False
        if not self._stop_spent:
            self._switch_view()
        self._paint_buttons()

    def _play_button(self):
        clip = self._link.clip
        song = self.song()
        if not self._mod and is_launchable(clip):
            if clip.is_playing or clip.is_triggered:
                clip.stop()
            else:
                clip.fire()
        else:
            song.is_playing = not song.is_playing
        self._paint_buttons()

    def _arrow(self, direction):
        if self._stop:
            self._stop_spent = True
            if self._mod:
                self._bank_step(direction)
            else:
                self._device_step(direction)
        elif self._mod:
            self._resize(direction)
        else:
            self._move_page(direction)
        self._paint_buttons()

    def _bank_step(self, direction):
        kit = self._kit()
        pitches = self._frame.pitches_with_notes if self._mod else set()
        usable = bank_usable(kit, pitches, self._lane)
        bank = next_bank(S.PICKER_BASE, self._bank, direction, usable)
        if bank is None:
            base = self._picker_base()
            edge = base + 15 if direction > 0 else base
            self._say('No more drums %s %s' % ('above' if direction > 0 else 'below',
                                               pitch_name(edge)))
            return
        self._bank = bank
        self._draw()
        self._announce_lane(kit)

    def _device_step(self, direction):
        track = self.song().view.selected_track
        devices = device_list(track)
        target = step_device(devices, track.view.selected_device, direction)
        if target is not None:
            self.song().view.select_device(target)

    def _resize(self, direction):
        if self._link.clip is None:
            return
        start, end = self._link.loop()
        steps = true_step_count(start, end)
        target = longer_steps(steps) if direction > 0 else shorter_steps(steps)
        if target is None:
            self._say('Clip is %s, the %s' % (bars_text(steps),
                                              'longest' if direction > 0 else 'shortest'))
            return
        try:
            self._link.set_loop_steps(target)
        except Exception:
            self._log_exception('set clip length')
            return
        self._say('Clip length %s (%d steps)' % (bars_text(target), target))
        self._clamp_page()
        self._draw()

    # ---------------------------------------------------------------- teardown

    def disconnect(self):
        self._ready = False
        for owner, name, callback in self._song_listeners:
            try:
                if getattr(owner, '%s_has_listener' % name)(callback):
                    getattr(owner, 'remove_%s_listener' % name)(callback)
            except Exception:
                pass
        self._song_listeners = []
        try:
            self._link.detach()
        except Exception:
            pass
        try:
            self._leds.all_off()
        except Exception:
            self._log_exception('disconnect: LEDs off')
        try:
            MVave_SMC_STEPSEQ._active_instances.remove(self)
        except ValueError:
            pass
        try:
            super(MVave_SMC_STEPSEQ, self).disconnect()
        except Exception:
            self._log_exception('disconnect')
