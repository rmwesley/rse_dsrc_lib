"""Check the decoders of the beacon's status replies on bytes built from Ind2A and the Kapsch BAC tables.
Needs no beacon.

Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.check_beacon_status
"""
import asyncio
import sys
from dataclasses import astuple

from ..bac_l7.ops1955_bac_l7 import Ops1955BacL7
from ..bac_l7.tgbv_bac_l7 import TgbvBacL7
from ..bac_l7.beacon_status import (
    Counters, decode_beacon_id, decode_counters, decode_supervision, decode_version_and_config,
    decode_version_and_config_ops1955, return_text,
)

COUNTERS = (bytes([0x02]) + bytes(10)                              # last-OBE counters, not kept
            + b''.join(n.to_bytes(2, 'little') for n in (1, 2, 3, 4, 5, 6, 7, 8, 513)))
VERSION_REPLY = (bytes([0x16, 0x00]) + b'TGBV#V1.2#FPGA 3\x00'
                 + bytes.fromhex('0007 00000001') + bytes(4)       # BeaconID, reserved
                 + (5).to_bytes(2, 'little') + (2).to_bytes(2, 'little') + bytes([0x03])
                 + (7).to_bytes(2, 'little') + bytes(11))
# Bed-47000000325-04 p.122-123: version, 12 unused, channel, baud rate 0007h, 13 unused
OPS_VERSION_REPLY = (bytes([0x16, 0x00]) + b'Kapsch TrafficCom AG - Layer7 - version 04.00.00\x00'
                     + bytes(12) + bytes([0x02]) + bytes([0x00, 0x07]) + bytes(13))


REPLIES = {0x01: bytes([0x01, 0x00, 0x01, 0x01]), 0x02: COUNTERS, 0x16: VERSION_REPLY, 0x1E: bytes([0x1E, 0x00]),
           0x54: bytes([0x54, 0x00, 0x01]) + bytes.fromhex('0007000000AB')}


async def driver_checks() -> dict[str, bool]:
    """The driver methods send the right command, without data, and decode its reply."""
    sent = []
    driver = TgbvBacL7.__new__(TgbvBacL7)       # no serial port

    async def send_command(message: bytes, *args, **kwargs) -> bytes:
        sent.append(message)
        return REPLIES[message[0]]
    driver.send_command = send_command
    supervision = await driver.read_supervision()
    counters = await driver.read_counters()
    config = await driver.read_version_and_config()
    beacon_id = await driver.read_beacon_id()
    reset_code = await driver.soft_reset()
    return {
        'driver sends 01h, 02h, 16h, 54h without data': sent[:4] == [b'\x01', b'\x02', b'\x16', b'\x54'],
        'TGB reset sends 1Eh with a 2-byte identifier': (reset_code, sent[4]) == (0, b'\x1e\x00\x00'),
        'driver decodes the replies': (supervision.transaction_in_progress, counters.frames_received_ok,
                                       config.bac_speed_baud, beacon_id.beacon_id)
                                      == (True, 513, 115200, '0007000000AB'),
    }


async def ops1955_checks() -> dict[str, bool]:
    """01h only outside Transparent, 02h as a ping in Transparent, no counters."""
    sent = []
    driver = Ops1955BacL7.__new__(Ops1955BacL7)     # no serial port, no settings file
    driver.mode = None

    async def send_command(message: bytes, *args, **kwargs) -> bytes:
        sent.append(message)
        return {0x00: bytes([0x00, 0x00]), 0x01: bytes([0x01, 0x00, 0x00, 0x00]), 0x02: bytes([0x02]) + bytes(28),
                0x65: bytes([0x65, 0x00])}[message[0]]
    driver.send_command = send_command
    stopped = await driver.read_supervision()
    await driver.set_mode(0x01)
    transparent = await driver.read_supervision()
    ping = sent[-1]
    try:
        await driver.read_counters()
        no_counters = False
    except NotImplementedError:
        no_counters = True
    reset_code = await driver.soft_reset()
    return {
        'OPS1955 resets with 65h and is Stopped after': (reset_code, sent[-1], driver.mode) == (0, b'\x65', 0x00),
        'OPS1955 01h in Stopped mode': stopped.mode == 'stopped' and sent[0] == b'\x01',
        'OPS1955 02h ping in Transparent mode': transparent.mode == 'transparent' and ping == b'\x02',
        'OPS1955 has no counters': no_counters,
    }


def main() -> bool:
    supervision = decode_supervision(bytes([0x01, 0x00, 0x01, 0x00]))
    restarted = decode_supervision(bytes([0x01, 0x0A]))
    config = decode_version_and_config(VERSION_REPLY)
    checks = {
        '01h transparent, no transaction': (supervision.mode, supervision.transaction_in_progress) == ('transparent', False),
        '01h return code text': supervision.return_text == 'OK',
        '01h without fields after an error': (restarted.return_text, restarted.mode) == ('beacon just restarted', None),
        '02h totals, little-endian': decode_counters(COUNTERS) == Counters(1, 2, 3, 4, 5, 6, 7, 8, 513),
        '16h version': config.version == 'TGBV#V1.2#FPGA 3',
        '16h BeaconID big-endian': config.beacon_id == '000700000001',
        '16h configuration': (config.bst_period_ms, config.ac_timeout_retries, config.frequency, config.bac_speed_baud)
                             == (5, 2, 'F3 5.8075 GHz', 115200),
        '16h refused in transparent mode': decode_version_and_config(bytes([0x16, 0x01])).version is None,
        '54h BeaconID': astuple(decode_beacon_id(REPLIES[0x54])) == (0, '0007000000AB'),
        '8Xh version error': return_text(0x83) == 'wrong version of command 3h',
        'OPS1955 16h, Kapsch layout': astuple(decode_version_and_config_ops1955(OPS_VERSION_REPLY)) == (
            0, 'Kapsch TrafficCom AG - Layer7 - version 04.00.00', None, None, None, 'F2 5.8025 GHz', 115200),
    }
    try:
        decode_counters(bytes([0x01]) + bytes(28))
        checks['a reply to another command is refused'] = False
    except ValueError:
        checks['a reply to another command is refused'] = True
    checks |= asyncio.run(driver_checks())
    checks |= asyncio.run(ops1955_checks())

    for name, ok in checks.items():
        print(f'{"PASS" if ok else "FAIL"}  {name}')
    return all(checks.values())


if __name__ == '__main__':
    sys.exit(0 if main() else 1)
