"""Loop over the given TDs on a real beacon and print one line per transaction. Ctrl+C stops it.

Prints outcomes only (no PAN, plate or key values). Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.run_campaign TIS DE                 (until Ctrl+C)
    python -m rse_dsrc_lib.tools.run_campaign TIS DE --count 6 --pause 1
"""
import argparse
import asyncio
import time

from ..dsrc_l7.campaign import Campaign
from ..dsrc_l7.dsrc_transactions import CTX_TRANSACTION_REGISTRY, TD_PROFILES
from ..dsrc_l7.efc_application import build_efc_app
from ..dsrc_l7.td_schedules import Cycle
from ..dsrc_l7.transaction_runner import TransactionRunner

OBE_AUTH_TEXT = {True: 'authentic', False: 'INVALID', None: 'not checked'}


async def run(campaign: Campaign, count: int | None):
    stop = asyncio.Event()
    done = 0
    async for result in campaign.run(stop):
        done += 1
        print(f'{time.strftime("%H:%M:%S")} {done:>4} {result.td:<12} {result.outcome:<8} '
              f'OBE auth: {OBE_AUTH_TEXT[result.obe_authentic]}', flush=True)
        if done == count:
            stop.set()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('td_keys', nargs='+', metavar='TD', help='TD keys of the config, run in turn')
    parser.add_argument('--count', type=int, help='stop after this number of transactions (default: no limit)')
    parser.add_argument('--pause', type=float, default=3.0, help='seconds between transactions (default: 3)')
    parser.add_argument('--beep', action='store_true', help='close with SET_MMI instead of ECHO')
    parser.add_argument('--beacon', default='TGBV')
    args = parser.parse_args()

    unknown = set(args.td_keys) - set(TD_PROFILES)
    if unknown:
        parser.error(f'unknown TD: {sorted(unknown)}, use {list(TD_PROFILES)}')

    runner = TransactionRunner(build_efc_app(args.beacon).rse_app, CTX_TRANSACTION_REGISTRY)
    campaign = Campaign(runner, Cycle(args.td_keys), TD_PROFILES, pause_s=args.pause, set_mmi=args.beep)
    try:
        asyncio.run(run(campaign, args.count))
    except KeyboardInterrupt:
        print('Stopped')


if __name__ == '__main__':
    main()
