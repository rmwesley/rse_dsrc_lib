"""Validate a TD transaction config and print its profiles. Needs no beacon, keys or DLL.

Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.show_td_profiles rse_dsrc_lib/settings/td_transaction_config.json
"""
import argparse
import json
import pathlib
import re

from ..toll_charging_security.td_profiles import load_profiles

# Read as text: importing the registry would load the keys and the beacon drivers
TRANSACTIONS_SOURCE = pathlib.Path(__file__).resolve().parent.parent / 'dsrc_l7/dsrc_transactions.py'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('config', type=pathlib.Path)
    args = parser.parse_args()

    transactions = re.findall(r'^@(?:dsrc|ctx)_transaction\("(\w+)"\)', TRANSACTIONS_SOURCE.read_text('utf-8'), re.MULTILINE)
    config = json.loads(args.config.read_text('utf-8'))
    for profile in load_profiles(config, transactions).values():
        print(profile)


if __name__ == '__main__':
    main()
