"""Find which toll charging master keyset each element of the OBE in front of the beacon really uses.

    python -m rse_dsrc_lib.tools.find_obe_keysets TGBV [--keyset NAME] [--after-wait]

Each element signs once, then every known keyset is tried on this PC, so a wrong keyset costs nothing on the OBE. Only
an element that may want access credentials costs a try: one, with its configured keyset, or --keyset. Three
refusals in a row block an OBE: this stops after two, counted together with diagnose_obe and personalise_obe.
Writes nothing to the OBE, changes no mapping, prints no key and no PAN.
tools/diagnose_obe.py does this too, then looks at the USET keys of a Kapsch OBE (who can write to it).
To save a keyset: tools/set_obe_keyset.py
"""
import argparse
import asyncio
from collections import defaultdict
from pathlib import Path

from obu_dsrc_security import config, secret_files
from obu_dsrc_security.dsrc_security.dsrc_mk_by_device_and_td_loader import load_master_keysets

from ..dsrc_l7.dsrc_l7_rse import RseDsrcL7App, build_and_init_rse_app
from ..dsrc_l7.keyset_reading import Answer
from ..dsrc_l7.obe_diagnosis import DiagnosisStopped, TollElement, TollVerdict, diagnose_toll_keys
from ..toll_charging_security.keyset_search import Match

ADVICE = {TollVerdict.AS_CONFIGURED: 'OK: as configured', TollVerdict.DIFFERS: 'NOT the configured keyset, in at least '
          'one toll domain', TollVerdict.NOT_CONFIGURED: 'no toll domain knows this contract: tools/set_obe_keyset.py',
          TollVerdict.OTHER_ISSUER: 'VIA-T2: its keys can be of another issuer. Not a fault'}


def keyset_lines(matches: list[Match]) -> list[str]:
    refs = defaultdict(list)
    for match in matches:
        refs[match.keyset, match.norm].append(match.key_ref)
    return [f'USES {keyset} (key {", ".join(found)}, {norm})' for (keyset, norm), found in refs.items()]


def show(eid: int, found: TollElement) -> None:
    element = found.element
    print(f'EID {eid}, EFC-CM {element.contract.efc_cm}')
    print('  configured: ' + (', '.join(f'{name} in {place}' for place, name in found.configured.items()) or 'nothing'))
    credentials = f'access credentials of {element.credentials_of}' if element.credentials_of else 'no credentials'
    if element.answer is Answer.REFUSED:
        print(f'  refused, status {element.status}, with {credentials}')
    elif element.answer is Answer.SIGNED:
        if element.credentials_of:
            print(f'  accepted the {credentials}')
        for line in keyset_lines(element.matches) or ['signed with a key that is in none of our keysets']:
            print(f'  {line}')
    else:
        print(f'  {element.answer.value}')
    if found.verdict in ADVICE:
        print(f'  {ADVICE[found.verdict]}')


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('beacon', help="the beacon's settings name: TGBV, OPS1955")
    parser.add_argument('--keyset', help='for the access credentials, in place of the configured one')
    parser.add_argument('--after-wait', action='store_true', help='after two refusals: the OBE has rested, go on')
    parser.add_argument('--secrets', type=Path, default=config.SECRETS_DIR)


def load_keys(args: argparse.Namespace) -> tuple[dict, dict]:
    """The master keysets, and which contract uses which. Before the beacon opens: a typo costs nothing."""
    try:
        keysets = load_master_keysets(secrets_dir=args.secrets)
        mapping = secret_files.toll_charging_keyset_names(args.secrets)
    except secret_files.SecretFileMissing as error:
        raise SystemExit(f'stopped: {error}') from None
    if args.keyset and args.keyset not in keysets:
        raise SystemExit(f'unknown keyset {args.keyset!r}. Known: {", ".join(keysets)}')
    return keysets, mapping


def find_and_show(app: RseDsrcL7App, keysets: dict, mapping: dict, args: argparse.Namespace) -> int:
    """The toll keys of the OBE in the beam, printed. Returns its Manufacturer Id."""
    try:
        diagnosis = asyncio.run(diagnose_toll_keys(app, keysets, mapping, args.keyset, after_wait=args.after_wait))
    except DiagnosisStopped as error:
        raise SystemExit(f'stopped: {error}') from None
    reading = diagnosis.reading
    print(f'OBE {reading.obu_id or "without an OBU id"}')
    for eid, found in diagnosis.elements.items():
        show(eid, found)
    if not diagnosis.elements:
        print('this OBE sends no EFC-ContextMark')
    if reading.must_rest:
        print('It refused two commands in a row: let it rest, then run this with --after-wait')
    return reading.manufacturer_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(parser)
    args = parser.parse_args()
    keysets, mapping = load_keys(args)
    find_and_show(build_and_init_rse_app(args.beacon), keysets, mapping, args)


if __name__ == '__main__':
    main()
