"""SET requests and GET_NONCE, and what a request with a key leaves behind: nothing."""
import asyncio
from types import SimpleNamespace

import pytest
from kapsch_obe import MANUFACTURER_KEY, App, KapschObe

from rse_dsrc_lib.bac_l2.bac_l2_host2beacon import ACK, BacHost, BacMsgTransfer, load_bac_l2_settings
from rse_dsrc_lib.dsrc_l7 import dsrc_l7_rse

SECRET = bytes(range(0xA0, 0xB0))


@pytest.fixture
def saved(monkeypatch):
    """The requests that would go into the transaction file."""
    requests = []
    monkeypatch.setattr(dsrc_l7_rse.disk_transaction_persistence, 'add_t_apdu_data_to_transaction_data',
                        lambda uuid, name, request, response, valid: requests.append(request))
    return requests


def test_a_set_request_is_encoded_as_in_the_device_description(saved):
    app = App(KapschObe())
    status = asyncio.run(app.send_set_request(2, bytes.fromhex('01020304'), {32: ('octetstring', b'\x05\x06')}))
    assert app.bac_l7_driver.sent == [('SET_REQ', '91' '4902' '0401020304' '01' '20' '020205' '06')]
    assert status == 1                      # wrong access credentials


def test_each_nonce_is_new(saved):
    app = App(KapschObe())
    first, second = (asyncio.run(app.get_nonce(1)) for _ in range(2))
    assert len(first) == len(second) == 4 and first != second


def test_a_secret_request_leaves_no_trace(saved, caplog):
    app = App(KapschObe())
    with caplog.at_level('DEBUG', logger=''), caplog.at_level('DEBUG', logger='T_APDU_logger'):
        asyncio.run(app.send_set_request(2, bytes(4), {124: ('octetstring', SECRET)}, secret=True))
        asyncio.run(app.send_set_request(2, bytes(4), {32: ('octetstring', SECRET)}))
    hidden, shown = saved
    assert hidden['set-request']['attrList'] == [{'attributeId': 124, 'attributeValue': 'secret'}]
    assert SECRET.hex() in str(shown).lower()       # only the request marked secret is hidden
    assert app.bac_l7_driver.sent[0] == ('SET_REQ', None) and app.bac_l7_driver.sent[1][1] is not None
    assert app.bac_l7_driver.hide_sent is False


@pytest.mark.parametrize('secret', [False, True])
def test_the_bac_l2_log_hides_a_secret_message(caplog, secret):
    """Through the real sender, on a serial port that acknowledges all."""
    port = SimpleNamespace(written=b'', read=lambda *args: ACK, timeout=None, baudrate=115200)
    port.write = lambda data: setattr(port, 'written', port.written + data)
    host = BacHost.__new__(BacHost)
    host.sender = BacMsgTransfer(load_bac_l2_settings('TGBV'), serial_instance=port)
    host.hide_sent = secret
    with caplog.at_level('DEBUG', logger=''):
        host._transfer_message(SECRET)
    assert SECRET in port.written
    assert (SECRET.hex() in caplog.text.lower()) is not secret
