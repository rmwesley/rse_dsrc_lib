"""A simulated Kapsch OBE and the beacon in front of it, driven through the library's real UPER encoding.

The rules are those of the device description (docs/kapsch_personalisation.md): one USET key per element, access
credentials from the last RndOBE, "No Write" lifted by the USET key, "argument error" for an attribute that does not
exist, and a block after three refusals in a row.
"""
from Crypto.Cipher import DES3

from rse_dsrc_lib.dsrc_l7 import dsrc_l7_rse
from rse_dsrc_lib.dsrc_l7.dsrc_l7_uper_serialization import build_serializer

MANUFACTURER_KEY, CUSTOMER_KEY, OTHER_KEY = (bytes(range(start, start + 16)) for start in (0x10, 0x40, 0x70))
KEY_REF = 0x0007
OK, NO_OBE_ANSWER = 0x00, 0x09


class KapschObe:
    def __init__(self, keys=None, obu_id='40108000'):
        self.memory = {eid: {24: ('equOBUId', bytes.fromhex(obu_id)), 124: ('octetstring', key),
                             16: ('octetstring', b''), 32: ('octetstring', b'')}
                       for eid, key in (keys or {1: MANUFACTURER_KEY, 2: MANUFACTURER_KEY, 3: MANUFACTURER_KEY}).items()}
        self.checks_credentials_first = True
        self.nonce = 0
        self.manufacturer_id, self.equipment_class = 0x0003, 0x7404
        self.refusals = 0           # in a row
        self.blocked = False
        self.answers_left = None    # then it leaves the beam; None: it stays

    def keys(self) -> dict:
        return {eid: attributes[124][1] for eid, attributes in self.memory.items()}

    def answer(self, kind: str, request: dict):
        """(response selector, value), or None: silent."""
        if self.blocked or self.answers_left == 0:
            return None
        if self.answers_left is not None:
            self.answers_left -= 1
        eid = request['eid']
        if kind == 'SET_REQ':
            return 'SET_RESP', {'fill': (0, 2), 'eid': eid} | self._set(eid, request)
        if kind == 'GET_REQ':
            if not set(request['attrIdList']) <= set(self.memory[eid]):
                return 'GET_RESP', {'fill': (0, 1), 'eid': eid, 'ret': 2}
            values = [{'attributeId': n, 'attributeValue': self.memory[eid][n]} for n in request['attrIdList']]
            return 'GET_RESP', {'fill': (0, 1), 'eid': eid, 'attributelist': values}
        if request['actionType'] == dsrc_l7_rse.GET_NONCE:
            self.nonce += 1
            return 'ACTION_RESP', {'fill': (0, 1), 'eid': eid,
                                   'responseParameter': ('octetstring', self.nonce.to_bytes(4, 'big'))}
        return 'ACTION_RESP', {'fill': (0, 1), 'eid': eid}      # ECHO, SET_MMI

    def _set(self, eid: int, request: dict) -> dict:
        exists = {attribute['attributeId'] for attribute in request['attrList']} <= set(self.memory[eid])
        if not exists and not self.checks_credentials_first:
            return {'ret': 2}
        uset = DES3.new(self.memory[eid][124][1], DES3.MODE_ECB)
        if request['accessCredentials'] != uset.encrypt(self.nonce.to_bytes(4, 'big') + bytes(4))[:4]:
            self.refusals += 1
            self.blocked = self.refusals >= 3
            return {'ret': 1}
        self.refusals = 0
        if not exists:
            return {'ret': 2}
        for attribute in request['attrList']:
            self.memory[eid][attribute['attributeId']] = attribute['attributeValue']
        return {}


class Beacon:
    """The driver calls RseDsrcL7App makes, answered by the OBE."""

    def __init__(self, obe: KapschObe):
        self.obe = obe
        self.serializer = build_serializer('AXXES_EFC')
        self.open = False
        self.hide_sent = False
        self.sent = []              # (selector, what the log may show)

    def _is_transaction_in_progress(self):
        return self.open

    async def _pertel_send_dsrc_l7_command_with_close_transaction_option(self, datagram, close_transaction):
        kind, (_, request) = self.serializer.decode_t_apdu(bytes(datagram[1:]))
        self.sent.append((kind, None if self.hide_sent else datagram.hex()))
        answer = self.obe.answer(kind, request)
        if close_transaction:
            self.open = False
        if answer is None:
            return bytes([0x04, NO_OBE_ANSWER])
        self.last_t_apdu_response_datagram = datagram[:1] + self.serializer.encode_t_apdu(*answer)
        return bytes([0x04, OK])


class App(dsrc_l7_rse.RseDsrcL7App):
    """The real app on that beacon; only the BST and the VST are made up."""

    def __init__(self, obe: KapschObe):
        self.frag_header = bytes([0x91])
        self.bac_l7_driver = Beacon(obe)
        self.efc_serializer = self.uper_serializer = build_serializer('AXXES_EFC')
        self.ccc_serializer = build_serializer('AXXES_CCC')
        self.keys = None
        self.transaction_uuid = self.transaction_data_filename = self.rnd_rse_val = self.requested_auk_ref = None
        self.last_vst_val = None

    async def initialize_transaction(self, mand_applications):
        obe = self.bac_l7_driver.obe
        if obe.blocked or obe.answers_left == 0:
            raise dsrc_l7_rse.BstTimeout('no OBE')
        self.bac_l7_driver.open = True
        self.uper_serializer = self.ccc_serializer if 20 in mand_applications else self.efc_serializer
        parameter = bytes(6) + b'\x02\x02' + KEY_REF.to_bytes(2, 'big') + b'\x02\x04' + bytes(4) 
        vst = {'applications': [{'aid': 1, 'eid': eid, 'parameter': ('octetstring', parameter)} for eid in obe.memory],
               'obeConfiguration': {'manufacturerID': obe.manufacturer_id, 'equipmentClass': obe.equipment_class}}
        self.last_vst_val = vst
        return {}, ('initialisation-response', vst)
