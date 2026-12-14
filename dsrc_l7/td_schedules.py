"""Which toll domain comes next. A schedule is asked once per transaction, before the BST.

Standard library only. TDs are config keys (TollDomainProfile.key), e.g. "TIS".
"""
import itertools
from collections.abc import Iterable
from typing import Protocol


class TollDomainSource(Protocol):
    """Anything that knows the TD now: a GPS, an operator, a test plan."""
    def current_td(self) -> str: ...


class TdSchedule(Protocol):
    def next_td(self) -> str: ...


class FixedTd:
    """Always the same TD."""
    def __init__(self, td: str) -> None:
        self.td = td

    def next_td(self) -> str:
        return self.td


class Cycle:
    """Each TD in turn, then start again."""
    def __init__(self, tds: Iterable[str]) -> None:
        tds = list(tds)
        if not tds:
            raise ValueError('Cycle needs at least one TD')
        self._tds = itertools.cycle(tds)

    def next_td(self) -> str:
        return next(self._tds)


class FromSource:
    """Ask the source each time, so a change of TD counts from the next transaction."""
    def __init__(self, source: TollDomainSource) -> None:
        self.source = source

    def next_td(self) -> str:
        return self.source.current_td()


class Interleave:
    """The main schedule, but one transaction in `every` comes from the extra one.

    every=3: main, main, extra, main, main, extra, ...
    """
    def __init__(self, main: TdSchedule, extra: TdSchedule, every: int) -> None:
        if every < 2:
            raise ValueError(f'every must be at least 2, not {every}: the main schedule would never run')
        self.main = main
        self.extra = extra
        self.every = every
        self._count = 0

    def next_td(self) -> str:
        self._count += 1
        if self._count % self.every == 0:
            return self.extra.next_td()
        return self.main.next_td()
