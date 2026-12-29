"""Which known master keyset made this signature? Pure: no beacon, no file, and it returns names, never a key.

An OBE signs its attributes with an authentication key derived from a master key (GET_STAMPED). One signature is enough
to try every master key we know, without asking the OBE again. See docs/obe_authentication.md.
"""
from typing import NamedTuple

from obu_dsrc_security.efc_security.efc_key_derivation import compute_auk

from .tc_dsrc_auth import compute_authenticator_with_auk_value

AUK_REFS = tuple(str(ref) for ref in range(111, 119))
NORMS = ('EN15509', 'TIS_decimal')


class Stamp(NamedTuple):
    """What an OBE signed, and its signature."""
    efc_cm: str             # hex
    pan: bytes              # the derivation uses it. Never print it
    signed: bytes           # the attribute list in UPER
    rnd_rse: int
    authenticator: bytes


class Match(NamedTuple):
    keyset: str
    key_ref: str            # where the keyset holds this key: not always the ref the OBE was asked for
    norm: str


def matching_keys(stamp: Stamp, keysets: dict[str, dict]) -> list[Match]:
    """Every known key that gives this signature. Several keysets can hold the same key."""
    return [Match(name, ref, norm)
            for name, keys in keysets.items() for ref in AUK_REFS if ref in keys for norm in NORMS
            if _authenticator(stamp, bytes.fromhex(keys[ref]['mk_hex_value']), norm) == stamp.authenticator]


def _authenticator(stamp: Stamp, master_key: bytes, norm: str) -> bytes | None:
    try:
        key = compute_auk(stamp.pan, stamp.efc_cm, master_key, norm)
    except (ValueError, AttributeError):    # TIS reads the PAN and the country as decimal: not possible for all
        return None
    return compute_authenticator_with_auk_value(stamp.signed, stamp.rnd_rse, key)
