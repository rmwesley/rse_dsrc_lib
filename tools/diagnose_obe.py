"""Find which keys an OBE really has. Writes nothing to it.

    python -m rse_dsrc_lib.tools.diagnose_obe TGBV

1. Its toll keys, any maker: which keyset each element signs with, and whether it accepts our access credentials
   (the same as find_obe_keysets).
2. Its USET keys, Kapsch only: manufacturer, customer, or a mix, for an OBE that was moved during its personalisation. A
   USET key cannot be read, so each element is asked with the two keys. EID 1 is left out: it is VIA-T2, so its key can
   be of another issuer (RESSA); --elements 1 asks it. The key service must run: python -m dsrc_sam.service

Three refusals in a row block a Kapsch OBE for a time: this stops after two, counted together over both parts and all
tools. Prints no key, only its check value (KVC).
Facts and design: docs/obe_authentication.md, docs/kapsch_personalisation.md, docs/kapsch_personalisation_design.md
"""
import argparse
import asyncio

from ..dsrc_l7.dsrc_l7_rse import build_and_init_rse_app
from ..dsrc_l7.kapsch_perso import KAPSCH, KapschPerso
from ..dsrc_l7.obe_diagnosis import USET_ADVICE, DiagnosisStopped, UsetDiagnosis, diagnose_uset_keys
from .find_obe_keysets import add_arguments, find_and_show, load_keys


def show(uset: UsetDiagnosis) -> None:
    obe = uset.obe
    print(f'OBE {obe.obu_id}, class {obe.equipment_class:04X}h, AC_CR-KeyRef {obe.key_ref:04X}h, model {uset.model}')
    print(', '.join(f'{name.name.lower()} key KVC {value}' for name, value in uset.kvcs.items()))
    for eid in uset.left_out:
        print(f'  element {eid} left out: VIA-T2, its key can be of another issuer')
    for eid, name in uset.result.keys.items():
        print(f'  element {eid}: {name.name.lower() if name else "neither"}')
    for eid in uset.result.not_tried:
        print(f'  element {eid}: not tried')
    print(f'{uset.result.verdict.upper()}: {USET_ADVICE[uset.result.verdict]}')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(parser)
    parser.add_argument('--model', help='USET, e.g. TRP_4010_20B_PL; default: found by its equipment class')
    parser.add_argument('--elements', type=int, nargs='+', metavar='EID',
                        help='USET, only these; default: all with a USET key but EID 1 (VIA-T2)')
    args = parser.parse_args()
    keysets, mapping = load_keys(args)
    app = build_and_init_rse_app(args.beacon)
    print('--- Toll keys')
    manufacturer_id = find_and_show(app, keysets, mapping, args)
    print('--- USET keys')
    if manufacturer_id != KAPSCH:
        print(f'none: only Kapsch OBEs have them, and this one is of manufacturer {manufacturer_id:04X}h')
        return
    # No after_wait here: it was for the refusals before this run, not for those of the first part
    try:
        show(asyncio.run(diagnose_uset_keys(KapschPerso(app), args.model, args.elements)))
    except DiagnosisStopped as error:
        raise SystemExit(f'stopped: {error}') from None


if __name__ == '__main__':
    main()
