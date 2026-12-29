"""Ask each element of an OBE for one signature, and find which known master keyset it uses. Writes nothing to the OBE.

Most of the work needs no OBE (toll_charging_security/keyset_search.py). Only an element that gives an AC_CR-KeyRef in
the VST costs a try: it wants access credentials first, so they are computed with one keyset, once.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum

from custom_its_decoders.custom_its_per_decoders import decode_efc_cm_rnd_obe_and_ac_cr_from_cardme_app_param
from obu_dsrc_security.dsrc_security.keyset_mapping import Contract
from obu_dsrc_security.efc_security.en15509_3des import compute_ack_with_mack_bytes

from ..toll_charging_security.keyset_search import Match, Stamp, matching_keys
from ..toll_charging_security.tc_dsrc_auth import compute_access_credentials_with_access_key
from ..toll_charging_security.tc_dsrc_contracts import contracts_in_vst
from .dsrc_l7_rse import RseDsrcL7App, signed_attributes

APPLICATIONS = [1, 20]      # EFC, CCC. Not 29 (UNI): its signature is made another way
MAC_KEY_REF = '120'
MAX_REFUSALS = 2            # a Kapsch OBE blocks after three in a row
PROTECTED_PARAMETER = 16    # length: EFC-CM, AC_CR-KeyRef, RndOBE


class Answer(Enum):
    SIGNED = 'signed'
    REFUSED = 'refused'
    NO_KEYSET = 'wants access credentials, and no keyset is known for it'
    NOT_ASKED = 'not asked, after two refusals in a row'


@dataclass(frozen=True)
class Element:
    contract: Contract
    answer: Answer
    credentials_of: str | None = None       # the keyset that signed our request
    status: int = 0                         # the OBE's Return Status
    matches: list[Match] = field(default_factory=list)


async def read_keysets(app: RseDsrcL7App, keysets: dict[str, dict], access_keyset: Callable[[Contract], str | None],
                       wait_seconds: float) -> dict[int, Element]:
    """Each element (EID) with an EFC-CM, and the keysets that match its signature.

    access_keyset: which keyset to use for the access credentials of a contract, when it wants some."""
    try:
        vst = await app.wait_for_obe(APPLICATIONS, wait_seconds)
        parameters = {application['eid']: application['parameter'][1] for application in vst['applications']
                      if 'parameter' in application}
        elements, refusals = {}, 0
        for eid, contract in contracts_in_vst(vst).items():
            protected = len(parameters[eid]) == PROTECTED_PARAMETER
            name = access_keyset(contract) if protected else None
            if refusals >= MAX_REFUSALS:
                elements[eid] = Element(contract, Answer.NOT_ASKED)
            elif protected and name is None:
                elements[eid] = Element(contract, Answer.NO_KEYSET)
            else:
                credentials = access_credentials(parameters[eid], keysets[name]) if name else None
                elements[eid] = await _ask(app, eid, contract, credentials, name, keysets)
                refusals = refusals + 1 if elements[eid].answer is Answer.REFUSED else 0
        return elements
    finally:
        await app.close_if_open()


def access_credentials(parameter: bytes, keyset: dict) -> bytes:
    """For the RndOBE of this VST parameter."""
    _, key_ref, rnd_obe = decode_efc_cm_rnd_obe_and_ac_cr_from_cardme_app_param(parameter)
    access_key = compute_ack_with_mack_bytes(key_ref, bytes.fromhex(keyset[MAC_KEY_REF]['mk_hex_value']))
    return compute_access_credentials_with_access_key(rnd_obe, access_key).to_bytes(4, 'big')


async def _ask(app: RseDsrcL7App, eid: int, contract: Contract, credentials: bytes | None, name: str | None,
               keysets: dict) -> Element:
    answer = await app.get_stamped(eid, credentials)
    if 'responseParameter' not in answer:
        return Element(contract, Answer.REFUSED, name, answer.get('ret', 0))
    stamped = answer['responseParameter'][1]
    attributes = stamped['attributeList']
    stamp = Stamp(contract.efc_cm, attributes[0]['attributeValue'][1]['personalAccountNumber'],
                  signed_attributes(attributes), int.from_bytes(app.rnd_rse_val, 'big'), stamped['authenticator'])
    return Element(contract, Answer.SIGNED, name, matches=matching_keys(stamp, keysets))
