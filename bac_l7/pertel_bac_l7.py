# Look into the TGB_VOIE_DS_Ind2A_070301.pdf document for details!
# It specifies the TGB beacon's BAC L7 protocol.
# It also recapitulates the PERTEL BAC L7 specs!

import asyncio
import datetime
import logging
from enum import Enum

from ..bac_l2 import bac_l2_host2beacon
from . import beacon_status
from .beacon_commands import BeaconCommand, BeaconCommandRefused
from ..globals import LOG_DIR

pertel_bac_l7_logger = logging.getLogger(__name__)
pertel_bac_l7_logger.setLevel(logging.INFO)

# SETTING UP LOGGER FILE HANDLER
startup_date = datetime.datetime.now()
logs_date_prefix = startup_date.strftime('%y%m%d')
transaction_logs_path = LOG_DIR / f'beacon_logs/{logs_date_prefix}_pertel_bac_l7.log'
transaction_logs_path.parent.mkdir(parents=True, exist_ok=True)
file_handler = logging.FileHandler(transaction_logs_path)
file_formatter = logging.Formatter("%(asctime)s - %(levelname)-8s - %(threadName)s - %(message)s")
file_handler.setFormatter(file_formatter)
pertel_bac_l7_logger.addHandler(file_handler)

class PertelBacL7Exception(Exception):
    pass
MAXIMUM_DSRC_L7_COMMAND_SIZE = 118

MODE_CHANGE_ERROR_DESCRIPTIONS = {
    0x00: 'No error',
    0x01: 'Command refused due to unknown mode',
    0x02: 'Command refused since a transaction in ongoing',
    0x03: 'Command refused due to problem in the beacon (only when requesting for Transparent mode)',
    0x1D: 'Configuration not applied'
}

class BCM_MODE_Enum(Enum):
    PERTEL_MODE_Stopped = 0x00
    PERTEL_MODE_Transparent = 0x01
    PERTEL_MODE_Maintenance = 0x03

class PertelBacL7(bac_l2_host2beacon.BacHost):
    RESTART_S = 3.0     # after a reset, before the beacon answers again
    COMMANDS: tuple[BeaconCommand, ...] = (
        BeaconCommand('read_config', 'Read configuration', '16h',
                      "Reads the beacon's version, BeaconID, frequency, BST period and BAC speed. "
                      'No transactions for about a second.', 'read_version_and_config', needs_stopped=True),
        BeaconCommand('reset_beacon', 'Reset beacon', '1Eh',
                      'Restarts the beacon; its counters go back to zero. No transactions for about 5 seconds.',
                      'reset', danger=True),
    )

    def __init__(self, beacon_name, *args, **kwargs):
        super().__init__(beacon_name, *args, **kwargs)
        self.t_apdu_containing_vst = None
        self.beacon_state = bytes(3)

    async def run_command(self, kind: str):
        """Run one of COMMANDS and leave the beacon Transparent. Returns its reply: str() is one line for a person.
        Raises ValueError for a command this beacon does not have, BeaconCommandRefused when it refuses. Only between
        two transactions."""
        command = next((c for c in self.COMMANDS if c.kind == kind), None)
        if command is None:
            raise ValueError(f'this beacon has no command {kind}')
        if command.needs_stopped:
            await self.set_mode(BCM_MODE_Enum.PERTEL_MODE_Stopped.value)
        try:
            reply = await getattr(self, command.method)()
        finally:
            await self.set_mode(BCM_MODE_Enum.PERTEL_MODE_Transparent.value)
        if reply.return_code != 0x00:
            raise BeaconCommandRefused(command.opcode, reply.return_code)
        return reply

    async def set_mode(self, mode_code=0) -> bytes:
        return await self._pertel_set_beacon_mode(mode_code)

    def _decode_pertel_00_response(self, response_content:bytes):
        command_id = response_content[0]
        error_code = response_content[1]
        decoded_response = {
            'command_id': command_id,
            'error_message': MODE_CHANGE_ERROR_DESCRIPTIONS[error_code]
        }
        if command_id != 0x00:
            raise PertelBacL7Exception('Decoding error!')
        return

    # def _pertel_set_beacon_mode(self, mode_code=0) -> tuple[bytes, dict]:
    async def _pertel_set_beacon_mode(self, mode_code=0) -> bytes:
        """
        Request:
            Command ID, 1 byte:
                0x00
            Functioning mode, 1 byte:
                0x00: STOP
                0x01: TRANSPARENT
                0x03: MAINTENANCE
        Response:
            Command ID, 1 byte:
                0x00
            Error, 1 byte:
                0x00: No error
                0x01: Command refused due to unknown mode
                0x02: Command refused since a transaction in ongoing
                0x03: Command refused due to problem in the beacon (only when requesting for Transparent mode)
                0x1D: Configuration not applied
        """
        message_content = bytes([0, mode_code])
        response_content = await self.send_command(message_content)
        # try:
        #     decoded_response = _decode_pertel_00_response(response_content)
        # except:
        #     decoded_response = None
        # return response_content, decoded_response
        return response_content

    async def _pertel_monitor_beacon(self) -> bytes:
        """
        Request:
            Command ID, 1 byte:
                0x01
        Response:
            Command ID, 1 byte:
                0x01
            Error, 1 byte:
                0x00: Nothing to report (RAS)
                0x01: Error in command/message length
                0x02: Beacon KO (:O)
                0x0A: Beacon just started
                0x1D: Configuration not applied
            Mode, 1 byte:
                0x00: STOP
                0x01: TRANSPARENT
                0x03: MAINTENANCE
            Transaction in progress, 1 byte:
                0x00: False
                0x01: True
        """
        message_content = bytes([0x01])
        return await self.send_command(message_content)

    async def update_state(self) -> bytes:
        response_content = await self._pertel_monitor_beacon()
        self.beacon_state = bytes(response_content[1:])
        return response_content
    def get_beacon_state(self) -> bytes:
        return self.beacon_state

    async def read_supervision(self) -> beacon_status.Supervision:
        """01h, any mode: return code, mode, transaction in progress (Ind2A p.37)."""
        return beacon_status.decode_supervision(await self.send_command(bytes([0x01])))

    async def read_counters(self) -> beacon_status.Counters:
        """02h, any mode: DSRC L2 totals and reception quality since power-on (Ind2A p.38)."""
        return beacon_status.decode_counters(await self.send_command(bytes([0x02])))

    async def soft_reset(self, identifier: int = 0x0000) -> int:
        """1Eh soft restart, any mode; clears the counters; the beacon comes back Stopped (Ind2A p.47, DLLBM section 4.3).
        Ind2A asks for a 2-byte identifier but gives neither its value nor its byte order (a wrong one: 01h).
        Returns the return code."""
        reply = await self.send_command(bytes([0x1E]) + identifier.to_bytes(2, 'big'))
        return reply[1] if len(reply) > 1 else 0xFF

    async def reset(self) -> beacon_status.VersionAndConfig:
        """Restart the beacon, wait until it is back, and read its configuration again. It stays Stopped."""
        return_code = await self.soft_reset()
        if return_code != 0x00:
            raise BeaconCommandRefused('reset', return_code)
        await asyncio.sleep(self.RESTART_S)
        await self.set_mode(BCM_MODE_Enum.PERTEL_MODE_Stopped.value)
        return await self.read_version_and_config()

    async def read_version_and_config(self) -> beacon_status.VersionAndConfig:
        """16h, no data. Accepted in Stopped or Maintenance mode only, refused (01h) in Transparent (Ind2A p.45)."""
        return beacon_status.decode_version_and_config(await self.send_command(bytes([0x16])))

    async def _pertel_get_communication_count(self) -> bytes:
        """DSRC Layer2 counters.
        There are counters for reallocated private Medium Access Control (MAC) windows, and
        LLC frame counts, LLC retries..."""
        message_content = bytes([0x02])
        response = await self.send_command(message_content)
        if response[0] != 0x02:
            raise Exception('Got a response for a different command!!')

        # Exchange counters
        # private_address = response[1:5]
        # exchange_llc_frames_count = response[5]
        # exchange_llc_timer_retry_count = response[6]
        # mac_private_window_realloc_count = response[7:9]
        # private_downlink_frames_count = response[9:11]

        # # Total counters
        # total_exchange_count = response[11:13]
        # total_llc_frames_count = response[13:15]
        # total_llc_timer_retry_count = response[15:17]
        # total_mac_private_window_realloc_count = response[17:19]
        # public_downlink_frames_count = response[19:21]
        # total_private_downlink_frames_count = response[21:23]

        # # Reception quality counters
        # count_of_missing_expected_responses = response[23:25]
        # count_of_frames_with_error = response[23:25]
        # count_of_frames_without_error = response[25:27]

        return response

    def get_vst(self) -> bytes:
        if self.t_apdu_containing_vst is None:
            raise Exception('No VST: No transaction in progress!!')
        return self.t_apdu_containing_vst
    def _is_transaction_in_progress(self) -> bool:
        return self.t_apdu_containing_vst != None

    # def pertel_start_bst_emission_and_get_vst(self, t_apdu_containing_bst: bytes, change_beacon_id_periodically:bool = True) -> bytes:
    #     """Emits BST using helper methods, based on the choice of BeaconID behavior (Normal or Periodically changed)"""
    #     if not change_beacon_id_periodically:
    #         return self._pertel_emit_bst_and_get_vst_without_changing_beacon_id(t_apdu_containing_bst)
    #     return self._pertel_emit_bst_and_get_vst(t_apdu_containing_bst)
        
    async def _pertel_start_bst_emission_and_await_vst(self, t_apdu_containing_bst:bytes) -> bytes:
        """
        Least significant 3 bits (modulo 8) of BeaconID (individualId) are incremented:
            Every 128 emissions, or
            Every new BST emission request from HOST to Beacon
        Request:
            Command ID, 1 byte:
                0x03
            BST, variable size:
        Response:
            Command ID, 1 byte:
                0x03
            Error, 1 byte:
            VST, variable size:
        """
        message_content = bytes([0x03]) + t_apdu_containing_bst
        response_content = await self.send_command(message_content, response_timeout=None)

        if response_content[1] != 0:
            pertel_bac_l7_logger.critical(f'Error response when requesting for BST!! Could not initialize BST. Response message: 0x{response_content.hex().upper()}')
            pertel_bac_l7_logger.debug('BST INIT ERROR STACK TRACE', stack_info=True)
        # Removing Command ID 0x03 and error code
        self.t_apdu_containing_vst = response_content[2:]
        return response_content

    async def _pertel_stop_bst_emission(self) -> bytes:
        """
        Stop BST emission
        """
        message_content = bytes([0x04])
        return await self.send_command(message_content)

    async def _pertel_send_dsrc_l7_command_with_close_transaction_option(self, t_apdu_containing_request:bytes, close_transaction:bool) -> bytes:
        if close_transaction:
            obu_response = await self._pertel_send_dsrc_l7_command_and_close_transaction(t_apdu_containing_request)
            self.t_apdu_containing_vst = None
            return obu_response
        else:
            return await self._pertel_send_dsrc_l7_command(t_apdu_containing_request)

    async def _pertel_send_dsrc_l7_command(self, t_apdu_containing_request:bytes) -> bytes:
        """
        Request:
            Command ID, 1 byte:
                0x05
            Request_T_APDU, variable:
        Response:
            Command ID, 1 byte:
                0x05
            Error, 1 byte:
                00h : commande acceptée et correctement exécutée
                01h : commande refusée car l’antenne de télépéage à
                puissance réduite n'est pas dans le mode transparent ou
                qu'aucune transaction n'est en cours ou défaut de longueur
                03h : commande refusée car problème antenne de
                télépéage à puissance réduite
                09h : commande terminée sur timeout de réponse de l’OBE
                1Dh : configuration non effectuée
            Response_T_APDU, variable:
        """
        message_content = bytes([0x05]) + t_apdu_containing_request
        response_content = await self.send_command(message_content)

        # Removing Command ID 0x05 and error code
        self.last_t_apdu_response_datagram = response_content[2:]

        return response_content

    async def _pertel_send_dsrc_l7_command_and_close_transaction(self, t_apdu_containing_request:bytes) -> bytes:
        """
        Request:
            Command ID, 1 byte:
                0x06
            Request_T_APDU, variable:
        Response:
            Command ID, 1 byte:
                0x06
            Error, 1 byte:
                00h : commande acceptée et correctement exécutée
                01h : commande refusée car l’antenne de télépéage à
                puissance réduite n'est pas dans le mode transparent ou
                qu'aucune transaction n'est en cours ou défaut de longueur
                03h : commande refusée car problème antenne de
                télépéage à puissance réduite
                09h : commande terminée sur timeout de réponse de l’OBE
                1Dh : configuration non effectuée
            Response_T_APDU, variable:
        """
        message_content = bytes([0x06]) + t_apdu_containing_request
        response_content = await self.send_command(message_content)

        if response_content[1] != 0x00:
            pertel_bac_l7_logger.error('BAC L2 error code present!!')
        if response_content[1] != 0x09:
            pertel_bac_l7_logger.warning('BAC L2 OBU Timeout (OK if on LLC: ACK CL-mode)')
        else:
            # Command 0x06 had a successful OBE response or an OBE timeout!
            # Transaction is over!! Setting VST to None!
            self.t_apdu_containing_vst = None

        # Removing Command ID 0x06 and error code
        self.last_t_apdu_response_datagram = response_content[2:]

        return response_content

    async def _pertel_change_config(self, config_parameters:bytes) -> bytes:
        """
        Request:
            Command ID, 1 byte:
                0x15
            BST, variable size:
        Response:
            Command ID, 1 byte:
                0x15
            Error, 1 byte:
            VST, variable size:
            """
        message_content = bytes([0x15]) + config_parameters
        response_content = await self.send_command(message_content)

        return response_content

    async def _pertel_emit_bst_and_get_vst_without_changing_beacon_id(self, t_apdu_containing_bst:bytes) -> bytes:
        """
        Request:
            Command ID, 1 byte:
                0x17
            BST, variable size:
        Response:
            Command ID, 1 byte:
                0x17
            Error, 1 byte:
            VST, variable size:
            """
        message_content = bytes([0x17]) + t_apdu_containing_bst
        response_content = await self.send_command(message_content, response_timeout=None)

        # Removing Command ID 0x17
        self.t_apdu_containing_vst = response_content[1:]
        return response_content
