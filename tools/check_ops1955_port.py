"""Show how the OPS-1955 port is found on this PC, step by step. Read-only: opens no port, changes nothing.

Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.check_ops1955_port [--service "Kapsch OPS-1955 Layer 7 CEN"]
"""
import argparse
import sys

from ..bac_l7.ops1955_discovery import (
    KAPSCH_INI_NAME, KAPSCH_L7_SERVICE, Ops1955DiscoveryError, check_bac_active, check_service_running,
    com0com_peer_name, com0com_port_names, host_serial_config, program_from_image_path, read_kapsch_bac_settings,
    service_image_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--service", default=KAPSCH_L7_SERVICE, help="name of the Kapsch Layer 7 service")
    return parser.parse_args()


def show_steps(service_name: str) -> dict:
    """Print each discovery step's result; return the host's serial config."""
    program = program_from_image_path(service_image_path(service_name))
    print(f"service program: {program}")
    ini_path = program.parent / KAPSCH_INI_NAME
    bac = read_kapsch_bac_settings(ini_path)
    print(f"[BAC] in {ini_path}: {bac}")
    check_bac_active(bac, ini_path)
    names = com0com_port_names()
    print(f"com0com ports: {names}")
    peer = com0com_peer_name(bac.port, names)
    print(f"peer of {bac.port}: {peer}")
    check_service_running(service_name)
    print("service: running")
    return host_serial_config(bac, peer)


def main() -> int:
    args = parse_args()
    try:
        config = show_steps(args.service)
    except Ops1955DiscoveryError as error:
        print(f"OPS1955 port auto: {error}")
        return 1
    print(f"host serial config: {config}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
