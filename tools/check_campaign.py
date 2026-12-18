"""Check the loop of Campaign with a fake runner. Needs no beacon and no OBE.

Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.check_campaign
"""
import asyncio
import logging
import sys
import time

from ..dsrc_l7.campaign import Campaign
from ..dsrc_l7.td_schedules import Cycle
from ..dsrc_l7.transaction_runner import TransactionResult
from ..toll_charging_security.td_profiles import TollDomainProfile

PROFILES = {td: TollDomainProfile(td, '', '', 'test_transaction', 'EN15509', 0, (1,)) for td in ('TIS', 'DE')}


class FakeRunner:
    """Every transaction in DE fails."""
    def __init__(self):
        self.beeps = []

    async def run(self, profile, set_mmi=False):
        self.beeps.append(set_mmi)
        outcome = 'error' if profile.key == 'DE' else 'ok'
        return TransactionResult(profile.key, profile.transaction, outcome, None, None, None, None)


async def collect(campaign, count) -> str:
    """Stop after `count` results and give them as text."""
    stop = asyncio.Event()
    found = []
    async for result in campaign.run(stop):
        found.append(f'{result.td}:{result.outcome}')
        if len(found) == count:
            stop.set()
    return ' '.join(found)


async def goes_on_after_errors():
    campaign = Campaign(FakeRunner(), Cycle(['TIS', 'DE', 'UNKNOWN']), PROFILES, pause_s=0)
    return await collect(campaign, 5) == 'TIS:ok DE:error UNKNOWN:error TIS:ok DE:error'


async def silent_by_default():
    runner = FakeRunner()
    await collect(Campaign(runner, Cycle(['TIS']), PROFILES, pause_s=0), 2)
    return runner.beeps == [False, False]


async def beeps_when_asked():
    runner = FakeRunner()
    await collect(Campaign(runner, Cycle(['TIS']), PROFILES, pause_s=0, set_mmi=True), 2)
    return runner.beeps == [True, True]


async def pauses_between_transactions():
    start = time.monotonic()
    await collect(Campaign(FakeRunner(), Cycle(['TIS']), PROFILES, pause_s=0.2), 3)
    # Two pauses: there is none after the last transaction
    return 0.35 < time.monotonic() - start < 0.6


async def stops_during_the_pause():
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.1, stop.set)
    start = time.monotonic()
    results = [result async for result in Campaign(FakeRunner(), Cycle(['TIS']), PROFILES, pause_s=60).run(stop)]
    return len(results) == 1 and time.monotonic() - start < 1


async def already_stopped():
    stop = asyncio.Event()
    stop.set()
    return [result async for result in Campaign(FakeRunner(), Cycle(['TIS']), PROFILES).run(stop)] == []



async def ends_after_the_count():
    """A test campaign: 2 loops of 2 TDs end by themselves, with no pause after the last transaction."""
    campaign = Campaign(FakeRunner(), Cycle(['TIS', 'DE']), PROFILES, pause_s=0.2)
    start = time.monotonic()
    results = [f'{r.td}:{r.outcome}' async for r in campaign.run(asyncio.Event(), transactions=4)]
    return results == ['TIS:ok', 'DE:error', 'TIS:ok', 'DE:error'] and time.monotonic() - start < 0.8

CASES = [goes_on_after_errors, silent_by_default, beeps_when_asked, pauses_between_transactions,
         stops_during_the_pause, already_stopped, ends_after_the_count]


async def run_cases() -> bool:
    all_ok = True
    for case in CASES:
        ok = await case()
        all_ok = all_ok and ok
        print(f'{"PASS" if ok else "FAIL"}  {case.__name__}')
    return all_ok


if __name__ == '__main__':
    # The campaign logs the unknown TD forced here
    logging.disable(logging.CRITICAL)
    sys.exit(0 if asyncio.run(run_cases()) else 1)
