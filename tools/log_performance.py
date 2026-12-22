"""How fast and how clean the transactions were, one line per day, from the beacon logs the library already writes.

    python tools/log_performance.py <beacon_logs folder> [<another one> ...] [--day 2026-12-14]

Read-only; prints times and counts, never OBE data. Per day, or per hour with --day:
- requests: from a request handed to the beacon to its answer (BAC and radio both ways), median and 90th percentile;
- VST: transactions in which an OBE answered, and their time from the VST to the last answer;
- left open: transactions the next one found still open; no VST: nobody answered the BST.
Compare days with the same beacon and the same toll domains only: both change these numbers more than code does.
"""

from __future__ import annotations

import argparse
import re
from collections import defaultdict
from datetime import datetime
from itertools import groupby
from pathlib import Path
from statistics import median, quantiles

LINE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}) - \w+ +- \w+ - (.*)")
EVENTS = {      # the text of each logger -> what happened
    "RSE will now start BST emission": "bst", "[TX] BST": "bst",
    "A VST was received": "vst", "[RX] VST": "vst",
    "Preparing request T-APDU to be sent": "request", "[TX] Rq T-APDU": "request",
    "Fragmented T-APDU response obtained": "answer", "[RX] Rs T-APDU": "answer",
    "A Transaction is unclosed": "left open",
}


def events(file: Path):
    """(time, what) of each line that matters, in order."""
    with file.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if match := LINE.match(line):
                for text, what in EVENTS.items():
                    if match[2].startswith(text):
                        yield datetime.strptime(match[1], "%Y-%m-%d %H:%M:%S,%f"), what
                        break


class Period:
    def __init__(self):
        self.requests, self.transactions = [], []       # ms
        self.bsts = self.vsts = self.left_open = 0

    def read(self, found) -> None:
        sent = vst = answered = None
        for at, what in found:
            if what == "bst":
                self._end(vst, answered)
                self.bsts, sent, vst, answered = self.bsts + 1, None, None, None
            elif what == "vst":
                self.vsts, vst = self.vsts + 1, at
            elif what == "request":
                sent = at
            elif what == "answer" and sent:
                self.requests.append(ms(sent, at))
                sent, answered = None, at
            elif what == "left open":
                self.left_open += 1
        self._end(vst, answered)

    def _end(self, vst, answered) -> None:
        if vst and answered and answered > vst:
            self.transactions.append(ms(vst, answered))


def merged(l7: Path) -> list:
    """The events of a day. Before August 2026 the exchanges are in the T-APDU log and only the errors in this one."""
    found = list(events(l7))
    t_apdu = l7.with_name(l7.name.replace("rse_dsrc_l7", "rse_t_apdu_uper"))
    if t_apdu.exists() and not any(what == "answer" for _, what in found):
        found += events(t_apdu)
    return found


def ms(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds() * 1000


def middle_and_slow(values: list[float]) -> str:
    if not values:
        return f"{'-':>13}"
    slow = quantiles(values, n=10)[-1] if len(values) > 9 else max(values)
    return f"{median(values):6.0f} {slow:6.0f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--day", help="one line per hour of this day only, e.g. 2026-12-14")
    args = parser.parse_args()
    label = "%Y-%m-%d %Hh" if args.day else "%Y-%m-%d"
    periods: dict[str, Period] = defaultdict(Period)
    for folder in args.folders:
        for l7 in sorted(folder.glob("*_rse_dsrc_l7.log")):
            for name, found in groupby(sorted(merged(l7)), key=lambda event: event[0].strftime(label)):
                if name.startswith(args.day or ""):
                    periods[name].read(found)
    print(f"{'':14} {'requests':>8} {'ms':>6} {'slow':>6} {'VST':>5} {'ms':>6} {'slow':>6} "
          f"{'left open':>9} {'no VST':>6}")
    for name, day in sorted(periods.items()):
        if day.requests:
            print(f"{name:14} {len(day.requests):8} {middle_and_slow(day.requests)} {day.vsts:5} "
                  f"{middle_and_slow(day.transactions)} {day.left_open:9} {max(0, day.bsts - day.vsts):6}")


if __name__ == "__main__":
    main()
