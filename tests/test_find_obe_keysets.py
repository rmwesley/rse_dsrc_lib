"""Which master keyset each element of an OBE uses: one signature from a simulated OBE, all the keysets on the PC."""
import asyncio
import json
from functools import partial

import pytest
from kapsch_obe import App, KapschObe
from obu_dsrc_security import config
from obu_dsrc_security.efc_security.efc_key_derivation import compute_auk
from obu_dsrc_security.efc_security.tis_dsrc_key_plaintext import compute_master_key_kcv

from rse_dsrc_lib.dsrc_l7 import dsrc_l7_rse
from rse_dsrc_lib.dsrc_l7.kapsch_perso import KapschPerso, KeyName, PersoError
from rse_dsrc_lib.dsrc_l7.keyset_reading import access_credentials, read_keysets
from rse_dsrc_lib.toll_charging_security.keyset_search import Match, Stamp, matching_keys
from rse_dsrc_lib.toll_charging_security.tc_dsrc_auth import compute_authenticator_with_auk_value
from rse_dsrc_lib.tools import find_obe_keysets

EFC_CM = 'B28031000779'
PAN = bytes.fromhex('1234567890123456789F')
PAYMENT = ('paymeans', {'personalAccountNumber': PAN, 'paymentMeansExpiryDate': {'year': 2030, 'month': 1, 'day': 1},
                        'paymentMeansUsageControl': bytes(2)})


def keyset(first: int) -> dict:
    keys = {str(ref): bytes((first + ref * 7 + i * 11) % 256 for i in range(16)) for ref in (111, 115, 120)}
    return {ref: {'mk_hex_value': key.hex(), 'kcv_hex': compute_master_key_kcv(key).hex().upper()}
            for ref, key in keys.items()}


KEYSETS = {'fake_a': keyset(1), 'fake_b': keyset(2), 'fake_c': keyset(3)}


class SigningObe(KapschObe):
    """`signs`: {eid: (keyset, norm)}, `protected`: {eid: keyset} for those that want access credentials,
    `key_ref_only`: those that give an AC_CR-KeyRef and want none (TRP-4010-00A VLPL)."""

    def __init__(self, signs, protected=None, key_ref_only=()):
        super().__init__(dict.fromkeys(signs, bytes(range(16))))
        self.signs, self.protected, self.key_ref_only, self.asked = signs, protected or {}, key_ref_only, []

    def parameter(self, eid):
        cardme = b'\x02\x02\x00\x07\x02\x04\x00\x00\x00\x09' if eid in (*self.protected, *self.key_ref_only) else b''
        return bytes.fromhex(EFC_CM) + cardme

    def answer(self, kind, request):
        if kind != 'ACTION_REQ' or request['actionType'] != dsrc_l7_rse.GET_STAMPED:
            return super().answer(kind, request)
        eid, stamped = request['eid'], request['actionParameter'][1]
        self.asked.append(eid)
        if eid not in self.protected and 'accessCredentials' in request:
            return 'ACTION_RESP', {'fill': (0, 1), 'eid': eid, 'ret': 2}
        if eid in self.protected and request.get('accessCredentials') != access_credentials(
                self.parameter(eid), KEYSETS[self.protected[eid]]):
            self.refusals += 1
            self.blocked = self.refusals >= 3
            return 'ACTION_RESP', {'fill': (0, 1), 'eid': eid, 'ret': 1}
        if eid in self.protected:
            self.refusals = 0
        name, norm = self.signs[eid]
        keys = KEYSETS.get(name) or keyset(77)      # 77: in none of our keysets
        key = compute_auk(PAN, EFC_CM, bytes.fromhex(keys['111']['mk_hex_value']), norm)
        attributes = [{'attributeId': 32, 'attributeValue': PAYMENT}]
        mac = compute_authenticator_with_auk_value(dsrc_l7_rse.signed_attributes(attributes),
                                                   int.from_bytes(stamped['nonce'], 'big'), key)
        return 'ACTION_RESP', {'fill': (0, 1), 'eid': eid, 'responseParameter':
                               ('gstrs', {'attributeList': attributes, 'authenticator': mac})}


class SigningApp(App):
    async def initialize_transaction(self, mand_applications):
        bst, (kind, vst) = await super().initialize_transaction(mand_applications)
        for application in vst['applications']:
            application['parameter'] = ('octetstring', self.bac_l7_driver.obe.parameter(application['eid']))
        return bst, (kind, vst)


@pytest.fixture
def run(monkeypatch, tmp_path, tmp_path_factory, capsys):
    """Run the tool on an OBE whose contract has this configured keyset; what it printed."""
    def run(obe, *words, configured=None):
        secrets = tmp_path_factory.mktemp('secrets')     # a new one each time: the files are cached
        mapping = {'FAKE_TD': {'0003': {'7404': {EFC_CM: configured}}} if configured else {}}
        for name, content in ((config.TC_KEYSET_NAMES_FILE, mapping), (config.TC_MASTER_KEYS_FILE, KEYSETS)):
            (secrets / name).parent.mkdir(exist_ok=True)
            (secrets / name).write_text(json.dumps(content))
        app = SigningApp(obe)
        monkeypatch.setattr(find_obe_keysets, 'read_keysets', partial(read_keysets, folder=tmp_path))
        monkeypatch.setattr(find_obe_keysets, 'build_and_init_rse_app', lambda beacon: app)
        monkeypatch.setattr(find_obe_keysets, 'WAIT_SECONDS', 0)
        monkeypatch.setattr('sys.argv', ['find_obe_keysets', 'TGBV', '--secrets', str(secrets), *words])
        find_obe_keysets.main()
        assert not app.bac_l7_driver.open
        assert {kind for kind, _ in app.bac_l7_driver.sent} <= {'ACTION_REQ', 'GET_REQ'}      # it writes nothing
        printed = capsys.readouterr().out
        secret = [PAN.hex(), *(key['mk_hex_value'] for keys in KEYSETS.values() for key in keys.values())]
        assert not any(value in printed.lower() for value in secret)
        return printed
    return run


def test_each_element_shows_the_keyset_it_really_uses(run):
    printed = run(SigningObe({1: ('fake_b', 'TIS_decimal'), 2: ('fake_c', 'EN15509')}), configured='fake_a')
    first, second = printed.split('EID 2')
    assert 'configured: fake_a in FAKE_TD' in first
    assert 'USES fake_b (key 111, TIS_decimal)' in first and 'USES fake_c (key 111, EN15509)' in second
    assert printed.count('USES') == 2


def test_an_unknown_key_is_said_so(run):
    assert 'none of our keysets' in run(SigningObe({1: ('unknown', 'EN15509')}))


def test_a_protected_element_is_asked_once_with_its_configured_keyset(run):
    signs, protected = {1: ('fake_b', 'EN15509')}, {1: 'fake_a'}
    printed = run(SigningObe(signs, protected), configured='fake_a')
    assert 'accepted the access credentials of fake_a' in printed and 'USES fake_b' in printed
    obe = SigningObe(signs, protected)
    assert 'refused, status 1, with access credentials of fake_c' in run(obe, configured='fake_c')
    assert obe.asked == [1]
    assert 'USES fake_b' in run(obe, '--keyset', 'fake_a', configured='fake_c')


def test_an_element_without_protection_is_asked_again_without_credentials(run):
    obe = SigningObe({1: ('fake_b', 'EN15509')}, key_ref_only=[1])
    printed = run(obe, configured='fake_a')
    assert 'USES fake_b' in printed and 'accepted' not in printed
    assert obe.asked == [1, 1] and obe.refusals == 0


def test_without_a_known_keyset_it_is_asked_once_without_credentials(run):
    assert 'USES fake_b' in run(SigningObe({1: ('fake_b', 'EN15509')}, key_ref_only=[1]))
    obe = SigningObe({1: ('fake_b', 'EN15509')}, {1: 'fake_a'})
    assert 'refused, status 1, with no credentials' in run(obe) and obe.asked == [1]


def test_it_stops_after_two_refusals_in_a_row(run):
    elements = (1, 2, 3)
    obe = SigningObe(dict.fromkeys(elements, ('fake_b', 'EN15509')), dict.fromkeys(elements, 'fake_a'))
    printed = run(obe, configured='fake_c')
    assert 'not asked: two refusals' in printed and 'let it rest' in printed and obe.asked == [1, 2]
    run(obe, configured='fake_a')                                   # nor in the next run, with the right keyset
    assert obe.asked == [1, 2]
    obe.refusals = 0                                                # it rested
    assert run(obe, '--after-wait', configured='fake_a').count('USES fake_b') == 3


def test_a_signature_without_credentials_does_not_end_the_row(run):
    obe = SigningObe(dict.fromkeys((1, 2, 3, 4), ('fake_b', 'EN15509')), dict.fromkeys((1, 3, 4), 'fake_a'))
    run(obe, configured='fake_c')
    assert obe.asked == [1, 2, 3] and not obe.blocked


def test_the_other_tools_count_the_same_refusals(run, tmp_path):
    obe = SigningObe(dict.fromkeys((1, 2), ('fake_b', 'EN15509')), dict.fromkeys((1, 2), 'fake_a'))
    printed = run(obe, configured='fake_c')
    assert 'OBE 40108000' in printed and obe.refusals == 2
    perso = KapschPerso(App(obe), tmp_path)
    with pytest.raises(PersoError, match='--after-wait'):
        asyncio.run(perso.diagnose(asyncio.run(perso.read()), [1], {KeyName.MANUFACTURER: b'm' * 16,
                                                                   KeyName.CUSTOMER: b'c' * 16}))
    assert obe.refusals == 2 and not obe.blocked


def test_an_unknown_keyset_name_is_refused_before_the_beacon_opens(run):
    with pytest.raises(SystemExit, match='unknown keyset'):
        run(SigningObe({1: ('fake_b', 'EN15509')}), '--keyset', 'typo')


@pytest.mark.parametrize('efc_cm, pan', [('B28002000A02', PAN), ('850041000202', PAN), ('000000000000', bytes(10)),
                                         ('FFFFFFFFFFFF', b'\xff' * 10), ('B28031000779', b'\xab' * 10)])
def test_any_contract_and_pan_can_be_searched(efc_cm, pan):
    key = compute_auk(pan, efc_cm, bytes.fromhex(KEYSETS['fake_b']['115']['mk_hex_value']), 'EN15509')
    stamp = Stamp(efc_cm, pan, b'signed', 5, compute_authenticator_with_auk_value(b'signed', 5, key))
    assert Match('fake_b', '115', 'EN15509') in matching_keys(stamp, KEYSETS)
