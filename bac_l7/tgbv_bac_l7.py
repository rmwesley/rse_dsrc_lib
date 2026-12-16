from . import beacon_status, pertel_bac_l7

class TgbvBacL7(pertel_bac_l7.PertelBacL7):
    def __init__(self, *args, **kwargs):
        super().__init__("TGBV", *args, **kwargs)
        self.beacon_id = bytes(6)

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

    async def read_beacon_id(self) -> tuple[int, str | None]:
        """54h, any mode: (return code, BeaconID of the last BST sent, hex) (Ind2A p.49)."""
        return beacon_status.decode_beacon_id(await self._tgb_read_beacon_id())

    def _tgb_change_communication_config(self) -> bytes:
        """Command ID 0x55"""
        return b''

    def _tgb_read_communication_config(self) -> bytes:
        """Command ID 0x56"""
        return b''