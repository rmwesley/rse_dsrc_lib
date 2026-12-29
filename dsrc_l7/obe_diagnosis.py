"""What keys the OBE in the beam has, as data: for the command lines (tools/) and for the web app (rse_remote).

Two questions: which toll keyset each element uses (any maker), and which USET key each element has (Kapsch only). Both
write nothing to the OBE and share one count of refusals (obe_journal.py). No result holds a key or a PAN.
"""
import asyncio
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum

from obu_dsrc_security import secret_files
from obu_dsrc_security.dsrc_security import kapsch_http_uset_key_obtention
from obu_dsrc_security.dsrc_security.key_check_values import kvc
from obu_dsrc_security.dsrc_security.keyset_mapping import Contract, keysets_by_toll_domain
from obu_dsrc_security.dsrc_security.perso_security_operations import (InvalidObuModel, obu_model_of, obu_models_of,
                                                                          uset_key_elements)

from .dsrc_l7_rse import BstTimeout, ObuResponseTimeout, RseDsrcL7App
from .kapsch_perso import Diagnosis, KapschPerso, KeyName, Obe, ObeMustRest, PersoError, derive_key
from .keyset_reading import Answer, Element, Reading, read_keysets
from .obe_journal import ACCESS_DENIED, Journal

VIA_T2_EID = 1          # VIA-T2 makes every OBE use this element, with the keys of the issuer of that contract
WAIT_SECONDS = 10       # to put the OBE in the beam
ASKED_KEY_REF = '111'   # the key every RSE asks for: a keyset that holds the OBE's key elsewhere fails on the road


USET_ADVICE = {         # by Diagnosis.verdict
    'manufacturer': 'every element has the manufacturer key: as in stock',
    'customer': 'every element has the customer key: as with a customer',
    'mixed': 'its key change was cut. personalise_obe change-key can finish it, to either key',
    'unknown key': 'at least one element refused both keys, or was not tried. Its key is another one, or was derived '
                   'from another AC_CR-KeyRef',
    'unproven': 'this OBE gave the same answer to every try, so the keys tried mean nothing. Try a healthy OBE of the '
                'same model: if that one is proven, the elements tried here have another key',
}


class DiagnosisStopped(Exception):
    """No result. The text says why, for a person, and holds no key."""

    def __init__(self, why: str, no_obe=False, needs_rest=False):
        super().__init__(why)
        self.no_obe = no_obe
        self.needs_rest = needs_rest        # two refusals in a row: a third could block the OBE


class TollVerdict(str, Enum):
    AS_CONFIGURED = 'as_configured'
    DIFFERS = 'differs'                     # a known keyset, but a toll domain has another one
    NOT_CONFIGURED = 'not_configured'       # a known keyset, and no toll domain knows this contract
    UNKNOWN_KEY = 'unknown_key'             # it signed with a key that is in none of our keysets
    OTHER_ISSUER = 'other_issuer'           # the same on VIA-T2: not a fault
    REFUSED = 'refused'
    NO_KEYSET = 'no_keyset'                 # it wants access credentials, and we know no keyset for it
    NOT_ASKED = 'not_asked'


@dataclass(frozen=True)
class TollElement:
    element: Element
    configured: dict[str, str]              # toll domain -> keyset
    verdict: TollVerdict


@dataclass(frozen=True)
class TollDiagnosis:
    reading: Reading
    elements: dict[int, TollElement]        # by EID


@dataclass(frozen=True)
class UsetDiagnosis:
    obe: Obe
    model: str
    kvcs: dict[KeyName, str]
    left_out: list[int]                     # elements whose key can be of another issuer
    result: Diagnosis
    needs_rest: bool


@contextmanager
def _said_in_words() -> Generator[None]:
    try:
        yield
    except BstTimeout:
        raise DiagnosisStopped('no OBE answered', no_obe=True) from None
    except ObuResponseTimeout:
        raise DiagnosisStopped('the OBE stopped answering: it left the beam, or it is blocked after three refusals. '
                               'Nothing was written: put it back and try again') from None
    except ObeMustRest as error:
        raise DiagnosisStopped(str(error), needs_rest=True) from None
    except (PersoError, InvalidObuModel, kapsch_http_uset_key_obtention.KapschHttpWsError,
            secret_files.SecretFileMissing) as error:
        raise DiagnosisStopped(str(error)) from None


def uses(element: Element, keyset: str) -> bool:
    return any(match.keyset == keyset and match.key_ref == ASKED_KEY_REF for match in element.matches)


def toll_verdict(eid: int, element: Element, configured: dict[str, str]) -> TollVerdict:
    if element.answer is Answer.NOT_ASKED:
        return TollVerdict.NOT_ASKED
    if element.answer is Answer.REFUSED:
        asked_without = element.status == ACCESS_DENIED and not element.credentials_of
        return TollVerdict.NO_KEYSET if asked_without else TollVerdict.REFUSED
    if not element.matches:
        return TollVerdict.OTHER_ISSUER if eid == VIA_T2_EID else TollVerdict.UNKNOWN_KEY
    if not configured:
        return TollVerdict.NOT_CONFIGURED
    as_configured = all(uses(element, keyset) for keyset in configured.values())
    return TollVerdict.AS_CONFIGURED if as_configured else TollVerdict.DIFFERS


async def diagnose_toll_keys(app: RseDsrcL7App, keysets: dict, mapping: dict, access_keyset: str | None = None,
                             wait_seconds: float = WAIT_SECONDS, after_wait=False) -> TollDiagnosis:
    """keysets: the master keysets. mapping: which contract uses which. access_keyset: for the access credentials, in
    place of the configured one. after_wait: a person says the OBE has rested."""
    def keyset_for(contract: Contract) -> str | None:
        configured = keysets_by_toll_domain(mapping, contract).values()
        return access_keyset or next((name for name in configured if name in keysets), None)

    with _said_in_words():
        reading = await read_keysets(app, keysets, keyset_for, wait_seconds, after_wait)
    elements = {}
    for eid, element in reading.elements.items():
        configured = keysets_by_toll_domain(mapping, element.contract)
        elements[eid] = TollElement(element, configured, toll_verdict(eid, element, configured))
    return TollDiagnosis(reading, elements)


def our_uset_elements(model: str) -> list[int]:
    """The elements whose USET key should be one of our two."""
    return [eid for eid in uset_key_elements(model) if eid != VIA_T2_EID]


def model_of(obe: Obe) -> str:
    """Its equipment class can be that of several models (20B PL and VL): then the elements it announces tell which."""
    models = obu_models_of(obe.equipment_ref)
    if len(models) > 1:
        announced = [model for model in models if obe.eids.intersection(our_uset_elements(model))]
        if len(announced) == 1:
            return announced[0]
    return obu_model_of(obe.equipment_ref)


async def diagnose_uset_keys(perso: KapschPerso, model: str | None = None, elements: list[int] | None = None,
                             wait_seconds: float = WAIT_SECONDS, after_wait=False) -> UsetDiagnosis:
    """model: default, the one of its equipment class. elements: default, all with a USET key but VIA-T2."""
    with _said_in_words():
        obe = await perso.read(wait_seconds)
        model = model or model_of(obe)
        values = await asyncio.gather(*(asyncio.to_thread(derive_key, obe, model, name) for name in KeyName))
        keys = dict(zip(KeyName, values))
        left_out = []
        if not elements:
            elements = our_uset_elements(model)
            left_out = [eid for eid in uset_key_elements(model) if eid not in elements]
        try:
            result = await perso.diagnose(obe, elements, keys, after_wait)
        except BstTimeout:              # it was there a moment ago
            raise ObuResponseTimeout from None
    return UsetDiagnosis(obe, model, {name: kvc(key) for name, key in keys.items()}, left_out, result,
                         Journal.of(obe.obu_id, perso.folder).must_rest)


def uset_keys_are_here() -> bool:
    """Does the USET key service run on this PC? Can take a moment: never on the event loop."""
    try:
        return bool(secret_files.kapsch_uset_mksets_by_obu_model()) and kapsch_http_uset_key_obtention.service_runs()
    except secret_files.SecretFileMissing:
        return False
