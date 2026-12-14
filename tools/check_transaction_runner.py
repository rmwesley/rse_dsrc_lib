"""Check each outcome of TransactionRunner on a fake beacon app. Needs no beacon and no OBE.

Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.check_transaction_runner
"""
import asyncio
import logging
import sys
from contextlib import asynccontextmanager

from ..dsrc_l7.dsrc_l7_rse import BstTimeout, TransactionContext
from ..dsrc_l7.transaction_runner import TransactionRunner, VstSummary
from ..toll_charging_security.tc_dsrc_contracts import NoValidObeEfcmFoundInVst
from ..toll_charging_security.td_profiles import TollDomainProfile

PROFILE = TollDomainProfile('TEST', '', '', 'test_transaction', 'EN15509', 0, (1,))
VST = {
    'obeConfiguration': {'manufacturerID': 1, 'equipmentClass': 2, 'obeStatus': 3},
    'applications': [{'aid': 20}, {'aid': 1, 'eid': 4, 'parameter': ('octetstring', bytes(range(12)))}],
}
SUMMARY = VstSummary(1, 2, 3, '000102030405')
SUMMARY_WITHOUT_CONTRACT = VstSummary(1, 2, 3, None)


class FakeRseApp:
    """Fails at the step given: 'beacon' (before the BST), 'bst', 'contract' or None."""
    def __init__(self, fails_at=None):
        self.fails_at = fails_at
        # Left by a previous transaction
        self.transaction_uuid = 'previous'
        self.obe_authentic = True
        self.last_vst_val = {'obeConfiguration': {'manufacturerID': 9, 'equipmentClass': 9}, 'applications': []}

    @asynccontextmanager
    async def transaction(self, profile):
        if self.fails_at == 'beacon':
            raise OSError('serial port closed')
        self.transaction_uuid = None
        self.obe_authentic = None
        if self.fails_at == 'bst':
            raise BstTimeout
        self.last_vst_val = VST
        self.transaction_uuid = 'new'
        if self.fails_at == 'contract':
            raise NoValidObeEfcmFoundInVst
        yield TransactionContext(self, profile, VST, 4)


async def works(ctx, set_mmi):
    ctx.rse_app.obe_authentic = True


async def finds_invalid_obe(ctx, set_mmi):
    ctx.rse_app.obe_authentic = False


async def fails(ctx, set_mmi):
    raise ValueError('bad response')


async def beeps(ctx, set_mmi):
    if set_mmi:
        raise AssertionError('SET_MMI must be asked for')


async def waits(ctx, set_mmi):
    await asyncio.Event().wait()


# Case, step that fails, transaction function, expected outcome, UUID, VST summary, OBE authentic, start of the error
CASES = [
    ('ok', None, works, 'ok', 'new', SUMMARY, True, None),
    ('invalid OBE', None, finds_invalid_obe, 'ok', 'new', SUMMARY, False, None),
    ('silent by default', None, beeps, 'ok', 'new', SUMMARY, None, None),
    ('no OBE', 'bst', works, 'no_obe', None, None, None, 'BstTimeout'),
    ('no known contract', 'contract', works, 'aborted', 'new', SUMMARY_WITHOUT_CONTRACT, None,
     'NoValidObeEfcmFoundInVst'),
    ('function fails', None, fails, 'error', 'new', SUMMARY, None, 'ValueError'),
    ('beacon fails before the BST', 'beacon', works, 'error', None, None, None, 'OSError'),
]


async def run_cases() -> bool:
    all_ok = True
    for name, fails_at, func, outcome, uuid, vst, authentic, error in CASES:
        result = await TransactionRunner(FakeRseApp(fails_at), {'test_transaction': func}).run(PROFILE)
        error_ok = result.error is None if error is None else (result.error or '').startswith(error)
        found = (result.outcome, result.uuid, result.vst, result.obe_authentic)
        ok = found == (outcome, uuid, vst, authentic) and error_ok
        all_ok = all_ok and ok
        print(f'{"PASS" if ok else "FAIL"}  {name:<28} {"" if ok else result}')

    task = asyncio.create_task(TransactionRunner(FakeRseApp(), {'test_transaction': waits}).run(PROFILE))
    await asyncio.sleep(0)
    task.cancel()
    await asyncio.wait([task])
    ok = task.cancelled()
    print(f'{"PASS" if ok else "FAIL"}  a cancellation goes through')
    return all_ok and ok


if __name__ == '__main__':
    # The runner logs the traceback of the errors forced here
    logging.disable(logging.CRITICAL)
    sys.exit(0 if asyncio.run(run_cases()) else 1)
