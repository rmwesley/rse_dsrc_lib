"""The commands each beacon driver lists (COMMANDS) and runs (run_command). No beacon, no serial port."""
import asyncio

import pytest

from rse_dsrc_lib.bac_l7.beacon_commands import BeaconCommandRefused
from rse_dsrc_lib.bac_l7.beacon_status import decode_version_and_config
from rse_dsrc_lib.dsrc_l7.dsrc_l7_rse import RSE_DRIVERS, beacon_commands

STOPPED, TRANSPARENT = b"\x00\x00", b"\x00\x01"
CONFIG_16H = {      # Ind2A p.45; Bed-47000000325-04 p.122-123
    "TGBV": b"\x16\x00TGBV#V1.2\x00" + bytes.fromhex("000700000001" "00000000" "1388" "012C" "01" "0007") + bytes(11),
    "OPS1955": b"\x16\x00Kapsch 04.00.00\x00" + bytes(12) + b"\x01\x00\x07" + bytes(13),
}
REPLIES = {
    0x00: b"\x00\x00", 0x1E: b"\x1e\x00", 0x65: b"\x65\x00", 0x61: b"\x61\x00",
    0x54: bytes.fromhex("5400010007000000AB"),      # Ind2A p.49
    0x56: bytes.fromhex("5600010001000004"),        # Ind2A p.52
    0x62: bytes.fromhex("62000101030201"),          # Bed-47000000325-04 p.125-126
}
SAYS = {
    ("TGBV", "read_config"): "TGBV#V1.2, BeaconID 000700000001, F1 5.7975 GHz",
    ("TGBV", "reset_beacon"): "TGBV#V1.2, BeaconID 000700000001, F1 5.7975 GHz",
    ("TGBV", "read_beacon_id"): "BeaconID of the last BST: 0007000000AB",
    ("TGBV", "read_communication_config"): "F1 5.7975 GHz, closes a transaction like a PERTEL, BST not shown in the "
                                           "monitoring reply",
    ("OPS1955", "read_config"): "Kapsch 04.00.00, F1 5.7975 GHz",
    ("OPS1955", "reset_beacon"): "Kapsch 04.00.00, F1 5.7975 GHz",
    ("OPS1955", "read_dsrc_config"): "F1 5.7975 GHz, BST every 3 ms, BeaconID changed by the beacon after each "
                                     "transaction, closes with ACn frames",
}


def driver_of(beacon, **replies):
    """A driver without its serial port; `driver.sent` is what reached the beacon."""
    driver = RSE_DRIVERS[beacon].__new__(RSE_DRIVERS[beacon])
    driver.RESTART_S = 0
    driver.mode = None
    driver.bac_l2_config = {"beacon_id_behavior_choice_name": "x", "release_command_config": "ACn",
                            "beacon_id_behaviors_config": {"x": {"behavior": 2}}}
    driver.sent = []
    answers = REPLIES | {0x16: CONFIG_16H[beacon]} | {int(k[1:], 16): v for k, v in replies.items()}

    async def send_command(message_content, **kwargs):
        driver.sent.append(message_content)
        return answers[message_content[0]]
    driver.send_command = send_command
    return driver


def test_the_16h_reply_of_a_real_tgbv():
    """Read on 2026-12-21, just after a reset: a BST every 5 ms, on a 115200 baud link."""
    config = decode_version_and_config(b"\x16\x00GEA_CATL_TGB_V1_3#\x00" + bytes(10)
                                       + bytes.fromhex("1388 012C 01 0007") + bytes(11))
    assert (config.version, config.beacon_id) == ("GEA_CATL_TGB_V1_3#", "000000000000")
    assert (config.bst_period_ms, config.frequency, config.bac_speed_baud) == (5, "F1 5.7975 GHz", 115200)


def test_every_command_listed_has_its_case_here():
    assert {(beacon, c.kind) for beacon in RSE_DRIVERS for c in beacon_commands(beacon)} == set(SAYS)


@pytest.mark.parametrize("beacon, kind", SAYS)
def test_a_command_sends_its_opcode_says_its_reply_and_leaves_the_beacon_transparent(beacon, kind):
    driver = driver_of(beacon)
    reply = asyncio.run(driver.run_command(kind))
    (command,) = [c for c in beacon_commands(beacon) if c.kind == kind]
    opcode = int(command.opcode.removesuffix("h"), 16)
    if command.needs_stopped:
        assert driver.sent[0] == STOPPED and driver.sent[1][0] == opcode
    else:
        assert driver.sent[0][0] == opcode
    assert driver.sent[-1] == TRANSPARENT and str(reply) == SAYS[beacon, kind]


def test_a_reset_ops1955_gets_our_dsrc_settings_again():
    """CD_RESET puts back Kapsch's defaults: BST every 10 ms, UI closing frames (p.128)."""
    driver = driver_of("OPS1955")
    asyncio.run(driver.run_command("reset_beacon"))
    assert driver.sent == [b"\x65", STOPPED, b"\x16", bytes.fromhex("610101030201"), TRANSPARENT]


def test_a_refused_command_raises_and_leaves_the_beacon_transparent():
    driver = driver_of("TGBV", x56=b"\x56\x01")
    with pytest.raises(BeaconCommandRefused, match="56h refused: 01h, wrong mode"):
        asyncio.run(driver.run_command("read_communication_config"))
    assert driver.sent[-1] == TRANSPARENT


def test_a_refused_reset_does_not_wait_for_a_restart():
    driver = driver_of("TGBV", x1E=b"\x1e\x02")
    with pytest.raises(BeaconCommandRefused, match="transaction in progress"):
        asyncio.run(driver.run_command("reset_beacon"))
    assert driver.sent == [b"\x1e\x00\x00", TRANSPARENT]


def test_a_command_of_another_beacon_sends_nothing():
    driver = driver_of("OPS1955")
    with pytest.raises(ValueError, match="no command read_beacon_id"):
        asyncio.run(driver.run_command("read_beacon_id"))
    assert driver.sent == []
