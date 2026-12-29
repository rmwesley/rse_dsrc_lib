import sys

from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
import json
import logging
import asyncio
import typing
from typing_extensions import Any

from pycrate_asn1rt.asnobj_construct import CHOICE
import uuid_extensions

from axxes_asn_compiles.ASN.compiled_DSRC_instances import AXXESv1_2
from custom_its_decoders import custom_its_per_decoders

from ..globals import LOG_DIR, RSE_HOST_UUID_PATH, SETTINGS_DIR
from ..bac_l7 import ops1955_bac_l7, pertel_bac_l7, tgbv_bac_l7
from ..bac_l7.beacon_commands import BeaconCommand
from ..toll_charging_security import tc_dsrc_auth, tc_dsrc_contracts, tc_manage_toll_domains
from ..toll_charging_security.key_store import KeyStore, load_key_store
from ..toll_charging_security.td_profiles import TollDomainProfile
from ..dsrc_transactions import disk_transaction_persistence
from .dsrc_l7_uper_serialization import build_serializer

# from ASN.compiled_DSRC_instances import EFCv5
EFCv5 = AXXESv1_2
# from ASN.compiled_DSRC_instances import CCCv1
# from ASN.compiled_DSRC_instances import LACv2_1 as efc_asn_compilation

efc_asn_compilation = AXXESv1_2

rse_dsrc_l7_logger = logging.getLogger(__name__)
rse_dsrc_l7_logger.setLevel(logging.DEBUG)
rse_dsrc_l7_logger.propagate = True

# File logger, so prevent propagation!!
t_apdu_uper_logger = logging.getLogger('T_APDU_logger')
t_apdu_uper_logger.setLevel(logging.INFO)
t_apdu_uper_logger.propagate = False

startup_date = datetime.now()
logs_date_prefix = startup_date.strftime('%y%m%d')

# SETTING UP LOGGER FILE HANDLER
rse_l7_logs_path = LOG_DIR / f'beacon_logs/{logs_date_prefix}_rse_dsrc_l7.log'
rse_l7_logs_path.parent.mkdir(parents=True, exist_ok=True)
file_handler = logging.FileHandler(rse_l7_logs_path)
file_formatter = logging.Formatter("%(asctime)s - %(levelname)-8s - %(threadName)s - %(message)s")
file_handler.setFormatter(file_formatter)
file_handler.setLevel(logging.DEBUG)
rse_dsrc_l7_logger.addHandler(file_handler)

rse_uper_logs_path = LOG_DIR / f'beacon_logs/{logs_date_prefix}_rse_t_apdu_uper.log'
t_apdu_file_handler = logging.FileHandler(rse_uper_logs_path)
t_apdu_file_handler.setFormatter(file_formatter)
t_apdu_uper_logger.addHandler(t_apdu_file_handler)

# Setting globals
## Garbage unsafe temporary globals
keep_looping = False

BCM_CONF_FILENAME = "bcm_config.json"

CCC_AID = 20
# Kapsch System Element: data of the OBE itself (serial number, battery...), so no contract and no VST parameter
SYSTEM_ELEMENT_AID = 0
SYSTEM_ELEMENT_EID = 0
# TODO: fake. Compute it from the RndOBE (GET_NONCE) and the Kapsch access key of the OBE model (803952C, 5.2.1)
SYSTEM_ELEMENT_FAKE_AC_CR = bytes.fromhex('DEADBEEF')

## SKIP DSRC AUTH
SKIP_CONTRACT_DSRC_AUTH = False

def log_attribute_list_val_in_hex_uper_format(attribute_list, attr_container:CHOICE):
    for attribute_pair in attribute_list:
        attr_id = attribute_pair['attributeId']
        attr_val = attribute_pair['attributeValue']
        attr_container.set_val(attr_val)
        attr_uper:bytes = attr_container.to_uper()

        # Decoded attribute value from T-APDU!
        t_apdu_uper_logger.debug(f'attributeId ({attr_id}) val: 0x{attr_uper.hex().upper()}')

def pdu_to_frag_header(pdu:int|None):
    if type(pdu) is not int:
        raise ValueError("PDU must be an integer")
    if pdu > 0xF:
        raise ValueError("PDU must be at most 4 bits!!")
    if pdu == 0 or pdu == 1:
        raise ValueError("PDU cannot be 0 or 1!!")
    # PDU is at most 4 bits
    pdu &= 0xF
    # The fragmentation header is 0b1xxxx001, where xxxx is the PDU
    # 0b10000001 = 0x81
    frag_header = bytes([0x81 | (pdu << 3)]) # 0x91, since pdu=0x2
    return frag_header

CCC_NAMES = {'getResponse': 'get-response', 'actionResponse': 'action-response'}     # the CCC ASN.1 has its own
PAYMENT_MEANS = 32  # attribute, holds the PAN
GET_STAMPED = 0     # ActionType
GET_NONCE = 6       # ActionType (EN 15509, TRP-4010 table 5.7)

RSE_DRIVERS = {'TGBV': tgbv_bac_l7.TgbvBacL7, 'OPS1955': ops1955_bac_l7.Ops1955BacL7}

def beacon_commands(beacon_name: str) -> tuple[BeaconCommand, ...]:
    """The commands this beacon model has. Needs no beacon: the driver class knows them."""
    return RSE_DRIVERS[beacon_name].COMMANDS

def get_rse_driver(beacon_name):
    """Get the beacon driver for beacon_name"""
    if beacon_name == 'TGBV':
        bac_l7_driver = tgbv_bac_l7.TgbvBacL7()
        return bac_l7_driver

    if beacon_name == 'OPS1955':
        bac_l7_driver = ops1955_bac_l7.Ops1955BacL7()
        asyncio.run(bac_l7_driver.kapsch_set_config_from_settings())

        return bac_l7_driver
    raise ValueError(f"Unknown beacon_name {beacon_name}: RSE driver not found!")

RSE_DRIVERS_DIR = SETTINGS_DIR / "rse_drivers"
def load_config(beacon_name) -> dict[str, typing.Any]:
    with ( RSE_DRIVERS_DIR / f"{beacon_name}.json" ).open('r') as bcm_cfg_file:
        bcm_config = json.load(bcm_cfg_file)
    return bcm_config

def pertel_beacon_state_description(beacon_state:bytes):
    return {
            'state': beacon_state[0],
            'mode': beacon_state[1],
            'trxInProgress': beacon_state[2]
            }

def compute_rnd_rse_from_session_time():
    rse_dsrc_l7_logger.debug(f"Updating DateAndTime/SessionTime value (to be used as RndRSE value)...")

    efc_asn_compilation.EfcDataDictionary.DateAndTime.set_val({
        'timeDate':{
            'year': datetime.utcnow().year,
            'month': datetime.utcnow().month,
            'day': datetime.utcnow().day,
        },
        'timeCompact':{
            'hours': datetime.utcnow().hour,
            'mins': datetime.utcnow().minute,
            'doubleSecs': datetime.utcnow().second // 2
        }
    })

    rse_dsrc_l7_logger.debug(f"RndRSE or SessionTime value (of type DateAndTime) in ASN:\n{efc_asn_compilation.EfcDataDictionary.DateAndTime.to_asn1()}")
    rnd_rse_bytes_val:bytes = efc_asn_compilation.EfcDataDictionary.DateAndTime.to_uper()
    setattr(sys.modules[__name__], "rnd_rse_bytes_value", rnd_rse_bytes_val)

    rse_dsrc_l7_logger.debug(f"RndRSE value (UPER hex): {rnd_rse_bytes_val.hex().upper()}")
    return rnd_rse_bytes_val


def signed_attributes(attribute_list:list) -> bytes:
    """The bytes the OBE signs in a GET_STAMPED.response: its attribute list in UPER."""
    container = efc_asn_compilation.EfcDsrcGeneric.EfcContainer
    container.set_val(('attrList', attribute_list))
    return container.to_uper()[1:]      # without the tag of the container


def verify_obe_auth(last_vst_val, get_st_act_rs_val, rnd_rse_val, keys:KeyStore, auk_ref:int) -> bool|None:
    """True: authentic, False: invalid, None: nothing to check in this response."""
    if 'responseParameter' not in get_st_act_rs_val:
        # Not a GET_STAMPED.response!!
        return None
    if get_st_act_rs_val['responseParameter'][0] != 'gstrs':
        # Not a GET_STAMPED.response!!
        return None

    get_stamped_rs = get_st_act_rs_val['responseParameter'][1]

    # if 'get_stamped_response_value' not in locals():
    #     bcm_logger.error("No GET_STAMPED.response to verify!!")
    eid = get_st_act_rs_val['eid']

    attributeList = get_stamped_rs['attributeList']
    rse_dsrc_l7_logger.debug(f'[OBE AUTH] attributeList value: {attributeList}')

    attribute_list_bytes = signed_attributes(attributeList)

    provided_authenticator = get_stamped_rs['authenticator']
    rse_dsrc_l7_logger.debug(f"[OBE AUTH] Authenticator provided by OBE (UPER hex): {provided_authenticator.hex().upper()}")

    rnd_rse_int = int.from_bytes(rnd_rse_val, 'big')

    pan_bytes = get_stamped_rs['attributeList'][0]['attributeValue'][1]['personalAccountNumber']

    rse_dsrc_l7_logger.debug(f'[OBE AUTH] AttributeList: {attribute_list_bytes}')
    rse_dsrc_l7_logger.debug(f'[OBE AUTH] RndRSE int: {rnd_rse_int}')

    if not SKIP_CONTRACT_DSRC_AUTH:
        obu_contract_ref = custom_its_per_decoders.get_obu_contract_ref_from_vst_value(eid, last_vst_val)
        td_name = tc_manage_toll_domains.get_current_toll_domain()
        norm = tc_manage_toll_domains.get_current_security_norm()
        authenticator = tc_dsrc_auth.compute_authenticator_with_device_contract_ref_and_auk_ref(pan_bytes, obu_contract_ref, attribute_list_bytes, rnd_rse_int, td_name, norm, keys, auk_ref)

        if provided_authenticator == authenticator:
            rse_dsrc_l7_logger.info('[OBE AUTH] OK: OBE is authentic!')
            return True
            # raise Exception('[OBE AUTH] Invalid OBE Auth!!')
        else:
            rse_dsrc_l7_logger.critical('[OBE AUTH] ERROR: Fraudulent OBE with invalid Auth keys!!!')
            return False


def without_attribute_values(set_request_jval:dict) -> dict:
    """A SET request as JSON, with its attribute ids but not their values."""
    ((name, value),) = set_request_jval.items()
    return {name: value | {'attrList': [{'attributeId': attribute['attributeId'], 'attributeValue': 'secret'}
                                        for attribute in value['attrList']]}}


class BeaconManagerException(Exception):...
class UnclosedTransactionException(Exception): ...
class EIDNotFoundException(Exception): ...
class BstTimeout(Exception): ...
class NoBeaconInitialized(Exception): ...

class ObuResponseTimeout(Exception): ...
class CommandRefused(Exception): ...


@dataclass(frozen=True)
class TransactionContext:
    """What a transaction function needs, see RseDsrcL7App.transaction()."""
    rse_app: 'RseDsrcL7App'
    profile: TollDomainProfile
    vst: dict[str, Any]
    eid: int                    # Application of the VST with a contract known in the TD, or the System Element (0)

class RseDsrcL7App():
    def __init__(self,
            pdu:int|None,
            beacon_name:str,
            keys:KeyStore,
        ) -> None:
        """pdu=None sets it to default 0x02"""
        self.frag_header                              = pdu_to_frag_header(pdu)
        self.bcm_config:dict                          = load_config(beacon_name)
        self.beacon_name:str                          = beacon_name
        self.bac_l7_driver:tgbv_bac_l7.TgbvBacL7|ops1955_bac_l7.Ops1955BacL7 = get_rse_driver(beacon_name)
        self.rnd_rse_val                              = compute_rnd_rse_from_session_time()
        # Key ref of the last GET_STAMPED.request: the response does not repeat it
        self.requested_auk_ref:int|None              = None
        self.init_data                                = None
        self.last_rs_t_apdu_val:tuple[str, Any]|None  = None
        self.last_vst_val:dict[str, Any]|None         = None
        self.transaction_data_filename                = None
        self.transaction_uuid                         = None
        # OBE authentication of the current transaction. None: not checked
        self.obe_authentic:bool|None                  = None

        self.keys = keys
        self.efc_serializer = build_serializer('AXXES_EFC')
        self.ccc_serializer = build_serializer('AXXES_CCC')
        # Set for each transaction, from the AIDs of its BST
        self.uper_serializer = self.efc_serializer

        # Initialize the host identifier if it is undefined!
        if not RSE_HOST_UUID_PATH.exists():
            with RSE_HOST_UUID_PATH.open("w") as txt_file:
                uuid_hex:str = uuid_extensions.uuid7(as_type='str')
                txt_file.write(uuid_hex)

    def update_rnd_rse(self):
        self.rnd_rse_val = compute_rnd_rse_from_session_time()

    async def reset_beacon(self):
        rse_dsrc_l7_logger.info('L7: Resetting beacon!!')
        await self.bac_l7_driver.run_command('reset_beacon')

    def close(self):
        """Close the beacon's serial port. Only reconnect() works after that."""
        driver, self.bac_l7_driver = self.bac_l7_driver, None
        if driver is None:
            return
        try:
            driver.close()
        except OSError:     # its adapter was unplugged: there is nothing left to close
            rse_dsrc_l7_logger.warning("L7: serial port not closed", exc_info=True)

    async def reconnect(self):
        """Open the beacon again, after it was unplugged or lost its power, and set it to Transparent.

        A serial port whose adapter was unplugged never works again, even once the adapter is back: this opens a new
        one. Raises while the beacon is not there; the app chooses when to call it again. Call it between two
        transactions: a transaction that was open is lost.
        """
        self.close()
        # In a thread: the OPS1955 driver runs asyncio.run()
        self.bac_l7_driver = await asyncio.to_thread(get_rse_driver, self.beacon_name)
        await self.transparent()

    BeaconModes = typing.Literal['Stopped', 'Transparent', 'Maintenance']
    async def change_trx_mode(self, mode_name:BeaconModes = 'Stopped'):

        if self.bac_l7_driver is None:
            rse_dsrc_l7_logger.error("L7: Beacon not initialized/configured!!")
            return
        rse_dsrc_l7_logger.info(f"Changing beacon mode to '{mode_name}'")

        # Same codes for TGB/TGBV (Ind2A p.36) and OPS1955 CD_MODE (Bed-47000000325-04 p.119)
        operating_modes = {
            'Stopped': 0x00,
            'Transparent': 0x01,
            'Maintenance': 0x03
        }
        await self.bac_l7_driver.set_mode(mode_code=operating_modes[mode_name])

    async def transparent(self):
        await self.change_trx_mode(mode_name='Transparent')
        rse_dsrc_l7_logger.debug("L7: Set RSE mode to transparent!")

    async def shutdown_beacon(self):
        if self.bac_l7_driver is None:
            rse_dsrc_l7_logger.error("L7 shutdown error: Beacon not initialized/configured!!")
            return
        await self.bac_l7_driver.set_mode(0x00)

    def get_last_beacon_state(self):
        if self.bac_l7_driver is None:
            rse_dsrc_l7_logger.error("L7: Beacon not initialized/configured!!")
            return

        return pertel_beacon_state_description(self.bac_l7_driver.beacon_state)

    # Start sending a BST
    async def try_to_start_bst_emission_and_await_vst(self, fragmented_t_apdu_with_bst: bytes):
        # Finally start BST emission!!
        if 'bst_timeout_delay' in self.bcm_config['dsrc_l7_config']:
            bst_timeout_delay = self.bcm_config['dsrc_l7_config']['bst_timeout_delay']
            try:
                vst_awaitable = self.bac_l7_driver._pertel_start_bst_emission_and_await_vst(fragmented_t_apdu_with_bst)
                response = await asyncio.wait_for(vst_awaitable, timeout=bst_timeout_delay)
            except TimeoutError as exc:
                rse_dsrc_l7_logger.warning('BST response timeout!')
                await self.bac_l7_driver._pertel_stop_bst_emission()
                # raise exc
                raise BstTimeout('BST response timeout!')
            except asyncio.CancelledError:
                await self.bac_l7_driver._pertel_stop_bst_emission()
                raise
        else:
            response = await self.bac_l7_driver._pertel_start_bst_emission_and_await_vst(fragmented_t_apdu_with_bst)

        if response[1] == 2:
            rse_dsrc_l7_logger.critical("A Transaction is unclosed!!")
            raise UnclosedTransactionException("A Transaction is unclosed!!")

        return response

    async def start_bst_emission_and_await_vst(self, bst_value: dict):
        bst_uper:bytes = self.uper_serializer.encode_t_apdu("BST", bst_value)
        _, bst_jval = self.uper_serializer.decode_t_apdu_jval(bst_uper)
        bst_choice = self.uper_serializer._t_apdu_choice_ids_conf["BST"]

        t_apdu_uper_logger.debug(f'[TX] BST: 0x{bst_uper.hex().upper()}')

        fragmented_t_apdu_with_bst = self.frag_header + bst_uper
        rse_dsrc_l7_logger.info(f"RSE will now start BST emission and await VST from OBE...")

        try:
            response = await self.try_to_start_bst_emission_and_await_vst(fragmented_t_apdu_with_bst)
        except UnclosedTransactionException:
            rse_dsrc_l7_logger.warning('Closing unclosed leftover transaction...')
            await self.send_close_transaction_echo()
            await asyncio.sleep(0.1)
            # raise SystemExit("Unclosed transaction! Exiting...")

            response = await self.try_to_start_bst_emission_and_await_vst(fragmented_t_apdu_with_bst)

        rse_dsrc_l7_logger.debug("We now get the lastest BeaconID just after starting the BST")

        await self.check_and_update_beacon_state()

        return bst_choice, bst_jval

    async def initialize_transaction(
            self,
            manufacturer_id=0x31,
            individual_id=0x111,
            mand_applications=[1, 20, 29],
            profile=0x00,
            profile_list=[0x00],
            non_mand_applications = [],
            timeout_delay:float=0
        ) -> tuple[dict, dict]:
        """
        The initialization phase comprises 2 steps for the beacon:
        Start of a BST, and
        wait for a VST

        The initialization phase locks the transaction thread when a VST is received!
        When the transaction is closed (no longer in progress) the transaction lock is released.
        """

        # Override beaconId value from config, ignoring function arguments!
        if 'beaconId' in self.bcm_config:
            beacon_id = self.bcm_config['beaconId']

            manufacturer_id = beacon_id['manufacturerid']
            individual_id = beacon_id['individualid']

        await self.check_and_update_beacon_state()

        # Close any previous leftover transaction and log it to its file.
        await self.close_if_open()

        # From here, no leftover transaction is left, we will create new transaction data files.
        self.transaction_data_filename = None
        self.transaction_uuid = None
        self.obe_authentic = None

        # The EFC ASN.1 cannot decode the CCC attributes
        self.uper_serializer = self.ccc_serializer if CCC_AID in mand_applications else self.efc_serializer

        mand_applications = [{'aid': mandatory_aid} for mandatory_aid in mand_applications]
        bst_value = {
            'rsu': {
                'manufacturerid': manufacturer_id,
                'individualid': individual_id
                },
            'time': int(datetime.utcnow().timestamp()),
            'profile': profile,
            'mandApplications': mand_applications,
            'profileList': profile_list
            }

        # Finally start BST emission!!
        bst_choice, init_rq_jval = await self.start_bst_emission_and_await_vst(bst_value=bst_value)

        rse_dsrc_l7_logger.info("A VST was received!")
        fragmented_t_apdu_init_resp_datagram = self.bac_l7_driver.get_vst()
    
        t_apdu_init_resp_datagram = bytes(fragmented_t_apdu_init_resp_datagram[1:])
        t_apdu_uper_logger.debug(f"[RX] VST: 0x{t_apdu_init_resp_datagram.hex().upper()}")

        context, init_rs_val = self.uper_serializer.decode_t_apdu(t_apdu_init_resp_datagram)
        self.last_rs_t_apdu_val = init_rs_val

        vst_choice = init_rs_val[0]
        self.last_vst_val:dict = init_rs_val[1]

        context, init_rs_jval = self.uper_serializer.decode_t_apdu_jval(t_apdu_init_resp_datagram)
        if context != "VST":
            raise RuntimeError(f"VST should not be {(context, init_rs_jval)}")

        self.transaction_data_filename, self.transaction_uuid, self.init_data = disk_transaction_persistence.create_transaction_data_file_from_init_phase_data(init_rq_jval, bst_choice, init_rs_jval, vst_choice)

        return (bst_value, init_rs_val)

    async def wait_for_obe(self, mand_applications: list[int], seconds: float) -> dict:
        """Open a transaction with the first OBE that answers within `seconds`, and return its VST; else BstTimeout.
        For an OBE put in the beam by hand: one BST period is short, above all with a weak battery."""
        end = asyncio.get_running_loop().time() + seconds
        while True:
            try:
                _, (_, vst) = await self.initialize_transaction(mand_applications=mand_applications)
                return vst
            except BstTimeout:
                if asyncio.get_running_loop().time() >= end:
                    raise
                await asyncio.sleep(0.1)

    async def close_if_open(self):
        """Close the transaction with an ECHO if it is still open. Log a failure, so the first error stays visible."""
        if not self.bac_l7_driver._is_transaction_in_progress():
            return
        rse_dsrc_l7_logger.warning('Transaction still open! Closing...')
        try:
            await self.send_close_transaction_echo()
        except Exception as exc:
            rse_dsrc_l7_logger.error(f'Could not close the transaction: {exc!r}')

    @asynccontextmanager
    async def transaction(self, profile:TollDomainProfile) -> typing.AsyncGenerator[TransactionContext, None]:
        """Open a transaction in the TD of the profile, and always close it: normal end, exception or cancellation."""
        # The OBE auth and the transaction files still read the TD from this global
        tc_manage_toll_domains.set_toll_domain(profile.key)
        try:
            _, (_, vst) = await self.initialize_transaction(mand_applications=profile.mand_applications)
            if profile.mand_applications == (SYSTEM_ELEMENT_AID,):
                eid = SYSTEM_ELEMENT_EID
            else:
                eid = tc_dsrc_contracts.get_eid_in_vst_with_valid_contract_in_td(vst, profile.key, self.keys)
            yield TransactionContext(self, profile, vst, eid)
        finally:
            await self.close_if_open()

    async def send_req_t_apdu_and_obtain_resp_t_apdu(self, context:str, t_apdu_val, close_transaction=False,
                                                      secret=False, check_stamp=True) -> dict:
        """secret=True: the request holds a key, so its attribute values go to no log and no transaction file.
        check_stamp=False: do not check the signature of the answer with the configured keyset."""
        if close_transaction:
            rse_dsrc_l7_logger.debug(f"Closing Transaction!! Info: BAC L2 command for closing a transaction is 0x06.")

        rse_dsrc_l7_logger.debug(f"Preparing request T-APDU to be sent...")
        request_t_apdu_uper = self.uper_serializer.encode_t_apdu(context, t_apdu_val)
        ctx, t_apdu_req_jval = self.uper_serializer.decode_t_apdu_jval(request_t_apdu_uper)

        if secret:
            t_apdu_req_jval = without_attribute_values(t_apdu_req_jval)
        shown = f'{context}, secret' if secret else f'0x{request_t_apdu_uper.hex().upper()}'
        t_apdu_uper_logger.debug(f'[TX] Rq T-APDU: {shown}')

        fragmented_t_apdu_request = self.frag_header + request_t_apdu_uper

        # Sending command!!!
        self.bac_l7_driver.hide_sent = secret
        try:
            bac_l2_response = (await self.bac_l7_driver
                ._pertel_send_dsrc_l7_command_with_close_transaction_option(
                    fragmented_t_apdu_request,
                    close_transaction
                    )
            )
        finally:
            self.bac_l7_driver.hide_sent = False
        bac_l2_error_code = bac_l2_response[1]
        if bac_l2_error_code != 0:
            # OBU Timeout (0x09 error code)
            if bac_l2_error_code == 0x09:
                raise ObuResponseTimeout('[BAC L2] Timeout OBE (0x09) received!!')
            if bac_l2_error_code == 0x01:
                raise CommandRefused(f'[BAC L2] Command Refused error (0x01)!!')
            if bac_l2_error_code == 0x03:
                raise Exception(f'[BAC L2] Command Refused due to beacon error (0x03)!!')

            else:
                rse_dsrc_l7_logger.error(f'[BAC L2] Error code (0x{bac_l2_error_code:02X}) present in BAC L2 response!!')
                raise Exception(f'[BAC L2] Error code (0x{bac_l2_error_code:02X}) present in BAC L2 response!!')
        self.bac_l7_driver.last_t_apdu_response_datagram
        fragmented_t_apdu_with_response_bytes = self.bac_l7_driver.last_t_apdu_response_datagram
        rse_dsrc_l7_logger.debug(f"Fragmented T-APDU response obtained from beacon in hex (UPER hex): {fragmented_t_apdu_with_response_bytes.hex().upper()}")

        try:
            t_apdu_with_response_bytes = bytes(fragmented_t_apdu_with_response_bytes[1:])
            t_apdu_uper_logger.debug(f'[RX] Rs T-APDU: 0x{t_apdu_with_response_bytes.hex().upper()}')

            rs_ctx, t_apdu_rs_val = self.uper_serializer.decode_t_apdu(t_apdu_with_response_bytes)
            rs_ctx, t_apdu_rs_jval = self.uper_serializer.decode_t_apdu_jval(t_apdu_with_response_bytes)
            self.last_rs_t_apdu_val = t_apdu_rs_val
            # TODO
            # Check context against rs_ctx! E.g.: GET_REQ should entail a GET_RESP

        except UnclosedTransactionException as e:
            rse_dsrc_l7_logger.error(repr(e))
            rse_dsrc_l7_logger.debug("Sending ECHO.request to close the unclosed transaction...")

            eid = t_apdu_val[1]['eid']
            await self.send_close_transaction_echo(eid=eid)
            return {}

        valid_stamp = None
        try:
            valid_stamp = self.verify_obe() if check_stamp else None
            if valid_stamp is not None:
                self.obe_authentic = valid_stamp
        finally:
            # Storing transaction files T-APDUs locally as a JSON, also when the OBE check raises
            disk_transaction_persistence.add_t_apdu_data_to_transaction_data(self.transaction_uuid, self.transaction_data_filename, t_apdu_req_jval, t_apdu_rs_jval, bool(valid_stamp))

        return t_apdu_rs_jval

    def verify_obe(self) -> bool|None:
        if self.last_rs_t_apdu_val is None:
            raise ValueError("Execute decode_t_apdu_response_uper() first, so that self.last_rs_t_apdu_val is defined!")
    
        get_st_act_rs_val = self.last_rs_t_apdu_val[1]

        if not self.last_vst_val or not get_st_act_rs_val or not self.rnd_rse_val:
            return None
        return verify_obe_auth(self.last_vst_val, get_st_act_rs_val, self.rnd_rse_val, self.keys, self.requested_auk_ref)

    async def check_and_update_beacon_state(self):
        if self.beacon_name is None:
            rse_dsrc_l7_logger.critical('No beacon is set!! Please fix the RSE config for a beacon to be initialized properly via BAC L7.')
            raise NoBeaconInitialized('No beacon is set!! Please fix the RSE config for a beacon to be initialized properly via BAC L7.')

        await self.bac_l7_driver._pertel_get_communication_count()

        if self.beacon_name == 'TGBV':
            beacon_state = await self.bac_l7_driver.update_state()
            if not type(self.bac_l7_driver) is tgbv_bac_l7.TgbvBacL7:
                raise RuntimeError("L7: Beacon name is TGBV, but driver is not TGBV!!")

            if beacon_state[1] == pertel_bac_l7.BCM_MODE_Enum.PERTEL_MODE_Stopped:
                raise BeaconManagerException("Beacon is in Stopped mode, not Transparent!!")

            rse_dsrc_l7_logger.debug(f"Last BeaconID: {self.bac_l7_driver.get_beacon_id().hex().upper()}")
            return beacon_state
        elif self.beacon_name == 'OPS1955':
            pass

    def get_init_data(self):
        return self.init_data

    def get_parameter_for_eid(self, eid):
        if eid == SYSTEM_ELEMENT_EID:
            rse_dsrc_l7_logger.debug(f'Kapsch System Element has no Parameter in VST!!!')
            return b''
        return self.get_parameter_bytes_from_eid_on_vst_value(eid=eid)

    def decode_vst_parameter_with_eid_only(self, eid):
        rse_dsrc_l7_logger.debug(f"Decoding VST parameter with EID {eid}...")
        parameter_bytes = self.get_parameter_for_eid(eid)

        decoded_parameter = custom_its_per_decoders.decode_vst_parameter_oct_str_bytes(parameter_bytes)
        return decoded_parameter

    def get_parameter_bytes_from_eid_on_vst_value(self, eid:int, vst_value=None) -> bytes:
        if not vst_value:
            if not self.last_vst_val:
                raise ValueError('Undefined VST value!')
            vst_value = self.last_vst_val
        return custom_its_per_decoders.get_parameter_bytes_from_vst_value_on_eid(eid, vst_value)

    def get_obu_contract_ref_with_eid_only(self, eid:int, vst_value:dict|None=None):
        if not vst_value:
            if not self.last_vst_val:
                raise ValueError('Undefined VST value!')
            vst_value = self.last_vst_val
        return custom_its_per_decoders.get_obu_contract_ref_from_vst_value(eid, vst_value)

    def compute_access_credentials_for_eid(self, eid:int) -> bytes:
        rse_dsrc_l7_logger.debug(f"Computing Access Credentials for EID {eid}...")
        if eid == SYSTEM_ELEMENT_EID:
            # The OBE should refuse it, and a TRP-4010 stops answering for a while after 3 wrong ones in a row
            rse_dsrc_l7_logger.warning('System Element (EID 0): fake access credentials!!')
            return SYSTEM_ELEMENT_FAKE_AC_CR
        decoded_vst_param = self.decode_vst_parameter_with_eid_only(eid)

        if len(decoded_vst_param) == 1:
            # VST parameter contains EFC-CM only, no AC_CR-KeyRef or RndOBE present
            # As such, we do not need any access credentials!
            return bytes(4)
        ac_cr_key_ref = decoded_vst_param['AC_CR-KeyReference']
        rnd_obe = decoded_vst_param['RndOBE']
        obu_contract_ref = self.get_obu_contract_ref_with_eid_only(eid)

        td_name = tc_manage_toll_domains.get_current_toll_domain()
        access_credentials_int = tc_dsrc_auth.compute_access_credentials_for_obu_on_td(obu_contract_ref, rnd_obe, ac_cr_key_ref, td_name=td_name, keys=self.keys)
        access_credentials_bytes = access_credentials_int.to_bytes(4, 'big')
        return access_credentials_bytes
        # except dsrc_security.TollDomainException:
        #     bcm_logger.error("TollDomainException occurred!", stack_info=True)

    async def send_get_request(self, eid, accessCredentialsPresent:bool = False, attrIdList=None, close_transaction = False) -> dict:
        if accessCredentialsPresent:
            accessCredentials = self.compute_access_credentials_for_eid(eid)
        else:
            accessCredentials = None
        # Get.Request is filled with 1 bit valued at 0
        get_req_value = {
            'eid': eid,
            'accessCredentials': accessCredentials,
            'attrIdList': attrIdList,
            'fill': (0, 1)
        }
        # Ignore keys in dict that map to None!!
        # That is, remove OPTIONAL elements that map to None
        # This is specially the case for the OPTIONAL accessCredentials
        get_req_value = {key: value for key, value in get_req_value.items() if value is not None}

        efc_asn_compilation.EfcDsrcGeneric.Get_Request.set_val(get_req_value)
        rse_dsrc_l7_logger.debug(f"Get.Request value: {efc_asn_compilation.EfcDsrcGeneric.Get_Request._val}")

        response_t_apdu_value = await self.send_req_t_apdu_and_obtain_resp_t_apdu("GET_REQ", get_req_value, close_transaction=close_transaction)

        rse_dsrc_l7_logger.debug("We now obtain the GET.response object from the T_APDU response!")
        rse_dsrc_l7_logger.debug("GET.response is a parameterized type, so we cannot encode/decode it, only the T_APDU!")

        return response_t_apdu_value

    # SET.request only exists for EFC, LAC UNI (AIDs 1, 20 and 29)! Not for CCC (AID 20).
    async def send_set_request(self, eid:int, access_credentials:bytes, attributes:dict[int, tuple[str, Any]],
                               secret=False) -> int:
        """Write attributes, {id: value}; return the OBE's Return Status: 0 done, 1 access denied (TRP-4010 table 5.8).

        secret=True for a key: its value goes to no log and no transaction file.
        """
        set_req_value = {
            'fill': (0, 1),
            'mode': True,       # confirmed: the OBE answers
            'eid': eid,
            'accessCredentials': access_credentials,
            'attrList': [{'attributeId': number, 'attributeValue': value} for number, value in attributes.items()],
        }
        await self.send_req_t_apdu_and_obtain_resp_t_apdu("SET_REQ", set_req_value, secret=secret)
        return self.answer_to('set-response').get('ret', 0)

    async def get_nonce(self, eid:int) -> bytes:
        """A new RndOBE, for the access credentials of the next commands."""
        action = {'mode': True, 'eid': eid, 'actionType': GET_NONCE}
        await self.send_req_t_apdu_and_obtain_resp_t_apdu("ACTION_REQ", action)
        return self.answer_to('action-response')['responseParameter'][1]

    async def get_stamped(self, eid:int, credentials:bytes|None=None, attributes=(PAYMENT_MEANS,), auk_ref=111) -> dict:
        """The OBE's answer to a GET_STAMPED, for a caller that checks the signature itself (rnd_rse_val: the nonce).
        Without 'responseParameter' the OBE refused, see 'ret'."""
        self.update_rnd_rse()
        self.requested_auk_ref = auk_ref
        request = {'attributeIdList': list(attributes), 'nonce': self.rnd_rse_val, 'keyRef': auk_ref}
        action = {'mode': True, 'eid': eid, 'actionType': GET_STAMPED, 'actionParameter': ('gstrq', request)}
        if credentials is not None:
            action['accessCredentials'] = credentials
        await self.send_req_t_apdu_and_obtain_resp_t_apdu("ACTION_REQ", action, check_stamp=False)
        return self.answer_to('action-response')

    def answer_to(self, expected:str) -> dict:
        kind, value = self.last_rs_t_apdu_val
        if CCC_NAMES.get(kind, kind) != expected:
            raise RuntimeError(f'the OBE answered {kind}, not {expected}')
        return value

    async def send_action_request(
            self,
            mode=True,
            eid=0,
            actionType=0xA,
            accessCredentialsPresent:bool = True,
            actionParameter = None,
            iid = None,
            close_transaction = False):
        if accessCredentialsPresent:
            accessCredentials = self.compute_access_credentials_for_eid(eid)
        else:
            accessCredentials = None
        if not actionParameter:
            actionParameter = ('setmmirq', 0)
        rse_dsrc_l7_logger.debug(f"Preparing an ACTION.request with ActionType ({actionParameter[0]})")

        # ACTION.request has a parameter, which needs to be inside a container
        efc_asn_compilation.EfcDsrcGeneric.EfcContainer.set_val(actionParameter)
        parameter_tag = efc_asn_compilation.EfcDsrcGeneric.EfcContainer._tag

        rse_dsrc_l7_logger.debug(f"ActionParameter is an EfcContainer of Type ({actionParameter[0]}) (tag {parameter_tag}) value decoded with JER:\n{efc_asn_compilation.EfcDsrcGeneric.EfcContainer.to_jer()}")
        rse_dsrc_l7_logger.debug(f"Same value but APER-encoded in hex: {efc_asn_compilation.EfcDsrcGeneric.EfcContainer.to_aper().hex().upper()}")

        action_request_value = {
            'mode': mode,
            'eid': eid,
            'actionType': actionType,
            'accessCredentials': accessCredentials,
            'actionParameter': actionParameter,
            'iid': iid
            }
        rse_dsrc_l7_logger.debug(f"ACTION.request value: {action_request_value}")

        # Ignore keys in dict that map to None!!
        # This is specially the case for the OPTIONAL accessCredentials and iid
        action_request_value = {key: value for key, value in action_request_value.items() if value is not None}

        rse_dsrc_l7_logger.debug(f"ACTION.request with ActionType {actionType} and actionParameter of type {actionParameter[0]} being now sent...")
        response_t_apdu_value = await self.send_req_t_apdu_and_obtain_resp_t_apdu("ACTION_REQ", action_request_value, close_transaction)
        return response_t_apdu_value

    async def presentation_request(
            self,
            eid:int,
            accessCredentialsPresent:bool = True,
            attrIdList=[],
            operator_auk_ref=111,
            close_transaction=False):
        return await self.send_get_stamped_request(eid, accessCredentialsPresent, attrIdList, operator_auk_ref, close_transaction)

    async def send_get_stamped_request(
            self,
            eid:int,
            accessCredentialsPresent:bool = True,
            attrIdList=[],
            operator_auk_ref=111,
            close_transaction=False):
        rse_dsrc_l7_logger.debug("Preparing an ActionParameter for an Action-Request of type GET_STAMPED.request (Presentation request)...")
        get_stamped_rq_value = self.get_stamped_request_action_parameter_preparation(eid, attrIdList, operator_auk_ref)

        rse_dsrc_l7_logger.debug("Putting the GetStampedRq inside a 'gstrq' EFC Container...")
        container_with_get_stamped_rq_value = ('gstrq', get_stamped_rq_value)
        rse_dsrc_l7_logger.debug(f"Container with GetStampedRq value: {container_with_get_stamped_rq_value}")

        # ActionType is 0 for GET_STAMPED.request and Mode is True (Always expects a response)
        response_t_apdu_value = await self.send_action_request(True, eid, 0, accessCredentialsPresent, container_with_get_stamped_rq_value, close_transaction=close_transaction)

        # custom_its_per_decoders.decode_get_response_param(response_t_apdu_value)

        return response_t_apdu_value

    def get_stamped_request_action_parameter_preparation(self, eid:int, attrIdList:list = [], operator_auk_ref=111):
        """
        ACTION.request of type GET_STAMPED.request (ActionType=0).

        The ActionParameter is thus of type GetStampedRs
        """
        if not attrIdList:
            attrIdList = []

        rse_dsrc_l7_logger.debug(f"Preparing a GET_STAMPED.request to get attributes with ids {attrIdList}")
        self.update_rnd_rse()
        self.requested_auk_ref = operator_auk_ref

        get_stamped_rq_value = {
            'attributeIdList': attrIdList,
            'nonce': self.rnd_rse_val,
            'keyRef': operator_auk_ref
            }
        rse_dsrc_l7_logger.debug(f"GetStampedRq value to be stored in definition: {get_stamped_rq_value}")
        efc_asn_compilation.EfcDsrcApplication.GetStampedRq.set_val(get_stamped_rq_value)

        rse_dsrc_l7_logger.debug(f"GetStampedRq in ASN: {efc_asn_compilation.EfcDsrcApplication.GetStampedRq.to_asn1()}")
        # bcm_logger.debug(f"GetStampedRs in JER:\n{efc_asn_compilation.EfcDsrcApplication.GetStampedRq.to_jer()}")
        return get_stamped_rq_value

    async def send_echo_action_request(self, eid=0, text='Hello, World!', close_transaction=False):
        """EID should always be 0 for ECHO.request!!!"""
        rse_dsrc_l7_logger.debug(f"Preparing an ECHO.request")

        echo_rq_value = ('octetstring', text.encode('utf-8'))

        efc_asn_compilation.EfcDsrcGeneric.EfcContainer.set_val(echo_rq_value)
        rse_dsrc_l7_logger.debug(f"EfcContainer of Type 02 (OCTET STRING) value decoded with JER:\n{efc_asn_compilation.EfcDsrcGeneric.EfcContainer.to_jer()}")
        rse_dsrc_l7_logger.debug(f"EfcContainer of Type 69 (OCTET STRING) value decoded with PER: {efc_asn_compilation.EfcDsrcGeneric.EfcContainer.to_uper()}")

        # ActionType is 15 or 0xF for ECHO.request
        echo_action_request_val = {
            'mode': True,
            'eid': 0,
            'actionType': 0xF,
            'actionParameter': echo_rq_value
            }
        rse_dsrc_l7_logger.debug(f"ACTION.request of Type 15 (ECHO) being now sent...")

        if close_transaction:
            rse_dsrc_l7_logger.debug("Closing transaction...")
        response_t_apdu_json = await self.send_req_t_apdu_and_obtain_resp_t_apdu("ACTION_REQ", echo_action_request_val, close_transaction=close_transaction)
        # response_t_apdu_json = send_action_request(mode=True, eid=eid, actionType=15, accessCredentialsPresent=False, actionParameter=echo_rq_value, close_transaction=close_transaction)

        if close_transaction:
            rse_dsrc_l7_logger.info("Closed transaction!")
        return response_t_apdu_json

    async def set_mmi(self, eid=0, close_transaction=False):
        rse_dsrc_l7_logger.debug(f"Preparing a SET_MMI.request")
        rse_dsrc_l7_logger.debug(f"The function to send ACTION.requests is defined to send a SET_MMI by default if no arguments are provided!")

        set_mmi_request_value = 0
        # SetMMI is a parameterized type, so it needs to be inside a container
        set_mmi_efc_container_value = ('setmmirq', set_mmi_request_value)
        efc_asn_compilation.EfcDsrcGeneric.EfcContainer.set_val(set_mmi_efc_container_value)
        rse_dsrc_l7_logger.debug(f"EfcContainer of Type 69 (SET_MMI) value decoded with JER:\n{efc_asn_compilation.EfcDsrcGeneric.EfcContainer.to_jer()}")
        rse_dsrc_l7_logger.debug(f"EfcContainer of Type 69 (SET_MMI) value decoded with PER: {efc_asn_compilation.EfcDsrcGeneric.EfcContainer.to_uper()}")

        # SetMMI ActionType is 0xA, or 10 in decimal
        set_mmi_action_request_val = {
            'mode': True,
            'eid': eid,
            'actionType': 0xA,
            'actionParameter': set_mmi_efc_container_value
            }

        t_apdu_with_action_response = await self.send_req_t_apdu_and_obtain_resp_t_apdu("ACTION_REQ", set_mmi_action_request_val, close_transaction)
        return t_apdu_with_action_response

    async def send_close_transaction_echo(self, eid=0, text="Hello, World!"):
        try:
            return await self.send_echo_action_request(eid=eid, text=text, close_transaction=True)
        except ObuResponseTimeout as exc:
            rse_dsrc_l7_logger.error('OBU response timeout during SET_MMI request!')
            # We optionally ignore OBU response timeouts during SET_MMI requests!
            if not self.bcm_config['bac_l2_config']['IGNORE_OBU_TIMEOUTS_WHEN_CLOSING_TRANSACTION']:
                raise exc

    async def send_close_transaction_setmmi(self, eid=0):
        try:
            return await self.set_mmi(eid, close_transaction=True)
        except ObuResponseTimeout as exc:
            rse_dsrc_l7_logger.error('OBU response timeout during SET_MMI request!')
            # We optionally ignore OBU response timeouts during SET_MMI requests!
            if not self.bcm_config['bac_l2_config']['IGNORE_OBU_TIMEOUTS_WHEN_CLOSING_TRANSACTION']:
                raise exc

# RSE <> OBE = Host <> Host BAC L2 <> Beacon BAC L2 <> Beacon DSRC L7 <> OBE DSRC L7
def build_rse_app(beacon_name:str):
    """Initialize the beacon manager wrapper"""
    # PDU cannot be 0 or 1
    pdu = 0x02
    rse_app = RseDsrcL7App(pdu, beacon_name, load_key_store())
    rse_dsrc_l7_logger.debug("Initialized RSE DSRC L7 app!!")
    return rse_app

def build_and_init_rse_app(beacon_name:str):
    rse_dsrc_l7_logger.debug("Instantiating/Initializing BeaconManager class...")
    rse_app = build_rse_app(beacon_name)
    rse_dsrc_l7_logger.debug("Initialized RSE DSRC L7 app!!")

    # SETTING BEACON TO TRANSPARENT MODE!!
    asyncio.run(rse_app.transparent())
    return rse_app
