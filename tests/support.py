# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Shared set-up for the test suite: import paths, the rig that hosts a script
# against the stand-ins, and small helpers.
#
# Importing this module puts tests/standins (fake `Live` and `_Framework`),
# the repo root (the three script packages) and tools/ on sys.path.
import importlib
import os
import sys
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
for path in (os.path.join(REPO, 'tools'), REPO, os.path.join(HERE, 'standins')):
    if path not in sys.path:
        sys.path.insert(0, path)

import Live                                     # noqa: E402  (the stand-in)
from _Framework import core as framework        # noqa: E402

NOTE_ON = 0x90


class CInstance(object):
    """What Live hands a script: song, MIDI out, status bar, log."""

    def __init__(self, rig):
        self._rig = rig

    def song(self):
        return self._rig.song

    def send_midi(self, midi_bytes):
        self._rig.sent.append(tuple(midi_bytes))

    def show_message(self, text):
        self._rig.status.append(text)

    def log_message(self, text):
        self._rig.log.append(text)

    def request_rebuild_midi_map(self):
        self._rig.map_dirty = True

    def handle(self):
        return self


class Rig(object):
    """One fake Live session hosting scripts.

    sent     every MIDI message the scripts sent, as tuples
    status   every status-bar text
    log      every log line
    events   what scripts did to Live objects (fire, create clip, ...)
    """

    def __init__(self, song=None, tracks=4, scenes=4, scale_api=True):
        self.events = []
        self.sent = []
        self.status = []
        self.log = []
        self.song = song or Live.make_song(tracks, scenes, self.events, scale_api)
        if song is not None:
            self.song.events[:] = []
            self.events = self.song.events
        Live.Application.current = Live._Application(self.events)
        self.surfaces = []
        self.map_dirty = True
        self._maps = {}

    # -- loading
    def load(self, package):
        """Load a script package (e.g. 'MVave_SMC_PAD') and return its surface."""
        module = importlib.import_module(package)
        surface = module.create_instance(CInstance(self))
        self.surfaces.append(surface)
        self.map_dirty = True
        surface.refresh_state()     # Live does this once a script is up
        return surface

    def close(self):
        for surface in list(self.surfaces):
            try:
                surface.disconnect()
            except Exception:
                pass
        self.surfaces = []

    # -- MIDI in
    def midi_map(self, surface):
        if self.map_dirty or surface not in self._maps:
            self._maps = {}
            for each in self.surfaces:
                handle = Live.MidiMapHandle()
                each.build_midi_map(handle)
                self._maps[each] = handle
            self.map_dirty = False
        return self._maps[surface]

    def send(self, status, number, value):
        """A message arriving on port 3. Returns where Live sent it, per
        surface: ('script',), ('track', channel, number) or ('nowhere',)."""
        kind = 'cc' if (status & 0xF0) == 0xB0 else 'note'
        routes = []
        for surface in list(self.surfaces):
            route = self.midi_map(surface).route(kind, status & 0x0F, number)
            routes.append(route)
            if route[0] == 'script':
                surface.receive_midi((status, number, value))
            elif route[0] == 'track':
                self.events.append(('track note', route[1], route[2], value))
        return routes

    def sysex(self, message, surfaces=None):
        """A SysEx message arriving: Live hands every one to the scripts on
        that port, with no MIDI map involved (default: every surface)."""
        for surface in list(self.surfaces if surfaces is None else surfaces):
            surface.receive_midi(tuple(message))

    def press(self, note, channel=0, velocity=127):
        return self.send(NOTE_ON | channel, note, velocity)

    def release(self, note, channel=0):
        return self.send(NOTE_ON | channel, note, 0)

    def tap(self, note, channel=0):
        self.press(note, channel)
        self.release(note, channel)

    # -- time
    def tick(self, count=1):
        for _ in range(count):
            for surface in list(self.surfaces):
                surface.update_display()

    # -- reading output
    def clear(self):
        del self.sent[:]
        del self.status[:]
        del self.log[:]
        del self.events[:]

    def leds(self, sent=None):
        """LED number -> last colour sent on the button channel."""
        state = {}
        for message in (self.sent if sent is None else sent):
            if len(message) == 3 and message[0] == NOTE_ON:
                state[message[1]] = message[2]
        return state

    def notes_sent(self):
        return [m for m in self.sent if len(m) == 3 and (m[0] & 0xF0) == NOTE_ON]

    def events_of(self, kind):
        return [e for e in self.events if e[0] == kind]

    def control(self, surface, name):
        for control in surface.controls():
            if control.name == name:
                return control
        raise KeyError(name)


@contextmanager
def patched(target, name, value):
    """Temporarily set target.name (a module setting, a class attribute)."""
    missing = object()
    old = getattr(target, name, missing)
    setattr(target, name, value)
    try:
        yield
    finally:
        if old is missing:
            delattr(target, name)
        else:
            setattr(target, name, old)


@contextmanager
def removed(cls, name):
    """Temporarily remove an attribute from a class (an API Live lacks)."""
    old = cls.__dict__[name]
    delattr(cls, name)
    try:
        yield
    finally:
        setattr(cls, name, old)


@contextmanager
def hook(name, value=True):
    with patched(framework.Hooks, name, value):
        yield


class Recorder(object):
    """Stands in for a sibling script: records every call made on it."""

    def __init__(self, log, raises=()):
        self._log = log
        self._raises = set(raises)

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)

        def call(*a):
            self._log.append((name,) + a)
            if name in self._raises:
                raise RuntimeError('%s failed' % name)
        return call


@contextmanager
def fake_sibling(package, instances):
    """Make `package.surface._active_instances` (what one script reads of
    another) hold `instances` without importing the real sibling."""
    import types
    saved = dict((k, sys.modules.get(k)) for k in (package, package + '.surface'))
    cls = type(package, (object,), {'_active_instances': list(instances)})
    pkg = types.ModuleType(package)
    pkg.__path__ = []
    mod = types.ModuleType(package + '.surface')
    setattr(mod, package, cls)
    setattr(pkg, package, mod)
    sys.modules[package] = pkg
    sys.modules[package + '.surface'] = mod
    try:
        yield cls
    finally:
        for key, value in saved.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value


def module(name):
    return importlib.import_module(name)


def live_listener_count(song):
    """Listeners on every Live object in the song: what a disconnect must
    leave at zero."""
    objects = [song, song.view, song.master_track, song.master_track.view]
    for track in list(song.tracks) + list(song.return_tracks):
        objects += [track, track.view] + list(track.devices)
        for slot in track.clip_slots:
            objects.append(slot)
            if slot.clip is not None:
                objects.append(slot.clip)
    return sum(o.listener_count() for o in objects)


class PadCase(object):
    """Mixin for unittest cases that host the PAD script on a fresh rig.
    Set up the song in `build(song)`; `self.pad` is loaded after it."""

    load_on_setup = True

    def setUp(self):
        self.rig = Rig()
        self.song = self.rig.song
        self.build(self.song)
        self.pad = self.rig.load('MVave_SMC_PAD') if self.load_on_setup else None
        self.addCleanup(self.rig.close)

    def build(self, song):
        pass

    def load(self):
        self.pad = self.rig.load('MVave_SMC_PAD')
        return self.pad

    def faults(self, text=''):
        return [line for line in self.rig.log if 'failed' in line and text in line]
