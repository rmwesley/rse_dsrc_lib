from . import beacon_status, pertel_bac_l7, tgbv_discovery
from .beacon_commands import BeaconCommand

class TgbvBacL7(pertel_bac_l7.PertelBacL7):
    COMMANDS = pertel_bac_l7.PertelBacL7.COMMANDS + (
        BeaconCommand('read_beacon_id', 'Read last BeaconID', '54h',
                      'Reads the BeaconID of the last BST the beacon sent.', 'read_beacon_id'),
        BeaconCommand('read_communication_config', 'Read communication settings', '56h',
                      'Reads the frequency and how the beacon closes a transaction. No transactions for about a '
                      'second.', 'read_communication_config', needs_stopped=True),
    )

    def __init__(self, *args, **kwargs):
        super().__init__("TGBV", *args, **kwargs)
        self.beacon_id = bytes(6)

    def _serial_config(self) -> dict:
        """A named port ("COM1") is used as it is; "auto" is the USB adapter behind which a beacon answers."""
        settings = super()._serial_config()
        if settings['port'] != 'auto':
            return settings
        return tgbv_discovery.discover_serial_config(self.bac_l2_config)

    def _tgb_change_beacon_id(self) -> bytes:
        """Command ID 0x53"""
        return b''

    async def _tgb_read_beacon_id(self) -> bytes:
        """Command ID 0x54"""
        message_content = bytes([0x54])
        return await self.send_command(message_content)

    async def update_beacon_id(self) -> bytes:
        response_content = await self._tgb_read_beacon_id()
        self.beacon_id = bytes(response_content[3:9])
        return self.beacon_id

    def get_beacon_id(self) -> bytes:
        return self.beacon_id

    async def read_beacon_id(self) -> beacon_status.LastBeaconId:
        """54h, any mode: BeaconID of the last BST sent (Ind2A p.49)."""
        return beacon_status.decode_beacon_id(await self._tgb_read_beacon_id())

    def _tgb_change_communication_config(self) -> bytes:
        """Command ID 0x55"""
        return b''

    async def read_communication_config(self) -> beacon_status.CommunicationConfig:
        """56h, Stopped or Maintenance mode only (Ind2A p.52)."""
        return beacon_status.decode_communication_config(await self.send_command(bytes([0x56])))
