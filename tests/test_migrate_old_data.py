"""migrate_old_data plans the moves of an older install's data into DATA_DIR (only planned here, nothing moves)."""
from rse_dsrc_lib.globals import LOCAL_STORAGE_DIR, TRANSACTIONS_DB_PATH
from rse_dsrc_lib.migrate_old_data import planned_moves


def test_planned_moves(tmp_path):
    storage = tmp_path / "checkout" / "local_file_storage"
    (storage / "campaigns").mkdir(parents=True)
    (storage / "campaigns" / "a_campaign.csv").write_text("x")
    (storage / "transactions").mkdir()
    (storage / "transactions" / ".gitignore").write_text("*")
    (storage / "rse_host_uuid.txt").write_text("id")
    (storage / "asn_compiles").mkdir()                     # shipped with the code now: not moved
    db = tmp_path / "transactions.db"
    db.write_bytes(b"")

    moves = planned_moves(tmp_path / "checkout", db)

    assert moves == [
        (db, TRANSACTIONS_DB_PATH),
        (storage / "campaigns" / "a_campaign.csv", LOCAL_STORAGE_DIR / "campaigns" / "a_campaign.csv"),
        (storage / "rse_host_uuid.txt", LOCAL_STORAGE_DIR / "rse_host_uuid.txt"),
    ]
