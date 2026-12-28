import logging

from obu_dsrc_security.dsrc_security.keyset_mapping import Contract, contract

from . import tc_manage_toll_domains
from .key_store import KeyStore

class NoValidObeEfcmFoundInVst(Exception):
    pass

dsrc_contracts_logger = logging.getLogger(__name__)

def contracts_in_vst(vst_value: dict) -> dict[int, Contract]:
    """The contract of each element (EID) in the VST that gives its EFC-CM, in the order of the VST."""
    config = vst_value['obeConfiguration']
    ids = f"{config['manufacturerID']:04X}", f"{config['equipmentClass']:04X}"
    # The parameter is OPTIONAL in the VST: without it, no EFC-CM. It starts with the EFC-CM (6 bytes)
    return {application['eid']: contract(*ids, application['parameter'][1][:6].hex())
            for application in vst_value['applications']
            if 'parameter' in application and len(application['parameter'][1]) >= 6}

def get_eid_in_vst_with_valid_contract_in_td(vst_value: dict, td_name: str, keys: KeyStore) -> int:
    """Get EID in VST with a valid EFC-CM for a given Toll Domain."""
    contracts = contracts_in_vst(vst_value)
    obu_contract_ref_list = [ref.efc_cm + ref.manufacturer_id + ref.equipment_class for ref in contracts.values()]
    dsrc_contracts_logger.info(f'OBU contract refs: {obu_contract_ref_list}')
    for eid, obu_contract_ref in zip(contracts, obu_contract_ref_list):
        if keys.knows_contract(td_name, obu_contract_ref):
            return eid
    dsrc_contracts_logger.error(f'No valid EFC-CM found in TD ({td_name}) for OBU Eq Refs: {obu_contract_ref_list}')
    raise NoValidObeEfcmFoundInVst(f'No valid EFC-CM found in TD ({td_name}) for OBU Eq Refs: {obu_contract_ref_list}')

def get_eid_in_vst_with_valid_contract_in_current_td(vst_value: dict, keys: KeyStore) -> int:
    """Get EID in VST with a valid EFC-CM for the current Toll Domain."""
    # Remember to set the current_toll_domain_name global variable in the tc_td_security_operations module!!!
    current_td = tc_manage_toll_domains.get_current_toll_domain()
    return get_eid_in_vst_with_valid_contract_in_td(vst_value, current_td, keys)
