# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Which controller layouts can send which number (docs/HARDWARE.md 3.6,
# 3.7). A layout is (preset, bank), both from 0. A
# number the current layout can't send means the user has switched, so the
# state is read at once instead of at the next poll.
#
# These numbers must match the PAD and STEPSEQ maps; the test suite checks.

BANKS = (0, 1)


def _both(preset):
    return [(preset, bank) for bank in BANKS]


def _build():
    table = {}

    def add(kind, numbers, layouts):
        for number in numbers:
            table.setdefault((kind, number), set()).update(layouts)

    rng = lambda lo, hi: range(lo, hi + 1)
    add('note', rng(1, 16), [(0, 0)])
    add('note', rng(49, 64), [(0, 1)])
    add('note', rng(101, 116), [(1, 0)])
    add('note', rng(117, 121), _both(1))
    add('note', rng(85, 100), [(2, 0)])
    add('note', rng(22, 37), [(2, 1)])
    add('note', rng(65, 80), [(3, 0)])
    add('note', list(rng(38, 48)) + list(rng(81, 84)) + [122], [(3, 1)])
    add('note', rng(17, 21), _both(0) + _both(2) + _both(3))
    add('cc', rng(1, 14), _both(0) + _both(1))
    add('cc', rng(15, 16), _both(1))
    add('cc', rng(17, 18), _both(0))
    add('cc', rng(21, 36), _both(2) + _both(3))
    return dict((key, frozenset(value)) for key, value in table.items())


SENDERS = _build()


def senders(kind, number):
    """The layouts that send this note or CC; None if it isn't in the table."""
    return SENDERS.get((kind, number))


def is_switch_hint(kind, number, layout):
    """True if the controller must have left `layout`: `number` is in the
    table and `layout` doesn't send it. False before the first reading."""
    if layout is None:
        return False
    layouts = SENDERS.get((kind, number))
    return layouts is not None and layout not in layouts
