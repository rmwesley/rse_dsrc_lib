"""Ask each element of an OBE for one signature, and find which known master keyset it uses. Writes nothing to the OBE.

Most of the work needs no OBE (toll_charging_security/keyset_search.py). An element that gives an AC_CR-KeyRef in the VST
may want access credentials, so they are computed with one keyset, once. It may also have no protection (TRP-4010-00A
VLPL): then it answers "argument error" to them, which is no refusal, and is asked again without.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from custom_its_decoders.custom_its_per_decoders import decode_efc_cm_rnd_obe_and_ac_cr_from_cardme_app_param
from obu_dsrc_security.dsrc_security.keyset_mapping import Contract
from obu_dsrc_security.efc_security.en15509_3des import compute_ack_with_mack_bytes

from ..globals import PERSO_DIR
from ..toll_charging_security.keyset_search import Match, Stamp, matching_keys
from ..toll_charging_security.tc_dsrc_auth import compute_access_credentials_with_access_key
from ..toll_charging_security.tc_dsrc_contracts import contracts_in_vst
from .dsrc_l7_rse import RseDsrcL7App, signed_attributes
from .obe_journal import ACCESS_DENIED, ARGUMENT_ERROR, Journal, read_obu_id

APPLICATIONS = [1, 20]      # EFC, CCC. Not 29 (UNI): its signature is made another way
MAC_KEY_REF = '120'
KEY_REF_PARAMETER = 16      # length: EFC-CM, AC_CR-KeyRef, RndOBE


class Answer(Enum):
    SIGNED = 'signed'
    REFUSED = 'refused'
    NOT_ASKED = 'not asked: two refusals in a row, a third could block the OBE'


@dataclass(frozen=True)
class Element:
    contract: Contract
    answer: Answer
    credentials_of: str | None = None       # the keyset that signed our request
    status: int = 0                         # the OBE's Return Status
    matches: list[Match] = field(default_factory=list)


@dataclass(frozen=True)
class Reading:
    obu_id: str | None
    manufacturer_id: int
    equipment_class: int
    elements: dict[int, Element]            # by EID, those with an EFC-CM
    must_rest: bool                         # two refusals in a row, in this run or before


async def read_keysets(app: RseDsrcL7App, keysets: dict[str, dict], access_keyset: Callable[[Contract], str | None],
                       wait_seconds: float, after_wait=False, folder: Path = PERSO_DIR) -> Reading:
    """Each element with an EFC-CM, and the keysets that match its signature.

    access_keyset: which keyset to use for the access credentials of a contract, when it wants some.
    after_wait: the OBE has rested. folder: the journals, which hold its refusals from every tool."""
    try:
        vst = await app.wait_for_obe(APPLICATIONS, wait_seconds)
        parameters = {application['eid']: application['parameter'][1] for application in vst['applications']
                      if 'parameter' in application}
        obu_id = await read_obu_id(app, vst)
        journal = Journal.of(obu_id, folder, after_wait)
        elements = {}
        for eid, contract in contracts_in_vst(vst).items():
            name = access_keyset(contract) if len(parameters[eid]) == KEY_REF_PARAMETER else None
            if journal.must_rest:
                elements[eid] = Element(contract, Answer.NOT_ASKED)
            else:
                credentials = access_credentials(parameters[eid], keysets[name]) if name else None
                elements[eid] = await _ask(app, eid, contract, credentials, name, keysets)
                if name and elements[eid].status == ARGUMENT_ERROR:
                    elements[eid] = await _ask(app, eid, contract, None, None, keysets)
                _record(journal, elements[eid])
        config = vst['obeConfiguration']
        return Reading(obu_id, config['manufacturerID'], config['equipmentClass'], elements, journal.must_rest)
    finally:
        await app.close_if_open()


def _record(journal: Journal, element: Element) -> None:
    """Only accepted credentials end a row of refusals: a signature given without any proves nothing about it."""
    if element.status == ACCESS_DENIED:
        journal.record(refused=True)
    elif element.answer is Answer.SIGNED and element.credentials_of:
        journal.record(refused=False)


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
