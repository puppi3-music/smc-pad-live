# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Stand-in for Live's `Live` module, for the test suite only.
#
# Two halves:
#   - the module API the scripts call (Application, MidiMap, Clip), and
#   - fake Live objects (song, tracks, slots, clips, devices) that the tests
#     build and inspect. Everything a script does to them that matters is
#     appended to a shared `events` list, so tests assert on what happened.
#
# Listeners work like Live's: add_<prop>_listener / remove_<prop>_listener /
# <prop>_has_listener exist only for the properties an object declares, and
# removing a listener that was never added raises.

MISSING = object()


class Observable(object):
    """An object with Live-style property listeners."""

    def __init__(self, listenable=(), events=None):
        object.__setattr__(self, '_listenable', set(listenable))
        object.__setattr__(self, '_listeners', {})
        object.__setattr__(self, 'events', events if events is not None else [])

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)
        listenable = self.__dict__.get('_listenable', ())
        for prefix, method in (('add_', self._add_listener), ('remove_', self._remove_listener)):
            if name.startswith(prefix) and name.endswith('_listener'):
                prop = name[len(prefix):-len('_listener')]
                if prop in listenable:
                    return lambda fn, _p=prop, _m=method: _m(_p, fn)
        if name.endswith('_has_listener'):
            prop = name[:-len('_has_listener')]
            if prop in listenable:
                return lambda fn, _p=prop: fn in self._listeners.get(_p, [])
        raise AttributeError('%s has no attribute %r' % (type(self).__name__, name))

    def __setattr__(self, name, value):
        old = self.__dict__.get(name, MISSING)
        object.__setattr__(self, name, value)
        if name in self.__dict__.get('_listenable', ()) and old is not MISSING and old != value:
            self.notify(name)

    def _add_listener(self, prop, fn):
        found = self._listeners.setdefault(prop, [])
        if fn in found:
            raise RuntimeError('listener already added to %s' % prop)
        found.append(fn)

    def _remove_listener(self, prop, fn):
        found = self._listeners.get(prop, [])
        if fn not in found:
            raise RuntimeError('listener not connected to %s' % prop)
        found.remove(fn)

    def notify(self, prop):
        for fn in list(self._listeners.get(prop, [])):
            fn()

    def listener_count(self, prop=None):
        if prop is not None:
            return len(self._listeners.get(prop, []))
        return sum(len(fns) for fns in self._listeners.values())


# ------------------------------------------------------------------ devices

class DeviceParameter(Observable):

    def __init__(self, name, value=0.0, min=0.0, max=1.0, quantized=False, enabled=True,
                 raises=False, events=None):
        Observable.__init__(self, ('value',), events)
        self.name = name
        self.min = min
        self.max = max
        self.is_quantized = quantized
        self.is_enabled = enabled
        self.raises_on_write = raises
        object.__setattr__(self, '_value', value)

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, new):
        if self.raises_on_write:
            raise RuntimeError('parameter %s cannot be written' % self.name)
        if not self.min <= new <= self.max:
            raise ValueError('%s out of range' % self.name)
        changed = new != self._value
        object.__setattr__(self, '_value', new)
        self.events.append(('parameter', self.name, new))
        if changed:
            self.notify('value')

    def str_for_value(self, value):
        return str(value)


class Chain(Observable):

    def __init__(self, name='Chain', devices=(), events=None):
        Observable.__init__(self, ('devices',), events)
        self.name = name
        self.devices = list(devices)
        self.canonical_parent = None
        for device in self.devices:
            device.canonical_parent = self


class DrumPad(Observable):

    def __init__(self, note, name='', chains=(), events=None):
        Observable.__init__(self, ('name', 'chains', 'mute', 'solo'), events)
        self.note = note
        self.name = name
        self.chains = list(chains)
        self.mute = False
        self.solo = False
        self.canonical_parent = None


class DeviceView(Observable):

    def __init__(self, events=None):
        Observable.__init__(self, ('selected_drum_pad', 'selected_chain'), events)
        self.selected_drum_pad = None
        self.selected_chain = None


class Device(Observable):
    """A device. `parameters` is a list of DeviceParameter; Device On first,
    as in Live. `bank_table` False drops Live's parameter bank table."""

    def __init__(self, name='Device', class_name='PluginDevice', parameters=None, chains=(),
                 drum=False, events=None, bank_table=True):
        Observable.__init__(self, ('name', 'parameters', 'chains', 'drum_pads'), events)
        self.name = name
        self.class_name = class_name
        if parameters is None:
            parameters = [DeviceParameter('Device On', 1.0, 0.0, 1.0, True, events=self.events)]
        self.parameters = list(parameters)
        self.chains = list(chains)
        for chain in self.chains:
            chain.canonical_parent = self
        self.can_have_chains = bool(chains) or drum
        self.can_have_drum_pads = drum
        self.drum_pads = [DrumPad(n, events=self.events) for n in range(128)] if drum else []
        for pad in self.drum_pads:
            pad.canonical_parent = self
        self.view = DeviceView(self.events)
        self.canonical_parent = None
        if bank_table:
            self.bank_table = True


def drum_rack(name='Drum Rack', events=None, loaded=None):
    """A Drum Rack with 128 pads; `loaded` maps note -> (pad name, [devices])."""
    events = events if events is not None else []
    rack = Device(name, 'DrumGroupDevice', drum=True, events=events)
    for note, (pad_name, devices) in (loaded or {}).items():
        pad = rack.drum_pads[note]
        pad.name = pad_name
        chain = Chain(pad_name, devices, events)
        chain.canonical_parent = pad
        for device in devices:
            device.canonical_parent = chain
        pad.chains = [chain]
    return rack


def chord_device(events=None, with_scale=True, on=True):
    """Live's Chord (MIDI effect), with the parameters ChordDevices reads."""
    events = events if events is not None else []
    params = [DeviceParameter('Device On', 1.0 if on else 0.0, 0.0, 1.0, True, events=events)]
    if with_scale:
        params.append(DeviceParameter('Use Current Scale', 0.0, 0.0, 1.0, True, events=events))
        for n in range(1, 7):
            params.append(DeviceParameter('Shift%d Scale Degrees' % n, 0, -7, 7, True,
                                          events=events))
    return Device('Chord', 'MidiChord', params, events=events)


# ------------------------------------------------------------- clips, slots

class Note(object):
    """One note as the extended note API returns it."""

    def __init__(self, pitch, start_time, duration, velocity, mute, note_id):
        self.pitch = pitch
        self.start_time = start_time
        self.duration = duration
        self.velocity = velocity
        self.mute = mute
        self.note_id = note_id


NOTE_API = ('get_notes_extended', 'add_new_notes', 'remove_notes_by_id',
            'remove_notes_extended')


class Clip(Observable):
    """A clip in a slot (`slot` is its parent) or, with `arrangement` True,
    in the Arrangement (`slot` is then the track). `note_api` False is a
    clip from before Live 11: no extended note API."""

    def __init__(self, slot=None, length=4.0, midi=True, events=None, note_api=True,
                 arrangement=False):
        Observable.__init__(self, ('playing_status', 'is_recording', 'name', 'notes',
                                   'playing_position', 'loop_start', 'loop_end',
                                   'end_marker'), events)
        object.__setattr__(self, '_deleted', False)
        object.__setattr__(self, '_note_api', note_api)
        object.__setattr__(self, '_notes', [])
        object.__setattr__(self, '_next_id', 1)
        self.canonical_parent = slot
        self.is_arrangement_clip = arrangement
        self.name = ''
        self.length = float(length)
        self.loop_start = 0.0
        self.loop_end = float(length)
        self.end_marker = float(length)
        self.is_midi_clip = midi
        self.is_audio_clip = not midi
        self.is_playing = False
        self.is_recording = False
        self.is_triggered = False
        self.will_record_on_start = False
        self.playing_position = 0.0

    def __getattribute__(self, name):
        own = object.__getattribute__(self, '__dict__')
        if not name.startswith('_') and own.get('_deleted'):
            raise RuntimeError('Clip was deleted')
        if name in NOTE_API and not own.get('_note_api', True):
            raise AttributeError(name)
        return object.__getattribute__(self, name)

    def __eq__(self, other):
        # Live's deleted objects compare equal to None.
        if other is None:
            return object.__getattribute__(self, '__dict__').get('_deleted', False)
        return self is other

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return id(self)

    # -- extended note API (Live 11+)
    def get_notes_extended(self, from_pitch, pitch_span, from_time, time_span):
        return [n for n in self._notes
                if from_pitch <= n.pitch < from_pitch + pitch_span
                and from_time <= n.start_time < from_time + time_span]

    def add_new_notes(self, specs):
        ids = []
        for spec in specs:
            note = Note(spec.pitch, spec.start_time, spec.duration, spec.velocity,
                        getattr(spec, 'mute', False), self._next_id)
            object.__setattr__(self, '_next_id', self._next_id + 1)
            self._notes.append(note)
            ids.append(note.note_id)
        self.events.append(('add notes', self, len(ids)))
        self.notify('notes')
        return ids

    def remove_notes_by_id(self, ids):
        ids = set(ids)
        self._notes[:] = [n for n in self._notes if n.note_id not in ids]
        self.events.append(('remove notes', self, len(ids)))
        self.notify('notes')

    def remove_notes_extended(self, from_pitch, pitch_span, from_time, time_span):
        gone = set(n.note_id for n in self.get_notes_extended(from_pitch, pitch_span,
                                                                from_time, time_span))
        self.remove_notes_by_id(gone)

    # -- tests only
    def add_note(self, pitch, start, duration=0.25, velocity=100):
        """A note added from outside the script (the mouse)."""
        return self.add_new_notes([MidiNoteSpecification(pitch, start, duration, velocity)])[0]

    def note_list(self):
        """(pitch, start, duration, velocity) of every note, sorted."""
        return sorted((n.pitch, n.start_time, n.duration, n.velocity) for n in self._notes)

    def delete(self):
        object.__setattr__(self, '_deleted', True)

    def set_state(self, playing=False, recording=False, triggered=False, record_on_start=False):
        self.is_playing = playing
        self.is_recording = recording
        self.is_triggered = triggered
        self.will_record_on_start = record_on_start
        self.notify('playing_status')

    def set_fire_button_state(self, state):
        self.events.append(('clip fire button', self, bool(state)))

    def fire(self):
        self.events.append(('clip fire', self))

    def stop(self):
        self.events.append(('clip stop', self))


class ClipSlot(Observable):
    """`refuse` makes create_clip raise with nothing made; `raise_after`
    makes it raise after making the clip."""

    def __init__(self, track, events=None):
        Observable.__init__(self, ('has_clip', 'is_triggered', 'playing_status'), events)
        self.canonical_parent = track
        self.clip = None
        self.is_triggered = False
        self.is_playing = False
        self.is_recording = False
        self.will_record_on_start = False
        self.has_stop_button = True
        self.refuse = False
        self.raise_after = False

    @property
    def has_clip(self):
        return self.clip is not None

    def put_clip(self, length=4.0, midi=True, note_api=True):
        self.clip = Clip(self, length, midi, self.events, note_api)
        self.notify('has_clip')
        return self.clip

    def create_clip(self, length):
        if self.refuse:
            raise RuntimeError('cannot create clip here')
        if self.clip is not None:
            raise RuntimeError('slot already has a clip')
        self.put_clip(length, True)
        self.events.append(('create clip', self, float(length)))
        if self.raise_after:
            raise RuntimeError('created, but raised')
        return self.clip

    def set_state(self, triggered=False, playing=False, recording=False, record_on_start=False):
        self.is_triggered = triggered
        self.is_playing = playing
        self.is_recording = recording
        self.will_record_on_start = record_on_start
        self.notify('playing_status')

    def set_fire_button_state(self, state):
        self.events.append(('slot fire button', self, bool(state)))
        if state and self.clip is None:
            # Live's default press on an empty slot.
            track = self.canonical_parent
            if getattr(track, 'arm', False):
                self.events.append(('record into slot', self))
            else:
                track.stop_all_clips()

    def fire(self):
        self.events.append(('slot fire', self))


# ------------------------------------------------------------------- tracks

class TrackView(Observable):

    def __init__(self, events=None):
        Observable.__init__(self, ('selected_device',), events)
        self.selected_device = None


class Track(Observable):
    """kind: 'midi', 'audio', 'group', 'return' or 'master'."""

    def __init__(self, name='Track', kind='midi', devices=(), events=None, insert_api=True):
        Observable.__init__(self, ('arm', 'mute', 'solo', 'current_monitoring_state', 'devices',
                                   'name', 'fired_slot_index', 'playing_slot_index',
                                   'color'), events)
        self.name = name
        self.kind = kind
        self.has_midi_input = kind == 'midi'
        self.has_audio_input = kind == 'audio'
        self.can_be_armed = kind in ('midi', 'audio')
        self.is_foldable = kind == 'group'
        self.arm = False
        self.mute = False
        self.solo = False
        self.current_monitoring_state = 1     # Auto
        self.fired_slot_index = -1
        self.playing_slot_index = -1
        self.color = 0
        self.devices = list(devices)
        for device in self.devices:
            device.canonical_parent = self
        self.view = TrackView(self.events)
        self.clip_slots = []
        self.canonical_parent = None
        self.chord_has_scale = True     # False: the Chord it inserts lacks scale degrees
        if insert_api:
            self.insert_device = self._insert_device

    def _insert_device(self, name, index=None):
        if name != 'Chord':
            raise RuntimeError('unknown device %s' % name)
        device = chord_device(self.events, with_scale=self.chord_has_scale)
        device.canonical_parent = self
        devices = list(self.devices)
        devices.insert(len(devices) if index is None else index, device)
        self.devices = devices
        self.events.append(('insert device', self, name, index))
        return device

    def stop_all_clips(self, quantized=True):
        self.events.append(('stop track clips', self))


# --------------------------------------------------------------------- song

class Scene(Observable):

    def __init__(self, song, events=None):
        Observable.__init__(self, ('name',), events)
        self.name = ''
        self.canonical_parent = song

    @property
    def clip_slots(self):
        index = self.canonical_parent.scenes.index(self)
        return [t.clip_slots[index] for t in self.canonical_parent.tracks]


class SongView(Observable):

    def __init__(self, song, events=None):
        Observable.__init__(self, ('selected_track', 'selected_scene', 'detail_clip',
                                   'highlighted_clip_slot'), events)
        self._song = song
        self.selected_track = None
        self.selected_scene = None
        self.detail_clip = None
        self.highlighted_clip_slot = None

    def select_device(self, device, should_focus=True):
        self.events.append(('select device', device))
        track = device
        while track is not None and not isinstance(track, Track):
            track = getattr(track, 'canonical_parent', None)
        if track is not None:
            track.view.selected_device = device


# Live 12's scale names and intervals (a subset is enough for the fakes).
SCALE_INTERVALS = {
    'Major': (0, 2, 4, 5, 7, 9, 11),
    'Minor': (0, 2, 3, 5, 7, 8, 10),
    'Dorian': (0, 2, 3, 5, 7, 9, 10),
    'Mixolydian': (0, 2, 4, 5, 7, 9, 10),
    'Lydian': (0, 2, 4, 6, 7, 9, 11),
    'Phrygian': (0, 1, 3, 5, 7, 8, 10),
    'Locrian': (0, 1, 3, 5, 6, 8, 10),
    'Harmonic Minor': (0, 2, 3, 5, 7, 8, 11),
    'Melodic Minor': (0, 2, 3, 5, 7, 9, 11),
    'Major Pentatonic': (0, 2, 4, 7, 9),
    'Minor Pentatonic': (0, 3, 5, 7, 10),
    'Minor Blues': (0, 3, 5, 6, 7, 10),
}


class Song(Observable):
    """`scale_api` False is a Live before 12: no root note or scale at all."""

    def __init__(self, events=None, scale_api=True):
        listenable = ['is_playing', 'record_mode', 'session_record', 'tracks', 'visible_tracks',
                      'return_tracks', 'scenes', 'signature_numerator', 'signature_denominator',
                      'current_song_time', 'tempo', 'session_record_status']
        if scale_api:
            listenable += ['root_note', 'scale_name', 'scale_intervals']
        Observable.__init__(self, listenable, events)
        self.is_playing = False
        self.record_mode = False
        self.session_record = False
        self.signature_numerator = 4
        self.signature_denominator = 4
        self.current_song_time = 0.0
        self.tempo = 120.0
        self.select_on_launch = True
        self.tracks = []
        self.return_tracks = []
        self.master_track = Track('Master', 'master', events=self.events, insert_api=False)
        self.scenes = []
        self.view = SongView(self, self.events)
        if scale_api:
            self.root_note = 0
            object.__setattr__(self, '_scale_name', 'Major')
            self.scale_intervals = SCALE_INTERVALS['Major']

    # Setting scale_name also sets the intervals, as Live does.
    def __setattr__(self, name, value):
        if name == 'scale_name':
            if value not in SCALE_INTERVALS:
                raise RuntimeError('unknown scale %r' % value)
            self.events.append(('set scale', value))
            self.set_scale(value, SCALE_INTERVALS[value])
            return
        if name == 'root_note' and 'root_note' in self.__dict__:
            self.events.append(('set root', value))
        Observable.__setattr__(self, name, value)

    @property
    def scale_name(self):
        if 'scale_intervals' not in self.__dict__:
            raise AttributeError('scale_name')
        return self._scale_name

    def set_scale(self, name, intervals):
        """Live's own change of scale (the user picked one in Live)."""
        changed = name != self.__dict__.get('_scale_name')
        object.__setattr__(self, '_scale_name', name)
        Observable.__setattr__(self, 'scale_intervals', tuple(intervals))
        if changed:
            self.notify('scale_name')

    @property
    def visible_tracks(self):
        return list(self.tracks)

    def start_playing(self):
        self.events.append(('start playing',))
        self.is_playing = True

    def stop_playing(self):
        self.events.append(('stop playing',))
        self.is_playing = False

    def continue_playing(self):
        self.is_playing = True

    # -------------------------------------------------- building (tests only)

    def add_track(self, name=None, kind='midi', devices=(), insert_api=True):
        track = Track(name or 'Track %d' % (len(self.tracks) + 1), kind, devices, self.events,
                      insert_api)
        track.canonical_parent = self
        for _ in self.scenes:
            track.clip_slots.append(ClipSlot(track, self.events))
        if kind == 'return':
            self.return_tracks = self.return_tracks + [track]
        else:
            self.tracks = self.tracks + [track]
        return track

    def add_scene(self):
        scene = Scene(self, self.events)
        self.scenes = self.scenes + [scene]
        for track in self.tracks:
            track.clip_slots.append(ClipSlot(track, self.events))
        return scene


def arrangement_clip(track, length=4.0):
    """A MIDI clip in the Arrangement: its parent is the track."""
    return Clip(track, length, True, track.events, arrangement=True)


def make_song(tracks=4, scenes=4, events=None, scale_api=True):
    song = Song(events, scale_api)
    for _ in range(scenes):
        song.add_scene()
    for _ in range(tracks):
        song.add_track()
    if song.tracks:
        song.view.selected_track = song.tracks[0]
    if song.scenes:
        song.view.selected_scene = song.scenes[0]
    return song


# --------------------------------------------------------- the module API

class _AppView(object):

    def __init__(self, events):
        self.events = events
        self.focused = None

    def show_view(self, name):
        self.events.append(('show view', name))
        self.focused = name

    def focus_view(self, name):
        self.show_view(name)

    def is_view_visible(self, name):
        return self.focused == name


class _Application(object):

    def __init__(self, events):
        self.view = _AppView(events)


class Application(object):
    current = _Application([])

    @staticmethod
    def get_application():
        return Application.current


class MidiMapHandle(object):
    """What build_midi_map fills in: notes/CCs forwarded to the script and
    notes translated onto another channel/number (played on the track)."""

    def __init__(self):
        self.forwarded = set()          # (kind, channel, number)
        self.translations = {}          # (kind, channel, number) -> (channel, number)

    def route(self, kind, channel, number):
        """('track', channel, number), ('script',) or ('nowhere',)."""
        key = (kind, channel, number)
        if key in self.translations:
            new_channel, new_number = self.translations[key]
            return ('track', new_channel, new_number)
        if key in self.forwarded:
            return ('script',)
        return ('nowhere',)


class MidiMap(object):

    @staticmethod
    def forward_midi_note(script_handle, midi_map_handle, channel, note):
        midi_map_handle.forwarded.add(('note', channel, note))
        return True

    @staticmethod
    def forward_midi_cc(script_handle, midi_map_handle, channel, cc):
        midi_map_handle.forwarded.add(('cc', channel, cc))
        return True


class MidiNoteSpecification(object):

    def __init__(self, pitch, start_time, duration, velocity=100, mute=False, **extra):
        self.pitch = pitch
        self.start_time = start_time
        self.duration = duration
        self.velocity = velocity
        self.mute = mute
        for key, value in extra.items():
            setattr(self, key, value)


class Clip(Clip):
    """Live.Clip is both the namespace and the class in Live."""
    MidiNoteSpecification = MidiNoteSpecification
