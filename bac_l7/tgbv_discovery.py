"""Find the serial port of the TGBV on this PC (docs/tgbv_port_discovery.md).

The TGBV has an RS232 port, so a PC reaches it through an RS232-to-USB adapter. Windows knows the adapter's chip, not
what is behind it. So every USB serial adapter is a candidate, and the beacon is the one that answers a supervision
request (01h), which changes nothing and is accepted in any mode.

Each function does one job; discover_serial_config() shows their order.
"""
from dataclasses import dataclass

import serial
from serial.tools import list_ports

from ..bac_l2.bac_l2_host2beacon import ACK, ENQ, BacHost, BacL2Exception, ByteString, is_reply_to

SUPERVISION = 0x01          # BAC L7 command, any mode (TGB_VOIE_DS Ind2A p.37)
ATTEMPTS = 3                # a beacon in the middle of a message fails the first one
REPLY_TIMEOUT_S = 1.0       # a TGBV answers 01h in about 20 ms
QUIET_S = 0.25              # line quiet for this long: the next attempt can start

NO_ANSWER = "no answer, check the beacon's power and its RS232 cable"
IN_USE = 'in use by another program, close it first (the beacon service?)'


class TgbvDiscoveryError(Exception):
    """The TGBV was not found; the message says what was checked and what to do."""


@dataclass(frozen=True)
class Candidate:
    """A USB serial adapter, and what happened when we asked for a beacon behind it."""
    port: str
    adapter: str            # as the Device Manager shows it
    is_beacon: bool
    result: str             # for a person


class BeaconProbe(BacHost):
    """One question on a port that is already open: is there a beacon? Not a driver."""
    MAX_ENQ_RETRIES = 30    # about 0.3 s: the device may be something else, so do not insist

    def __init__(self, bac_l2_config: dict, line: serial.Serial):
        self.bac_l2_config = bac_l2_config
        self._use_line(line)

    def beacon_answers(self) -> bool:
        for _ in range(ATTEMPTS):
            try:
                self._send_request_message(bytes([SUPERVISION]))
                if is_reply_to(self._next_frame(), SUPERVISION):
                    return True
            except (BacL2Exception, IndexError):    # IndexError: a message that stops halfway
                pass
            self._drain_line(QUIET_S)
        return False

    def _next_frame(self) -> ByteString:
        if self.read_with_timeout(1, REPLY_TIMEOUT_S) != ENQ:
            raise BacL2Exception('no reply')
        self.serial.write(ACK)
        return self._receive_message()


def usb_serial_adapters() -> list:
    """The USB serial ports of this PC. Bluetooth, built-in and virtual (com0com) ports have no USB id."""
    return sorted((port for port in list_ports.comports() if port.vid is not None), key=lambda port: port.device)


def ask_for_beacon(port: str, adapter: str, bac_l2_config: dict) -> Candidate:
    """Open the port, ask, and close it again."""
    line_settings = {**bac_l2_config['beacon_host_serial_config'], 'port': port}
    try:
        with serial.Serial(**line_settings) as line:
            answers = BeaconProbe(bac_l2_config, line).beacon_answers()
    except serial.SerialException as error:
        return Candidate(port, adapter, False, open_failure(error))
    return Candidate(port, adapter, answers, 'beacon found' if answers else NO_ANSWER)


def open_failure(error: serial.SerialException) -> str:
    """Windows says "access denied" for a port that another program has open."""
    return IN_USE if 'PermissionError' in str(error) else str(error)


def ask_all_adapters(bac_l2_config: dict) -> list[Candidate]:
    return [ask_for_beacon(port.device, port.description, bac_l2_config) for port in usb_serial_adapters()]


def beacon_port(candidates: list[Candidate]) -> str:
    """The port of the one candidate that is a beacon."""
    if not candidates:
        raise TgbvDiscoveryError('TGBV not found: no USB serial adapter on this PC. Plug in its RS232-to-USB adapter.')
    beacons = [candidate.port for candidate in candidates if candidate.is_beacon]
    if not beacons:
        checked = '; '.join(f'{candidate.adapter}: {candidate.result}' for candidate in candidates)
        raise TgbvDiscoveryError(f'TGBV not found. {checked}.')
    if len(beacons) > 1:
        raise TgbvDiscoveryError(f'{len(beacons)} beacons answer, on {" and ".join(beacons)}. Choose one: set '
                                 f'beacon_host_serial_config.port in TGBV.json.')
    return beacons[0]


def discover_serial_config(bac_l2_config: dict) -> dict:
    """pyserial arguments: the line settings of TGBV.json, on the port where the beacon answers."""
    port = beacon_port(ask_all_adapters(bac_l2_config))
    return {**bac_l2_config['beacon_host_serial_config'], 'port': port}
