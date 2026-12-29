"""The SNMP encoding has to be exact, so it gets its own tests."""

from manara.discovery import ber


def test_oid_round_trip():
    for oid in ["1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.43.5.1.1.17.1"]:
        encoded = ber.encode_oid(oid)
        tag, value, _ = ber.read_tlv(encoded, 0)
        assert tag == 0x06
        assert ber.decode_oid(value) == oid


def test_integer_encoding_uses_the_shortest_form():
    assert ber.encode_int(0) == b"\x02\x01\x00"
    assert ber.encode_int(1) == b"\x02\x01\x01"
    assert ber.encode_int(127) == b"\x02\x01\x7f"
    # 128 needs a leading zero so it does not read as negative
    assert ber.encode_int(128) == b"\x02\x02\x00\x80"


def test_length_forms():
    assert ber.encode_length(5) == b"\x05"
    assert ber.encode_length(0x81) == b"\x81\x81"


def test_tlv_and_walk():
    body = ber.tlv(0x02, b"\x01") + ber.tlv(0x04, b"hello")
    tags = [tag for tag, _ in ber.walk(body)]
    assert tags == [0x02, 0x04]
