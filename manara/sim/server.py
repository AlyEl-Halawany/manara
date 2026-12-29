"""The fake devices: real sockets, real protocol answers.

Every simulated device binds real TCP and UDP listeners on loopback and speaks
the same protocols the probes speak. That is the point: the scanner, the parsers
and the findings rules are exercised end to end, not mocked. What is simulated
is the hardware, not the software.
"""

from __future__ import annotations

import socket
import struct
import threading
from dataclasses import dataclass, field
from typing import Callable, Optional

from ..discovery import ber
from ..discovery.security import DEFAULT_CREDENTIALS
from .ports import map_port


@dataclass
class FakeDevice:
    index: int
    ip: str
    kind: str                     # printer | camera | host
    name: str
    model: str
    serial: str = ""
    firmware: str = ""
    location: str = ""
    mac: str = ""
    ports: tuple[int, ...] = ()
    snmp_community: Optional[str] = None
    credentials: Optional[tuple[str, str]] = None   # what the web login accepts
    rtsp_open: bool = False
    ipp: bool = False
    state: str = "idle"


# ---------------------------------------------------------------- fake devices

DEVICES: list[FakeDevice] = [
    FakeDevice(
        index=0, ip="10.20.0.11", kind="printer", name="RECEPTION-M404",
        model="HP LaserJet Pro M404dn", serial="VNB3K12345", firmware="202A.211101",
        location="Reception desk", mac="00:21:5a:3f:8c:11",
        ports=(80, 631, 9100), snmp_community="public", ipp=True,
    ),
    FakeDevice(
        index=1, ip="10.20.0.12", kind="printer", name="FINANCE-WFC5290",
        model="Epson WorkForce Pro WF-C5290", serial="X4JT012345", firmware="16.62",
        location="Finance office", mac="00:00:48:aa:12:07",
        ports=(80, 631, 9100), snmp_community="public", ipp=True,
    ),
    FakeDevice(
        index=2, ip="10.20.0.13", kind="printer", name="WAREHOUSE-L2350",
        model="Brother HL-L2350DW", serial="U63812A1J123456", firmware="1.42",
        location="Warehouse", mac="00:1b:a9:44:19:02",
        ports=(9100,), ipp=False,
    ),
    FakeDevice(
        index=3, ip="10.20.0.21", kind="camera", name="Front Door",
        model="Hikvision DS-2CD2143G2-I", serial="DS-2CD2143G2-20240517",
        location="Main entrance", mac="44:19:b6:71:0d:3a",
        ports=(80, 554), credentials=("admin", "12345"), rtsp_open=True,
    ),
    FakeDevice(
        index=4, ip="10.20.0.22", kind="camera", name="Car Park",
        model="Dahua IPC-HDW2431T-AS", serial="5J0A3B7PAA00021",
        location="Car park", mac="3c:ef:8c:02:9b:44",
        ports=(80, 554), credentials=("ops", "K7q!vince22"), rtsp_open=False,
    ),
    FakeDevice(
        index=5, ip="10.20.0.23", kind="camera", name="Server Room",
        model="Axis M3045-V", serial="ACCC8E3B9117",
        location="Server room", mac="ac:cc:8e:3b:91:17",
        ports=(80, 554), credentials=("admin", "admin"), rtsp_open=True,
    ),
    FakeDevice(
        index=6, ip="10.20.0.31", kind="host", name="DESKTOP-FIN02",
        model="Windows workstation", mac="d8:3a:dd:55:12:0f",
        ports=(80,),
    ),
    FakeDevice(
        index=7, ip="10.20.0.41", kind="host", name="SW-CORE-01",
        model="Managed switch", mac="f4:f2:6d:10:aa:31",
        ports=(80, 443),
    ),
]

SUBNET = "10.20.0.0/24"


def device_for_ip(ip: str) -> Optional[FakeDevice]:
    return next((device for device in DEVICES if device.ip == ip), None)


# ------------------------------------------------------------------- listeners

class _TcpListener:
    """One accepting socket, one thread, requests handled inline."""

    def __init__(self, port: int, handler: Callable[[bytes], bytes]) -> None:
        self.handler = handler
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", port))
        self.sock.listen(8)
        self.sock.settimeout(0.3)
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(1.0)
                try:
                    request = conn.recv(8192)
                    response = self.handler(request)
                    if response:
                        conn.sendall(response)
                except OSError:
                    pass

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
    def join(self, timeout: float = 1.0) -> None:
        # A thread blocked in accept() holds the file description open, and the
        # port with it, until it wakes. Closing every socket first and joining
        # afterwards keeps a restart quick.
        self.thread.join(timeout)


class _UdpListener:
    def __init__(self, port: int, handler: Callable[[bytes], Optional[bytes]]) -> None:
        self.handler = handler
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", port))
        self.sock.settimeout(0.3)
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                data, peer = self.sock.recvfrom(8192)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                reply = self.handler(data)
                if reply:
                    self.sock.sendto(reply, peer)
            except OSError:
                pass

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
    def join(self, timeout: float = 1.0) -> None:
        # A thread blocked in accept() holds the file description open, and the
        # port with it, until it wakes. Closing every socket first and joining
        # afterwards keeps a restart quick.
        self.thread.join(timeout)


# ------------------------------------------------------------ protocol answers

def _http_response(status: str, headers: list[tuple[str, str]], body: bytes = b"") -> bytes:
    head = [f"HTTP/1.1 {status}"]
    head += [f"{key}: {value}" for key, value in headers]
    head.append(f"Content-Length: {len(body)}")
    head.append("Connection: close")
    return ("\r\n".join(head) + "\r\n\r\n").encode() + body


def _digest_ok(header: str, username: str, password: str, device: FakeDevice) -> bool:
    """Check a Digest answer the way a real camera would."""
    import hashlib
    import re

    pairs = re.findall(r'(\w+)=(?:"([^"]*)"|([^,]+))', header)
    fields = {key: (quoted or bare).strip() for key, quoted, bare in pairs}
    if fields.get("username") != username:
        return False
    md5 = lambda text: hashlib.md5(text.encode()).hexdigest()
    ha1 = md5(f"{username}:{fields.get('realm', '')}:{password}")
    ha2 = md5(f"GET:{fields.get('uri', '/')}")
    if fields.get("qop"):
        expected = md5(
            f"{ha1}:{fields.get('nonce','')}:{fields.get('nc','')}:"
            f"{fields.get('cnonce','')}:{fields.get('qop')}:{ha2}"
        )
    else:
        expected = md5(f"{ha1}:{fields.get('nonce','')}:{ha2}")
    return fields.get("response") == expected


def http_handler(device: FakeDevice) -> Callable[[bytes], bytes]:
    def handle(request: bytes) -> bytes:
        text = request.decode("latin-1", "replace")
        if "GetDeviceInformation" in text:
            return _http_response(
                "200 OK",
                [("Content-Type", "application/soap+xml")],
                (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">'
                    "<s:Body><tds:GetDeviceInformationResponse "
                    'xmlns:tds="http://www.onvif.org/ver10/device/wsdl">'
                    f"<tds:Manufacturer>{device.model.split()[0]}</tds:Manufacturer>"
                    f"<tds:Model>{device.model}</tds:Model>"
                    f"<tds:FirmwareVersion>{device.firmware or 'V5.7.3'}</tds:FirmwareVersion>"
                    f"<tds:SerialNumber>{device.serial}</tds:SerialNumber>"
                    "<tds:HardwareId>88</tds:HardwareId>"
                    "</tds:GetDeviceInformationResponse></s:Body></s:Envelope>"
                ).encode(),
            )
        body = (
            f"<html><head><title>{device.name}</title></head>"
            f"<body><h1>{device.model}</h1><p>{device.location}</p></body></html>"
        ).encode()
        if device.credentials is None:
            return _http_response("200 OK", [("Content-Type", "text/html")], body)
        username, password = device.credentials
        auth = ""
        for line in text.split("\r\n"):
            if line.lower().startswith("authorization:"):
                auth = line.split(":", 1)[1].strip()
        if auth.lower().startswith("basic"):
            import base64

            decoded = base64.b64decode(auth.split(None, 1)[1]).decode("utf-8", "replace")
            if decoded == f"{username}:{password}":
                return _http_response("200 OK", [("Content-Type", "text/html")], body)
        elif auth.lower().startswith("digest") and _digest_ok(auth, username, password, device):
            return _http_response("200 OK", [("Content-Type", "text/html")], body)
        return _http_response(
            "401 Unauthorized",
            [
                ("WWW-Authenticate",
                 f'Digest realm="{device.name}", qop="auth", nonce="4f1a2b3c4d5e", algorithm=MD5'),
                ("Content-Type", "text/html"),
            ],
            b"<html><body>Authentication required</body></html>",
        )

    return handle


def ipp_handler(device: FakeDevice) -> Callable[[bytes], bytes]:
    def attr(tag: int, name: str, value: str) -> bytes:
        raw = value.encode()
        return bytes([tag]) + struct.pack(">H", len(name)) + name.encode() + struct.pack(">H", len(raw)) + raw

    def handle(request: bytes) -> bytes:
        body = b"\x02\x00" + b"\x00\x00" + b"\x00\x00\x00\x01"
        body += b"\x01"
        body += attr(0x47, "attributes-charset", "utf-8")
        body += attr(0x48, "attributes-natural-language", "en")
        body += b"\x02"
        body += attr(0x42, "printer-name", device.name)
        body += attr(0x41, "printer-info", device.location or device.name)
        body += attr(0x41, "printer-make-and-model", device.model)
        body += attr(0x41, "printer-device-id",
                     f"MFG:{device.model.split()[0]};MDL:{device.model};CMD:PDF,PS;CLS:PRINTER;DES:{device.serial};")
        body += attr(0x41, "printer-serial-number", device.serial)
        body += attr(0x44, "printer-state-reasons", "none")
        body += b"\x03"
        return _http_response("200 OK", [("Content-Type", "application/ipp")], body)

    return handle


def rtsp_handler(device: FakeDevice) -> Callable[[bytes], bytes]:
    def handle(request: bytes) -> bytes:
        text = request.decode("latin-1", "replace")
        method = text.split(" ", 1)[0] if text else ""
        if method == "OPTIONS":
            return (
                "RTSP/1.0 200 OK\r\nCSeq: 1\r\n"
                "Public: OPTIONS, DESCRIBE, SETUP, PLAY, TEARDOWN\r\n"
                f"Server: {device.model.split()[0]} RTSP Server\r\n\r\n"
            ).encode()
        if not device.rtsp_open:
            return "RTSP/1.0 401 Unauthorized\r\nCSeq: 2\r\nWWW-Authenticate: Digest realm=\"IP Camera\"\r\n\r\n".encode()
        sdp = (
            "v=0\r\no=- 12345 1 IN IP4 {ip}\r\ns={name}\r\n"
            "m=video 0 RTP/AVP 96\r\na=rtpmap:96 H264/90000\r\n"
        ).format(ip=device.ip, name=device.name)
        return f"RTSP/1.0 200 OK\r\nCSeq: 2\r\nContent-Type: application/sdp\r\n\r\n{sdp}".encode()

    return handle


def raw_print_handler() -> Callable[[bytes], bytes]:
    def handle(request: bytes) -> bytes:
        return b""  # a raw print port accepts bytes and says nothing

    return handle


def snmp_handler(device: FakeDevice) -> Callable[[bytes], Optional[bytes]]:
    values = {
        "1.3.6.1.2.1.1.1.0": f"{device.model}, firmware {device.firmware or '1.0'}",
        "1.3.6.1.2.1.1.3.0": "412300",
        "1.3.6.1.2.1.1.5.0": device.name,
        "1.3.6.1.2.1.1.6.0": device.location,
        "1.3.6.1.2.1.43.5.1.1.17.1": device.serial,
        "1.3.6.1.2.1.25.3.2.1.3.1": device.model,
    }

    def handle(request: bytes) -> Optional[bytes]:
        try:
            _, message, _ = ber.read_tlv(request, 0)
            parts = list(ber.walk(message))
            community = parts[1][1].decode()
            if community != device.snmp_community:
                return None  # wrong community: no answer at all, as a real agent would
            _, pdu_body = parts[2]
            fields = list(ber.walk(pdu_body))
            request_id_tag, request_id_raw = fields[0]
            varbind_list = fields[-1][1]
            out = b""
            for tag, varbind in ber.walk(varbind_list):
                inner = list(ber.walk(varbind))
                oid = ber.decode_oid(inner[0][1])
                value = values.get(oid, "")
                if oid in ("1.3.6.1.2.1.1.3.0",):
                    out += ber.tlv(0x30, ber.encode_oid(oid) + ber.tlv(0x43, int(value).to_bytes(4, "big")))
                else:
                    out += ber.tlv(0x30, ber.encode_oid(oid) + ber.tlv(0x04, value.encode()))
            pdu = ber.tlv(
                0xA2,
                ber.tlv(request_id_tag, request_id_raw)
                + ber.encode_int(0) + ber.encode_int(0) + ber.tlv(0x30, out),
            )
            message_out = ber.encode_int(1) + ber.tlv(0x04, community.encode()) + pdu
            return ber.tlv(0x30, message_out)
        except (IndexError, ValueError):
            return None

    return handle


def onvif_handler(device: FakeDevice) -> Callable[[bytes], Optional[bytes]]:
    def handle(request: bytes) -> Optional[bytes]:
        if b"Probe" not in request:
            return None
        scopes = (
            f"onvif://www.onvif.org/type/video_encoder "
            f"onvif://www.onvif.org/name/{device.name.replace(' ', '_')} "
            f"onvif://www.onvif.org/hardware/{device.model.replace(' ', '_')} "
            f"onvif://www.onvif.org/location/{device.location.replace(' ', '_')}"
        )
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
            'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
            'xmlns:a="http://schemas.xmlsoap.org/ws/2004/08/addressing">'
            "<s:Body><d:ProbeMatches><d:ProbeMatch>"
            f"<a:EndpointReference><a:Address>urn:uuid:manara-{device.index}</a:Address></a:EndpointReference>"
            f"<d:Types>dn:NetworkVideoTransmitter</d:Types>"
            f"<d:Scopes>{scopes}</d:Scopes>"
            f"<d:XAddrs>http://{device.ip}/onvif/device_service</d:XAddrs>"
            "<d:MetadataVersion>1</d:MetadataVersion>"
            "</d:ProbeMatch></d:ProbeMatches></s:Body></s:Envelope>"
        ).encode()

    return handle


# ----------------------------------------------------------------- the launcher

class Simulator:
    """Starts and stops every fake device."""

    def __init__(self, devices: Optional[list[FakeDevice]] = None) -> None:
        self.devices = devices if devices is not None else DEVICES
        self.listeners: list = []

    def start(self) -> "Simulator":
        for device in self.devices:
            for port in device.ports:
                bound = map_port(device.index, port)
                if port == 9100:
                    handler = raw_print_handler()
                elif port == 631 and device.ipp:
                    handler = ipp_handler(device)
                elif port in (554, 8554):
                    handler = rtsp_handler(device)
                else:
                    handler = http_handler(device)
                try:
                    listener = _TcpListener(bound, handler)
                except OSError:
                    continue  # another simulator already owns this port; share it
                listener.start()
                self.listeners.append(listener)
            if device.snmp_community and 161 in (161, *device.ports):
                if device.kind == "printer":
                    try:
                        udp = _UdpListener(map_port(device.index, 161), snmp_handler(device))
                    except OSError:
                        udp = None
                    if udp:
                        udp.start()
                        self.listeners.append(udp)
            if device.kind == "camera":
                try:
                    udp = _UdpListener(map_port(device.index, 3702), onvif_handler(device))
                except OSError:
                    udp = None
                if udp:
                    udp.start()
                    self.listeners.append(udp)
        # Give every listener thread a moment to reach its accept/recv loop: a
        # datagram that arrives before then is simply lost, as it would be on a
        # real network.
        threading.Event().wait(0.1)
        return self

    def stop(self) -> None:
        for listener in self.listeners:
            listener.stop()
        for listener in self.listeners:
            listener.join()
        self.listeners.clear()


def port_map(host: str, port: int) -> int:
    """Used by the loopback transport: fake IP plus standard port to loopback port."""
    device = device_for_ip(host)
    index = device.index if device else 0
    return map_port(index, port)


def device_ips() -> list[str]:
    return [device.ip for device in DEVICES]
