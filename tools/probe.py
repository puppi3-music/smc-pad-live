#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
probe.py -- measure the SMC-PAD from the command line, without Live.

Opens the controller's MIDI ports itself, logs what arrives, lights pads with
note-ons and prints tables. One mode per run:

  --list       the port names, inputs and outputs
  --listen     log everything the controller sends for a while (--seconds)
  --light      light a range of numbers, hold, switch them off
  --sweep      the same, block by block (--step), to find which numbers light
  --colours    one pad through a list of velocities; you say what it shows
  --clear      switch every pad off (after a crash, or after Live quits)
  --curves     what the VELOCITY 1-4 settings change, one round per setting
  --knobs      the CC, channel and encoding of every encoder, bank by bank

The output modes send to LED numbers, not to the notes the pads play: on this
project's presets the two differ (docs/HARDWARE.md 4.2), so a pad's note
lights nothing. Off is always note-on velocity 0.

Needs Python 3.8+ with mido and python-rtmidi (tools/requirements.txt). On
Windows run tools\\run_probe.bat, which sets that up; elsewhere see the
message printed when they are missing.
"""

import argparse
import math
import sys
import time

try:
    import mido
    import rtmidi  # noqa: F401  (the backend mido opens ports with)
except ImportError:
    mido = None

SETUP_HELP = """\
The probe needs the MIDI packages in tools/requirements.txt (mido and
python-rtmidi). Set them up once:

  Windows:        tools\\run_probe.bat --list
                  (makes tools\\venv-midi on its first run; pass the probe's
                  flags to it every time)
  macOS / Linux:  python3 -m venv tools/venv-midi
                  tools/venv-midi/bin/pip install -r tools/requirements.txt
                  tools/venv-midi/bin/python tools/probe.py --list
"""

COARSE = [1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 40, 48, 60, 64, 80,
          96, 112, 127]
SEND_GAP = 0.002        # seconds between messages in a bulk send
SWEEP_GAP = 0.15        # seconds between sweep blocks
POLL = 0.001            # input polling interval
PORT_COLUMN = 22        # width of the port column in the --listen log

MODES = ('list', 'listen', 'light', 'sweep', 'colours', 'clear', 'curves',
         'knobs')
INPUT_MODES = ('listen', 'curves', 'knobs')
DROPPED_TYPES = ('aftertouch', 'polytouch')


class ProbeExit(Exception):
    """Stops the run with a message for the user (exit code 1)."""


# --------------------------------------------------------------------------
# Command line

def _int_in(low, high, offset=0):
    def convert(text):
        try:
            value = int(text)
        except ValueError:
            value = None
        if value is None or not low <= value <= high:
            raise argparse.ArgumentTypeError(
                'must be a whole number from %d to %d, not %r'
                % (low, high, text))
        return value - offset
    return convert


def _hold_time(text):
    try:
        value = float(text)
    except ValueError:
        value = None
    if value is None or math.isnan(value) or math.isinf(value) \
            or not 0 <= value <= 3600:
        raise argparse.ArgumentTypeError(
            'must be a number of seconds from 0 to 3600, not %r' % text)
    return value


def _velocity_list(text):
    word = text.strip().lower()
    if word == 'coarse':
        return list(COARSE)
    if word == 'all':
        return list(range(1, 128))
    values = []
    for part in text.split(','):
        part = part.strip()
        if not part.isdigit() or int(part) > 127:
            raise argparse.ArgumentTypeError(
                "must be 'coarse', 'all' or a comma list of 0-127, "
                'not %r' % text)
        values.append(int(part))
    return values


def build_parser():
    parser = argparse.ArgumentParser(
        prog='probe.py',
        description='Measure the SMC-PAD: list its ports, log what it sends, '
                    'light its pads. Exactly one mode per run.',
        epilog='Output modes light LED numbers, not pad notes '
               '(docs/HARDWARE.md 4.2).')
    group = parser.add_argument_group('modes (pick one)')
    modes = group.add_mutually_exclusive_group(required=True)
    modes.add_argument('--list', dest='mode', action='store_const',
                       const='list', help='print the port names')
    modes.add_argument('--listen', dest='mode', action='store_const',
                       const='listen',
                       help='log what arrives on every matching input')
    modes.add_argument('--light', dest='mode', action='store_const',
                       const='light', help='light --lo..--hi, hold, off')
    modes.add_argument('--sweep', dest='mode', action='store_const',
                       const='sweep',
                       help='light --lo..--hi in blocks of --step')
    modes.add_argument('--colours', dest='mode', action='store_const',
                       const='colours',
                       help='step one pad through --velocities')
    modes.add_argument('--clear', dest='mode', action='store_const',
                       const='clear', help='switch every pad off')
    modes.add_argument('--curves', dest='mode', action='store_const',
                       const='curves',
                       help='compare the VELOCITY 1-4 settings')
    modes.add_argument('--knobs', dest='mode', action='store_const',
                       const='knobs', help='map every encoder, bank by bank')

    opts = parser.add_argument_group('options')
    opts.add_argument('--port', help='part of the port name (any case)')
    opts.add_argument('--port2',
                      help='a second input to watch (--curves only)')
    opts.add_argument('--channel', type=_int_in(1, 16, offset=1), default=0,
                      metavar='1-16', help='MIDI channel to send on '
                      '(default 1)')
    opts.add_argument('--lo', type=_int_in(0, 127), default=0,
                      metavar='0-127', help='first number (default 0)')
    opts.add_argument('--hi', type=_int_in(0, 127), default=127,
                      metavar='0-127', help='last number (default 127)')
    opts.add_argument('--velocity', type=_int_in(0, 127), default=127,
                      metavar='0-127', help='velocity to light with '
                      '(default 127)')
    opts.add_argument('--hold', type=_hold_time, default=3.0,
                      metavar='0-3600', help='seconds to keep pads lit '
                      '(default 3)')
    opts.add_argument('--step', type=_int_in(1, 128), default=16,
                      metavar='1-128', help='sweep block size (default 16)')
    opts.add_argument('--seconds', type=_int_in(1, 86400), default=60,
                      metavar='1-86400', help='how long --listen runs '
                      '(default 60)')
    opts.add_argument('--banks', type=_int_in(1, 16), default=2,
                      metavar='1-16', help='encoder banks to map (default 2)')
    opts.add_argument('--count', type=_int_in(1, 64), default=8,
                      metavar='1-64', help='encoders per bank (default 8)')
    opts.add_argument('--note', type=_int_in(0, 127), default=0,
                      metavar='0-127', help='number --colours lights '
                      '(default 0)')
    opts.add_argument('--velocities', type=_velocity_list,
                      default=list(COARSE), metavar='LIST',
                      help="'coarse' (default), 'all', or e.g. 1,64,127")
    return parser


def parse_args(argv):
    """Parse and check every value; a bad one exits with a usage error
    before any port opens. --channel comes back as 0-15."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.mode in ('light', 'sweep') and args.lo > args.hi:
        parser.error('--lo (%d) is above --hi (%d): nothing would be sent'
                     % (args.lo, args.hi))
    return args


# --------------------------------------------------------------------------
# Choosing ports

def _listing(names):
    return '\n'.join('  ' + name for name in names) or '  (none)'


def match_ports(names, wanted, kind, take_all=False):
    """The ports among `names` whose name contains `wanted`, ignoring case.

    `kind` is 'input' or 'output' and goes into the messages. Unless
    `take_all`, exactly one must match: the probe never picks for the user.
    """
    if not names:
        raise ProbeExit('No MIDI %s ports at all. Is the controller plugged '
                        'in and awake?' % kind)
    if wanted is None:
        raise ProbeExit('This mode needs --port. The %s ports are:\n%s'
                        % (kind, _listing(names)))
    if wanted.strip().isdigit():
        raise ProbeExit(
            '--port %s is only a number. The backend numbers ports from 0 at '
            'the end of each name, so a bare number matches the wrong one. '
            'Use part of a real name. The %s ports are:\n%s'
            % (wanted, kind, _listing(names)))
    found = [name for name in names if wanted.lower() in name.lower()]
    if not found:
        raise ProbeExit("No %s port name contains '%s'. Searched the %s "
                        'ports:\n%s' % (kind, wanted, kind, _listing(names)))
    if len(found) > 1 and not take_all:
        raise ProbeExit(
            "'%s' matches %d %s ports; this mode needs exactly one. Use a "
            'longer part of the name (quoted, with the number at the end on '
            'Windows):\n%s' % (wanted, len(found), kind, _listing(found)))
    return found


def match_second(names, wanted, first):
    """--port2: one more input, exactly one match, not --port's port."""
    second = match_ports(names, wanted, 'input')[0]
    if second == first:
        raise ProbeExit("--port2 '%s' picks the same port as --port (%s)."
                        % (wanted, first))
    return second


def _busy_hint():
    if sys.platform.startswith('win'):
        return ('On Windows a MIDI port has one owner: if Live has it (a '
                'Track, Sync or Remote box ticked, or a Control Surface slot '
                'using it, even with Live stopped), close Live first.')
    return ('Ports are shared on this system, so the device or the name is '
            'wrong.')


def _open(opener, name):
    try:
        return opener(name)
    except Exception as error:      # the backend raises its own types
        raise ProbeExit('Could not open %s (%s).\n%s'
                        % (name, error, _busy_hint()))


# --------------------------------------------------------------------------
# Sending

class Output(object):
    """Sends note-ons, pacing bulk sends.

    `send(channel, number, velocity)` puts one note-on on the wire; `clock`
    and `sleep` are injectable so the pacing can be checked without a device.
    """

    def __init__(self, send, clock=time.perf_counter, sleep=time.sleep):
        self._send = send
        self._clock = clock
        self._sleep = sleep
        self._last = None

    def note(self, channel, number, velocity):
        if self._last is not None:
            due = self._last + SEND_GAP
            now = self._clock()
            while now < due:
                self._sleep(due - now)
                now = self._clock()
        self._send(channel, number, velocity)
        self._last = self._clock()

    def notes(self, channel, numbers, velocity):
        for number in numbers:
            self.note(channel, number, velocity)

    def off(self, channel, numbers):
        """Off is note-on velocity 0; the device ignores note-off."""
        self.notes(channel, numbers, 0)


def _mido_output(port):
    def send(channel, number, velocity):
        port.send(mido.Message('note_on', channel=channel, note=number,
                               velocity=velocity))
    return Output(send)


# --------------------------------------------------------------------------
# Reading

def _drain(port):
    return list(port.iter_pending())


def _ask(prompt):
    """input() that reports Ctrl+C / end of input / 'q' as None."""
    try:
        answer = input(prompt)
    except (KeyboardInterrupt, EOFError):
        print()
        return None
    if answer.strip().lower() == 'q':
        return None
    return answer


def _channel_of(msg):
    channel = getattr(msg, 'channel', None)
    return None if channel is None else channel + 1


def _number_of(msg):
    for attr in ('note', 'control'):
        if hasattr(msg, attr):
            return getattr(msg, attr)
    return None


def _value_of(msg):
    for attr in ('velocity', 'value', 'pitch', 'program'):
        if hasattr(msg, attr):
            return getattr(msg, attr)
    return None


def _distinct(values):
    seen = []
    for value in values:
        if value not in seen:
            seen.append(value)
    return seen


def _show_values(values, first):
    seen = _distinct(v for v in values if v is not None)
    if not seen:
        return '-'
    text = ' '.join(str(v) for v in seen[:first])
    if len(seen) > first:
        text += ' ... (%d distinct, %d-%d)' % (len(seen), min(seen),
                                               max(seen))
    return text


def verdict(values):
    """Name an encoder's encoding from the values it sent. Clustered, not
    exact: accelerated or doubled ticks send +-2 and must not read as
    absolute."""
    if not values:
        return '-'
    if all(abs(v - 64) <= 8 for v in values):
        return 'relative, centred'
    if all(v <= 8 or v >= 120 for v in values):
        return "relative, two's complement"
    if len(set(values)) <= 3:
        return 'relative?'
    return 'absolute'


def group_by_cc(messages):
    """[(channel 1-16, cc, [values])], most messages first."""
    groups = {}
    for msg in messages:
        if msg.type == 'control_change':
            key = (msg.channel + 1, msg.control)
            groups.setdefault(key, []).append(msg.value)
    return sorted(((ch, cc, vals) for (ch, cc), vals in groups.items()),
                  key=lambda g: (-len(g[2]), g[0], g[1]))


def group_ranges(answers):
    """[(velocity, answer)] -> [(first, last, answer)], merging consecutive
    identical answers."""
    out = []
    for velocity, answer in answers:
        if out and out[-1][2] == answer:
            out[-1] = (out[-1][0], velocity, answer)
        else:
            out.append((velocity, velocity, answer))
    return out


# --------------------------------------------------------------------------
# Modes

def run_list(args):
    print('Inputs (the controller sends to the computer on these):')
    print(_listing(mido.get_input_names()))
    print('Outputs (the computer sends to the controller on these):')
    print(_listing(mido.get_output_names()))
    print('\nThe device manual calls the second and third pairs the generic '
          'and the DAW ports.\nA pair being listed says nothing about what '
          'it carries: --listen shows that.')
    return 0


def run_listen(args):
    names = match_ports(mido.get_input_names(), args.port, 'input',
                        take_all=True)
    ports = []
    for name in names:
        try:
            ports.append((name, mido.open_input(name)))
        except Exception as error:
            print('Could not open %s (%s): in use by Live?' % (name, error))
    if not ports:
        raise ProbeExit('No input could be opened.\n' + _busy_hint())
    try:
        return _listen(ports, args.seconds)
    finally:
        for _, port in ports:
            port.close()


def _listen(ports, seconds):
    print('Watching for %d s:' % seconds)
    for name, _ in ports:
        print('  ' + name)
    print('Press every pad and button, turn every knob both ways. '
          'Ctrl+C ends early.\n')
    rows = {}
    start = time.time()
    try:
        while time.time() - start < seconds:
            got = False
            for name, port in ports:
                for msg in port.iter_pending():
                    got = True
                    if msg.type in DROPPED_TYPES:
                        continue
                    label = name if len(name) <= PORT_COLUMN \
                        else name[:PORT_COLUMN - 1] + '~'
                    print('%8.3f  %-*s  %s' % (time.time() - start,
                                               PORT_COLUMN, label, msg))
                    key = (name, msg.type, _channel_of(msg), _number_of(msg))
                    rows.setdefault(key, []).append(_value_of(msg))
            if not got:
                time.sleep(POLL)
    except KeyboardInterrupt:
        print('\nStopped.')
    print_listen_summary(rows)
    return 0


def print_listen_summary(rows):
    """`rows`: {(port, type, channel 1-16 or None, number or None): values}."""
    print('\nSummary')
    if not rows:
        print('Nothing arrived. (A control that sends nothing is a result '
              'too, but if nothing at all came, check the port.)')
        return

    def order(key):
        port, kind, channel, number = key
        return (port, kind, -1 if channel is None else channel,
                -1 if number is None else number)

    print('%-*s  %-15s %4s %6s %6s  %s' % (PORT_COLUMN, 'port', 'type', 'ch',
                                           'number', 'count', 'values'))
    for key in sorted(rows, key=order):
        port, kind, channel, number = key
        values = rows[key]
        label = port if len(port) <= PORT_COLUMN \
            else port[:PORT_COLUMN - 1] + '~'
        print('%-*s  %-15s %4s %6s %6d  %s' % (
            PORT_COLUMN, label, kind, '-' if channel is None else channel,
            '-' if number is None else number, len(values),
            _show_values(values, 10)))
    channels = sorted(set(k[2] for k in rows if k[2] is not None))
    print('\nChannels seen: %s' % (', '.join(str(c) for c in channels)
                                   or 'none'))
    if any(k[1] == 'control_change' for k in rows):
        print('CC rows: a couple of values clustered round one point means a '
              'relative encoder\n(a direction per click); a wide spread means '
              'absolute (a position).')
    if any(k[1] == 'note_on' and set(v) <= {0, 127} for k, v in rows.items()):
        print('A pad showing only 0 and 127 is a fixed-velocity pad that '
              'releases with note-on 0, not note-off.')
    print('A control with no row sent nothing on these ports; that is a '
          'result, not a fault.')


def _open_one_output(args):
    name = match_ports(mido.get_output_names(), args.port, 'output')[0]
    return name, _open(mido.open_output, name)


def run_light(args):
    name, port = _open_one_output(args)
    out = _mido_output(port)
    numbers = list(range(args.lo, args.hi + 1))
    lit = False
    try:
        print('Lighting %d-%d on channel %d at velocity %d via %s for %g s: '
              'watch the pads.' % (args.lo, args.hi, args.channel + 1,
                                   args.velocity, name, args.hold))
        lit = True
        out.notes(args.channel, numbers, args.velocity)
        time.sleep(args.hold)
    except KeyboardInterrupt:
        print('\nStopped.')
    finally:
        if lit:
            out.off(args.channel, numbers)
            print('Switched %d-%d off (note-on velocity 0).'
                  % (args.lo, args.hi))
        port.close()
    _ask('Did anything light? (These are LED numbers, not pad notes. '
         'A single pad that stayed dark: re-test it alone with --lo = --hi.) '
         'Enter to finish: ')
    return 0


def run_sweep(args):
    name, port = _open_one_output(args)
    out = _mido_output(port)
    blocks = [list(range(lo, min(lo + args.step, args.hi + 1)))
              for lo in range(args.lo, args.hi + 1, args.step)]
    done = False
    print('Sweeping %d-%d in blocks of %d on channel %d via %s.'
          % (args.lo, args.hi, args.step, args.channel + 1, name))
    try:
        for block in blocks:
            print('  %d-%d' % (block[0], block[-1]))
            out.notes(args.channel, block, args.velocity)
            time.sleep(args.hold)
            out.off(args.channel, block)
            time.sleep(SWEEP_GAP)
        done = True
    except KeyboardInterrupt:
        print('\nStopped.')
    finally:
        if not done:
            out.off(args.channel, range(args.lo, args.hi + 1))
            print('Switched %d-%d off.' % (args.lo, args.hi))
        port.close()
    _ask('Which block lit? Narrow --lo/--hi to it and re-run with --step 1. '
         'Enter to finish: ')
    return 0


def run_colours(args):
    name, port = _open_one_output(args)
    out = _mido_output(port)
    answers = []
    print('Lighting number %d on channel %d via %s, one velocity at a time.\n'
          'Type what the pad shows and Enter. Enter alone = ?, q stops.'
          % (args.note, args.channel + 1, name))
    try:
        for velocity in args.velocities:
            out.note(args.channel, args.note, velocity)
            answer = _ask('velocity %3d: ' % velocity)
            if answer is None:
                break
            answers.append((velocity, answer.strip() or '?'))
    except KeyboardInterrupt:
        print()
    finally:
        out.off(args.channel, [args.note])
        port.close()
    if not answers:
        print('Nothing recorded.')
        return 0
    print('\nVelocity -> what you saw')
    for velocity, answer in answers:
        print('  %3d  %s' % (velocity, answer))
    print('\nGrouped')
    for first, last, answer in group_ranges(answers):
        span = '%d' % first if first == last else '%d-%d' % (first, last)
        print('  %-8s %s' % (span, answer))
    return 0


def run_clear(args):
    name, port = _open_one_output(args)
    try:
        _mido_output(port).off(args.channel, range(128))
    finally:
        port.close()
    print('Sent note-on velocity 0 to 0-127 on channel %d via %s.'
          % (args.channel + 1, name))
    return 0


def run_curves(args):
    names = mido.get_input_names()
    first = match_ports(names, args.port, 'input')[0]
    chosen = [first]
    if args.port2 is not None:
        chosen.append(match_second(names, args.port2, first))
    ports = [(name, _open(mido.open_input, name)) for name in chosen]
    results = []        # (setting, {port: [velocities]}, led answer)
    try:
        for setting in range(1, 5):
            if _ask('\nVELOCITY %d: hold Shift and press pad %d, then Enter: '
                    % (setting, 8 + setting)) is None:
                break
            for _, port in ports:
                _drain(port)
            if _ask('Hit one pad about ten times, softest to hardest, then '
                    'Enter: ') is None:
                break
            hits = {}
            for name, port in ports:
                hits[name] = [m.velocity for m in _drain(port)
                              if m.type == 'note_on' and m.velocity > 0]
            led = _ask("What did that pad's own LED do? ")
            results.append((setting, hits, '' if led is None else led))
            if led is None:
                break
    except KeyboardInterrupt:
        print()
    finally:
        for _, port in ports:
            port.close()
    print_curves(results, chosen)
    return 0


def print_curves(results, names):
    if not results:
        print('Nothing gathered.')
        return
    print('\n%-8s %-*s %5s %4s %4s  %s' % ('setting', PORT_COLUMN, 'port',
                                           'hits', 'min', 'max', 'values'))
    for setting, hits, _ in results:
        for name in names:
            values = hits.get(name, [])
            if values:
                print('%-8d %-*s %5d %4d %4d  %s' % (
                    setting, PORT_COLUMN, name[:PORT_COLUMN], len(values),
                    min(values), max(values), _show_values(values, 12)))
            else:
                print('%-8d %-*s nothing received'
                      % (setting, PORT_COLUMN, name[:PORT_COLUMN]))
    print('\nLED per setting')
    for setting, _, led in results:
        print('  VELOCITY %d: %s' % (setting, led or '(no answer)'))
    print('\nIdentical figures across settings mean the setting does not '
          'reach that port,\nprobably because the preset fixes the pad\'s '
          'velocity.')


def run_knobs(args):
    name = match_ports(mido.get_input_names(), args.port, 'input')[0]
    port = _open(mido.open_input, name)
    readings = []       # (bank, encoder, [(channel, cc, values)])
    print('Mapping %d bank(s) of %d encoders on %s. q at any prompt stops.'
          % (args.banks, args.count, name))
    try:
        _map_knobs(port, args.banks, args.count, readings)
    except KeyboardInterrupt:
        print()
    finally:
        port.close()
    print_knob_report(readings)
    return 0


def _map_knobs(port, banks, count, readings):
    for bank in range(1, banks + 1):
        if _ask('\nBank %d: step KNOB BANK round to it and press Enter: '
                % bank) is None:
            return
        for encoder in range(1, count + 1):
            _drain(port)
            if _ask('  bank %d, encoder %d: rock it back and forth, '
                    'then press Enter: ' % (bank, encoder)) is None:
                return
            groups = group_by_cc(_drain(port))
            readings.append((bank, encoder, groups))
            if not groups:
                print('    sent nothing')
            for channel, cc, values in groups:
                print('    ch %2d  CC %3d  %-27s %4d msgs  %s' % (
                    channel, cc, verdict(values), len(values),
                    _show_values(values, 6)))


def print_knob_report(readings):
    if not readings:
        print('Nothing gathered.')
        return
    print('\n%-5s %-8s %3s %4s  %-27s %5s' % ('bank', 'encoder', 'ch', 'CC',
                                              'verdict', 'msgs'))
    silent = {}
    sources = {}
    for bank, encoder, groups in readings:
        if not groups:
            silent.setdefault(bank, []).append(encoder)
            print('%-5d %-8d %3s %4s  %-27s %5s' % (bank, encoder, '-', '-',
                                                    '-', '-'))
        for channel, cc, values in groups:
            print('%-5d %-8d %3d %4d  %-27s %5d' % (
                bank, encoder, channel, cc, verdict(values), len(values)))
            sources.setdefault((bank, channel, cc), []).append(encoder)
    if silent:
        print('\nSent nothing: ' + '; '.join(
            'bank %d: %s' % (bank, ', '.join(str(e) for e in encoders))
            for bank, encoders in sorted(silent.items())))
    for (bank, channel, cc), encoders in sorted(sources.items()):
        if len(encoders) > 1:
            print('CLASH: bank %d, channel %d, CC %d from encoders %s'
                  % (bank, channel, cc, ', '.join(str(e) for e in encoders)))
    print("\nrelative, centred = ENCODER_SCHEME 'offset64' in "
          "MVave_SMC_KNOBS/settings.py;\nrelative, two's complement = "
          "'twos_complement'.")


RUNNERS = {
    'list': run_list, 'listen': run_listen, 'light': run_light,
    'sweep': run_sweep, 'colours': run_colours, 'clear': run_clear,
    'curves': run_curves, 'knobs': run_knobs,
}


def main(argv=None):
    if mido is None:
        sys.stderr.write(SETUP_HELP)
        return 1
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return RUNNERS[args.mode](args)
    except ProbeExit as stop:
        sys.stderr.write('%s\n' % stop)
        return 1
    except KeyboardInterrupt:
        print('\nStopped.')
        return 0


if __name__ == '__main__':
    sys.exit(main())
