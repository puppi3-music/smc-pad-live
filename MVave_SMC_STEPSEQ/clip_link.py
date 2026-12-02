# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The bound MIDI clip: its listeners and every read and write of its notes.
# The clip is the only state; nothing here keeps
# a copy of the pattern.
from .settings import STEP_BEATS
from .steps import to_step, step_time

try:
    import Live
except ImportError:             # outside Live (tests)
    Live = None

# (listener name, required). A missing optional one is logged once.
_LISTENERS = (('notes', True), ('playing_position', True), ('playing_status', True),
              ('loop_start', False), ('loop_end', False))


def alive(clip):
    """False for None and for a clip Live has deleted."""
    if clip is None:
        return False
    try:
        clip.name
        return clip != None     # deleted Live objects compare equal to None
    except Exception:
        return False


def has_note_api(clip):
    return (hasattr(clip, 'get_notes_extended') and hasattr(clip, 'add_new_notes')
            and _note_spec() is not None)


def _note_spec():
    try:
        return Live.Clip.MidiNoteSpecification
    except Exception:
        return None


def clip_track(clip):
    """The track a clip lives on: a Session clip's slot's parent, or an
    Arrangement clip's own parent."""
    parent = clip.canonical_parent
    if hasattr(parent, 'has_clip'):
        return parent.canonical_parent
    return parent


def is_launchable(clip):
    """A Session clip (an Arrangement clip has no slot to fire from)."""
    if not alive(clip) or getattr(clip, 'is_arrangement_clip', False):
        return False
    return hasattr(clip.canonical_parent, 'has_clip')


def describe(clip):
    try:
        return '"%s" on track "%s"' % (clip.name, clip_track(clip).name)
    except Exception:
        return 'a clip'


class ClipLink(object):
    """Holds the bound clip and the callbacks attached to it."""

    def __init__(self, on_notes, on_position, on_status, on_loop, note_once):
        self.clip = None
        self._callbacks = {'notes': on_notes, 'playing_position': on_position,
                           'playing_status': on_status, 'loop_start': on_loop,
                           'loop_end': on_loop}
        self._note_once = note_once     # log a plain message once
        self._attached = []

    def attach(self, clip):
        """Unbind the old clip, bind `clip` (may be None)."""
        self.detach()
        self.clip = clip
        if clip is None:
            return
        for name, required in _LISTENERS:
            adder = getattr(clip, 'add_%s_listener' % name, None)
            if adder is None:
                if required:
                    raise AttributeError('clip has no %s listener' % name)
                self._note_once('this Live has no clip %s listener; a dragged loop brace '
                                'will not move the grid' % name)
                continue
            adder(self._callbacks[name])
            self._attached.append(name)

    def detach(self):
        """Remove our listeners. Survives a deleted clip (Live has dropped them)."""
        clip, names = self.clip, self._attached
        self.clip = None
        self._attached = []
        if clip is None:
            return
        for name in names:
            try:
                callback = self._callbacks[name]
                if getattr(clip, '%s_has_listener' % name)(callback):
                    getattr(clip, 'remove_%s_listener' % name)(callback)
            except Exception:
                return          # deleted: every further read raises too

    # ------------------------------------------------------------ loop

    def loop(self):
        """(loop start, loop end) of the bound clip."""
        clip = self.clip
        return clip.loop_start, clip.loop_end

    # ------------------------------------------------------------ notes

    def note_steps(self, low_pitch, span, first_step, steps):
        """{pitch: set of steps} for notes of `span` pitches from `low_pitch`
        starting in steps [first_step, first_step + steps)."""
        start, end = self.loop()
        t0 = step_time(first_step, start)
        found = {}
        notes = self.clip.get_notes_extended(low_pitch, span, t0 - 1e-4,
                                             steps * STEP_BEATS + 2e-4)
        for note in notes:
            step = to_step(note.start_time, start)
            if first_step <= step < first_step + steps:
                found.setdefault(note.pitch, set()).add(step)
        return found

    def toggle(self, pitch, step, velocity):
        """Remove the notes of `pitch` starting in the step's window, or add
        one there. True if a note was added (spec 5.1)."""
        clip = self.clip
        start, end = self.loop()
        t0 = step_time(step, start)
        notes = clip.get_notes_extended(pitch, 1, t0 - 1e-4, STEP_BEATS + 2e-4)
        hits = [n for n in notes if to_step(n.start_time, start) == step]
        if hits:
            if hasattr(clip, 'remove_notes_by_id'):
                clip.remove_notes_by_id([n.note_id for n in hits])
            else:
                for n in hits:
                    clip.remove_notes_extended(pitch, 1, n.start_time, 1e-4)
            return False
        spec = _note_spec()(pitch=pitch, start_time=t0, duration=STEP_BEATS,
                            velocity=velocity, mute=False)
        clip.add_new_notes((spec,))
        return True

    # ------------------------------------------------------------ length

    def set_loop_steps(self, steps):
        """Loop end = loop start + steps, keeping the end marker at or past
        the loop end at every moment (spec 6.7)."""
        clip = self.clip
        new_end = clip.loop_start + steps * STEP_BEATS
        if new_end > clip.loop_end:
            if clip.end_marker < new_end:
                clip.end_marker = new_end
            clip.loop_end = new_end
        else:
            clip.loop_end = new_end
            if clip.end_marker > new_end:
                clip.end_marker = new_end
