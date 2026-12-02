# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# When to ask the controller for its state, and the startup move that puts it
# on a known layout. Pure logic: the surface feeds in
# ticks, hints and readings and does the sending.


class PollClock(object):
    """Decides on each display tick (and on each layout hint) whether to send
    the state request. Polling is quiet (every few ticks) except while the
    startup move is running and for a while after a detected switch."""

    def __init__(self, every, fast_ticks):
        self._every = every
        self._fast_ticks = fast_ticks
        self._fast_left = 0
        self._quiet = 0             # ticks since the last ask
        self._hint_spent = False    # a hint has asked since the last tick

    def start_fast(self):
        self._fast_left = self._fast_ticks

    def tick(self, urgent):
        """A display tick. `urgent`: poll every tick regardless (startup move).
        Returns True when a request should go out now."""
        self._hint_spent = False
        if urgent or self._fast_left > 0:
            if self._fast_left > 0:
                self._fast_left -= 1
            return self._asked()
        self._quiet += 1
        if self._quiet >= self._every:
            return self._asked()
        return False

    def hint(self):
        """A layout hint. True at most once between two ticks."""
        if self._hint_spent:
            return False
        self._hint_spent = True
        return self._asked()

    def _asked(self):
        self._quiet = 0
        return True


class StartupMove(object):
    """Moves the controller to the target preset, then the target bank, one
    write per reply, giving up after `limit` writes. A target of None is
    left alone."""

    def __init__(self, preset, bank, limit):
        self._preset = preset
        self._bank = bank
        self._limit = limit
        self._writes = 0
        self.done = preset is None and bank is None
        self.gave_up = False

    def on_reply(self, preset, bank):
        """Returns ('preset' | 'bank', value) to write now, or None. When it
        returns None the move is over and this reply's reading counts."""
        if self.done:
            return None
        wanted = None
        if self._preset is not None and preset != self._preset:
            wanted = ('preset', self._preset)
        elif self._bank is not None and bank != self._bank:
            wanted = ('bank', self._bank)
        if wanted is None:
            self.done = True
            return None
        if self._writes >= self._limit:
            self.done = True
            self.gave_up = True
            return None
        self._writes += 1
        return wanted


class Readings(object):
    """The last preset/bank and VELOCITY readings, and whether each is the
    first since load."""

    def __init__(self):
        self.layout = None
        self.velocity = None

    def new_layout(self, layout):
        """Returns (changed, first)."""
        if layout == self.layout:
            return False, False
        first = self.layout is None
        self.layout = layout
        return True, first

    def new_velocity(self, velocity):
        """Returns (changed, first)."""
        if velocity == self.velocity:
            return False, False
        first = self.velocity is None
        self.velocity = velocity
        return True, first
