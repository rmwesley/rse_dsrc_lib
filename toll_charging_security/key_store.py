"""Where a transaction gets its master keys from.

The beacon app receives a KeyStore instead of importing the keys, so another source (a test store, a SAM) can
replace it. Nothing is read when this module is imported.
"""
from typing import Protocol


class TollDomainMasterKeysNotFoundException(Exception):
    pass


class ObuMasterKeysNotFoundException(Exception):
    pass


class KeyStore(Protocol):
    """`td_key` is TollDomainProfile.key. `obu_contract_ref` is EFC-CM + ManufacturerId + EquipmentClass in hex."""

    def knows_contract(self, td_key: str, obu_contract_ref: str) -> bool: ...

    def master_keys(self, td_key: str, obu_contract_ref: str) -> dict[str, dict[str, str]]:
        """Master keys by key ref: {'120': {'mk_hex_value': ..., 'kcv_hex': ...}, ...}"""
        ...


class DictKeyStore:
    """KeyStore on a dict: {td_key: {obu_contract_ref: {key_ref: {'mk_hex_value', 'kcv_hex'}}}}"""

    def __init__(self, master_keys_by_td: dict[str, dict[str, dict]]) -> None:
        self._master_keys_by_td = master_keys_by_td

    def knows_contract(self, td_key: str, obu_contract_ref: str) -> bool:
        return obu_contract_ref.upper() in self._contracts(td_key)

    def master_keys(self, td_key: str, obu_contract_ref: str) -> dict[str, dict[str, str]]:
        contracts = self._contracts(td_key)
        # The config refs are in upper case, the VST decoder returns the EFC-CM in lower case
        obu_contract_ref = obu_contract_ref.upper()
        if obu_contract_ref not in contracts:
            raise ObuMasterKeysNotFoundException(f'MasterKeys not found for OBU with contract {obu_contract_ref} on TD {td_key}!!!')
        return contracts[obu_contract_ref]

    def _contracts(self, td_key: str) -> dict[str, dict]:
        if td_key not in self._master_keys_by_td:
            raise TollDomainMasterKeysNotFoundException(f'NO MASTERKEYS FOUND FOR TOLL DOMAIN ({td_key})')
        return self._master_keys_by_td[td_key]


def load_key_store(keyset_names_path: str|None = None, master_keys_path: str|None = None) -> DictKeyStore:
    """Read the two key files now. Without paths, the files set in obu_dsrc_security/globals.py.

    keyset_names_path: which keyset each contract uses, by TD. master_keys_path: the keys of each keyset."""
    from obu_dsrc_security import globals as default_paths
    from obu_dsrc_security.dsrc_security import dsrc_mk_by_device_and_td_loader
    return DictKeyStore(dsrc_mk_by_device_and_td_loader.load_master_keys_by_toll_domain(
        keyset_names_path or default_paths.OBU_MK_CONF_PATH,
        master_keys_path or default_paths.DSRC_MKSETS_CONF_PATH))
