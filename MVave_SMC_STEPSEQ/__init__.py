# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Ableton Live Remote Script: the M-Vave SMC-PAD's step sequencer (port 3, preset 2).
from .surface import MVave_SMC_STEPSEQ


def create_instance(c_instance):
    return MVave_SMC_STEPSEQ(c_instance)
