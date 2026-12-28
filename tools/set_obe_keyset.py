"""Set the master keyset of the OBE in front of the beacon: shows its contracts (EFC-CM) with their elements (EID), then
asks which known keyset the chosen one uses.

    python -m rse_dsrc_lib.tools.set_obe_keyset TGBV [--toll-domain TIS] [--keyset NAME] [--override]

A contract that has a keyset in that toll domain already is left alone, unless --override.

Only for an OBE you trust: this believes the ids it sends and does not check that the keyset is the right one. Writes
nothing to the OBE. Saves the mapping of obu_dsrc_security as its next patch version, after a `y`; a program that runs
already (the beacon service) uses it after a restart. Without an OBE: tools/set_keyset.py of obu_dsrc_security.
"""
import argparse
import asyncio
from pathlib import Path

from obu_dsrc_security import config, secret_files
from obu_dsrc_security.dsrc_security.keyset_mapping import Contract, MappingError
from obu_dsrc_security.dsrc_security.keyset_prompt import ask_and_set_keyset, choose

from ..dsrc_l7.dsrc_l7_rse import BstTimeout, RseDsrcL7App, build_and_init_rse_app
from ..toll_charging_security.tc_dsrc_contracts import contracts_in_vst

EFC_AID = 1
WAIT_SECONDS = 10       # to put the OBE in the beam


async def read_contracts(app: RseDsrcL7App) -> dict[int, Contract]:
    """The contract of each element (EID). The transaction is closed before a person has to answer."""
    try:
        return contracts_in_vst(await app.wait_for_obe([EFC_AID], WAIT_SECONDS))
    finally:
        await app.close_if_open()


def pick(contracts: dict[int, Contract]) -> Contract:
    """The contract the person picks by its EFC-CM; no question if there is only one. The EIDs only help to choose."""
    if not contracts:
        raise MappingError('this OBE sends no EFC-ContextMark')
    eids: dict[Contract, list[str]] = {}
    for eid, ref in contracts.items():
        eids.setdefault(ref, []).append(str(eid))
    lines = {f'{ref.efc_cm} (EID {", ".join(found)})': ref for ref, found in eids.items()}
    first = next(iter(eids))
    print(f'OBE: manufacturer {first.manufacturer_id}, class {first.equipment_class}')
    if len(lines) == 1:
        print('EFC-CM', *lines)
        return first
    answer = choose('EFC-CM', list(lines))
    for line, ref in lines.items():
        if answer.upper() in (line.upper(), ref.efc_cm):
            return ref
    raise MappingError(f'this OBE sends no EFC-CM {answer!r}')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('beacon', help="the beacon's settings name: TGBV, OPS1955")
    parser.add_argument('--toll-domain')
    parser.add_argument('--keyset')
    parser.add_argument('--override', action='store_true', help='set it again if the contract has a keyset already')
    parser.add_argument('--secrets', type=Path, default=config.SECRETS_DIR)
    args = parser.parse_args()
    try:
        ref = pick(asyncio.run(read_contracts(build_and_init_rse_app(args.beacon))))
        ask_and_set_keyset(ref, args.toll_domain, args.keyset, args.override, args.secrets)
    except BstTimeout:
        raise SystemExit(f'no OBE answered in {WAIT_SECONDS} s: nothing changed') from None
    except (MappingError, secret_files.SecretFileMissing) as error:
        raise SystemExit(f'stopped: {error}') from None


if __name__ == '__main__':
    main()
