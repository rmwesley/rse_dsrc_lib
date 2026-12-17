"""Move a PC's machine data from the old places (checkout, start folder) into globals.DATA_DIR.

    python -m rse_dsrc_lib.migrate_old_data --db C:\\path\\to\\transactions.db [--checkout PATH] [--apply]

Before DATA_DIR existed, rse_dsrc_lib kept its data in the checkout (local_file_storage/) and opened transactions.db
in whatever folder it was started from. This moves, into DATA_DIR:
- the database given by --db (the one the beacon service really used; check the sync service's rse_db_path);
- local_file_storage/{campaigns, transactions, td_zones_files, dsrc_perso_tasks} and rse_host_uuid.txt.
It never overwrites: a file that already exists in DATA_DIR stops the run before anything moves. Settings are not
moved: globals.py copies the shipped defaults, and the old settings/ folder became default_settings/. Stop the
beacon and sync services first. Without --apply it lists what it would move; with it, it moves and counts.
rse_remote's installer runs it when it finds the database of an older install next to the checkouts.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from .globals import DATA_DIR, LOCAL_STORAGE_DIR, PACKAGE_DIR, TRANSACTIONS_DB_PATH

STORAGE_ITEMS = ("campaigns", "transactions", "td_zones_files", "dsrc_perso_tasks", "rse_host_uuid.txt")


def planned_moves(checkout: Path, db: Path) -> list[tuple[Path, Path]]:
    moves = [(db, TRANSACTIONS_DB_PATH)]
    for item in STORAGE_ITEMS:
        source = checkout / "local_file_storage" / item
        if source.is_dir():
            moves += [(f, LOCAL_STORAGE_DIR / item / f.relative_to(source))
                      for f in sorted(source.rglob("*")) if f.is_file() and f.name != ".gitignore"]
        elif source.is_file():
            moves.append((source, LOCAL_STORAGE_DIR / item))
    return moves


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, required=True, help="the transactions.db the beacon service used")
    parser.add_argument("--checkout", type=Path, default=PACKAGE_DIR,
                        help="the checkout that held the data (default: this package's folder)")
    parser.add_argument("--apply", action="store_true", help="move the files (default: only list them)")
    args = parser.parse_args()
    if not args.db.is_file():
        raise SystemExit(f"no database at {args.db}")

    moves = planned_moves(args.checkout.resolve(), args.db.resolve())
    taken = [target for _, target in moves if target.exists()]
    if taken:
        print(f"already in {DATA_DIR}, nothing moved:\n  " + "\n  ".join(map(str, taken)))
        return 1
    if not args.apply:
        for source, target in moves:
            print(f"{source} -> {target}")
        print(f"{len(moves)} files into {DATA_DIR}; dry run: add --apply to move them")
        return 0
    for source, target in moves:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(source, target)
    print(f"moved {len(moves)} files from {args.db.parent} and {args.checkout} into {DATA_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
