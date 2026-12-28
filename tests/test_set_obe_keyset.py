"""The keyset of the OBE in front of the beacon: its contract comes from the VST, the keyset from a person."""
import asyncio
import json

import pytest
from kapsch_obe import App, KapschObe
from obu_dsrc_security import config

from rse_dsrc_lib.dsrc_l7.dsrc_l7_rse import BstTimeout
from rse_dsrc_lib.toll_charging_security.key_store import DictKeyStore
from rse_dsrc_lib.toll_charging_security.tc_dsrc_contracts import (NoValidObeEfcmFoundInVst, contracts_in_vst,
                                                                   get_eid_in_vst_with_valid_contract_in_td)
from rse_dsrc_lib.tools import set_obe_keyset

VST = {'obeConfiguration': {'manufacturerID': 3, 'equipmentClass': 0x7326},
       'applications': [{'aid': 1, 'eid': 1}, {'aid': 1, 'eid': 2, 'parameter': ('octetstring', b'\xa0\0\0\0\0\1\2')},
                        {'aid': 1, 'eid': 3, 'parameter': ('octetstring', b'\xb0\0\0\0\0\2\2')}]}


@pytest.fixture
def secrets(tmp_path):
    current = tmp_path / config.TC_KEYSET_NAMES_FILE
    current.parent.mkdir(parents=True)
    for path in (current, current.with_name(current.name.replace('.json', '.10.3.json'))):
        path.write_text('{"FAKE_TD": {}}')
    (tmp_path / config.TC_MASTER_KEYS_FILE).write_text('{"fake_a": {}, "fake_b": {}}')
    return tmp_path


def run(monkeypatch, secrets, app, answers):
    monkeypatch.setattr(set_obe_keyset, 'build_and_init_rse_app', lambda beacon: app)
    monkeypatch.setattr(set_obe_keyset, 'WAIT_SECONDS', 0)
    monkeypatch.setattr('sys.argv', ['set_obe_keyset', 'TGBV', '--secrets', str(secrets)])

    def answer(prompt):
        assert not app.bac_l7_driver.open       # no OBE waits while a person thinks
        return answers.pop(0)
    monkeypatch.setattr('builtins.input', answer)
    set_obe_keyset.main()
    return json.loads((secrets / config.TC_KEYSET_NAMES_FILE).read_text())


def test_the_contract_of_the_obe_gets_the_chosen_keyset(monkeypatch, secrets):
    obe = KapschObe()
    saved = run(monkeypatch, secrets, App(obe), ['1', 'fake_b', 'y'])
    assert saved == {'FAKE_TD': {'0003': {'7404': {'000000000000': 'fake_b'}}}}
    assert (secrets / config.TC_KEYSET_NAMES_FILE.replace('.json', '.10.4.json')).exists()


def test_without_an_obe_nothing_is_asked(monkeypatch, secrets):
    obe = KapschObe()
    obe.blocked = True
    with pytest.raises(SystemExit, match='no OBE answered'):
        run(monkeypatch, secrets, App(obe), [])


def test_the_contracts_are_read_from_the_vst():
    contracts = contracts_in_vst(VST)
    assert contracts == {2: ('0003', '7326', 'A00000000001'), 3: ('0003', '7326', 'B00000000002')}
    keys = DictKeyStore({'FAKE_TD': {'B0000000000200037326': {}}, 'EMPTY': {}})
    assert get_eid_in_vst_with_valid_contract_in_td(VST, 'FAKE_TD', keys) == 3
    with pytest.raises(NoValidObeEfcmFoundInVst):
        get_eid_in_vst_with_valid_contract_in_td(VST, 'EMPTY', keys)


def test_one_of_several_contracts_is_picked(monkeypatch):
    contracts = list(contracts_in_vst(VST).values())
    monkeypatch.setattr('builtins.input', lambda prompt: '2')
    assert set_obe_keyset.pick(contracts).efc_cm == 'B00000000002'
    monkeypatch.setattr('builtins.input', lambda prompt: '7')
    with pytest.raises(set_obe_keyset.MappingError, match='no contract'):
        set_obe_keyset.pick(contracts)


def test_the_beacon_waits_for_an_obe_that_comes_later():
    obe = KapschObe()
    obe.blocked = True

    async def wait(seconds):
        asyncio.get_running_loop().call_later(0.25, setattr, obe, 'blocked', False)
        return await App(obe).wait_for_obe([1], seconds)
    with pytest.raises(BstTimeout):
        asyncio.run(wait(0))
    assert asyncio.run(wait(5))['obeConfiguration']['manufacturerID'] == 3
