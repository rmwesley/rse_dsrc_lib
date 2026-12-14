"""Check on a real beacon, with an OBE on it, that a transaction is closed whatever happens inside it.

Each case breaks a transaction on purpose, then asks the beacon itself if a transaction is still in progress.
The first case has no protection: it must stay open, else this check proves nothing.
Prints outcomes only (no PAN, plate or key values). Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.check_transaction_close TIS
"""
import argparse
import asyncio
import json
import sys
from dataclasses import replace

from ..dsrc_l7.dsrc_transactions import DSRC_TRANSACTION_REGISTRY, TD_PROFILES, tc_single_transaction
from ..dsrc_l7.efc_application import build_efc_app
from ..dsrc_transactions.disk_transaction_persistence import transactions_stg_path
from ..toll_charging_security.key_store import DictKeyStore


class ForcedError(Exception):
    pass


async def is_open_on_beacon(rse_app) -> bool:
    response = await rse_app.bac_l7_driver._pertel_monitor_beacon()
    # Command ID, error, mode, transaction in progress
    return response[3] != 0


def count_saved_exchanges(filename: str) -> int:
    path = transactions_stg_path / filename
    return len(json.loads(path.read_text())['data']['transaction_phase'])


async def unprotected(rse_app, profile):
    await rse_app.initialize_transaction(mand_applications=profile.mand_applications)
    raise ForcedError


async def normal_end(rse_app, profile):
    async with rse_app.transaction(profile) as ctx:
        await rse_app.presentation_request(ctx.eid, accessCredentialsPresent=profile.security_level == 1, attrIdList=[32])


async def leftover_on_beacon(rse_app, profile):
    """The beacon has an open transaction that this program does not know, as after a crash."""
    await rse_app.initialize_transaction(mand_applications=profile.mand_applications)
    rse_app.bac_l7_driver.t_apdu_containing_vst = None
    leftover_filename = rse_app.transaction_data_filename

    await normal_end(rse_app, profile)

    if count_saved_exchanges(leftover_filename) != 0:
        raise AssertionError('The closing ECHO went in the file of the leftover transaction')


async def error_inside(rse_app, profile):
    async with rse_app.transaction(profile) as ctx:
        await rse_app.presentation_request(ctx.eid, accessCredentialsPresent=profile.security_level == 1, attrIdList=[32])
        raise ForcedError


async def obe_check_raises(rse_app, profile):
    def verify_obe():
        raise ForcedError

    rse_app.verify_obe = verify_obe     # Hides the method on this instance only
    try:
        await error_inside(rse_app, profile)
    finally:
        del rse_app.verify_obe


async def cancelled(rse_app, profile):
    opened = asyncio.Event()

    async def wait_inside():
        async with rse_app.transaction(profile):
            opened.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(wait_inside())
    opened_wait = asyncio.create_task(opened.wait())
    await asyncio.wait([task, opened_wait], return_when=asyncio.FIRST_COMPLETED)
    opened_wait.cancel()
    task.cancel()
    await task


async def old_function_fails(rse_app, profile):
    """A transaction function that opens by itself and fails, run by tc_single_transaction."""
    async def failing(rse_app, mand_applications, accessCredentialsPresent, set_mmi):
        await unprotected(rse_app, profile)

    DSRC_TRANSACTION_REGISTRY['failing'] = failing
    TD_PROFILES[profile.key] = replace(profile, transaction='failing')
    try:
        await tc_single_transaction(rse_app, set_mmi=False, td_name=profile.key)
    finally:
        TD_PROFILES[profile.key] = profile
        del DSRC_TRANSACTION_REGISTRY['failing']


async def no_known_contract(rse_app, profile):
    """The loops only catch AbortedTransaction, so tc_single_transaction must raise that one."""
    keys = rse_app.keys
    rse_app.keys = DictKeyStore({profile.key: {}})
    try:
        await tc_single_transaction(rse_app, set_mmi=False, td_name=profile.key)
    finally:
        rse_app.keys = keys


# Case, expected exception, expected state on the beacon, expected exchanges in the file (with the closing ECHO)
CASES = [
    (unprotected, 'ForcedError', True, 0),
    (normal_end, None, False, 2),
    (leftover_on_beacon, None, False, 2),
    (error_inside, 'ForcedError', False, 2),
    (obe_check_raises, 'ForcedError', False, 2),
    (cancelled, 'CancelledError', False, 1),
    (old_function_fails, 'ForcedError', False, 1),
    (no_known_contract, 'AbortedTransaction', False, 1),
]


async def run_cases(rse_app, profile) -> bool:
    all_ok = True
    for case, expected_error, expected_open, expected_exchanges in CASES:
        error = None
        try:
            await case(rse_app, profile)
        except (Exception, asyncio.CancelledError) as exc:
            # The type only: messages can hold OBE data
            error = type(exc).__name__

        still_open = await is_open_on_beacon(rse_app)
        exchanges = count_saved_exchanges(rse_app.transaction_data_filename) if rse_app.transaction_data_filename else None
        ok = (error, still_open, exchanges) == (expected_error, expected_open, expected_exchanges)
        all_ok = all_ok and ok
        print(f'{"PASS" if ok else "FAIL"}  {case.__name__:<20} raised: {error!s:<15} '
              f'open on the beacon: {still_open!s:<6} exchanges saved: {exchanges}', flush=True)
    await rse_app.close_if_open()
    return all_ok


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('td_key', nargs='?', default='TIS', choices=list(TD_PROFILES), metavar='TD',
                        help='TD with a contract of the OBE (default: TIS)')
    parser.add_argument('--beacon', default='TGBV')
    args = parser.parse_args()

    rse_app = build_efc_app(args.beacon, aid=1).rse_app
    sys.exit(0 if asyncio.run(run_cases(rse_app, TD_PROFILES[args.td_key])) else 1)


if __name__ == '__main__':
    main()
