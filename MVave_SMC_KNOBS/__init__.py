# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Ableton Live Remote Script: the M-Vave SMC-PAD's encoders and controller
# state (port 1 in and out).
from .surface import MVave_SMC_KNOBS


def create_instance(c_instance):
    return MVave_SMC_KNOBS(c_instance)
