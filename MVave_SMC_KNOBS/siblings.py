# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Finding the PAD and STEPSEQ scripts. All three run in
# the same Python inside Live; the only channel between them is importing the
# other package by name at the moment of use. Never cached: the Control
# Surface slots load in an order no script controls.
from functools import partial

PAD = ('MVave_SMC_PAD.surface', 'MVave_SMC_PAD')
STEPSEQ = ('MVave_SMC_STEPSEQ.surface', 'MVave_SMC_STEPSEQ')

IMPORT_FAILED = 'import failed'
NOT_LOADED = 'not loaded'


def find(which):
    """(instance, None) for the first live instance, else (None, reason)."""
    module_name, class_name = which
    try:
        module = __import__(module_name, fromlist=[class_name])
        cls = getattr(module, class_name)
    except Exception:
        return None, IMPORT_FAILED
    instances = getattr(cls, '_active_instances', None) or []
    if not instances:
        return None, NOT_LOADED
    return instances[0], None


def instance(which):
    return find(which)[0]


def entry(script, name):
    """The script's method `name`, or None if it doesn't provide one."""
    if script is None:
        return None
    method = getattr(script, name, None)
    return method if callable(method) else None


def schedule(script, delay, name, *args):
    """Call script.name(*args) `delay` ticks from now in the script's own
    context. The argument is bound in: the framework's helper drops a falsy
    argument, so play_intro(False) would arrive as play_intro()."""
    method = entry(script, name)
    if method is None:
        return False
    script.schedule_message(delay, partial(method, *args))
    return True
