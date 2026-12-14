"""Check the serial protocol (BAC L2) against a fake beacon: no hardware needed.

The fake beacon follows TGB_VOIE_DS_Ind2A, 4.1.1: it is the primary station, so it wins an ENQ conflict.
Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.check_bac_l2
"""
import asyncio
import sys
import time

from ..bac_l2 import bac_l2_host2beacon as bac_l2
from ..bac_l2.bac_l2_host2beacon import ACK, ENQ, EOT, BacHost, BacL2Exception, wrap_message

REQUEST = bytes([0x01])
ANSWER = bytes([0x01, 0x00, 0x01, 0x00])
LATE_VST = bytes([0x03, 0x00, 0x91])


class ReadWithoutTimeLimit(Exception):
    pass


class FakeBeacon:
    """Stands in for serial.Serial: the host writes to it and reads from it."""
    baudrate = 115200

    def __init__(self, answers=True, powered=True, late_message=None, renews_enq=True):
        self.timeout = None
        self.answers = answers
        self.powered = powered
        self.renews_enq = renews_enq
        self.to_host = bytearray()
        self.message = None         # Announced with an ENQ, not sent yet
        self.frame_sent = False
        self.requests = []          # Requests received in full
        if late_message:
            self._announce(late_message)

    def _announce(self, message: bytes):
        self.message = message
        self.to_host += ENQ

    def read(self, size=1) -> bytes:
        if not self.to_host:
            if self.timeout is None:
                raise ReadWithoutTimeLimit
            time.sleep(self.timeout)
            return b''
        data = bytes(self.to_host[:size])
        del self.to_host[:size]
        return data

    def write(self, data: bytes):
        if not self.powered:
            return
        if data == ENQ:
            if self.message is None:
                self.to_host += ACK
            elif self.renews_enq:
                self.to_host += ENQ     # Conflict: the primary station insists
            else:
                self.message = None     # Gives up, so the host can send
        elif data == ACK:
            if self.frame_sent:
                self.to_host += EOT
                self.message, self.frame_sent = None, False
            elif self.message is not None:
                self.to_host += wrap_message(self.message)
                self.frame_sent = True
        elif data == EOT:
            if self.answers:
                self._announce(ANSWER)
        else:
            self.requests.append(data)
            self.to_host += ACK

    def close(self):
        pass


# Case, fake beacon settings, expected result
CASES = [
    ('normal exchange', {}, 'answer'),
    ('conflict with a late VST', {'late_message': LATE_VST}, 'answer'),
    ('conflict, beacon gives up', {'late_message': LATE_VST, 'renews_enq': False}, 'answer'),
    ('beacon never answers', {'answers': False}, 'BacL2Exception'),
    ('beacon switched off', {'powered': False}, 'BacL2Exception'),
]


async def run_case(settings: dict) -> str:
    beacon = FakeBeacon(**settings)
    real_serial = bac_l2.serial.Serial
    bac_l2.serial.Serial = lambda *args, **kwargs: beacon
    try:
        host = BacHost('TGBV')
    finally:
        bac_l2.serial.Serial = real_serial

    try:
        response = await asyncio.wait_for(host.send_command(REQUEST), timeout=10)
    except BacL2Exception:
        return 'BacL2Exception'
    except ReadWithoutTimeLimit:
        return 'HANG (read without a time limit)'
    except TimeoutError:
        return f'HANG (request received by the beacon: {bool(beacon.requests)})'
    finally:
        host.close()
    return 'answer' if response == ANSWER else 'wrong answer'


async def run_all() -> bool:
    all_ok = True
    for name, settings, expected in CASES:
        start = time.monotonic()
        result = await run_case(settings)
        ok = result == expected
        all_ok = all_ok and ok
        print(f'{"PASS" if ok else "FAIL"}  {name:<28} {result:<48} {time.monotonic() - start:5.1f}s', flush=True)
    return all_ok


if __name__ == '__main__':
    sys.exit(0 if asyncio.run(run_all()) else 1)
