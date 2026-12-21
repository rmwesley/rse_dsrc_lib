"""The commands a person can send to a beacon, described as data, so an app can list them without knowing the model.

Each driver class lists its own in `COMMANDS` and runs them with `run_command(kind)`. An app never tests the model's
name: it asks the driver. A new command goes in the class of the beacons that have it:
- `PertelBacL7`: the PERTEL set every beacon shares;
- `TgbvBacL7`, `Ops1955BacL7`: what only that beacon has, or does its own way.
It needs a method that sends it and returns a reply with `return_code` and a one-line `str()`, and an entry here.
"""
from dataclasses import dataclass

from . import beacon_status


@dataclass(frozen=True)
class BeaconCommand:
    kind: str                       # its name for an app, e.g. "read_config"
    title: str
    opcode: str                     # as the beacon's manual writes it, e.g. "16h"
    effect: str                     # what it does and what it interrupts, for the person who sends it
    method: str                     # the driver's method
    needs_stopped: bool = False     # the beacon refuses it in Transparent mode
    danger: bool = False            # it changes or restarts the beacon

    def describe(self) -> dict:
        """What an app shows, as JSON."""
        return {"kind": self.kind, "title": self.title, "opcode": self.opcode, "effect": self.effect,
                "danger": self.danger}


class BeaconCommandRefused(Exception):
    """The beacon answered with another return code than 00h."""

    def __init__(self, command: str, return_code: int):
        super().__init__(f'{command} refused: {return_code:02X}h, {beacon_status.return_text(return_code)}')
        self.return_code = return_code
