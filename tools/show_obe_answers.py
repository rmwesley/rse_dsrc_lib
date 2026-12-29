"""Show what the OBE in the beam answers to different BSTs: which elements, for which applications (AIDs).

    python -m rse_dsrc_lib.tools.show_obe_answers TGBV [--ask 1 --ask 20 --ask 1,20] [--tries 2]

For an OBE that one tool sees and another does not. It only opens a transaction and closes it: no key, no write.
Stop the beacon service first: it holds the port.
"""
import argparse
import asyncio

from ..dsrc_l7.dsrc_l7_rse import BstTimeout, RseDsrcL7App, build_and_init_rse_app

DEFAULT_ASKS = [[1, 29], [1, 20], [1], [20]]


def aids(text: str) -> list[int]:
    return [int(aid) for aid in text.split(',')]


def described(vst: dict) -> str:
    obe = vst['obeConfiguration']
    elements = [f"AID {app['aid']} EID {app.get('eid', '-')}"
                + (f" {app['parameter'][1].hex().upper()}" if 'parameter' in app else '') for app in vst['applications']]
    return f"{obe['manufacturerID']:04X} {obe['equipmentClass']:04X}: " + '; '.join(elements)


async def ask(app: RseDsrcL7App, applications: list[int]) -> str:
    """One BST, its answer in words."""
    try:
        return described(await app.wait_for_obe(applications, seconds=0))
    except BstTimeout:
        return 'no answer'
    finally:
        await app.close_if_open()


async def ask_in_turn(app: RseDsrcL7App, asks: list[list[int]], tries: int) -> None:
    """All combinations, then all again: an OBE that leaves the beam then misses them all, not only the last."""
    for _ in range(tries):
        for applications in asks:
            print(f"AID {', '.join(map(str, applications)):6} -> {await ask(app, applications)}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('beacon', help="the beacon's settings name: TGBV, OPS1955")
    parser.add_argument('--ask', type=aids, action='append', metavar='AID[,AID...]', help='default: 1,29  1,20  1  20')
    parser.add_argument('--tries', type=int, default=2)
    args = parser.parse_args()
    asyncio.run(ask_in_turn(build_and_init_rse_app(args.beacon), args.ask or DEFAULT_ASKS, args.tries))


if __name__ == '__main__':
    main()
