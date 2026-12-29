"""Show how the TGBV's port is found on this PC: each USB serial adapter, and whether a beacon answers behind it.

It only asks for the beacon's state, and changes no setting. Stop the beacon service first: it holds the port.

Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.check_tgbv_port
"""
import argparse
import sys

from ..bac_l2.bac_l2_host2beacon import load_bac_l2_settings
from ..bac_l7.tgbv_discovery import TgbvDiscoveryError, ask_all_adapters, beacon_port


def main() -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    bac_l2_config = load_bac_l2_settings('TGBV')
    print(f"port in TGBV.json: {bac_l2_config['beacon_host_serial_config']['port']}")
    candidates = ask_all_adapters(bac_l2_config)
    for candidate in candidates:
        print(f'{candidate.port}  {candidate.adapter}: {candidate.result}')
    try:
        print(f'TGBV found on {beacon_port(candidates)}')
    except TgbvDiscoveryError as error:
        print(error)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
