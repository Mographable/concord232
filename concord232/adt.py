"""
Read-only support for the ADT variant of the Concord automation module
(56-738-03-INS, as used with ADT Pulse).

The ADT module does not speak the standard ASCII-hex Concord protocol.  It
sends binary frames at 115200 8N1:

    01 03 LEN CK <payload...>     data frame (LEN = whole frame length,
                                  CK = sum of all other bytes mod 256)
    01 04 05 CK 06 / 15           ACK / NAK control frame

The first payload byte is a channel:

    02  a standard Concord automation message without its checksum:
        <len-1> <cmd> <data...>
    03  ADT-specific.  `03 24 ff 00 <slot> 4b 11 <tokens>` carries the
        keypad display text (Concord text tokens); it is passed to an
        optional display callback.  Other channel-03 frames are ignored.
    01  touchpad keypresses - ignored and NEVER logged (they contain the
        user's access code)

AdtSerialInterface converts channel-02 messages into the binary format the
rest of concord232 expects ([len, cmd, data..., checksum]) so the existing
command parsers can be reused unchanged.  It never writes to the port.
"""

import collections
import re
import time
from typing import Any, Callable, Deque, List, Optional, Tuple

import serial

from concord232.concord_tokens import decode_text_tokens

ADT_BAUD = 115200
FRAME_START = 0x01
TYPE_DATA = 0x03
TYPE_CTRL = 0x04
CHANNEL_CONCORD = 0x02
CHANNEL_ADT = 0x03
MAX_FRAME_LEN = 200

MSG_START = chr(0x0A)  # matches concord.MSG_START


def frame_checksum_ok(frame: bytes) -> bool:
    return (sum(frame) - frame[3]) & 0xFF == frame[3]


def display_text_from_adt_payload(payload: bytes) -> Optional[str]:
    """Return the keypad display text from a channel-03 display frame, else None."""
    if (
        len(payload) >= 7
        and payload[0] == CHANNEL_ADT
        and payload[1] == 0x24
        and payload[5] == 0x4B
    ):
        return decode_text_tokens(list(payload[7:])).strip()
    return None


def concord_from_adt_payload(payload: bytes) -> Optional[List[int]]:
    """Turn a channel-02 payload into a concord232 binary message.

    *payload* starts at the channel byte: 02 <len-1> <cmd> <data...>.
    Returns [len, cmd, data..., checksum] or None if malformed.
    """
    if len(payload) < 3 or payload[0] != CHANNEL_CONCORD:
        return None
    inner = list(payload[1:])
    if inner[0] != len(inner) - 1:  # inner length counts cmd+data
        return None
    msg = [inner[0] + 1] + inner[1:]
    msg.append(sum(msg) & 0xFF)
    return msg


class AdtFrameParser(object):
    """Splits a byte stream into ADT frames."""

    def __init__(self) -> None:
        self.buf = bytearray()
        self.bad_frames = 0

    def feed(self, data: bytes) -> List[bytes]:
        self.buf += data
        out: List[bytes] = []
        while True:
            i = self._find_start()
            if i < 0:
                # keep a trailing 0x01 that may start the next frame
                keep = 1 if self.buf[-1:] == b"\x01" else 0
                del self.buf[: len(self.buf) - keep]
                return out
            del self.buf[:i]
            if len(self.buf) < 3:
                return out
            n = self.buf[2]
            if n < 5 or n > MAX_FRAME_LEN:
                del self.buf[:2]
                self.bad_frames += 1
                continue
            if len(self.buf) < n:
                return out
            frame = bytes(self.buf[:n])
            if frame_checksum_ok(frame):
                out.append(frame)
                del self.buf[:n]
            else:
                self.bad_frames += 1
                del self.buf[:2]

    def _find_start(self) -> int:
        hits = [
            j
            for j in (self.buf.find(b"\x01\x03"), self.buf.find(b"\x01\x04"))
            if j >= 0
        ]
        return min(hits) if hits else -1


class AdtSerialInterface(object):
    """Drop-in, read-only replacement for concord.SerialInterface."""

    def __init__(
        self,
        dev_name: str,
        timeout_secs: float,
        control_char_cb: Callable[[str], None],
        logger: Any,
        display_cb: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.logger = logger
        self.display_cb = display_cb
        self.timeout_secs = timeout_secs
        self.parser = AdtFrameParser()
        self.pending: Deque[List[int]] = collections.deque()
        self.serdev = serial.serial_for_url(
            dev_name,
            baudrate=ADT_BAUD,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=timeout_secs,
            xonxoff=False,
            rtscts=False,
            dsrdtr=False,
        )
        self.logger.info(
            "ADT module mode (read-only): %s opened at %d 8N1", dev_name, ADT_BAUD
        )

    # --- reading -----------------------------------------------------------

    def _pump(self, block: bool) -> None:
        if block:
            data = self.serdev.read(max(1, self.serdev.in_waiting))
        else:
            n = self.serdev.in_waiting
            data = self.serdev.read(n) if n else b""
        if not data:
            return
        for frame in self.parser.feed(data):
            self._handle_frame(frame)

    def _handle_frame(self, frame: bytes) -> None:
        if frame[1] != TYPE_DATA:
            return  # ACK/NAK control frames
        payload = frame[4:]
        if payload and payload[0] == CHANNEL_ADT:
            text = display_text_from_adt_payload(payload)
            if text is not None and self.display_cb is not None:
                try:
                    self.display_cb(text)
                except Exception:
                    self.logger.exception("ADT display callback failed")
            return
        if not payload or payload[0] != CHANNEL_CONCORD:
            return  # keypad (01) channel: deliberately not logged
        msg = concord_from_adt_payload(payload)
        if msg is None:
            self.logger.debug("ADT: malformed Concord payload (%d bytes)", len(payload))
            return
        self.pending.append(msg)

    def message_chars_maybe_available(self) -> bool:
        if self.pending:
            return True
        self._pump(block=False)
        return bool(self.pending) or self.serdev.in_waiting > 0

    def wait_for_message_start(self) -> Optional[str]:
        deadline = time.monotonic() + self.timeout_secs
        while not self.pending:
            self._pump(block=True)
            if not self.pending and time.monotonic() >= deadline:
                return None
        return MSG_START

    def read_next_message(self) -> List[int]:
        return self.pending.popleft()

    # --- writing: disabled ---------------------------------------------------

    def write_message(self, msg: List[int]) -> None:
        self.logger.debug("ADT read-only mode: not sending message")

    def write(self, data: Any) -> None:
        pass  # no ACK/NAK on this link; the module does not need them

    def close(self) -> None:
        self.serdev.close()


def parse_zone_names(spec: str) -> List[Tuple[int, str, Optional[str]]]:
    """
    Parse '1=Front Door:door; 12=Entry Motion:motion; 4=Living Room Slider'
    into [(1, 'Front Door', 'door'), (12, 'Entry Motion', 'motion'),
    (4, 'Living Room Slider', None)].  The optional ':class' suffix is a
    Home Assistant binary_sensor device class, used for MQTT discovery.
    """
    zones: List[Tuple[int, str, Optional[str]]] = []
    for part in spec.replace("\n", ";").split(";"):
        part = part.strip()
        if not part:
            continue
        num, _, rest = part.partition("=")
        name, sep, cls = rest.rpartition(":")
        if not sep or not re.fullmatch(r"[a-z_]+", cls.strip()):
            name, cls = rest, ""
        num = num.strip()
        zones.append((int(num), name.strip() or "Zone %s" % num, cls.strip() or None))
    return zones
