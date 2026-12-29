"""Personalise the Kapsch OBE in front of the beacon. Only where nobody can listen: a new key is sent in clear.

    python -m rse_dsrc_lib.tools.personalise_obe TGBV read
    python -m rse_dsrc_lib.tools.personalise_obe TGBV change-key --model TRP_4010_20B_PL --to customer [--data data.json]
    python -m rse_dsrc_lib.tools.personalise_obe TGBV write --model TRP_4010_20B_PL --key customer --data data.json

change-key: `customer` for an OBE that goes to a customer, `manufacturer` for one that comes back to stock. If it
is interrupted, run it again. data.json: {"EID": {"attribute id": "EfcContainer in hex"}}.
Prints no key, only its check value (KVC). Design: docs/kapsch_personalisation_design.md
"""
import argparse
import asyncio
import json
from pathlib import Path

from obu_dsrc_security.dsrc_security.kapsch_http_uset_key_obtention import KapschHttpWsError
from obu_dsrc_security.dsrc_security.key_check_values import kvc
from obu_dsrc_security.dsrc_security.perso_security_operations import InvalidObuModel, uset_key_elements

from ..dsrc_l7.dsrc_l7_rse import BstTimeout, ObuResponseTimeout, build_and_init_rse_app
from ..dsrc_l7.kapsch_perso import KapschPerso, KeyName, PersoError, derive_key

WAIT_SECONDS = 10       # to put the OBE in the beam
OTHER = {KeyName.CUSTOMER: KeyName.MANUFACTURER, KeyName.MANUFACTURER: KeyName.CUSTOMER}


def key_name(text: str) -> KeyName:
    if text.upper() not in KeyName.__members__:
        raise argparse.ArgumentTypeError(f'{text}: customer or manufacturer')
    return KeyName[text.upper()]


def read_data(path: Path | None) -> dict[int, dict[int, str]]:
    raw = json.loads(path.read_text(encoding='utf-8')) if path else {}
    return {int(eid): {int(number): value for number, value in attributes.items()} for eid, attributes in raw.items()}


async def run(perso: KapschPerso, args: argparse.Namespace) -> None:
    obe = await perso.read(WAIT_SECONDS)
    print(f'OBE {obe.obu_id}, class {obe.equipment_class:04X}h, AC_CR-KeyRef {obe.key_ref:04X}h')
    if args.command == 'write':
        key = await asyncio.to_thread(derive_key, obe, args.model, args.key)
        await perso.write(obe, read_data(args.data), key, args.after_wait)
        print('written')
    if args.command == 'change-key':
        current, new = await asyncio.gather(*(asyncio.to_thread(derive_key, obe, args.model, name)
                                              for name in (OTHER[args.to], args.to)))
        print(f'current key KVC {kvc(current)}, new key KVC {kvc(new)}')
        elements = uset_key_elements(args.model)
        await perso.change_key(obe, elements, current, new, args.to, read_data(args.data), args.after_wait)
        print(f'elements {elements} have the {args.to.name.lower()} key')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('beacon', help="the beacon's settings name: TGBV, OPS1955")
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('read', help='which OBE is there; writes nothing')
    write = commands.add_parser('write', help='write contract data')
    change = commands.add_parser('change-key', help='change the USET key of every element')
    names = {'type': key_name, 'required': True, 'metavar': 'customer|manufacturer'}
    write.add_argument('--key', help='the USET key the OBE has', **names)
    write.add_argument('--data', type=Path, required=True)
    change.add_argument('--to', help='the USET key it gets', **names)
    change.add_argument('--data', type=Path, help='contract data to write first')
    for command in (write, change):
        command.add_argument('--model', required=True, help='its model in obu_dsrc_security, e.g. TRP_4010_20B_PL')
        command.add_argument('--after-wait', action='store_true', help='after two refusals: the OBE has rested, go on')
    args = parser.parse_args()
    perso = KapschPerso(build_and_init_rse_app(args.beacon))
    try:
        asyncio.run(run(perso, args))
    except (PersoError, InvalidObuModel, KapschHttpWsError) as error:
        raise SystemExit(f'stopped: {error}') from None
    except (BstTimeout, ObuResponseTimeout) as error:
        raise SystemExit(f'the OBE does not answer ({type(error).__name__}). Put it back in front of the beacon and run '
                         'the same command again') from None


if __name__ == '__main__':
    main()
