"""Run the default transaction of each given TD once on a real beacon and print one outcome per TD.

Prints outcomes only (no PAN, plate or key values); the details stay in the usual log files.
Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.run_transactions TIS RPASS ECOPASS
    python -m rse_dsrc_lib.tools.run_transactions          (all the TDs of the config)
"""
import argparse
import asyncio
import logging

from ..dsrc_l7.dsrc_transactions import CTX_TRANSACTION_REGISTRY, TD_PROFILES
from ..dsrc_l7.efc_application import build_efc_app
from ..dsrc_l7.transaction_runner import TransactionRunner


class ObeAuthOutcome(logging.Handler):
    """Keep the result of the OBE authentication: today it is only logged, not returned."""
    def __init__(self):
        super().__init__()
        self.result = 'not checked'

    def emit(self, record):
        message = record.getMessage()
        if 'OBE is authentic' in message:
            self.result = 'authentic'
        elif 'Fraudulent OBE' in message:
            self.result = 'INVALID'


async def run_all(rse_app, td_keys: list[str]):
    runner = TransactionRunner(rse_app, CTX_TRANSACTION_REGISTRY)
    for td_key in td_keys:
        auth = ObeAuthOutcome()
        logging.getLogger('rse_dsrc_lib.dsrc_l7.dsrc_l7_rse').addHandler(auth)
        try:
            result = await runner.run(TD_PROFILES[td_key])
        finally:
            logging.getLogger('rse_dsrc_lib.dsrc_l7.dsrc_l7_rse').removeHandler(auth)
        # The exception type only: messages can hold OBE data
        error_type = result.error.split('(')[0] if result.error else ''
        print(f'{td_key:<12} {result.outcome:<8} {error_type:<36} OBE auth: {auth.result}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('td_keys', nargs='*', metavar='TD', help='TD keys of the config (default: all)')
    parser.add_argument('--beacon', default='TGBV')
    args = parser.parse_args()

    unknown = set(args.td_keys) - set(TD_PROFILES)
    if unknown:
        parser.error(f'unknown TD: {sorted(unknown)}, use {list(TD_PROFILES)}')

    efc_app = build_efc_app(args.beacon, aid=1)
    asyncio.run(run_all(efc_app.rse_app, args.td_keys or list(TD_PROFILES)))


if __name__ == '__main__':
    main()
