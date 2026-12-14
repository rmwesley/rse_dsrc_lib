"""Run transactions on the beacon, with colored logs. Ctrl+C stops it.

Run it from the parent folder of the repo:
    py -3.14 -m rse_dsrc_lib.main               one transaction in DEFAULT_TDS
    py -3.14 -m rse_dsrc_lib.main DE            one transaction in DE
    py -3.14 -m rse_dsrc_lib.main TIS DE CH     loop over these TDs
"""
import asyncio
import logging
import sys

from rse_dsrc_lib.dsrc_l7.campaign import Campaign
from rse_dsrc_lib.dsrc_l7.campaign_log import CampaignLog
from rse_dsrc_lib.dsrc_l7.dsrc_l7_rse import build_and_init_rse_app
from rse_dsrc_lib.dsrc_l7.dsrc_transactions import CTX_TRANSACTION_REGISTRY, TD_PROFILES
from rse_dsrc_lib.dsrc_l7.td_schedules import Cycle
from rse_dsrc_lib.dsrc_l7.transaction_runner import TransactionRunner
from rse_dsrc_lib.globals import CAMPAIGN_LOG_DIR

root_logger = logging.getLogger()

# SETTING UP COLORED CONSOLE LOGGING
console_handler = logging.StreamHandler()
class ColoredFormatterWrapper(logging.Formatter):
    GRAY = "\033[38m"
    YELLOW = "\033[33m"
    RED = "\033[31;20m"
    BOLD_RED = "\033[31m"
    BLUE = "\33[34m"
    RESET_COLOR = "\033[0m"
    default_formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s (%(filename)s:%(lineno)d)")
    formatter = None

    LEVEL_COLORS = {
        logging.DEBUG: GRAY,
        logging.INFO: BLUE,
        logging.WARNING: YELLOW,
        logging.ERROR: RED,
        logging.CRITICAL: BOLD_RED,
    }

    def __init__(self, formatter=default_formatter):
        self.formatter = formatter

    def format(self, record):
        color = ColoredFormatterWrapper.LEVEL_COLORS[record.levelno]
        if not self.formatter:
            raise ValueError("Undefined formatter!")

        colored_formatting = color + self.formatter.format(record) + ColoredFormatterWrapper.RESET_COLOR
        return colored_formatting
console_formatter = ColoredFormatterWrapper(logging.Formatter(f"%(levelname)-8s %(filename)22s:%(lineno)-4s - %(threadName)s: %(message)s"))
console_handler.setFormatter(console_formatter)
console_handler.setLevel(logging.INFO)
root_logger.addHandler(console_handler)
root_logger.propagate = True

# More than one TD: loop over them
DEFAULT_TDS = ['DE']
# CCC
# DEFAULT_TDS = ['CH', 'CEA', 'NL', 'BE', 'DE']
# EFC
# DEFAULT_TDS = ['VIA-T2', 'TIS', 'IT_CEN', 'TIS_INCONNU']
# EFC and CCC
# DEFAULT_TDS = ['TIS', 'EasyGo', 'CH', 'BE']
# DEFAULT_TDS = ['NL', 'TIS', 'DE', 'CH', 'BE', 'VIA-T2', 'IT_CEN']

PAUSE_S = 5.0
SET_MMI = False     # True: the OBE beeps at the end of each transaction


async def run(runner:TransactionRunner, td_list:list[str]):
    campaign = Campaign(runner, Cycle(td_list), TD_PROFILES, pause_s=PAUSE_S, set_mmi=SET_MMI)
    stop = asyncio.Event()
    with CampaignLog(CAMPAIGN_LOG_DIR, loop_size=len(td_list)) as log:
        print(f'Results in {log.path}')
        async for result in campaign.run(stop):
            log.write(result)
            print(f'{result.td}: {result.outcome}, OBE authentic: {result.obe_authentic}', flush=True)
            if len(td_list) == 1:
                stop.set()


# Main execution
if __name__ == "__main__":
    td_list = sys.argv[1:] or DEFAULT_TDS
    unknown = set(td_list) - set(TD_PROFILES)
    if unknown:
        sys.exit(f'Unknown TD: {sorted(unknown)}, use {list(TD_PROFILES)}')

    rse_app = build_and_init_rse_app("TGBV")
    # rse_app.SKIP_CONTRACT_DSRC_AUTH = True
    try:
        asyncio.run(run(TransactionRunner(rse_app, CTX_TRANSACTION_REGISTRY), td_list))
    except KeyboardInterrupt:
        print('Stopped')
