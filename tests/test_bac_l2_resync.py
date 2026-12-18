"""BAC L2 resync after a failed exchange (docs/bac_l2_resync.md), on a fake serial port: no beacon needed.

The junk replays the 2026-12-17 TGBV incident: a resent 02h reply, then the beacon's queued ENQs and an ACK.
"""
import asyncio
from types import SimpleNamespace

import pytest

from rse_dsrc_lib.bac_l2 import bac_l2_host2beacon
from rse_dsrc_lib.bac_l2.bac_l2_host2beacon import ACK, ENQ, BacHost, BacL2Exception

RESENT_02H_REPLY = bytes.fromhex("1002" "02F3E2E08E0800000008007C02C70E930B651010C2C75A1A8E1438080317" "1003D9A5")
JUNK = [RESENT_02H_REPLY, ENQ * 300 + ACK]


class FakeSerial:
    """Each read returns the next chunk (the bytes that arrived during that read's timeout), then nothing."""

    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.timeout = None
        self.read_timeouts = []     # the timeout each read ran with

    @property
    def reads(self):
        return len(self.read_timeouts)

    def read(self, size=1):
        self.read_timeouts.append(self.timeout)
        return self.chunks.pop(0) if self.chunks else b''


def host_on(port: FakeSerial) -> BacHost:
    host = BacHost.__new__(BacHost)        # no port opened, no settings file read
    host.serial = port
    host.receiver = SimpleNamespace(EOT_CHAR_TIMEOUT=1000 / 115200 * 2)     # TGBV: T1 + T2 = 17 ms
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


def test_resync_waits_at_least_the_minimum_quiet_window():
    port = FakeSerial(JUNK)
    host_on(port)._resync_line()                      # TGBV's T1 + T2 (17 ms) is shorter than the minimum
    assert port.read_timeouts == [bac_l2_host2beacon.RESYNC_MIN_QUIET_S] * 3 and not port.chunks


def test_a_failed_exchange_leaves_a_quiet_line_and_still_fails():
    port = FakeSerial(JUNK)
    host = host_on(port)

    def fail_like_the_incident(message_content):
        raise BacL2Exception('Message did not start with DLE/STX = 0x1002 control sequence!!: 0x06')
    host._send_request_message = fail_like_the_incident

    with pytest.raises(BacL2Exception, match="DLE/STX"):
        asyncio.run(host.send_command_and_await_response(bytes([0x01])))
    assert not port.chunks          # the junk is gone: the next command starts clean


def test_a_missing_eot_is_logged_before_it_raises(caplog):
    receiver = bac_l2_host2beacon.BacMsgReceiver.__new__(bac_l2_host2beacon.BacMsgReceiver)
    receiver.serial_instance, receiver.EOT_CHAR_TIMEOUT = FakeSerial([ENQ]), 0.017
    logger = bac_l2_host2beacon.bac_serial_wrapper_logger
    logger.addHandler(caplog.handler)       # the lib's logger does not propagate
    try:
        with pytest.raises(BacL2Exception, match="non-EOT"):
            receiver._receive_eot_char()
    finally:
        logger.removeHandler(caplog.handler)
    assert "Expected EOT (0x04) after the message, got 0x05" in caplog.text


def test_a_reply_is_the_frame_with_the_command_code():
    assert bac_l2_host2beacon.is_reply_to(bytes([0x01, 0x00]), 0x01)
    assert not bac_l2_host2beacon.is_reply_to(bytes([0x02, 0x00]), 0x01)
    assert not bac_l2_host2beacon.is_reply_to(b'', 0x01)


def test_stale_frames_are_dropped_until_the_reply_comes():
    """The incident's resent 02h reply, then a late VST (03h), then the 01h reply the host waits for."""
    host = host_on(FakeSerial([]))
    frames = [bytes.fromhex("02F3E2E0"), bytes.fromhex("0300AABB"), bytes.fromhex("01000100")]

    async def next_frame(response_timeout):
        return frames.pop(0)
    host._receive_response_message = next_frame
    assert asyncio.run(host._await_reply(0x01, 5.0)) == bytes.fromhex("01000100") and not frames


def test_the_reply_timeout_covers_the_stale_frames_too():
    host = host_on(FakeSerial([]))
    timeouts = []

    async def stale_frame(response_timeout):
        timeouts.append(response_timeout)
        if response_timeout == 0.0:
            raise BacL2Exception("No response from beacon")
        await asyncio.sleep(0.02)
        return bytes([0x03, 0x00])
    host._receive_response_message = stale_frame
    with pytest.raises(BacL2Exception):
        asyncio.run(host._await_reply(0x01, 0.05))
    assert timeouts[0] == pytest.approx(0.05, abs=0.01) and timeouts[-1] == 0.0
