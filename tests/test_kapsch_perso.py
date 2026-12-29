"""Personalising a simulated Kapsch OBE: whatever interrupts a key change, it is seen, harmless and finished later."""
import asyncio
import json

import pytest
from kapsch_obe import CUSTOMER_KEY, KEY_REF, MANUFACTURER_KEY, OTHER_KEY, App, KapschObe
from obu_dsrc_security.dsrc_security.key_check_values import kvc

from rse_dsrc_lib.dsrc_l7 import dsrc_l7_rse, kapsch_perso
from rse_dsrc_lib.dsrc_l7.kapsch_perso import KapschPerso, KeyName, PersoError

ELEMENTS = [1, 2, 3]
DATA = {1: {32: '020205AA'}, 2: {32: '020206BB', 16: '0201CC'}}
INTERRUPTIONS = (dsrc_l7_rse.ObuResponseTimeout, dsrc_l7_rse.BstTimeout)


@pytest.fixture(autouse=True)
def no_transaction_file(monkeypatch):
    monkeypatch.setattr(dsrc_l7_rse.disk_transaction_persistence, 'add_t_apdu_data_to_transaction_data',
                        lambda *args: None)


def read(simulated, folder):
    return asyncio.run(KapschPerso(App(simulated), folder).read())


def change(simulated, folder, current=MANUFACTURER_KEY, new=CUSTOMER_KEY, name=KeyName.CUSTOMER, **options):
    obe = kapsch_perso.Obe('40108000', 3, 0x7404, KEY_REF)
    asyncio.run(KapschPerso(App(simulated), folder).change_key(obe, ELEMENTS, current, new, name, **options))


def journal(folder):
    return json.loads((folder / '40108000.json').read_text())


def test_it_says_which_obe_is_there(tmp_path):
    obe = read(KapschObe(), tmp_path)
    assert (obe.obu_id, obe.equipment_ref, obe.key_ref) == ('40108000', '00037404', KEY_REF)


def test_an_obe_of_another_maker_is_named_and_left_alone(tmp_path):
    simulated = KapschObe()
    simulated.manufacturer_id, simulated.equipment_class = 0x0007, 0x5113      # Yunex
    with pytest.raises(PersoError, match='not a Kapsch OBE: manufacturer 0007h, class 5113h'):
        read(simulated, tmp_path)
    assert simulated.nonce == 0


def test_the_key_changes_in_every_element_and_back(tmp_path):
    simulated = KapschObe()
    change(simulated, tmp_path)
    assert set(simulated.keys().values()) == {CUSTOMER_KEY} and simulated.refusals == 0
    done = {'key': 'CUSTOMER', 'kvc': kvc(CUSTOMER_KEY), 'state': 'done'}
    assert journal(tmp_path)['elements'] == {str(eid): done for eid in ELEMENTS}
    change(simulated, tmp_path, CUSTOMER_KEY, MANUFACTURER_KEY, KeyName.MANUFACTURER)
    assert set(simulated.keys().values()) == {MANUFACTURER_KEY}


def test_the_same_key_twice_is_a_mistake(tmp_path):
    with pytest.raises(PersoError, match='are the same'):
        change(KapschObe(), tmp_path, new=MANUFACTURER_KEY)


def test_running_it_again_changes_nothing(tmp_path):
    simulated = KapschObe()
    change(simulated, tmp_path)
    change(simulated, tmp_path)
    assert set(simulated.keys().values()) == {CUSTOMER_KEY} and simulated.refusals == 0


@pytest.mark.parametrize('journal_lost', [False, True])
def test_cut_at_any_request_it_is_finished_by_running_it_again(tmp_path, journal_lost):
    """The OBE leaves the beam after n answers, for every n until the change passes."""
    for answers in range(100):
        folder, simulated = tmp_path / str(answers), KapschObe()
        simulated.answers_left = answers
        try:
            change(simulated, folder, data=DATA)
            break
        except INTERRUPTIONS:
            pass
        assert not simulated.blocked
        simulated.answers_left = None
        if journal_lost and folder.exists():
            (folder / '40108000.json').unlink(missing_ok=True)
        change(simulated, folder, data=DATA)
        assert set(simulated.keys().values()) == {CUSTOMER_KEY}, f'cut after {answers} answers'
        assert simulated.memory[2][32] == ('octetstring', b'\x06\xbb') and simulated.refusals == 0
    assert answers > 15         # it was really cut in many places


def test_it_stops_before_the_obe_blocks_itself(tmp_path):
    simulated = KapschObe({1: OTHER_KEY, 2: MANUFACTURER_KEY, 3: MANUFACTURER_KEY})
    with pytest.raises(PersoError, match='element 1 has neither'):
        change(simulated, tmp_path)
    with pytest.raises(PersoError, match='--after-wait'):       # nor by running it again
        change(simulated, tmp_path)
    assert simulated.refusals == 2 and not simulated.blocked
    assert simulated.keys()[2] == simulated.keys()[3] == MANUFACTURER_KEY


def test_after_the_wait_a_person_can_go_on(tmp_path):
    simulated = KapschObe({eid: OTHER_KEY for eid in ELEMENTS})
    with pytest.raises(PersoError):
        change(simulated, tmp_path)
    simulated.refusals = 0      # the OBE waited too
    change(simulated, tmp_path, current=OTHER_KEY, after_wait=True)
    assert set(simulated.keys().values()) == {CUSTOMER_KEY}


def test_another_obe_is_left_alone(tmp_path):
    simulated = KapschObe(obu_id='40109999')
    with pytest.raises(PersoError, match='another OBE'):
        change(simulated, tmp_path)
    assert set(simulated.keys().values()) == {MANUFACTURER_KEY}


def test_no_key_in_any_log_or_journal(tmp_path, caplog):
    with caplog.at_level('DEBUG', logger=''), caplog.at_level('DEBUG', logger='T_APDU_logger'):
        change(KapschObe(), tmp_path, data=DATA)
    written = (caplog.text + (tmp_path / '40108000.json').read_text()).lower()
    assert 'element 3' in written
    for key in (MANUFACTURER_KEY, CUSTOMER_KEY):
        assert key.hex() not in written and repr(key).lower() not in written
