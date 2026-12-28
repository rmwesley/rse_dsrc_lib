"""Find which USET key each element of a Kapsch OBE has: manufacturer, customer, or a mix. Writes nothing to the OBE.

    python -m rse_dsrc_lib.tools.diagnose_obe TGBV

For an OBE that was moved during its personalisation. A USET key cannot be read, so each element is asked with the two
keys. Three refusals in a row block an OBE for a time: this stops after two. An OBE that another tool just failed on may
have refusals already: let it rest first. EID 1 is left out: it is always VIA-T2, so its key can be of another issuer
(RESSA); --elements 1 asks it. Prints no key, only its check value (KVC).
Facts and design: docs/kapsch_personalisation.md, docs/kapsch_personalisation_design.md
"""
import argparse
import asyncio

from obu_dsrc_security.dsrc_security.kapsch_http_uset_key_obtention import KapschHttpWsError
from obu_dsrc_security.dsrc_security.key_check_values import kvc
from obu_dsrc_security.dsrc_security.perso_security_operations import (InvalidObuModel, obu_model_of,
                                                                          uset_key_elements)

from ..dsrc_l7.dsrc_l7_rse import BstTimeout, ObuResponseTimeout, build_and_init_rse_app
from ..dsrc_l7.kapsch_perso import Diagnosis, KapschPerso, KeyName, PersoError, derive_key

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


async def diagnose(perso: KapschPerso, args: argparse.Namespace) -> Diagnosis:
    obe = await perso.read(WAIT_SECONDS)
    print(f'OBE {obe.obu_id}, class {obe.equipment_class:04X}h, AC_CR-KeyRef {obe.key_ref:04X}h')
    model = args.model or obu_model_of(obe.equipment_ref)
    print(f'model {model}')
    values = await asyncio.gather(*(asyncio.to_thread(derive_key, obe, model, name) for name in KeyName))
    keys = dict(zip(KeyName, values))
    print(', '.join(f'{name.name.lower()} key KVC {kvc(key)}' for name, key in keys.items()))
    return await perso.diagnose(obe, args.elements or our_elements(model), keys, args.after_wait)


def show(diagnosis: Diagnosis) -> None:
    for eid, name in diagnosis.keys.items():
        print(f'  element {eid}: {name.name.lower() if name else "neither"}')
    for eid in diagnosis.not_tried:
        print(f'  element {eid}: not tried')
    print(ADVICE[diagnosis.verdict])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('beacon', help="the beacon's settings name: TGBV, OPS1955")
    parser.add_argument('--model', help='e.g. TRP_4010_20B_PL; default: found by its equipment class')
    parser.add_argument('--elements', type=int, nargs='+', metavar='EID',
                        help='only these; default: all with a USET key but EID 1 (VIA-T2)')
    parser.add_argument('--after-wait', action='store_true', help='after two refusals: the OBE has rested, go on')
    args = parser.parse_args()
    perso = KapschPerso(build_and_init_rse_app(args.beacon))
    try:
        show(asyncio.run(diagnose(perso, args)))
    except (PersoError, InvalidObuModel, KapschHttpWsError) as error:
        raise SystemExit(f'stopped: {error}') from None
    except (BstTimeout, ObuResponseTimeout) as error:
        raise SystemExit(f'the OBE does not answer ({type(error).__name__}): it left the beam, or it is blocked after '
                         'three refusals. Nothing was written: let it rest, then run this again') from None


if __name__ == '__main__':
    main()
