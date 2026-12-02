# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The controller's editor protocol, as far as this script uses it: reading the
# live-settings block (preset, PAD BANK, VELOCITY) and writing one byte of it.
# Facts: docs/HARDWARE.md 7 and 8. Pure functions, no Live imports.
#
# An 8-bit packet travels inside SysEx as one little-endian bit stream cut
# into 7-bit bytes. Every packet starts 00 59, which is why every message
# starts F0 00 32: that is packed head, not a manufacturer ID.

HEAD = (0x00, 0x59)
CMD_WRITE = 0x22
CMD_READ = 0x23

STATE_MEMORY = 4                # the 12-byte live-settings block
STATE_SIZE = 12
PRESET_OFFSET = 0x0A
BANK_OFFSET = 0x0B

# Positions in an unpacked state reply (docs/HARDWARE.md 7.1).
REPLY_VELOCITY = 22
REPLY_PRESET = 24
REPLY_BANK = 25

REPLY_PREFIX = (0xF0, 0x00, 0x32, 0x0D, 0x21, 0x01)
REPLY_LENGTH = 33
DEVICE_PREFIX = (0xF0, 0x00, 0x32)


def pack(data):
    """8-bit bytes -> 7-bit bytes, low bits first; a partial last group is
    sent zero-padded."""
    out = []
    acc = 0
    bits = 0
    for byte in data:
        acc |= (byte & 0xFF) << bits
        bits += 8
        while bits >= 7:
            out.append(acc & 0x7F)
            acc >>= 7
            bits -= 7
    if bits:
        out.append(acc & 0x7F)
    return out


def unpack(data):
    """7-bit bytes -> 8-bit bytes; leftover bits that don't fill a byte are dropped."""
    out = []
    acc = 0
    bits = 0
    for byte in data:
        acc |= (byte & 0x7F) << bits
        bits += 7
        if bits >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            bits -= 8
    return out


def checksum(payload):
    return ~sum(payload) & 0xFF


def _le(value, size):
    return [(value >> (8 * i)) & 0xFF for i in range(size)]


def packet(command, payload):
    payload = list(payload)
    return list(HEAD) + [command] + _le(len(payload), 3) + payload + [checksum(payload)]


def message(command, payload):
    """A complete SysEx message (a tuple, ready for _send_midi)."""
    return tuple([0xF0] + pack(packet(command, payload)) + [0xF7])


def memory_payload(memory, address, count, data=()):
    return [memory] + _le(address, 4) + _le(count, 3) + list(data)


STATE_REQUEST = message(CMD_READ, memory_payload(STATE_MEMORY, 0, STATE_SIZE))


def state_write(offset, value):
    """Write one byte of the state block (docs/HARDWARE.md 7.4)."""
    return message(CMD_WRITE, memory_payload(STATE_MEMORY, offset, 1, [value]))


def is_device_sysex(midi_bytes):
    return tuple(midi_bytes[:3]) == DEVICE_PREFIX


def is_state_reply(midi_bytes):
    return len(midi_bytes) == REPLY_LENGTH and tuple(midi_bytes[:6]) == REPLY_PREFIX


def read_state(midi_bytes):
    """(preset, bank, velocity setting) from a state reply, or None if the
    message isn't one. Reads the unpacked bytes only: the packed ones move
    with more than the state."""
    if not is_state_reply(midi_bytes):
        return None
    body = unpack(midi_bytes[1:-1])
    if len(body) <= REPLY_BANK:
        return None
    return body[REPLY_PRESET], body[REPLY_BANK], body[REPLY_VELOCITY]
