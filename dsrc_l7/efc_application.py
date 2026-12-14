from ..toll_charging_security import tc_manage_toll_domains

from axxes_asn_compiles.ASN.compiled_DSRC_instances import AXXESv1_2
EFCv5 = AXXESv1_2

from .dsrc_l7_rse import RseDsrcL7App, build_and_init_rse_app
from .dsrc_transactions import DSRC_TRANSACTION_REGISTRY, tc_single_transaction

class EfcApp():
    def __init__(self, rse_app) -> None:
        if type(rse_app) is not RseDsrcL7App:
            raise ValueError("Pass a RseDsrcL7App instance to constructor!!")
        self.rse_app = rse_app

    async def execute_transaction(self, transaction_name:str, *args, **kwargs):
        transaction_func = DSRC_TRANSACTION_REGISTRY[transaction_name]
        await transaction_func(self.rse_app, *args, **kwargs)

    async def td_default_transaction(self, set_mmi=False):
        current_td = tc_manage_toll_domains.get_current_toll_domain()

        await tc_single_transaction(self.rse_app, set_mmi=set_mmi, td_name=current_td)

def build_efc_app(beacon_name:str, aid:int|None=None):
    """`aid` has no effect any more: each transaction uses the AIDs of its TD profile."""
    rse_app = build_and_init_rse_app(beacon_name)
    return EfcApp(rse_app)
