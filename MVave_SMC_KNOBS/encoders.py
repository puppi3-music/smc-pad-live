# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Relative encoder maths (docs/HARDWARE.md 6).
# Pure functions; Live objects are only read and written through the
# attributes Live's DeviceParameter has.


def decode(value, scheme):
    """Clicks from one relative CC value. 0 means no movement."""
    if scheme == 'twos_complement':
        return value if value < 64 else value - 128
    return value - 64


def clamp(value, low, high):
    return max(low, min(high, value))


def apply_click(parameter, steps, sweep):
    """Move a Live parameter by `steps` clicks. Returns True if it was written.
    Disabled: left alone. Quantized: one value per click. Continuous: `sweep`
    clicks across the whole range. Always clamped: writing outside the range
    raises inside a MIDI callback."""
    if not steps or not parameter.is_enabled:
        return False
    low, high = parameter.min, parameter.max
    current = parameter.value
    if parameter.is_quantized:
        target = current + steps
    else:
        target = current + steps * (high - low) / float(sweep)
    target = clamp(target, low, high)
    if target == current:
        return False
    parameter.value = target
    return True


def moved_offset(offset, steps, count, size):
    """A session-box offset after `steps`, kept within 0 .. count - size
    (never negative: the framework asserts on that)."""
    return clamp(offset + steps, 0, max(0, count - size))
