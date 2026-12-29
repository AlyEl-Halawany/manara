"""MAC address vendor lookup from the OUI prefix.

A short table on purpose: the vendors that actually turn up in a small office
(printers, cameras, laptops, phones). Anything not listed comes back as None
rather than a wrong guess, and the field stays empty.
"""

from __future__ import annotations

from typing import Optional

VENDORS: dict[str, str] = {
    # printers and multifunction devices
    "00:00:48": "Seiko Epson",
    "00:1b:a9": "Brother",
    "00:80:77": "Brother",
    "00:1e:8f": "Canon",
    "00:00:85": "Canon",
    "3c:2a:f4": "Brother",
    "00:21:5a": "HP",
    "3c:d9:2b": "HP",
    "9c:b6:54": "HP",
    "b0:5a:da": "HP",
    "00:15:99": "Samsung",
    "00:17:c8": "Kyocera",
    "00:26:73": "Ricoh",
    "00:00:aa": "Xerox",
    "00:21:b7": "Lexmark",
    # cameras
    "44:19:b6": "Hangzhou Hikvision",
    "bc:ad:28": "Hangzhou Hikvision",
    "3c:ef:8c": "Dahua",
    "e0:50:8b": "Dahua",
    "ac:cc:8e": "Axis Communications",
    "00:40:8c": "Axis Communications",
    "00:09:18": "Hanwha Techwin",
    "00:80:f0": "Panasonic",
    "00:0f:7c": "Vivotek",
    "00:1d:aa": "Uniview",
    "c0:56:e3": "Hangzhou Hikvision",
    # network gear and general computing
    "00:1a:11": "Google",
    "00:50:56": "VMware",
    "08:00:27": "VirtualBox",
    "b8:27:eb": "Raspberry Pi",
    "dc:a6:32": "Raspberry Pi",
    "f0:18:98": "Apple",
    "a4:83:e7": "Apple",
    "00:1b:63": "Apple",
    "d8:3a:dd": "Intel",
    "3c:52:82": "Intel",
    "00:1c:c0": "Intel",
    "50:eb:f6": "ASUSTek",
    "f4:f2:6d": "TP-Link",
    "14:cc:20": "TP-Link",
    "00:1d:7e": "Cisco-Linksys",
    "00:0c:29": "VMware",
    "00:e0:4c": "Realtek",
    "b4:2e:99": "GIGA-BYTE",
}


def vendor_for(mac: Optional[str]) -> Optional[str]:
    if not mac:
        return None
    prefix = mac.lower().replace("-", ":")[:8]
    return VENDORS.get(prefix)
