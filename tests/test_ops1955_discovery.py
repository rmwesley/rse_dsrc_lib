"""ops1955_discovery: the pure steps (ini, com0com pair, service command line, sc output) with made-up inputs."""
from pathlib import Path

import pytest

from rse_dsrc_lib.bac_l7.ops1955_discovery import (
    KapschBacSettings, Ops1955DiscoveryError, check_bac_active, com0com_peer_name, host_serial_config,
    parse_kapsch_bac_settings, parse_sc_state, program_from_image_path, resolve_serial_config)

INI = Path("Kapsch_OPS1955_config.ini")
KAPSCH_INI = """# comment
[BAC]
active = true
port = OPSCOM
baudrate = 115200
parity = even
stopbits = 2

[TRX]
port =
"""
NAMES = {"CNCA0": "OPSCOM", "CNCB0": "COM13", "CNCA1": "COM14", "CNCB1": "COM15"}


def test_parse_kapsch_bac_settings():
    assert parse_kapsch_bac_settings(KAPSCH_INI, INI) == KapschBacSettings(True, "OPSCOM", 115200, "E", 2.0)


def test_parse_refuses_an_unknown_parity():
    with pytest.raises(Ops1955DiscoveryError, match="parity"):
        parse_kapsch_bac_settings(KAPSCH_INI.replace("even", "evenish"), INI)


def test_parse_refuses_an_ini_without_bac():
    with pytest.raises(Ops1955DiscoveryError, match=r"no \[BAC\]"):
        parse_kapsch_bac_settings("[TRX]\nport =\n", INI)


def test_check_bac_active_refuses_an_inactive_bac():
    with pytest.raises(Ops1955DiscoveryError, match="active is not true"):
        check_bac_active(KapschBacSettings(False, "OPSCOM", 115200, "E", 2.0), INI)


@pytest.mark.parametrize("port, peer", [("OPSCOM", "COM13"), ("opscom", "COM13"), ("COM13", "OPSCOM"),
                                        ("COM15", "COM14")])
def test_com0com_peer_name(port, peer):
    assert com0com_peer_name(port, NAMES) == peer


def test_com0com_peer_name_refuses_a_port_outside_com0com():
    with pytest.raises(Ops1955DiscoveryError, match="not a com0com port"):
        com0com_peer_name("COM3", NAMES)


def test_com0com_peer_name_refuses_a_half_pair():
    with pytest.raises(Ops1955DiscoveryError, match="has no peer CNCB0"):
        com0com_peer_name("OPSCOM", {"CNCA0": "OPSCOM"})


@pytest.mark.parametrize("image_path", [
    r'"C:\Program Files (x86)\Kapsch\OPS1955\Kapsch_OPS-1955_Layer_7_CEN.exe" "C:\Program Files (x86)\Kapsch'
    r'\OPS1955\OPS1955_fpga.bit" OPS-1955',
    r'C:\Kapsch\OPS1955\Kapsch_OPS-1955_Layer_7_CEN.exe OPS-1955',
])
def test_program_from_image_path(image_path):
    assert program_from_image_path(image_path).name == "Kapsch_OPS-1955_Layer_7_CEN.exe"


def test_parse_sc_state():
    output = ("SERVICE_NAME: Kapsch OPS-1955 Layer 7 CEN\n        TYPE               : 10  WIN32_OWN_PROCESS\n"
              "        STATE              : 4  RUNNING\n        WIN32_EXIT_CODE    : 0  (0x0)\n")
    assert parse_sc_state(output) == 4


def test_parse_sc_state_refuses_an_error():
    with pytest.raises(Ops1955DiscoveryError, match="service state"):
        parse_sc_state("[SC] EnumQueryServicesStatus:OpenService FAILED 1060:\n")


def test_resolve_serial_config_keeps_a_named_port():
    settings = {"port": "COM13", "baudrate": 115200, "parity": "E", "stopbits": 2}
    assert resolve_serial_config(settings, discover=lambda: pytest.fail("no discovery")) is settings


DISCOVERED = {"port": "COM13", "baudrate": 115200, "parity": "E", "stopbits": 2.0}


def test_resolve_serial_config_discovers_auto():
    settings = {"port": "auto", "baudrate": 115200, "parity": "E", "stopbits": 2}
    assert resolve_serial_config(settings, discover=lambda: DISCOVERED) == DISCOVERED
    assert resolve_serial_config({"port": "auto"}, discover=lambda: DISCOVERED) == DISCOVERED


def test_resolve_serial_config_refuses_line_settings_unlike_the_ini():
    with pytest.raises(Ops1955DiscoveryError, match=r"baudrate 9600 \(Kapsch ini: 115200\), parity N"):
        resolve_serial_config({"port": "auto", "baudrate": 9600, "parity": "N"}, discover=lambda: DISCOVERED)


def test_the_ops1955_driver_opens_the_discovered_port(monkeypatch):
    """BacHost opens the port _serial_config() gives; the OPS1955 driver resolves "auto" there (no port opened)."""
    from rse_dsrc_lib.bac_l7 import ops1955_discovery
    from rse_dsrc_lib.bac_l7.ops1955_bac_l7 import Ops1955BacL7
    monkeypatch.setattr(ops1955_discovery, "discover_serial_config", lambda: DISCOVERED)
    driver = Ops1955BacL7.__new__(Ops1955BacL7)
    driver.bac_l2_config = {"beacon_host_serial_config": {"port": "auto"}}
    assert driver._serial_config() == DISCOVERED


def test_host_serial_config():
    bac = KapschBacSettings(True, "OPSCOM", 115200, "E", 2.0)
    assert host_serial_config(bac, "COM13") == {"port": "COM13", "baudrate": 115200, "parity": "E", "stopbits": 2.0}
