"""List a beacon model's commands, or run some of them on the beacon (stop the beacon service first: one program at
a time can hold the serial port).

Run from the parent folder of the repo:
    python -m rse_dsrc_lib.tools.run_beacon_command TGBV
    python -m rse_dsrc_lib.tools.run_beacon_command TGBV read_config read_beacon_id
"""
import argparse
import asyncio

from ..bac_l7.beacon_commands import BeaconCommandRefused
from ..dsrc_l7.dsrc_l7_rse import RSE_DRIVERS, beacon_commands, get_rse_driver


async def run(driver, kinds: list[str]) -> bool:
    """Run each command and print its reply; True if the beacon accepted them all."""
    ok = True
    for kind in kinds:
        try:
            print(f'{kind}: {await driver.run_command(kind)}')
        except BeaconCommandRefused as exc:
            print(f'{kind}: {exc}')
            ok = False
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('beacon', choices=RSE_DRIVERS)
    parser.add_argument('kinds', nargs='*', help='commands to run, in this order; none: list them')
    args = parser.parse_args()
    if not args.kinds:
        for command in beacon_commands(args.beacon):
            print(f'{command.kind:28}{command.opcode:5}{command.title}: {command.effect}')
        return 0
    return 0 if asyncio.run(run(get_rse_driver(args.beacon), args.kinds)) else 1


if __name__ == '__main__':
    raise SystemExit(main())
