"""Check the decoders of the beacon's status replies on bytes built from Ind2A. Needs no beacon.

Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.check_beacon_status
"""
import sys

from ..bac_l7.beacon_status import (
    Counters, decode_beacon_id, decode_counters, decode_supervision, decode_version_and_config, return_text,
)

COUNTERS = (bytes([0x02]) + bytes(10)                              # last-OBE counters, not kept
            + b''.join(n.to_bytes(2, 'little') for n in (1, 2, 3, 4, 5, 6, 7, 8, 513)))
VERSION_REPLY = (bytes([0x16, 0x00]) + b'TGBV#V1.2#FPGA 3\x00'
                 + bytes.fromhex('0007 00000001') + bytes(4)       # BeaconID, reserved
                 + (5).to_bytes(2, 'little') + (2).to_bytes(2, 'little') + bytes([0x03])
                 + (7).to_bytes(2, 'little') + bytes(11))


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
        '54h BeaconID': decode_beacon_id(bytes([0x54, 0x00, 0x01]) + bytes.fromhex('0007000000AB')) == (0, '0007000000AB'),
        '8Xh version error': return_text(0x83) == 'wrong version of command 3h',
    }
    try:
        decode_counters(bytes([0x01]) + bytes(28))
        checks['a reply to another command is refused'] = False
    except ValueError:
        checks['a reply to another command is refused'] = True

    for name, ok in checks.items():
        print(f'{"PASS" if ok else "FAIL"}  {name}')
    return all(checks.values())


if __name__ == '__main__':
    sys.exit(0 if main() else 1)
