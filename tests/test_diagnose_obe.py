"""Which keys an OBE has, found without writing to a simulated one and without blocking it. The search of the toll keys
itself is tested in test_find_obe_keysets.py."""
import copy
import itertools
from functools import partial

import pytest
from kapsch_obe import CUSTOMER_KEY, MANUFACTURER_KEY, OTHER_KEY, App, KapschObe
from obu_dsrc_security.dsrc_security.kapsch_http_uset_key_obtention import KapschHttpWsError

from rse_dsrc_lib.dsrc_l7 import dsrc_l7_rse, kapsch_perso, obe_diagnosis
from rse_dsrc_lib.dsrc_l7.kapsch_perso import KeyName
from rse_dsrc_lib.dsrc_l7.keyset_reading import read_keysets
from rse_dsrc_lib.tools import diagnose_obe

KEYS = {KeyName.MANUFACTURER: MANUFACTURER_KEY, KeyName.CUSTOMER: CUSTOMER_KEY}
NAMES = {MANUFACTURER_KEY: 'manufacturer', CUSTOMER_KEY: 'customer', OTHER_KEY: 'neither'}
M, C, OTHER = MANUFACTURER_KEY, CUSTOMER_KEY, OTHER_KEY


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """Run the command line on a simulated OBE; what it printed. The OBE's memory must stay as it was."""
    monkeypatch.setattr(obe_diagnosis, 'derive_key', lambda obe, model, name: KEYS[name])
    monkeypatch.setattr(obe_diagnosis, 'uset_key_elements', lambda model: [1, 2, 3])
    monkeypatch.setattr(obe_diagnosis, 'VIA_T2_EID', None)      # these tests count the elements from 1
    monkeypatch.setattr(obe_diagnosis, 'model_of', lambda obe: f'MODEL_OF_{obe.equipment_ref}')
    monkeypatch.setattr(diagnose_obe, 'load_keys', lambda args: ({}, {}))      # no toll keyset known
    monkeypatch.setattr(obe_diagnosis, 'read_keysets', partial(read_keysets, folder=tmp_path))
    monkeypatch.setattr(diagnose_obe, 'KapschPerso', lambda app: kapsch_perso.KapschPerso(app, tmp_path))
    monkeypatch.setattr(dsrc_l7_rse.disk_transaction_persistence, 'add_t_apdu_data_to_transaction_data',
                        lambda *args: None)

    def run_on(simulated, *words):
        before = copy.deepcopy(simulated.memory)
        monkeypatch.setattr(diagnose_obe, 'build_and_init_rse_app', lambda beacon: App(simulated))
        monkeypatch.setattr('sys.argv', ['diagnose_obe', 'TGBV', *words])
        try:
            diagnose_obe.main()
        finally:
            assert simulated.memory == before and not simulated.blocked
        return capsys.readouterr().out
    return run_on


def obe(*keys):
    return KapschObe(dict(enumerate(keys, start=1)))


@pytest.mark.parametrize('keys', list(itertools.product((M, C), repeat=3)))
def test_every_mix_of_the_two_keys_is_found(run, keys):
    simulated = obe(*keys)
    printed = run(simulated)
    for eid, key in enumerate(keys, start=1):
        assert f'element {eid}: {NAMES[key]}\n' in printed
    assert ('MIXED' in printed) == (len(set(keys)) > 1)
    assert simulated.refusals == 0      # the OBE is left with no refusal in its row
    assert not any(key.hex() in printed.lower() for key in KEYS.values())


@pytest.mark.parametrize('keys', [(M, M, M), (C, M, M), (C, C, M), (M, C, C)])
def test_a_cut_key_change_costs_at_most_two_refusals(run, monkeypatch, keys):
    """Two in all, not only in a row: safe even if an accepted command does not end the OBE's count."""
    statuses, real = [], KapschObe._set
    monkeypatch.setattr(KapschObe, '_set', lambda *args: statuses.append(real(*args)) or statuses[-1])
    run(obe(*keys))
    assert statuses.count({'ret': 1}) <= 2


def test_an_element_with_another_key_does_not_hide_the_next_ones(run):
    printed = run(obe(M, OTHER, C))
    assert 'element 2: neither' in printed and 'element 3: customer' in printed and 'refused both keys' in printed


def test_it_stops_before_the_obe_blocks_itself(run):
    simulated = obe(OTHER, M, M)
    printed = run(simulated)
    assert 'element 1: neither' in printed and 'element 2: not tried' in printed and 'UNPROVEN' in printed
    assert simulated.refusals == 2
    with pytest.raises(SystemExit, match='--after-wait'):
        run(simulated)
    simulated.refusals = 0      # it rested
    assert 'element 3: manufacturer' in run(simulated, '--after-wait', '--elements', '2', '3')


def test_an_obe_that_does_not_check_the_key_first_proves_nothing(run):
    simulated = obe(M, C, M)
    simulated.checks_credentials_first = False
    assert 'UNPROVEN' in run(simulated)


def test_an_obe_that_has_the_attribute_is_not_asked(run):
    simulated = obe(M, M, M)
    simulated.memory[2][kapsch_perso.ABSENT_ATTRIBUTE] = ('octetstring', b'\x01')
    with pytest.raises(SystemExit, match='element 2 may have an attribute 86'):
        run(simulated)
    assert simulated.nonce == 0     # no SET was even prepared


def test_another_maker_gets_its_toll_keys_and_no_uset(run):
    simulated = obe(M)
    simulated.manufacturer_id, simulated.equipment_class = 0x0007, 0x5113      # Yunex
    printed = run(simulated)
    assert 'EID 1, EFC-CM 000000000000' in printed
    assert 'none: only Kapsch OBEs have them, and this one is of manufacturer 0007h' in printed
    assert simulated.nonce == 0


def test_an_obe_that_leaves_is_said_in_words(run):
    simulated = obe(C, M, M)
    simulated.answers_left = 7
    with pytest.raises(SystemExit, match='Nothing was written'):
        run(simulated)


def test_two_equal_keys_are_a_mistake(run, monkeypatch):
    monkeypatch.setitem(KEYS, KeyName.CUSTOMER, M)
    with pytest.raises(SystemExit, match='cannot be told apart'):
        run(obe(M, M, M))


def test_the_model_comes_from_the_obe_or_from_the_command(run):
    assert 'model MODEL_OF_0003' in run(obe(M, M, M))
    assert 'model NAMED\n' in run(obe(M, M, M), '--model', 'NAMED')


def test_without_the_key_service_no_key_is_tried(run, monkeypatch):
    def no_service(*args):
        raise KapschHttpWsError('the USET key service does not answer')
    monkeypatch.setattr(obe_diagnosis, 'derive_key', no_service)
    simulated = obe(M, M, M)
    with pytest.raises(SystemExit, match='stopped: the USET key service'):
        run(simulated)
    assert simulated.nonce == 0


def test_the_via_t2_element_is_asked_only_by_name(run, monkeypatch):
    monkeypatch.setattr(obe_diagnosis, 'VIA_T2_EID', 1)
    printed = run(obe(OTHER, C, C))
    assert 'element 1 left out' in printed and 'element 1:' not in printed
    assert 'element 3: customer' in printed and 'every element has the customer key' in printed
    assert 'element 1: neither' in run(obe(OTHER, C, C), '--elements', '1')
