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
from obu_dsrc_security.dsrc_security.keyset_mapping import Contract, keysets_by_toll_domain

from ..dsrc_l7.dsrc_l7_rse import BstTimeout, ObuResponseTimeout, RseDsrcL7App, build_and_init_rse_app
from ..dsrc_l7.keyset_reading import Answer, Element, Reading, read_keysets
from ..toll_charging_security.keyset_search import Match

WAIT_SECONDS = 10       # to put the OBE in the beam


def keyset_lines(matches: list[Match]) -> list[str]:
    refs = defaultdict(list)
    for match in matches:
        refs[match.keyset, match.norm].append(match.key_ref)
    return [f'USES {keyset} (key {", ".join(found)}, {norm})' for (keyset, norm), found in refs.items()]


def show(eid: int, element: Element, configured: dict[str, str]) -> None:
    print(f'EID {eid}, EFC-CM {element.contract.efc_cm}')
    print('  configured: ' + (', '.join(f'{name} in {place}' for place, name in configured.items()) or 'nothing'))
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


def find_and_show(app: RseDsrcL7App, keysets: dict, mapping: dict, args: argparse.Namespace) -> Reading:
    """The toll keys of the OBE in the beam, printed."""
    def access_keyset(contract: Contract) -> str | None:
        configured = keysets_by_toll_domain(mapping, contract).values()
        return args.keyset or next((name for name in configured if name in keysets), None)

    try:
        reading = asyncio.run(read_keysets(app, keysets, access_keyset, WAIT_SECONDS, args.after_wait))
    except BstTimeout:
        raise SystemExit(f'no OBE answered in {WAIT_SECONDS} s') from None
    except ObuResponseTimeout:
        raise SystemExit('the OBE stopped answering: put it back in the beam and run this again') from None
    print(f'OBE {reading.obu_id or "without an OBU id"}')
    for eid, element in reading.elements.items():
        show(eid, element, keysets_by_toll_domain(mapping, element.contract))
    if not reading.elements:
        print('this OBE sends no EFC-ContextMark')
    if reading.must_rest:
        print('It refused two commands in a row: let it rest, then run this with --after-wait')
    return reading


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(parser)
    args = parser.parse_args()
    keysets, mapping = load_keys(args)
    find_and_show(build_and_init_rse_app(args.beacon), keysets, mapping, args)


if __name__ == '__main__':
    main()
