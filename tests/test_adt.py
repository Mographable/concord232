"""Tests for the read-only ADT automation-module support (real captured frames)."""

import logging

from concord232.adt import (
    AdtFrameParser,
    AdtSerialInterface,
    concord_from_adt_payload,
    display_text_from_adt_payload,
    parse_zone_names,
)
from concord232.concord import AlarmPanelInterface, validate_message_checksum
from concord232.concord_commands import RX_COMMANDS


NL = chr(10)


def h(s: str) -> bytes:
    return bytes.fromhex(s)


ZONE1_OPEN = h("01030c3c020621010000 0101".replace(" ", ""))
ZONE1_CLOSED = h("01030c3b0206210100000100")
ARM_STAY = h("01030d360207220101000 0f602".replace(" ", ""))
ARM_OFF = h("01030d35020722010100 00f601".replace(" ", ""))
EXIT_DELAY = h("01030dbc02072203010040003c")
SIREN_SYNC = h("0103083702022205")
ADT_HEARTBEAT = h("010306350328")
KEYPAD_STAR = h("010309ab018211000a")  # channel 01: must never surface
ACK = h("0104051006")


def test_real_frames_have_valid_checksums() -> None:
    for f in (ZONE1_OPEN, ZONE1_CLOSED, ARM_STAY, ARM_OFF, EXIT_DELAY, SIREN_SYNC):
        assert (sum(f) - f[3]) & 0xFF == f[3]


def test_conversion_to_concord_format() -> None:
    msg = concord_from_adt_payload(ZONE1_OPEN[4:])
    assert msg == [0x07, 0x21, 0x01, 0x00, 0x00, 0x01, 0x01, 0x2B]
    assert validate_message_checksum(msg)


def test_parser_splits_and_resyncs() -> None:
    p = AdtFrameParser()
    stream = b"\x00\x05" + ADT_HEARTBEAT + ZONE1_OPEN + KEYPAD_STAR + ACK + ARM_STAY
    frames = []
    for i in range(0, len(stream), 3):  # deliver in awkward chunks
        frames += p.feed(stream[i : i + 3])
    assert frames == [ADT_HEARTBEAT, ZONE1_OPEN, KEYPAD_STAR, ACK, ARM_STAY]


def test_parser_drops_bad_checksum() -> None:
    bad = bytearray(ZONE1_OPEN)
    bad[-1] ^= 0xFF
    p = AdtFrameParser()
    assert p.feed(bytes(bad) + ZONE1_CLOSED) == [ZONE1_CLOSED]
    assert p.bad_frames >= 1


class FakeSerial:
    def __init__(self, data: bytes) -> None:
        self.data = bytearray(data)
        self.written = b""

    @property
    def in_waiting(self) -> int:
        return len(self.data)

    def read(self, n: int) -> bytes:
        out = bytes(self.data[:n])
        del self.data[:n]
        return out

    def write(self, b: bytes) -> None:
        self.written += b

    def close(self) -> None:
        pass


def make_iface(data: bytes) -> AdtSerialInterface:
    iface = AdtSerialInterface.__new__(AdtSerialInterface)
    iface.logger = logging.getLogger("test")
    iface.timeout_secs = 0.01
    iface.display_cb = None
    iface.parser = AdtFrameParser()
    import collections

    iface.pending = collections.deque()
    iface.serdev = FakeSerial(data)
    return iface


def test_interface_only_surfaces_concord_messages_and_never_writes() -> None:
    iface = make_iface(KEYPAD_STAR + ADT_HEARTBEAT + ZONE1_OPEN + SIREN_SYNC + ACK)
    msgs = []
    while iface.message_chars_maybe_available():
        assert iface.wait_for_message_start() is not None
        msgs.append(iface.read_next_message())
    assert [m[1] for m in msgs] == [0x21, 0x22]  # zone status, siren sync
    assert all(m[1] != 0x82 for m in msgs)
    iface.write(b"\x06")
    iface.write_message([1, 2, 3])
    assert iface.serdev.written == b""


def make_panel(data: bytes) -> AlarmPanelInterface:
    panel = AlarmPanelInterface("fake", 0.01, logging.getLogger("test"))
    panel.adt_mode = True
    panel.serial_interface = make_iface(data)
    panel.seed_adt_panel(parse_zone_names("1=Front Door; 4=Living Room Slider"))
    return panel


def drain(panel: AlarmPanelInterface) -> None:
    iface = panel.serial_interface
    while iface.message_chars_maybe_available():
        iface.wait_for_message_start()
        msg = iface.read_next_message()
        assert validate_message_checksum(msg)
        panel.handle_message(msg)


def test_zone_and_arming_updates() -> None:
    panel = make_panel(ZONE1_OPEN + ARM_STAY + EXIT_DELAY)
    assert panel.zones["p1z1"]["zone_state"] == ["Normal"]
    assert panel.zones["p1z1"]["zone_text"] == "Front Door"
    drain(panel)
    assert panel.zones["p1z1"]["zone_state"] == ["Tripped"]
    assert panel.zones["p1z4"]["zone_state"] == ["Normal"]
    assert panel.partitions[1]["arming_level_code"] == 2
    panel.serial_interface = make_iface(ZONE1_CLOSED + ARM_OFF)
    drain(panel)
    assert panel.zones["p1z1"]["zone_state"] == ["Normal"]
    assert panel.partitions[1]["arming_level"] == "Off"


def test_unlisted_zone_appears_when_it_reports() -> None:
    zone12 = h("01030c47020621010000" + "0c01")
    panel = make_panel(zone12)
    drain(panel)
    assert panel.zones["p1z12"]["zone_state"] == ["Tripped"]


def test_commands_are_refused_in_adt_mode() -> None:
    panel = make_panel(b"")
    panel.send_message([0x05, 0x40, 0x01, 0x00, 0x02, 0x48])
    assert panel.tx_pending is None
    assert panel.serial_interface.serdev.written == b""


def test_parse_zone_names() -> None:
    assert parse_zone_names(" 1=Front Door;\n15 = Upstairs Smoke ; ") == [
        (1, "Front Door", None),
        (15, "Upstairs Smoke", None),
    ]
    assert parse_zone_names("9=Garage Door:garage_door; 3=Odd: Name") == [
        (9, "Garage Door", "garage_door"),
        (3, "Odd: Name", None),
    ]


def test_rx_commands_cover_what_we_need() -> None:
    assert 0x21 in RX_COMMANDS and (0x22, 0x01) in RX_COMMANDS


DISPLAY_CLOCK = h(
    "0103228b0324ff00014b11231124 2b1e1f262b0208fb00040d03092b201d2b2001fb".replace(" ", "")
)
DISPLAY_ENTER_CODE = h("01030d410324ff00014b11604d")
DISPLAY_OTHER = h("010310460324ff0001681112800000 00".replace(" ", ""))


def test_display_frames_decode() -> None:
    for f in (DISPLAY_CLOCK, DISPLAY_ENTER_CODE, DISPLAY_OTHER):
        assert frame_ok(f)
    assert display_text_from_adt_payload(DISPLAY_ENTER_CODE[4:]) == "ENTER CODE"
    assert display_text_from_adt_payload(DISPLAY_CLOCK[4:]) == "SAT NOV 28" + NL + "04:39 PM P1"
    assert display_text_from_adt_payload(DISPLAY_OTHER[4:]) is None
    assert display_text_from_adt_payload(ADT_HEARTBEAT[4:]) is None


def frame_ok(f: bytes) -> bool:
    return (sum(f) - f[3]) & 0xFF == f[3]


def test_panel_display_handlers_fire_on_change_only() -> None:
    panel = make_panel(DISPLAY_CLOCK + DISPLAY_CLOCK + DISPLAY_ENTER_CODE + ZONE1_OPEN)
    panel.serial_interface.display_cb = panel._on_adt_display
    seen = []
    panel.display_handlers.append(seen.append)
    drain(panel)
    assert seen == ["SAT NOV 28" + NL + "04:39 PM P1", "ENTER CODE"]
    assert panel.keypad_display == "ENTER CODE"
    assert panel.zones["p1z1"]["zone_state"] == ["Tripped"]
