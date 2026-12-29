"""What we did to each OBE, over all runs and all tools: above all its refusals in a row, since three block it.

Every tool that signs a command goes through this count, so two refusals in one tool and one in another cannot add up.
"""
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from obu_dsrc_security.dsrc_security.key_check_values import kvc

from ..globals import PERSO_DIR
from .dsrc_l7_rse import RseDsrcL7App

OBU_ID_ATTRIBUTE = 24
ACCESS_DENIED = 1           # Return Status
ARGUMENT_ERROR = 2          # among others: no such attribute or key, or credentials for an element without protection
MAX_REFUSALS = 2            # the OBE blocks after three in a row
UNKNOWN_OBE = 'unknown'     # the OBEs that give no OBU id share one journal: too careful, never too bold


@dataclass
class Journal:
    """For a person and for the refusals. The OBE stays the truth. Never holds a key."""
    path: Path
    refusals: int = 0                                   # in a row, over all runs
    elements: dict = field(default_factory=dict)        # EID -> {"key": its name, "kvc", "state": "writing" or "done"}
    updated_at: str = ''

    @classmethod
    def of(cls, obu_id: str | None, folder: Path = PERSO_DIR, after_wait=False) -> 'Journal':
        """after_wait: a person says the OBE has rested, so its row of refusals is over."""
        path = folder / f'{obu_id or UNKNOWN_OBE}.json'
        journal = cls(path, **json.loads(path.read_text(encoding='utf-8'))) if path.exists() else cls(path)
        if after_wait:
            journal.refusals = 0
            journal.save()
        return journal

    @property
    def must_rest(self) -> bool:
        """One more refusal could block the OBE."""
        return self.refusals >= MAX_REFUSALS

    def record(self, refused: bool) -> None:
        """The answer to a command with access credentials: refused, or accepted, which ends the row."""
        if refused or self.refusals:
            self.refusals = self.refusals + 1 if refused else 0
            self.save()

    def note(self, eid: int, name: Enum, key: bytes, state: str) -> None:
        self.elements[str(eid)] = {'key': name.name, 'kvc': kvc(key), 'state': state}
        self.save()

    def save(self) -> None:
        self.updated_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
        content = {name: value for name, value in asdict(self).items() if name != 'path'}
        new = self.path.with_suffix('.new')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new.write_text(json.dumps(content, indent=2), encoding='utf-8')
        new.replace(self.path)


async def read_obu_id(app: RseDsrcL7App, vst: dict) -> str | None:
    """The equOBUId in hex, from the first element that gives it. In an open transaction."""
    for eid in (application['eid'] for application in vst['applications'] if application.get('eid')):
        await app.send_get_request(eid, attrIdList=[OBU_ID_ATTRIBUTE])
        for attribute in app.answer_to('get-response').get('attributelist', []):
            if attribute['attributeId'] == OBU_ID_ATTRIBUTE:
                return attribute['attributeValue'][1].hex().upper()
    return None
