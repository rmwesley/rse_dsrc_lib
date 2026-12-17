"""Find the serial port of the Kapsch OPS-1955 on this PC (docs/ops1955_port_discovery.md).

The Kapsch service "Kapsch OPS-1955 Layer 7 CEN" drives the OPS-1955 over USB and offers BAC on its own end of a
com0com pair: the [BAC] port of Kapsch_OPS1955_config.ini, next to the service program (OPSCOM). The Kapsch
installer installs com0com (its MSI holds com0com_32_setup.exe, com0com_64_setup.exe and com0com_install.bat).
The host opens the other end of that pair. com0com keeps the port names of each pair under
HKLM\\SYSTEM\\CurrentControlSet\\Services\\com0com\\Parameters\\CNCA<n> / CNCB<n>, value PortName.

Standard library only. Each function does one job; discover_serial_config() shows their order.
"""
import configparser
import re
import shlex
import subprocess
import winreg
from dataclasses import dataclass
from pathlib import Path

KAPSCH_L7_SERVICE = "Kapsch OPS-1955 Layer 7 CEN"
KAPSCH_INI_NAME = "Kapsch_OPS1955_config.ini"
SERVICES_KEY = r"SYSTEM\CurrentControlSet\Services"
COM0COM_PARAMETERS_KEY = SERVICES_KEY + r"\com0com\Parameters"
SERVICE_RUNNING = 4                      # SERVICE_STATUS.dwCurrentState, as `sc query` prints it
PARITY_LETTERS = {"none": "N", "even": "E", "odd": "O", "mark": "M", "space": "S"}   # pyserial's letters
LINE_SETTINGS = ("baudrate", "parity", "stopbits")


class Ops1955DiscoveryError(Exception):
    """The OPS-1955 port cannot be found automatically; the message says what was checked and what to do."""


@dataclass(frozen=True)
class KapschBacSettings:
    """The [BAC] section of the Kapsch ini: the service's end of the serial line."""
    active: bool
    port: str
    baudrate: int
    parity: str          # pyserial letter
    stopbits: float


def registry_value(key_path: str, name: str) -> str:
    """One value under HKEY_LOCAL_MACHINE (read-only, no admin rights needed)."""
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
        return winreg.QueryValueEx(key, name)[0]


def service_image_path(service_name: str) -> str:
    """The command line Windows starts the service with (its ImagePath)."""
    try:
        return registry_value(rf"{SERVICES_KEY}\{service_name}", "ImagePath")
    except FileNotFoundError:
        raise Ops1955DiscoveryError(
            f'service "{service_name}" is not installed. Install the OPS-1955 Layer 7 software with the BAC '
            f'interface, or set beacon_host_serial_config.port to a COM port.') from None


def program_from_image_path(image_path: str) -> Path:
    """The program of a service command line: its first word, quoted or not."""
    return Path(shlex.split(image_path, posix=False)[0].strip('"'))


def read_kapsch_bac_settings(ini_path: Path) -> KapschBacSettings:
    """Read the [BAC] section of the Kapsch ini."""
    if not ini_path.is_file():
        raise Ops1955DiscoveryError(f"{ini_path} not found next to the service program.")
    return parse_kapsch_bac_settings(ini_path.read_text(encoding="latin-1"), ini_path)


def parse_kapsch_bac_settings(text: str, ini_path: Path) -> KapschBacSettings:
    """The [BAC] section of the Kapsch ini text; ini_path only names the file in errors."""
    ini = configparser.ConfigParser()
    ini.read_string(text)
    if not ini.has_section("BAC"):
        raise Ops1955DiscoveryError(f"no [BAC] section in {ini_path}: the BAC interface is not installed.")
    bac = ini["BAC"]
    parity = bac.get("parity", "").strip().lower()
    if parity not in PARITY_LETTERS:
        raise Ops1955DiscoveryError(f'[BAC] parity "{parity}" in {ini_path} is not one of {", ".join(PARITY_LETTERS)}.')
    return KapschBacSettings(active=bac.getboolean("active", fallback=False), port=bac.get("port", "").strip(),
                             baudrate=bac.getint("baudrate"), parity=PARITY_LETTERS[parity],
                             stopbits=bac.getfloat("stopbits"))


def check_bac_active(bac: KapschBacSettings, ini_path: Path) -> None:
    """Raise unless the service offers BAC on a named port."""
    if not bac.active:
        raise Ops1955DiscoveryError(f"[BAC] active is not true in {ini_path}. Set active = true and restart "
                                    f"the service.")
    if not bac.port:
        raise Ops1955DiscoveryError(f"[BAC] port is empty in {ini_path}.")


def com0com_port_names() -> dict[str, str]:
    """The port name of each com0com port, e.g. {"CNCA0": "OPSCOM", "CNCB0": "COM13"}."""
    try:
        parameters = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, COM0COM_PARAMETERS_KEY)
    except FileNotFoundError:
        raise Ops1955DiscoveryError(f"com0com is not installed (no HKLM\\{COM0COM_PARAMETERS_KEY}).") from None
    with parameters:
        port_ids = [winreg.EnumKey(parameters, index) for index in range(winreg.QueryInfoKey(parameters)[0])]
    return {port_id: registry_value(rf"{COM0COM_PARAMETERS_KEY}\{port_id}", "PortName") for port_id in port_ids}


def com0com_peer_name(port_name: str, names: dict[str, str]) -> str:
    """The name of the other end of the com0com pair that port_name belongs to (CNCA<n> <-> CNCB<n>)."""
    port_ids = [port_id for port_id, name in names.items() if name.upper() == port_name.upper()]
    if not port_ids:
        raise Ops1955DiscoveryError(f'the service\'s BAC port "{port_name}" is not a com0com port. A real serial '
                                    f'cable cannot be found automatically: set beacon_host_serial_config.port.')
    port_id = port_ids[0]
    peer_id = {"CNCA": "CNCB", "CNCB": "CNCA"}[port_id[:4].upper()] + port_id[4:]
    if peer_id not in names:
        raise Ops1955DiscoveryError(f'com0com port {port_id} ("{port_name}") has no peer {peer_id}.')
    return names[peer_id]


def service_state(service_name: str) -> int:
    """The service's current state number (4 = running), as `sc query` prints it (no admin rights needed)."""
    result = subprocess.run(["sc", "query", service_name], capture_output=True, text=True)
    return parse_sc_state(result.stdout)


def parse_sc_state(sc_output: str) -> int:
    """The state number in `sc query` output ("STATE : 4  RUNNING")."""
    match = re.search(r"^\s*STATE\s*:\s*(\d+)", sc_output, re.M)
    if not match:
        raise Ops1955DiscoveryError(f"cannot read the service state from `sc query`: {sc_output.strip()[:200]}")
    return int(match.group(1))


def check_service_running(service_name: str) -> None:
    """Raise unless the service runs: its end of the com0com pair is closed otherwise."""
    if service_state(service_name) != SERVICE_RUNNING:
        raise Ops1955DiscoveryError(f'service "{service_name}" is not running. Start it (services.msc).')


def host_serial_config(bac: KapschBacSettings, peer: str) -> dict:
    """pyserial arguments for the host's end: the peer port, with the service's line settings."""
    return {"port": peer, "baudrate": bac.baudrate, "parity": bac.parity, "stopbits": bac.stopbits}


def resolve_serial_config(settings: dict, discover=None) -> dict:
    """The settings' pyserial arguments; with port "auto", the discovered ones (discover: for tests)."""
    if settings.get("port") != "auto":
        return settings
    discovered = (discover or discover_serial_config)()
    check_line_settings_match(settings, discovered)
    return discovered


def check_line_settings_match(settings: dict, discovered: dict) -> None:
    """Raise when a line setting of the settings file differs from the Kapsch ini's: the two ends must agree."""
    differ = [f"{name} {settings[name]} (Kapsch ini: {discovered[name]})"
              for name in LINE_SETTINGS if name in settings and settings[name] != discovered[name]]
    if differ:
        raise Ops1955DiscoveryError(f"beacon_host_serial_config differs from the Kapsch service's [BAC]: "
                                    f"{', '.join(differ)}. Make OPS1955.json match it.")


def discover_serial_config(service_name: str = KAPSCH_L7_SERVICE) -> dict:
    """pyserial arguments for the host's end of the Kapsch service's com0com pair."""
    ini_path = program_from_image_path(service_image_path(service_name)).parent / KAPSCH_INI_NAME
    bac = read_kapsch_bac_settings(ini_path)
    check_bac_active(bac, ini_path)
    peer = com0com_peer_name(bac.port, com0com_port_names())
    check_service_running(service_name)
    return host_serial_config(bac, peer)
