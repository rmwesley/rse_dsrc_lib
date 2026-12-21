from . import beacon_status, ops1955_discovery, pertel_bac_l7
from .beacon_commands import BeaconCommand

class Ops1955BacL7Exception(Exception):
    pass

class Ops1955BacL7(pertel_bac_l7.PertelBacL7):
    # Same kinds as PertelBacL7 where the purpose is the same, with Kapsch's opcode and effect
    COMMANDS = (
        BeaconCommand('read_config', 'Read configuration', '16h',
                      "Reads the beacon's version, frequency and BAC speed. No transactions for about a second.",
                      'read_version_and_config', needs_stopped=True),
        BeaconCommand('read_dsrc_config', 'Read DSRC settings', '62h',
                      'Reads the frequency, the BST period, how the BeaconID changes and how a transaction is closed. '
                      'No transactions for about a second.', 'read_dsrc_config', needs_stopped=True),
        BeaconCommand('reset_beacon', 'Reset beacon', '65h',
                      'Restarts the beacon, then sets our DSRC settings again. No transactions for about 5 seconds.',
                      'reset', danger=True),
    )

    def __init__(self, *args, **kwargs):
        super().__init__("OPS1955", *args, **kwargs)
        self.mode: int | None = None        # last mode the beacon accepted (CD_MODE)

    def _serial_config(self) -> dict:
        """Port "auto": the host's end of the Kapsch service's com0com pair (ops1955_discovery)."""
        return ops1955_discovery.resolve_serial_config(super()._serial_config())

    async def _pertel_set_beacon_mode(self, mode_code=0) -> bytes:
        response = await super()._pertel_set_beacon_mode(mode_code)
        if len(response) > 1 and response[1] == 0x00:
            self.mode = mode_code
        return response

    async def read_supervision(self) -> beacon_status.Supervision:
        """CD_MONITOR 01h is Stopped or Maintenance only on the OPS1955 (Bed-47000000325-04 Table 106), unlike
        TGB/TGBV 01h (any mode). In Transparent, DDE_CTR 02h (all modes) proves the beacon answers; the mode is the
        last one it accepted, and whether a transaction runs is not known."""
        if self.mode != 0x01:
            return await super().read_supervision()
        reply = await self.send_command(bytes([0x02]))
        if not reply or reply[0] != 0x02:
            raise ValueError(f'not a 02h reply: {reply[:1].hex()}')
        return beacon_status.Supervision(0x00, 'transparent', None)

    async def read_counters(self) -> beacon_status.Counters:
        raise NotImplementedError('OPS1955 DDE_CTR 02h returns 28 dummy 00h bytes (Bed-47000000325-04 p.121)')

    async def soft_reset(self, identifier: int = 0x0000) -> int:
        """CD_RESET 65h, all modes; the reset follows the reply; back to defaults and STOP (Bed-47000000325-04
        p.128). The OPS1955 has no 1Eh. `identifier` is ignored. Returns the error code."""
        reply = await self.send_command(bytes([0x65]))
        if len(reply) > 1 and reply[1] == 0x00:
            self.mode = 0x00
        return reply[1] if len(reply) > 1 else 0xFF

    async def reset(self) -> beacon_status.VersionAndConfig:
        """CD_RESET puts the DSRC settings back to Kapsch's defaults (BST every 10 ms, UI closing frames,
        Bed-47000000325-04 p.128): ours are set again."""
        config = await super().reset()
        await self._kapsch_cd_set_dsrc_config_from_settings()
        return config

    async def read_version_and_config(self) -> beacon_status.VersionAndConfig:
        """DDE_CONFIG 16h, Kapsch layout (Bed-47000000325-04 p.122-123). Table 106 says all modes, section 2.2.3 says
        Stopped or Maintenance only: send it in Stopped mode."""
        return beacon_status.decode_version_and_config_ops1955(await self.send_command(bytes([0x16])))

    async def read_dsrc_config(self) -> beacon_status.DsrcConfig:
        """CD_READ_DSRC_CONFIG 62h, Stopped or Maintenance mode only (Bed-47000000325-04 p.125-126)."""
        return beacon_status.decode_dsrc_config_ops1955(await self._kapsch_cd_read_dsrc_config())

    async def kapsch_set_config_from_settings(self):
        # STOP the beacon first!!
        await self._pertel_set_beacon_mode(0x00)
        await self._pertel_monitor_beacon()

        await self._kapsch_cd_read_dsrc_config()
        await self._kapsch_cd_set_dsrc_config_from_settings()
        # We now set its mode to transparent and stop serial communication!
        await self._pertel_set_beacon_mode(0x01)

    async def _kapsch_cd_set_dsrc_config(self,
        msg_data_struct_version: int,
        dsrc_channel: int,
        bst_repetition_time_ms: int,
        beacon_id_behavior: int,
        end_transceiver_behavior:int
        ) -> bytes:
        """
        Kapsch-specific.
        CD_SET_DSRC_CONFIG
        Message ID 0x61

        msg_data_struct_version (int)
            0x01: Version of the data structure

        dsrc_channel (int)
            0x01: 5,7975 GHz
            0x02: 5,8025 GHz
            0x03: 5,8075 GHz unused
            0x04: 5,8125 GHz unused

        bst_repetition_time_ms (int)
            3 – 255
            Is the minimum time in ms between
            sequentially transmitted BSTs.
        
        beacon_id_behavior (int)
            0x00: The individual part of the
            beacon ID is managed by the device
            and incremented after no reply.
            0x01: The individual part of the
            beacon ID is managed by the host.
            0x02: The beacon ID is managed by
            the device and is incremented after
            each transaction.

        """
        msg_id = 0x61 # 97

        message_content = bytes([msg_id, msg_data_struct_version, dsrc_channel, bst_repetition_time_ms, beacon_id_behavior, end_transceiver_behavior])
        response = await self.send_command(message_content=message_content)

        error_code_int = response[1]
        if error_code_int == 0x03:
            raise Ops1955BacL7Exception("Kapsch transceiver not OK")
        if error_code_int == 0x0B:
            raise Ops1955BacL7Exception("Command refused because the parameters are wrong")
        return response

    async def _kapsch_cd_set_dsrc_config_from_settings(self) -> bytes:
        """
        Kapsch-specific.
        CD_SET_DSRC_CONFIG
        Message ID 0x61
        """
        msg_id = 0x61 # 97
        msg_data_struct_version = 0x01
        dsrc_channel = 0x01

        # BST repetition time in ms, between 3ms and 255ms for OPS1955
        bst_repetition_time_ms = 0x03

        # 0x00: Managed by the device and incremented after no reply
        # 0x01: Managed by the host
        # 0x02: Managed by the device and incremented after each transaction
        beacon_id_behavior_choice_name = self.bac_l2_config['beacon_id_behavior_choice_name']
        bid_behavior = self.bac_l2_config['beacon_id_behaviors_config'][beacon_id_behavior_choice_name]

        beacon_id_behavior = bid_behavior['behavior']
        if beacon_id_behavior not in [0, 1, 2]:
            raise ValueError(f'Beacon ID behavior should be one of [0, 1, 2], not {beacon_id_behavior}!!!')
        if beacon_id_behavior == 1:
            # TODO: Display BeaconID behavior info!
            ...

        # ACn mode : Release with Private AC Command, OBE response expected
        # UI mode : Release with 3 Private UI Command emissions, without OBE response 
        if self.bac_l2_config['release_command_config'] == 'UI':
            end_transceiver_behavior = 0x00
        elif self.bac_l2_config['release_command_config'] == 'ACn':
            end_transceiver_behavior = 0x01

        response = await self._kapsch_cd_set_dsrc_config(msg_data_struct_version, dsrc_channel, bst_repetition_time_ms, beacon_id_behavior, end_transceiver_behavior)
        return response

    async def _kapsch_cd_read_dsrc_config(self) -> bytes:
        """
        Kapsch-specific.
        CD_READ_DSRC_CONFIG
        Message ID 0x62
        """
        msg_id = 0x62 # 98
        message_content = bytes([msg_id])
        return await self.send_command(message_content=message_content)