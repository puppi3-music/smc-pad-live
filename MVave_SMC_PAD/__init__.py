# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Ableton Live Remote Script for the M-Vave SMC-PAD's lit pads (port 3).
from .surface import MVave_SMC_PAD


def create_instance(c_instance):
    return MVave_SMC_PAD(c_instance)
