"""Decode the beacon's status replies (TGB_VOIE_DS Ind2A, host-to-beacon commands). No I/O: bytes in, values out.

Every reply starts with the command code. Most then carry a return code ("erreur", "cr"); the fields after it exist
only when it is 00h (Ind2A section 4.1.2.5 p.35). Counters are little-endian (p.38); the BeaconID is big-endian (p.45).
"""
from dataclasses import dataclass

# Ind2A section 4.1.2.5 p.35 (0Ch: p.44-45)
RETURN_CODES = {
    0x00: 'OK',
    0x01: 'wrong mode, no transaction in progress, or wrong length',
    0x02: 'transaction in progress',
    0x03: 'antenna problem',
    0x09: 'OBE response timeout',
    0x0A: 'beacon just restarted',
    0x0B: 'wrong parameters',
    0x0C: 'configuration memory problem',
    0x1D: 'configuration not done',
}
MODES = {0x00: 'stopped', 0x01: 'transparent', 0x03: 'maintenance'}       # p.36
FREQUENCIES = {1: 'F1 5.7975 GHz', 2: 'F2 5.8025 GHz', 3: 'F3 5.8075 GHz', 4: 'F4 5.8125 GHz'}    # p.44, p.55
BAC_SPEEDS = {3: 9600, 4: 19200, 5: 38400, 6: 57600, 7: 115200, 8: 230400}    # p.44-45
KAPSCH_BAC_SPEEDS = {0: 1200, 1: 2400, 2: 4800, 3: 9600, 4: 19200, 5: 38400, 6: 57600, 7: 115200}  # Bed-...-04 p.123


def return_text(code: int) -> str:
    if code & 0xF0 == 0x80:
        return f'wrong version of command {code & 0x0F:X}h'
    return RETURN_CODES.get(code, 'unknown return code')


def _check(reply: bytes, command: int, min_length: int) -> None:
    if len(reply) < min_length or reply[0] != command:
        raise ValueError(f'not a {command:02X}h reply of at least {min_length} bytes: {len(reply)} bytes, '
                         f'first {reply[:1].hex()}')


@dataclass(frozen=True)
class Supervision:
    """01h, any mode (p.37). The beacon refreshes this state cyclically."""
    return_code: int
    mode: str | None                        # None when return_code is not 00h
    transaction_in_progress: bool | None

    @property
    def return_text(self) -> str:
        return return_text(self.return_code)


def decode_supervision(reply: bytes) -> Supervision:
    _check(reply, 0x01, 2)
    if len(reply) < 4:
        return Supervision(reply[1], None, None)
    return Supervision(reply[1], MODES.get(reply[2], f'unknown {reply[2]:02X}h'), reply[3] == 0x01)


@dataclass(frozen=True)
class Counters:
    """02h, any mode (p.38). Totals since power-on; the reply has no return code."""
    exchanges: int
    llc_frames: int
    llc_timer_retries: int
    mac_private_window_reallocations: int
    public_downlink_frames: int
    private_downlink_frames: int
    frames_expected_not_received: int
    frames_received_with_error: int
    frames_received_ok: int


def decode_counters(reply: bytes) -> Counters:
    _check(reply, 0x02, 29)
    # Bytes 1-10: counters of the last OBE (reset at each new OBE), not kept here. Totals from byte 11, 2 bytes each
    values = [int.from_bytes(reply[i:i + 2], 'little') for i in range(11, 29, 2)]
    return Counters(*values)


@dataclass(frozen=True)
class VersionAndConfig:
    """16h, Stopped or Maintenance mode only (p.45)."""
    return_code: int
    version: str | None                 # '#'-separated fields: beacon type and firmware versions
    beacon_id: str | None               # hex, 2 bytes ManufacturerID + 4 bytes IndividualID
    bst_period_ms: int | None
    ac_timeout_retries: int | None
    frequency: str | None
    bac_speed_baud: int | None


def decode_version_and_config(reply: bytes) -> VersionAndConfig:
    _check(reply, 0x16, 2)
    if reply[1] != 0x00:
        return VersionAndConfig(reply[1], None, None, None, None, None, None)
    end = reply.index(0, 2)
    version = reply[2:end].decode('latin-1')
    rest = reply[end + 1:]
    if len(rest) < 17:
        raise ValueError(f'16h reply too short after the version: {len(rest)} bytes')
    # The byte order of the 2-byte fields is not stated (p.45): little-endian like the counters (p.38). Check on a beacon
    word = lambda i: int.from_bytes(rest[i:i + 2], 'little')
    return VersionAndConfig(
        return_code=0x00,
        version=version,
        beacon_id=rest[0:6].hex().upper(),
        bst_period_ms=word(10),
        ac_timeout_retries=word(12),
        frequency=FREQUENCIES.get(rest[14], f'unknown {rest[14]:02X}h'),
        bac_speed_baud=BAC_SPEEDS.get(word(15)),
    )


def decode_version_and_config_ops1955(reply: bytes) -> VersionAndConfig:
    """Kapsch OPS1955 DDE_CONFIG 16h (Bed-47000000325-04 p.122-123): version, 12 unused, channel 1, baud rate 2,
    13 unused. Not the TGB layout: no BeaconID and no BST period, and the channel sits 2 bytes earlier."""
    _check(reply, 0x16, 2)
    if reply[1] != 0x00:
        return VersionAndConfig(reply[1], None, None, None, None, None, None)
    end = reply.index(0, 2)
    rest = reply[end + 1:]
    if len(rest) < 15:
        raise ValueError(f'16h reply too short after the version: {len(rest)} bytes')
    # "0000h-0007h": the byte order is not stated either; both orders agree when the high byte is 00h
    baud_code = max(rest[13], rest[14])
    return VersionAndConfig(
        return_code=0x00,
        version=reply[2:end].decode('latin-1'),
        beacon_id=None,
        bst_period_ms=None,
        ac_timeout_retries=None,
        frequency=FREQUENCIES.get(rest[12], f'unknown {rest[12]:02X}h'),
        bac_speed_baud=KAPSCH_BAC_SPEEDS.get(baud_code),
    )


def decode_beacon_id(reply: bytes) -> tuple[int, str | None]:
    """54h, any mode (p.49): (return code, BeaconID of the last BST sent, hex)."""
    _check(reply, 0x54, 2)
    if reply[1] != 0x00 or len(reply) < 9:
        return reply[1], None
    return 0x00, reply[3:9].hex().upper()
