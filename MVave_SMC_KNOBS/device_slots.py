# SPDX-FileCopyrightText: 2026 puppi3-music
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The device the knobs write to, and which of its parameters the 16 preset-3/4
# knob slots play.
#
# Slots follow Live's own bank table (the one Push uses) when it lists the
# device's class, so a built-in instrument answers without any mapping.
# Anything else -- racks, plugins, Max devices, or a Live without the table --
# gets parameters 1-16 in order.

TABLE_MODULE = 'ableton.v2.control_surface.default_bank_definitions'


def load_bank_table():
    """(table, parameters key) from Live, or (None, None) if this Live has none."""
    try:
        module = __import__(TABLE_MODULE, fromlist=['BANK_DEFINITIONS'])
        table = module.BANK_DEFINITIONS
        key = getattr(module, 'BANK_PARAMETERS_KEY', 'Parameters')
        len(table)
        return table, key
    except Exception:
        return None, None


def alive(obj):
    """False for None and for a Live object that has been deleted."""
    try:
        return obj is not None and obj != None   # noqa: E711 (Live's deleted objects equal None)
    except Exception:
        return False


def same(a, b):
    try:
        return a is b or (alive(a) and alive(b) and a == b)
    except Exception:
        return False


def _table_entry(table, class_name):
    if table is None or not class_name:
        return None
    try:
        if class_name in table:
            return table[class_name]
    except Exception:
        pass
    return None


def _bank_names(bank, key, width):
    """Up to `width` names from one bank, padded with None."""
    names = bank.get(key) if hasattr(bank, 'get') else bank
    names = list(names or ())[:width]
    return names + [None] * (width - len(names))


def table_names(table, key, class_name, banks, width):
    """The first `banks` banks' names for this class, flattened and padded, or
    None if the table doesn't list it."""
    entry = _table_entry(table, class_name)
    if entry is None:
        return None
    bank_list = list(entry.values()) if hasattr(entry, 'values') else list(entry)
    names = []
    for index in range(banks):
        bank = bank_list[index] if index < len(bank_list) else ()
        names.extend(_bank_names(bank, key, width))
    return names


def _original_name(parameter):
    name = getattr(parameter, 'original_name', None)
    return name if name is not None else parameter.name


def slots_by_name(parameters, names):
    """Parameter index for each name (first match by original name), or None."""
    originals = [str(_original_name(p)) for p in parameters]
    slots = []
    for name in names:
        index = None
        if name is not None:
            text = str(name)
            if text and text in originals:
                index = originals.index(text)
        slots.append(index)
    return slots


def slots_in_order(parameters, count):
    """Parameters 1..count (0 is the device's on switch); None past the end."""
    return [n if n < len(parameters) else None for n in range(1, count + 1)]


class SlotMap(object):
    """Resolves the 16 slots for the target device. Table devices are cached
    until the device changes (resolving reads every name); others are resolved
    on every click, because a plugin's list changes under Configure."""

    def __init__(self, table, key, banks, width):
        self._table = table
        self._key = key
        self._banks = banks
        self._width = width
        self._cached_device = None
        self._cached_slots = None

    @property
    def using_table(self):
        return self._table is not None

    def table_size(self):
        try:
            return len(self._table) if self._table is not None else 0
        except Exception:
            return 0

    def slots(self, device):
        if self._cached_slots is not None and same(device, self._cached_device):
            return self._cached_slots
        parameters = list(device.parameters)
        names = table_names(self._table, self._key, device.class_name, self._banks, self._width)
        if names is None:
            self._cached_device = self._cached_slots = None
            return slots_in_order(parameters, self._banks * self._width)
        slots = slots_by_name(parameters, names)
        self._cached_device, self._cached_slots = device, slots
        return slots


def component_device(component):
    """(found, device) as the framework's device component reports it.
    found is False when the component has no way to say."""
    if component is None:
        return False, None
    if hasattr(component, 'device'):
        getter = component.device
        return True, (getter() if callable(getter) else getter)
    if hasattr(component, '_device'):
        return True, component._device
    return False, None


def pick_device(track):
    """The track's selected device, else its first, else None."""
    device = track.view.selected_device
    if not alive(device):
        devices = list(track.devices)
        device = devices[0] if devices else None
    return device
