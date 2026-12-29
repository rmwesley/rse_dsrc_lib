"""The command line of tools/personalise_obe.py, on a simulated OBE with made-up keys."""
import json

import pytest
from kapsch_obe import CUSTOMER_KEY, MANUFACTURER_KEY, App, KapschObe

from rse_dsrc_lib.dsrc_l7 import dsrc_l7_rse, kapsch_perso
from rse_dsrc_lib.dsrc_l7.kapsch_perso import KeyName
from rse_dsrc_lib.tools import personalise_obe

KEYS = {KeyName.MANUFACTURER: MANUFACTURER_KEY, KeyName.CUSTOMER: CUSTOMER_KEY}


@pytest.fixture
def simulated(tmp_path, monkeypatch):
    obe = KapschObe()
    monkeypatch.setattr(personalise_obe, 'build_and_init_rse_app', lambda beacon: App(obe))
    monkeypatch.setattr(personalise_obe, 'KapschPerso', lambda app: kapsch_perso.KapschPerso(app, tmp_path))
    monkeypatch.setattr(personalise_obe, 'derive_key', lambda obe, model, name: KEYS[name])
    monkeypatch.setattr(personalise_obe, 'uset_key_elements', lambda model: [1, 2, 3])
    monkeypatch.setattr(dsrc_l7_rse.disk_transaction_persistence, 'add_t_apdu_data_to_transaction_data',
                        lambda *args: None)
    return obe


def command(monkeypatch, *words):
    monkeypatch.setattr('sys.argv', ['personalise_obe', 'TGBV', *map(str, words)])
    personalise_obe.main()


def test_an_obe_goes_to_a_customer_and_comes_back(simulated, tmp_path, monkeypatch, capsys):
    data = tmp_path / 'data.json'
    data.write_text(json.dumps({'2': {'32': '020206BB'}}))
    command(monkeypatch, 'change-key', '--model', 'M', '--to', 'customer', '--data', data)
    assert set(simulated.keys().values()) == {CUSTOMER_KEY} and simulated.memory[2][32] == ('octetstring', b'\x06\xbb')
    command(monkeypatch, 'change-key', '--model', 'M', '--to', 'manufacturer')
    assert set(simulated.keys().values()) == {MANUFACTURER_KEY}
    printed = capsys.readouterr().out
    assert 'OBE 40108000, class 7404h' in printed and MANUFACTURER_KEY.hex() not in printed.lower()


def test_an_obe_that_leaves_is_said_in_words(simulated, monkeypatch):
    simulated.answers_left = 6
    with pytest.raises(SystemExit, match='run the same command again'):
        command(monkeypatch, 'change-key', '--model', 'M', '--to', 'customer')


@pytest.mark.parametrize('error', [personalise_obe.InvalidObuModel('no Stock USET key is known for the model M'),
                                   personalise_obe.KapschHttpWsError('no key now: waiting for the card')])
def test_without_a_key_nothing_is_written(simulated, monkeypatch, error):
    def no_key(*args):
        raise error
    monkeypatch.setattr(personalise_obe, 'derive_key', no_key)
    before = simulated.keys()
    with pytest.raises(SystemExit, match=f'stopped: {error}'):
        command(monkeypatch, 'change-key', '--model', 'M', '--to', 'customer')
    assert simulated.keys() == before


def test_only_the_two_keys_exist(simulated, monkeypatch, capsys):
    with pytest.raises(SystemExit):
        command(monkeypatch, 'change-key', '--model', 'M', '--to', 'transport')
    assert 'transport: customer or manufacturer' in capsys.readouterr().err
