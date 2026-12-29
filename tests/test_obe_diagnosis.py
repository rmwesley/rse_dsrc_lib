"""The verdict on each element, and whether this PC can run the USET part. The runs are in test_find_obe_keysets.py and
test_diagnose_obe.py."""
import pytest
from obu_dsrc_security import secret_files
from obu_dsrc_security.dsrc_security import kapsch_http_uset_key_obtention
from obu_dsrc_security.dsrc_security.keyset_mapping import Contract
from obu_dsrc_security.dsrc_security.perso_security_operations import InvalidObuModel

from rse_dsrc_lib.dsrc_l7 import obe_diagnosis
from rse_dsrc_lib.dsrc_l7.keyset_reading import Answer, Element
from rse_dsrc_lib.dsrc_l7.kapsch_perso import Obe
from rse_dsrc_lib.dsrc_l7.obe_diagnosis import model_of, toll_verdict
from rse_dsrc_lib.toll_charging_security.keyset_search import Match

CONTRACT = Contract('0007', '5113', 'B28031000A8D')
SIGNED_A = Element(CONTRACT, Answer.SIGNED, matches=[Match('a', '111', 'EN15509'), Match('b', '114', 'EN15509')])
UNKNOWN = Element(CONTRACT, Answer.SIGNED)


@pytest.mark.parametrize('eid, element, configured, verdict', [
    (4, SIGNED_A, {'TIS': 'a', 'TIS_VL': 'a'}, 'as_configured'),
    (4, SIGNED_A, {'TIS': 'a', 'DE': 'c'}, 'differs'),
    (4, SIGNED_A, {'TIS': 'b'}, 'differs'),         # b has this key under 114, and every RSE asks for 111
    (4, SIGNED_A, {}, 'not_configured'),
    (4, UNKNOWN, {'TIS': 'a'}, 'unknown_key'),
    (1, UNKNOWN, {'VIA-T2': 'a'}, 'other_issuer'),
    (4, Element(CONTRACT, Answer.REFUSED, 'a', 1), {'TIS': 'a'}, 'refused'),
    (4, Element(CONTRACT, Answer.REFUSED, None, 1), {}, 'no_keyset'),
    (4, Element(CONTRACT, Answer.REFUSED, None, 2), {}, 'refused'),
    (4, Element(CONTRACT, Answer.NOT_ASKED), {'TIS': 'a'}, 'not_asked'),
])
def test_the_verdict_on_an_element(eid, element, configured, verdict):
    assert toll_verdict(eid, element, configured).value == verdict


def test_the_uset_part_needs_the_key_service_and_the_names_of_the_keys(monkeypatch, tmp_path):
    def missing():
        raise secret_files.SecretFileMissing(tmp_path / 'names.json')
    monkeypatch.setattr(kapsch_http_uset_key_obtention, 'service_runs', lambda: True)
    monkeypatch.setattr(secret_files, 'kapsch_uset_mksets_by_obu_model', lambda: {'a model': {}})
    assert obe_diagnosis.uset_keys_are_here()
    monkeypatch.setattr(secret_files, 'kapsch_uset_mksets_by_obu_model', missing)
    assert not obe_diagnosis.uset_keys_are_here()
    monkeypatch.setattr(secret_files, 'kapsch_uset_mksets_by_obu_model', lambda: {'a model': {}})
    monkeypatch.setattr(kapsch_http_uset_key_obtention, 'service_runs', lambda: False)
    assert not obe_diagnosis.uset_keys_are_here()


@pytest.fixture
def two_models_of_one_class(monkeypatch):
    def model(*eids):
        return {'supported_obu_eq_refs': ['00037404'],
                'dsrc_mem_key_locations': {str(eid): {'uset_key': {}} for eid in eids}}
    monkeypatch.setattr(secret_files, 'kapsch_uset_mksets_by_obu_model', lambda: {'PL': model(1, 2, 3), 'VL': model(16)})


@pytest.mark.parametrize('eids, model', [({1, 2}, 'PL'), ({3}, 'PL'), ({1, 16}, 'VL')])
def test_the_elements_it_announces_tell_a_pl_from_a_vl(two_models_of_one_class, eids, model):
    assert model_of(Obe('40108000', 3, 0x7404, 7, frozenset(eids))) == model


@pytest.mark.parametrize('eids', [{1}, {2, 16}, set()])
def test_a_model_that_cannot_be_told_is_not_guessed(two_models_of_one_class, eids):
    with pytest.raises(InvalidObuModel, match='several models'):
        model_of(Obe('40108000', 3, 0x7404, 7, frozenset(eids)))
