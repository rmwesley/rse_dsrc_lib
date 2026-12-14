"""Run one transaction and return what happened as a TransactionResult, instead of raising or only logging."""
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from ..toll_charging_security.tc_dsrc_contracts import NoValidObeEfcmFoundInVst
from ..toll_charging_security.td_profiles import TollDomainProfile
from .dsrc_l7_rse import BstTimeout, RseDsrcL7App, TransactionContext

logger = logging.getLogger(__name__)

Outcome = Literal[
    'ok',
    'no_obe',   # No OBE answered the BST
    'aborted',  # The OBE has no contract known in the TD
    'error',
]


@dataclass(frozen=True)
class VstSummary:
    manufacturer_id: int
    equipment_class: int
    obe_status: int | None  # Raw value: the battery bit depends on the ISO 14906 edition
    efc_cm: str | None      # In hex, of the application used. None: aborted, or no parameter in the VST


@dataclass(frozen=True)
class TransactionResult:
    td: str                 # TollDomainProfile.key
    transaction: str | None  # None when the TD has no profile
    outcome: Outcome
    uuid: str | None        # None when there is no transaction file (no VST received)
    vst: VstSummary | None
    obe_authentic: bool | None  # None: not checked. False does not change the outcome
    error: str | None       # Exception type and message. Can hold OBE data: do not publish it


class TransactionRunner:
    def __init__(
            self,
            rse_app: RseDsrcL7App,
            transactions: Mapping[str, Callable[[TransactionContext, bool], Awaitable[None]]],
        ) -> None:
        """`transactions`: the transaction functions by registered name, e.g. CTX_TRANSACTION_REGISTRY."""
        self.rse_app = rse_app
        self.transactions = transactions

    async def run(self, profile: TollDomainProfile, set_mmi: bool = False) -> TransactionResult:
        """Run the transaction of the profile. Only a cancellation or an unknown transaction name raises.

        set_mmi=True makes the OBE beep at the end.
        """
        transaction_func = self.transactions[profile.transaction]
        previous_uuid = self.rse_app.transaction_uuid
        eid = None
        error = None
        try:
            async with self.rse_app.transaction(profile) as ctx:
                eid = ctx.eid
                await transaction_func(ctx, set_mmi)
            outcome = 'ok'
        except BstTimeout as exc:
            outcome, error = 'no_obe', repr(exc)
        except NoValidObeEfcmFoundInVst as exc:
            outcome, error = 'aborted', repr(exc)
        except Exception as exc:
            logger.exception(f'Transaction failed in TD ({profile.key})')
            outcome, error = 'error', repr(exc)

        # A failure before the BST leaves the data of the previous transaction in rse_app
        uuid = self.rse_app.transaction_uuid
        if uuid == previous_uuid:
            uuid = None
        vst = summarize_vst(self.rse_app.last_vst_val, eid) if uuid else None
        obe_authentic = self.rse_app.obe_authentic if uuid else None
        return TransactionResult(profile.key, profile.transaction, outcome, uuid, vst, obe_authentic, error)


def summarize_vst(vst: dict, eid: int | None) -> VstSummary:
    obe_config = vst['obeConfiguration']
    efc_cm = None
    for application in vst['applications']:
        if eid is not None and application.get('eid') == eid and 'parameter' in application:
            # The VST parameter starts with the EFC-CM (6 bytes)
            efc_cm = application['parameter'][1][:6].hex().upper()
    return VstSummary(
        manufacturer_id=obe_config['manufacturerID'],
        equipment_class=obe_config['equipmentClass'],
        obe_status=obe_config.get('obeStatus'),
        efc_cm=efc_cm,
    )
