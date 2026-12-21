"""RseDsrcL7App.reconnect(): a beacon that was unplugged or lost its power is opened again. No beacon needed."""
import asyncio

import pytest

from rse_dsrc_lib.dsrc_l7 import dsrc_l7_rse
from rse_dsrc_lib.dsrc_l7.dsrc_l7_rse import RseDsrcL7App


class FakeDriver:
    """One open serial port, as Windows gives it: an unplugged one fails for good."""

    def __init__(self, calls, dead=False):
        self.calls = calls
        self.dead = dead

    def close(self):
        self.calls.append("close")
        if self.dead:
            raise OSError("The device does not recognize the command")

    async def set_mode(self, mode_code):
        self.calls.append(f"mode {mode_code}")


@pytest.fixture
def calls():
    return []


@pytest.fixture
def app(calls):
    app = RseDsrcL7App.__new__(RseDsrcL7App)       # no port opened, no settings or keys read
    app.beacon_name = "TGBV"
    app.bac_l7_driver = FakeDriver(calls, dead=True)
    return app


def test_reconnect_opens_a_new_port_and_sets_the_beacon_transparent(app, calls, monkeypatch):
    old = app.bac_l7_driver

    def driver(beacon_name):
        asyncio.run(asyncio.sleep(0))      # as the OPS1955 driver does: fails in a thread with a running loop
        calls.append(f"open {beacon_name}")
        return FakeDriver(calls)
    monkeypatch.setattr(dsrc_l7_rse, "get_rse_driver", driver)
    asyncio.run(app.reconnect())
    assert calls == ["close", "open TGBV", "mode 1"] and app.bac_l7_driver is not old


def test_reconnect_raises_while_the_beacon_is_away_and_works_once_it_is_back(app, calls, monkeypatch):
    def no_port(beacon_name):
        raise OSError("could not open port 'COM1'")
    monkeypatch.setattr(dsrc_l7_rse, "get_rse_driver", no_port)
    for _ in range(2):
        with pytest.raises(OSError, match="could not open port"):
            asyncio.run(app.reconnect())
    monkeypatch.setattr(dsrc_l7_rse, "get_rse_driver", lambda name: FakeDriver(calls))
    asyncio.run(app.reconnect())
    assert calls == ["close", "mode 1"]        # the dead port is closed once
