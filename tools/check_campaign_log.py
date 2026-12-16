"""Check the CSV file of a campaign, written in a temporary folder. Needs no beacon and no OBE.

Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.check_campaign_log
"""
import csv
import datetime
import pathlib
import sys
import tempfile

from ..dsrc_l7.campaign_log import COLUMNS, CampaignLog
from ..dsrc_l7.transaction_runner import TransactionResult, VstSummary

VST = VstSummary(3, 0x7404, 0x0005, '000102030405')
SECRET = 'error text with OBE data'
RESULTS = [
    TransactionResult('TIS', 'cardme_transaction', 'ok', 'uuid-1', VST, True, None),
    TransactionResult('DE', 'ccc_2023_transaction', 'error', 'uuid-2', VST, False, SECRET),
    TransactionResult('TIS', 'cardme_transaction', 'no_obe', None, None, None, SECRET),
    TransactionResult('UNKNOWN', None, 'error', None, None, None, SECRET),
]
# Without the time
EXPECTED = [
    ['1', 'TIS', 'uuid-1', 'ok', 'True', '0x0005'],
    ['1', 'DE', 'uuid-2', 'error', 'False', '0x0005'],
    ['2', 'TIS', '', 'no_obe', '', ''],
    ['2', 'UNKNOWN', '', 'error', '', ''],
]


def read_rows(path: pathlib.Path) -> list[list[str]]:
    with path.open(newline='', encoding='utf-8') as csv_file:
        return list(csv.reader(csv_file))


def main() -> bool:
    checks = {}
    with tempfile.TemporaryDirectory() as folder:
        with CampaignLog(pathlib.Path(folder) / 'campaigns', loop_size=2) as log:
            log.write(RESULTS[0])
            checks['a row is in the file at once'] = len(read_rows(log.path)) == 2
            for result in RESULTS[1:]:
                log.write(result)
        header, *rows = read_rows(log.path)
        checks['header'] = header == COLUMNS
        checks['rows and loop index'] = [[row[0], *row[2:]] for row in rows] == EXPECTED
        checks['time has a UTC offset'] = all(datetime.datetime.fromisoformat(row[1]).tzinfo for row in rows)
        checks['no error text'] = SECRET not in log.path.read_text('utf-8')
        with CampaignLog(pathlib.Path(folder) / 'same', 1) as first, CampaignLog(pathlib.Path(folder) / 'same', 1) as second:
            same_second = first.path.name[:15] == second.path.name[:15]
            checks['two campaigns in one second get two files'] = first.path != second.path and (
                not same_second or second.path.name.endswith('-2_campaign.csv'))

    for name, ok in checks.items():
        print(f'{"PASS" if ok else "FAIL"}  {name}')
    return all(checks.values())


if __name__ == '__main__':
    sys.exit(0 if main() else 1)
