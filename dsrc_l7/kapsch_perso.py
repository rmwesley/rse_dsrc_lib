"""Write the contract data and the USET keys of a Kapsch OBE. Facts: docs/kapsch_personalisation.md, and why it works
this way: docs/kapsch_personalisation_design.md.

In short: three refused commands in a row block the OBE, so this stops after two. A key change that was interrupted is
finished by running it again. No key is ever logged or stored.
"""
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from custom_its_decoders.custom_its_per_decoders import (
    NoCardmeAppPresentInVst, vst_decode_eid_efc_cm_rnd_obe_and_ac_cr_from_any_cardme_app_in_vst)
from obu_dsrc_security.dsrc_security import perso_security_operations
from obu_dsrc_security.dsrc_security.key_check_values import kvc

from ..globals import PERSO_DIR
from .dsrc_l7_rse import RseDsrcL7App
from .obe_journal import ACCESS_DENIED, ARGUMENT_ERROR, Journal, read_obu_id

logger = logging.getLogger(__name__)

USET_ATTRIBUTE = 124
KAPSCH = 0x0003             # Manufacturer Id
ABSENT_ATTRIBUTE = 86       # in no Kapsch memory map: a SET of it can write nothing
MAND_APPLICATIONS = [1, 29]     # 29: the Key Element (EID 16) of a TIS-VL OBE


class KeyName(str, Enum):
    """The two USET keys an OBE can have; the value is the name in our secrets and in the Kapsch key service."""
    MANUFACTURER = 'Stock'      # in stock: new or recycled
    CUSTOMER = 'Exploit'        # with a customer (AXXES)


class PersoError(Exception):
    """Personalisation stopped. The message says why and what to do, and holds no key."""


class ObeMustRest(PersoError):
    """It refused two commands in a row: a third one could block it."""


@dataclass(frozen=True)
class Obe:
    obu_id: str                 # equOBUId, hex
    manufacturer_id: int
    equipment_class: int
    key_ref: int                # AC_CR-KeyRef: its keys are derived from it
    eids: frozenset[int] = field(default=frozenset(), compare=False)    # the elements it announces in its VST

    @property
    def equipment_ref(self) -> str:
        return f'{self.manufacturer_id:04X}{self.equipment_class:04X}'


@dataclass
class Diagnosis:
    """Which USET key each element answers to."""
    keys: dict[int, KeyName | None] = field(default_factory=dict)   # EID -> its key; None: it refused both
    not_tried: list[int] = field(default_factory=list)              # one more refusal could have blocked the OBE
    proven: bool = False        # the OBE accepted one key and refused the other, so its answers depend on the key

    @property
    def verdict(self) -> str:
        if not self.proven:
            return 'unproven'
        names = {name.name.lower() for name in self.keys.values() if name}
        if self.not_tried or None in self.keys.values():
            return 'unknown key'
        return 'mixed' if len(names) > 1 else names.pop()


def derive_key(obe: Obe, obu_model: str, key: KeyName) -> bytes:
    """Ask the key service. Slow: never while an OBE waits."""
    perso_security_operations.check_obu_model(obe.equipment_ref, obu_model)
    return perso_security_operations.perso_get_uset_derived_key_for_obu_model(obu_model, obe.key_ref, key.value)


class KapschPerso:
    def __init__(self, app: RseDsrcL7App, folder: Path = PERSO_DIR):
        self.app = app
        self.folder = folder        # one journal for each OBU id

    async def read(self, wait_seconds: float = 0) -> Obe:
        """Which OBE is in front of the beacon, or comes there within `wait_seconds`."""
        async with self._transaction(wait_seconds=wait_seconds) as obe:
            return obe

    async def write(self, obe: Obe, data: dict[int, dict[int, str]], key: bytes, after_wait=False) -> None:
        """Write {EID: {attribute id: value}}, signed with the USET key the OBE has now. A value is an EfcContainer in
        hex (its tag first), as in the memory maps."""
        async with self._transaction(obe):
            await self._write_all(Journal.of(obe.obu_id, self.folder, after_wait), data, key)

    async def change_key(self, obe: Obe, elements: list[int], current: bytes, new: bytes, name: KeyName,
                         data: dict[int, dict[int, str]] | None = None, after_wait=False) -> None:
        """Give each of these elements the USET key `new`, called `name`; first write `data`, if any. Run it again after
        an interruption: elements that already have the new key accept it."""
        if current == new:
            raise PersoError(f'the current and the new key are the same (KVC {kvc(new)}): nothing done')
        async with self._transaction(obe):
            journal = Journal.of(obe.obu_id, self.folder, after_wait)
            await self._write_all(journal, data or {}, current, new)
            for eid in elements:
                await self._change_one(journal, eid, current, new, name)

    async def diagnose(self, obe: Obe, elements: list[int], keys: dict[KeyName, bytes], after_wait=False) -> Diagnosis:
        """Find which of these USET keys each element has. Writes nothing to the OBE.

        A USET key cannot be read, and only a SET uses it. So this signs a SET of an attribute the element does not
        have: a wrong key is refused, the right one gets "the attribute does not exist". The key of the element before
        is tried first: an OBE whose key change was cut has one place where the key changes, so one refusal.
        """
        if len(set(keys.values())) < len(keys):
            raise PersoError('the two keys are the same: they cannot be told apart')
        result = Diagnosis(not_tried=list(elements))
        order, refused = list(keys), False
        async with self._transaction(obe):
            journal = Journal.of(obe.obu_id, self.folder, after_wait)
            for eid in elements:
                await self._check_absent(eid)
            for eid in elements:
                result.keys[eid] = None
                result.not_tried.remove(eid)
                for name in list(order):
                    if await self._has_key(journal, eid, keys[name]):
                        result.keys[eid] = name
                        order.sort(key=lambda other: other is not name)     # stable: this one first
                        break
                    refused = True
                if result.keys[eid] is None and not await self._end_refusals(journal, result, keys):
                    break
            known = next((eid for eid, name in result.keys.items() if name), None)
            if known is not None and not refused:       # every first try passed: would a wrong key be refused?
                refused = not await self._has_key(journal, known, keys[order[-1]])
                await self._end_refusals(journal, result, keys)
            result.proven = known is not None and refused
        return result

    async def _end_refusals(self, journal: Journal, result: Diagnosis, keys: dict[KeyName, bytes]) -> bool:
        """One command with a key known to be good, so the OBE's row of refusals ends; False if none is known."""
        for eid, name in result.keys.items():
            if name:
                return await self._has_key(journal, eid, keys[name], ends_refusals=True)
        return False

    async def _has_key(self, journal: Journal, eid: int, key: bytes, ends_refusals=False) -> bool:
        """Does this element accept this USET key? Asked with an attribute it does not have, so nothing is written."""
        nothing = {ABSENT_ATTRIBUTE: ('octetstring', bytes(1))}
        status = await self._send_signed(journal, eid, nothing, key, ends_refusals)
        if status not in (ACCESS_DENIED, ARGUMENT_ERROR):
            raise PersoError(f'element {eid}: Return Status {status} to a SET of attribute {ABSENT_ATTRIBUTE}, which '
                             'it does not have: stopped, this OBE does not do what its documents say')
        return status == ARGUMENT_ERROR

    async def _check_absent(self, eid: int) -> None:
        await self.app.send_get_request(eid, attrIdList=[ABSENT_ATTRIBUTE])
        status = self.app.answer_to('get-response').get('ret', 0)
        if status != ARGUMENT_ERROR:
            raise PersoError(f'element {eid} may have an attribute {ABSENT_ATTRIBUTE} (Return Status {status}): '
                             'stopped, because a SET could write to it')

    async def _change_one(self, journal: Journal, eid: int, current: bytes, new: bytes, name: KeyName) -> None:
        started = journal.elements.get(str(eid), {}).get('kvc') == kvc(new)     # by an earlier run
        journal.note(eid, name, new, 'writing')
        new_key = {USET_ATTRIBUTE: ('octetstring', new)}
        for signer in (new, current) if started else (current, new):
            if await self._set(journal, eid, new_key, signer, secret=True):
                break
        else:
            raise PersoError(f'element {eid} has neither the current nor the new key: stopped, the next ones are '
                             'unchanged')
        # Only an element with the new key accepts this, and it changes nothing
        if signer is current and not await self._set(journal, eid, new_key, new, secret=True):
            raise PersoError(f'element {eid} accepted the new key but does not use it: stopped')
        journal.note(eid, name, new, 'done')

    async def _write_all(self, journal: Journal, data: dict, *keys: bytes) -> None:
        """Signed with the first of `keys` the element accepts: a half-changed OBE has two."""
        for eid, attributes in data.items():
            for number, value in attributes.items():
                for key in keys:
                    if await self._set(journal, eid, {number: self._decoded(value)}, key):
                        keys = (key, *(other for other in keys if other is not key))      # the likely one for the next
                        break
                else:
                    raise PersoError(f'element {eid} refused attribute {number}: stopped')

    async def _set(self, journal: Journal, eid: int, attributes: dict, key: bytes, secret=False) -> bool:
        """One SET; False when the OBE refuses the key."""
        status = await self._send_signed(journal, eid, attributes, key, secret=secret)
        if status not in (0, ACCESS_DENIED):
            raise PersoError(f'element {eid}: the OBE answered Return Status {status} to a SET of {list(attributes)}')
        logger.info('element %s, attributes %s: %s', eid, list(attributes), 'refused' if status else 'written')
        return not status

    async def _send_signed(self, journal: Journal, eid: int, attributes: dict, key: bytes, ends_refusals=False,
                           secret=False) -> int:
        """One SET signed with this USET key; its Return Status. Never sends one more when the OBE must rest,
        unless this key is known to be good (ends_refusals)."""
        if journal.must_rest and not ends_refusals:
            raise ObeMustRest(f'the OBE refused {journal.refusals} commands in a row, a third one would block it: let '
                              'it rest, make sure of its key, then say so when you run this again (--after-wait)')
        nonce = int.from_bytes(await self.app.get_nonce(eid), 'big')
        credentials = perso_security_operations.compute_kapsch_uset_access_credentials_from_a_provided_uset(nonce, key)
        status = await self.app.send_set_request(eid, credentials, attributes, secret=secret)
        journal.record(refused=status == ACCESS_DENIED)
        return status

    @asynccontextmanager
    async def _transaction(self, expected: Obe | None = None, wait_seconds: float = 0):
        """An open transaction with the OBE, always closed; PersoError if it is not the `expected` one."""
        try:
            vst = await self.app.wait_for_obe(MAND_APPLICATIONS, wait_seconds)
            obe = await self._identify(vst)
            if expected is not None and obe != expected:
                raise PersoError(f'another OBE ({obe.obu_id}) is in front of the beacon, not {expected.obu_id}')
            yield obe
        finally:
            await self.app.close_if_open()

    async def _identify(self, vst: dict) -> Obe:
        config = vst['obeConfiguration']
        if config['manufacturerID'] != KAPSCH:
            raise PersoError(f"not a Kapsch OBE: manufacturer {config['manufacturerID']:04X}h, class "
                             f"{config['equipmentClass']:04X}h. Only Kapsch OBEs have these USET keys")
        try:
            _, _, key_ref, _ = vst_decode_eid_efc_cm_rnd_obe_and_ac_cr_from_any_cardme_app_in_vst(vst)
        except NoCardmeAppPresentInVst:
            raise PersoError('no element of this OBE gives its AC_CR-KeyRef in the VST, so its keys are unknown') from None
        obu_id = await read_obu_id(self.app, vst)
        if obu_id is None:
            raise PersoError('no element of this OBE gives its OBU id (attribute 24)')
        eids = frozenset(application['eid'] for application in vst['applications'] if 'eid' in application)
        return Obe(obu_id, config['manufacturerID'], config['equipmentClass'], key_ref, eids)

    def _decoded(self, value_hex: str) -> tuple:
        return self.app.efc_serializer.decode_attribute(bytes.fromhex(value_hex))
