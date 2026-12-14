"""Check the order of the TDs given by each schedule. Needs no beacon, keys or DLL.

Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.check_td_schedules
"""
import sys

from ..dsrc_l7.td_schedules import Cycle, FixedTd, FromSource, Interleave


class MovingSource:
    """A vehicle that enters another TD after two questions."""
    def __init__(self):
        self.asked = 0

    def current_td(self) -> str:
        self.asked += 1
        return 'TIS' if self.asked <= 2 else 'DE'


# Case, schedule, expected TDs
CASES = [
    ('FixedTd', FixedTd('TIS'), 'TIS TIS TIS'),
    ('Cycle', Cycle(['TIS', 'DE', 'CH']), 'TIS DE CH TIS DE'),
    ('FromSource', FromSource(MovingSource()), 'TIS TIS DE DE'),
    ('Interleave', Interleave(FixedTd('DE'), Cycle(['TIS', 'CH']), every=3), 'DE DE TIS DE DE CH DE DE TIS'),
    # The old "default + extra TDs" loop lost the default TD after the first round
    ('Interleave keeps the source', Interleave(FromSource(MovingSource()), FixedTd('BE'), every=2), 'TIS BE TIS BE DE BE DE'),
]
# Case, constructor that must refuse its arguments
REFUSED = [
    ('empty Cycle', lambda: Cycle([])),
    ('Interleave every=1', lambda: Interleave(FixedTd('TIS'), FixedTd('DE'), every=1)),
]


def is_refused(build) -> bool:
    try:
        build()
    except ValueError:
        return True
    return False


def main() -> bool:
    all_ok = True
    for name, schedule, expected in CASES:
        found = ' '.join(schedule.next_td() for _ in expected.split())
        all_ok = all_ok and found == expected
        print(f'{"PASS" if found == expected else "FAIL"}  {name:<28} {found}')
    for name, build in REFUSED:
        ok = is_refused(build)
        all_ok = all_ok and ok
        print(f'{"PASS" if ok else "FAIL"}  {name:<28} refused: {ok}')
    return all_ok


if __name__ == '__main__':
    sys.exit(0 if main() else 1)
