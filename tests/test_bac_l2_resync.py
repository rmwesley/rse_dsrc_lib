"""BAC L2 resync after a failed exchange (docs/bac_l2_resync.md), on a fake serial port: no beacon needed.

The junk replays the 2026-12-17 TGBV incident: a resent 02h reply, then the beacon's queued ENQs and an ACK.
"""
from rse_dsrc_lib.bac_l2 import bac_l2_host2beacon
from rse_dsrc_lib.bac_l2.bac_l2_host2beacon import ACK, ENQ, BacHost

RESENT_02H_REPLY = bytes.fromhex("1002" "02F3E2E08E0800000008007C02C70E930B651010C2C75A1A8E1438080317" "1003D9A5")
JUNK = [RESENT_02H_REPLY, ENQ * 300 + ACK]


class FakeSerial:
    """Each read returns the next chunk (the bytes that arrived during that read's timeout), then nothing."""

    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.timeout = None
        self.reads = 0

    def read(self, size=1):
        self.reads += 1
        return self.chunks.pop(0) if self.chunks else b''


def host_on(port: FakeSerial) -> BacHost:
    host = BacHost.__new__(BacHost)        # no port opened, no settings file read
    host.serial = port
    return host


def test_drain_line_drops_everything_until_quiet():
    port = FakeSerial(JUNK)
    assert host_on(port)._drain_line(0.25) == RESENT_02H_REPLY + ENQ * 300 + ACK
    assert port.reads == 3 and port.timeout is None          # the quiet read ends it; the old timeout is back


def test_drain_line_on_a_quiet_line_drops_nothing():
    assert host_on(FakeSerial([]))._drain_line(0.25) == b''


def test_drain_line_stops_on_a_line_that_never_goes_quiet():
    port = FakeSerial([ENQ] * 1000)
    assert host_on(port)._drain_line(0.25) == ENQ * bac_l2_host2beacon.MAX_DRAIN_ROUNDS
