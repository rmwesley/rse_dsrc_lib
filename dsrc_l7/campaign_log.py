"""Write the results of a campaign in a CSV file: one file per campaign, one row per transaction.

Identifiers only: no PAN, no plate, no error text (it can hold OBE data). The UUID leads to the transaction file.
"""
import csv
import datetime
import pathlib

from .transaction_runner import TransactionResult

COLUMNS = ['loop_index', 'time', 'td_name', 'transaction_uuid', 'result', 'obe_authentic', 'obe_status']


class CampaignLog:
    def __init__(self, folder: pathlib.Path, loop_size: int = 1) -> None:
        """loop_size: transactions in one loop, e.g. the number of TDs of a Cycle."""
        if loop_size < 1:
            raise ValueError(f'loop_size must be at least 1, not {loop_size}')
        self.loop_size = loop_size
        self._count = 0

        folder.mkdir(parents=True, exist_ok=True)
        stamp = f'{datetime.datetime.now():%Y%m%dT%H%M%S}'
        # Stays open during the campaign. "x": never overwrite the file of another campaign. A campaign started
        # again in the same second (after a beacon command) gets "-2", "-3"...
        for n in range(1, 100):
            self.path = folder / f'{stamp}{"" if n == 1 else f"-{n}"}_campaign.csv'
            try:
                self._file = self.path.open('x', newline='', encoding='utf-8')
                break
            except FileExistsError:
                continue
        else:
            raise FileExistsError(f'100 campaigns started in {stamp}')
        self._writer = csv.writer(self._file)
        self._write_row(COLUMNS)

    def __enter__(self) -> 'CampaignLog':
        return self

    def __exit__(self, *exc_info) -> None:
        self._file.close()

    def write(self, result: TransactionResult) -> None:
        loop_index = self._count // self.loop_size + 1
        self._count += 1
        obe_status = result.vst.obe_status if result.vst else None
        # The csv module writes None as an empty cell
        self._write_row([
            loop_index,
            datetime.datetime.now().astimezone().isoformat(timespec='seconds'),  # With the UTC offset
            result.td,
            result.uuid,
            result.outcome,
            result.obe_authentic,
            None if obe_status is None else f'0x{obe_status:04X}',
        ])

    def _write_row(self, row: list) -> None:
        self._writer.writerow(row)
        # A crash or a power cut keeps the rows already written
        self._file.flush()
