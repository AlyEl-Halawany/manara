"""Where the fake devices listen.

Each fake device gets a block of loopback ports: standard port 631 on device 2
becomes 20000 + 2 * 100 + 6. A block per device instead of an address per
device, because only 127.0.0.1 can be bound on Windows.
"""

from __future__ import annotations

SIM_BASE = 20000
BLOCK = 100

# The standard ports the simulator can emulate, in a fixed order so the mapping
# never changes between runs.
STANDARD_PORTS = (80, 161, 443, 515, 554, 631, 3702, 8000, 8080, 8554, 9100)


def map_port(index: int, port: int) -> int:
    """The loopback port that stands in for `port` on fake device `index`."""
    try:
        slot = STANDARD_PORTS.index(port) + 1
    except ValueError:
        slot = 0
    return SIM_BASE + index * BLOCK + slot
