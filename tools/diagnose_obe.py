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

from obu_dsrc_security.dsrc_security.kapsch_http_uset_key_obtention import KapschHttpWsError
from obu_dsrc_security.dsrc_security.key_check_values import kvc
from obu_dsrc_security.dsrc_security.perso_security_operations import (InvalidObuModel, obu_model_of,
                                                                          uset_key_elements)

from ..dsrc_l7.dsrc_l7_rse import BstTimeout, ObuResponseTimeout, build_and_init_rse_app
from ..dsrc_l7.kapsch_perso import KAPSCH, Diagnosis, KapschPerso, KeyName, PersoError, derive_key
from .find_obe_keysets import add_arguments, find_and_show, load_keys

VIA_T2_EID = 1          # VIA-T2 makes every OBE use this element, with the keys of the issuer of that contract
WAIT_SECONDS = 10       # to put the OBE in the beam
ADVICE = {
    'manufacturer': 'every element has the manufacturer key: as in stock',
    'customer': 'every element has the customer key: as with a customer',
    'mixed': 'MIXED: its key change was cut. personalise_obe change-key can finish it, to either key',
    'unknown key': 'at least one element refused both keys, or was not tried. Its key is another one, or was derived '
                   'from another AC_CR-KeyRef. --elements asks only the others',
    'unproven': 'UNPROVEN: this OBE gave the same answer to every try, so the keys above mean nothing. Try a healthy '
                'OBE of the same model: if that one is proven, the elements tried here have another key',
}


def our_elements(model: str) -> list[int]:
    """The elements whose USET key should be one of our two."""
    elements = uset_key_elements(model)
    if VIA_T2_EID in elements:
        print(f'element {VIA_T2_EID} left out: VIA-T2, its key can be of another issuer')
    return [eid for eid in elements if eid != VIA_T2_EID]


async def diagnose_uset(perso: KapschPerso, args: argparse.Namespace) -> Diagnosis:
    obe = await perso.read(WAIT_SECONDS)
    print(f'OBE {obe.obu_id}, class {obe.equipment_class:04X}h, AC_CR-KeyRef {obe.key_ref:04X}h')
    model = args.model or obu_model_of(obe.equipment_ref)
    print(f'model {model}')
    values = await asyncio.gather(*(asyncio.to_thread(derive_key, obe, model, name) for name in KeyName))
    keys = dict(zip(KeyName, values))
    print(', '.join(f'{name.name.lower()} key KVC {kvc(key)}' for name, key in keys.items()))
    return await perso.diagnose(obe, args.elements or our_elements(model), keys)


def show(diagnosis: Diagnosis) -> None:
    for eid, name in diagnosis.keys.items():
        print(f'  element {eid}: {name.name.lower() if name else "neither"}')
    for eid in diagnosis.not_tried:
        print(f'  element {eid}: not tried')
    print(ADVICE[diagnosis.verdict])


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
    reading = find_and_show(app, keysets, mapping, args)
    print('--- USET keys')
    if reading.manufacturer_id != KAPSCH:
        print(f'none: only Kapsch OBEs have them, and this one is of manufacturer {reading.manufacturer_id:04X}h')
        return
    # Not after_wait again: it was for the refusals before this run, not for those of the first part
    try:
        show(asyncio.run(diagnose_uset(KapschPerso(app), args)))
    except (PersoError, InvalidObuModel, KapschHttpWsError) as error:
        raise SystemExit(f'stopped: {error}') from None
    except (BstTimeout, ObuResponseTimeout) as error:
        raise SystemExit(f'the OBE does not answer ({type(error).__name__}): it left the beam, or it is blocked after '
                         'three refusals. Nothing was written: let it rest, then run this again') from None


if __name__ == '__main__':
    main()
