"""Finding the TGBV's port (docs/tgbv_port_discovery.md), on fake serial ports: no beacon needed."""
from types import SimpleNamespace

import pytest
import serial

from rse_dsrc_lib.bac_l2.bac_l2_host2beacon import ACK, DLE, ENQ, EOT, STX, wrap_message
from rse_dsrc_lib.bac_l7 import tgbv_discovery
from rse_dsrc_lib.bac_l7.tgbv_bac_l7 import TgbvBacL7
from rse_dsrc_lib.bac_l7.tgbv_discovery import BeaconProbe, Candidate, TgbvDiscoveryError, beacon_port

CONFIG = {'beacon_host_serial_config': {'port': 'auto', 'baudrate': 115200, 'parity': 'E', 'stopbits': 2},
          'SOURCE_MAX_RESPONSE_MAX_UNIT_INTERVALS': 1000, 'DEST_MAX_REQUEST_MAX_UNIT_INTERVALS': 1000}
STATE_REPLY = bytes.fromhex('01000100')         # a real TGBV's: no error, Transparent, no transaction


class SilentLine:
    """An open port with nothing behind it, or something that does not answer."""
    baudrate = 115200

    def __init__(self, waiting=b''):
        self.timeout = None
        self.waiting = bytearray(waiting)       # what the PC has yet to read
        self.written = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def write(self, data):
        self.written.append(bytes(data))

    def read(self, size=1):
        chunk = bytes(self.waiting[:size])
        del self.waiting[:size]
        return chunk


class BeaconLine(SilentLine):
    """A beacon's side of BAC L2: gives its turn, takes a request, then sends each of its replies in turn."""

    def __init__(self, replies=(STATE_REPLY,), waiting=b''):
        super().__init__(waiting)
        self.frames = [wrap_message(reply) for reply in replies]
        self.sending = False

    def write(self, data):
        super().write(data)
        if data == ENQ or data[:2] == DLE + STX:
            self.waiting += ACK
        elif data == EOT and self.frames:
            self.waiting += ENQ
        elif data == ACK:                       # first our "go on", then our "well received"
            self.waiting += EOT if self.sending else self.frames.pop(0)
            self.sending = not self.sending


@pytest.fixture
def ports(monkeypatch):
    """The ports of this PC: port name -> its open line, or the error Windows gives."""
    ports = {}

    def comports():
        return [SimpleNamespace(device=name, description=f'Prolific ({name})', vid=0x067B) for name in ports]

    def open_port(port, **line_settings):
        assert line_settings == {'baudrate': 115200, 'parity': 'E', 'stopbits': 2}
        if isinstance(ports[port], Exception):
            raise ports[port]
        return ports[port]
    monkeypatch.setattr(tgbv_discovery.list_ports, 'comports', comports)
    monkeypatch.setattr(tgbv_discovery.serial, 'Serial', open_port)
    return ports


def test_the_port_where_a_beacon_answers_is_found(ports):
    ports.update(COM4=SilentLine(), COM7=BeaconLine(), COM9=serial.SerialException('PermissionError(13)'))
    assert tgbv_discovery.discover_serial_config(CONFIG) == {'port': 'COM7', 'baudrate': 115200, 'parity': 'E',
                                                            'stopbits': 2}


def test_the_beacon_is_only_asked_for_its_state(ports):
    ports['COM7'] = BeaconLine()
    tgbv_discovery.discover_serial_config(CONFIG)
    assert ports['COM7'].written == [ENQ, wrap_message(b'\x01'), EOT, ACK, ACK]


def test_a_beacon_with_an_old_message_waiting_is_found():
    """Its first frame is a late VST (03h): the state comes at the next attempt."""
    late_vst = bytes.fromhex('0300')
    assert BeaconProbe(CONFIG, BeaconLine([late_vst, STATE_REPLY], waiting=b'\x33\x44')).beacon_answers()


def test_a_device_that_is_no_beacon_is_left_alone_soon():
    line = SilentLine()
    assert not BeaconProbe(CONFIG, line).beacon_answers()
    assert set(line.written) == {ENQ} and len(line.written) <= 100


def test_an_echo_is_not_a_beacon():
    class Echo(SilentLine):
        def write(self, data):
            super().write(data)
            self.waiting += data
    assert not BeaconProbe(CONFIG, Echo()).beacon_answers()


def test_only_usb_ports_are_opened(monkeypatch):
    ports = [SimpleNamespace(device='COM10', vid=None), SimpleNamespace(device='COM1', vid=0x067B)]
    monkeypatch.setattr(tgbv_discovery.list_ports, 'comports', lambda: ports)
    assert [port.device for port in tgbv_discovery.usb_serial_adapters()] == ['COM1']


def test_no_adapter_says_to_plug_it_in():
    with pytest.raises(TgbvDiscoveryError, match='no USB serial adapter on this PC. Plug in'):
        beacon_port([])


def test_no_answer_says_what_was_checked(ports):
    ports.update(COM1=SilentLine(), COM2=serial.SerialException("could not open port: PermissionError(13, '', 5)"))
    with pytest.raises(TgbvDiscoveryError) as error:
        tgbv_discovery.discover_serial_config(CONFIG)
    assert str(error.value) == ("TGBV not found. Prolific (COM1): no answer, check the beacon's power and its RS232 "
                                'cable; Prolific (COM2): in use by another program, close it first (the beacon '
                                'service?).')


def test_two_beacons_are_not_guessed():
    with pytest.raises(TgbvDiscoveryError, match='2 beacons answer, on COM1 and COM2. Choose one'):
        beacon_port([Candidate(port, '', True, '') for port in ('COM1', 'COM2')])


def test_the_driver_keeps_a_named_port_and_asks_nobody(monkeypatch):
    monkeypatch.setattr(tgbv_discovery, 'discover_serial_config', lambda config: pytest.fail('no discovery'))
    driver = TgbvBacL7.__new__(TgbvBacL7)
    driver.bac_l2_config = {'beacon_host_serial_config': {'port': 'COM1', 'baudrate': 115200}}
    assert driver._serial_config() == {'port': 'COM1', 'baudrate': 115200}


def test_the_driver_opens_the_discovered_port(ports):
    ports['COM7'] = BeaconLine()
    driver = TgbvBacL7.__new__(TgbvBacL7)
    driver.bac_l2_config = CONFIG
    assert driver._serial_config()['port'] == 'COM7'
