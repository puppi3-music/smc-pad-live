# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Latched logging for code that runs inside Live's callbacks. A standalone copy
# of MVave_SMC_PAD/fault_log.py, so this script loads without that package.
#
# One track click reaches every surface, and a fault in a listener tends to
# repeat on every click after it. Writing each one would bury the first entry,
# which is the useful one. So a fault is written once (keyed on its label, the
# innermost file and line, and the final message), and after LIMIT distinct
# faults nothing more is written. Plain notes ("this Live has no X") are
# latched the same way on their key.
import sys
import traceback

LIMIT = 32


class FaultLog(object):

    def __init__(self, prefix, write=None):
        self._prefix = prefix
        self._write = write     # callable taking one string; None until Live's log is up
        self._faults = set()
        self._notes = set()
        # Lines logged before Live's log is up (the framework's constructor
        # can already call our handlers). They are latched like any other, so
        # dropping them would lose them for good: kept until attach().
        self._pending = []

    def attach(self, write):
        self._write = write
        pending, self._pending = self._pending, []
        for text in pending:
            self._emit(text)

    def _emit(self, text):
        write = self._write
        if write is None:
            self._pending.append(text)
            return
        try:
            write('%s: %s' % (self._prefix, text))
        except Exception:
            pass

    def exception(self, label):
        """Log the exception being handled, once per distinct fault. Never raises."""
        try:
            kind, value, tb = sys.exc_info()
            if kind is None:
                return
            frames = traceback.extract_tb(tb)
            where = '%s:%s' % (frames[-1][0], frames[-1][1]) if frames else '?'
            final = ''.join(traceback.format_exception_only(kind, value)).strip()
            key = (label, where, final)
            if key in self._faults or len(self._faults) >= LIMIT:
                return
            self._faults.add(key)
            text = ''.join(traceback.format_exception(kind, value, tb))
            self._emit('%s failed\n%s' % (label, text.rstrip()))
            if len(self._faults) == LIMIT:
                self._emit('%d distinct faults logged; logging no more' % LIMIT)
        except Exception:
            pass

    def once(self, text, key=None):
        """Log a plain message the first time its key (default: the text) is seen."""
        try:
            key = text if key is None else key
            if key in self._notes or len(self._notes) >= LIMIT:
                return
            self._notes.add(key)
            self._emit(text)
        except Exception:
            pass
