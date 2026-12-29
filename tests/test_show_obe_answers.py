"""tools/show_obe_answers.py, on a simulated OBE."""
import asyncio

from kapsch_obe import App, KapschObe

from rse_dsrc_lib.tools.show_obe_answers import ask_in_turn, described


def test_an_obe_that_leaves_misses_every_question(capsys):
    obe = KapschObe()
    obe.answers_left = 0
    asyncio.run(ask_in_turn(App(obe), [[1, 29], [20]], tries=2))
    assert capsys.readouterr().out.splitlines() == ['AID 1, 29  -> no answer', 'AID 20     -> no answer'] * 2


def test_an_answer_names_the_obe_and_its_elements():
    vst = {'obeConfiguration': {'manufacturerID': 7, 'equipmentClass': 0x5113},
           'applications': [{'aid': 1, 'eid': 4, 'parameter': ('octetstring', b'\xb2\x80')}, {'aid': 20, 'eid': 2}]}
    assert described(vst) == '0007 5113: AID 1 EID 4 B280; AID 20 EID 2'
