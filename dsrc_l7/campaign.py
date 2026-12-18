"""Run transactions one after the other: until told to stop, or a given number (a test)."""
import asyncio
import logging
from collections.abc import AsyncGenerator, Mapping

from ..toll_charging_security.td_profiles import TollDomainProfile
from .td_schedules import TdSchedule
from .transaction_runner import TransactionResult, TransactionRunner

logger = logging.getLogger(__name__)


class Campaign:
    def __init__(
            self,
            runner: TransactionRunner,
            schedule: TdSchedule,
            profiles: Mapping[str, TollDomainProfile],
            pause_s: float = 3.0,
            set_mmi: bool = False,
        ) -> None:
        """set_mmi=True makes the OBE beep at the end of each transaction."""
        self.runner = runner
        self.schedule = schedule
        self.profiles = profiles
        self.pause_s = pause_s
        self.set_mmi = set_mmi

    async def run(self, stop: asyncio.Event,
                  transactions: int | None = None) -> AsyncGenerator[TransactionResult, None]:
        """Give one result per transaction. `stop` ends the campaign between two transactions, also in the pause.

        transactions: end after this many, with no pause after the last (a test). None: until `stop` (toll charging).
        """
        done = 0
        while not stop.is_set():
            yield await self._run_next()
            done += 1
            if done == transactions:
                return
            try:
                await asyncio.wait_for(stop.wait(), self.pause_s)
            except TimeoutError:
                pass    # The pause is over, nobody asked to stop

    async def _run_next(self) -> TransactionResult:
        td = self.schedule.next_td()
        profile = self.profiles.get(td)
        if profile is None:
            # The TD can come from outside (GPS zones): one unknown TD must not end the campaign
            error = f'No profile for TD ({td})'
            logger.error(error)
            return TransactionResult(td, None, 'error', uuid=None, vst=None, obe_authentic=None, error=error)
        return await self.runner.run(profile, self.set_mmi)
