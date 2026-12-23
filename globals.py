"""Every file and folder rse_dsrc_lib uses. Standard library only; no module builds a path on its own.

Two kinds:
- shipped with the code (PACKAGE_DIR): default settings, web fronts, ASN compile configs; read-only once installed;
- machine data (DATA_DIR, outside the code): this PC's settings, logs, transactions, campaigns, the RSE host id.

Importing this module prepares DATA_DIR: it creates the folders and copies each default setting that is missing,
never overwriting one, so a fresh install starts with the shipped defaults and keeps this PC's changes afterwards.
"""
import pathlib
import shutil

PACKAGE_DIR = pathlib.Path(__file__).resolve().parent
BASE_DIR = PACKAGE_DIR          # old name, kept for snippets and tools

# --- Shipped with the code -------------------------------------------------------------------------------------------
DEFAULT_SETTINGS_DIR = PACKAGE_DIR / "default_settings"
WEB_FRONTEND_DIR = PACKAGE_DIR / "fronts" / "web"
ASN_COMPILES_DIR = PACKAGE_DIR / "asn_compiles"

# --- Machine data ----------------------------------------------------------------------------------------------------
DATA_DIR = pathlib.Path(r"C:\ProgramData\rse_dsrc_lib")

SETTINGS_DIR = DATA_DIR / "settings"
TD_TRANSACTION_CONFIG_PATH = SETTINGS_DIR / "td_transaction_config.json"
DEFAULT_TD_PATH = SETTINGS_DIR / "default_td.txt"

LOG_DIR = DATA_DIR / "logs"
LOG_SUBDIRS = ("beacon_logs", "api_logs", "proxy_client_logs")

TRANSACTIONS_DB_PATH = DATA_DIR / "transactions.db"
LOCAL_STORAGE_DIR = DATA_DIR / "local_file_storage"
CAMPAIGN_LOG_DIR = LOCAL_STORAGE_DIR / "campaigns"
TRANSACTIONS_DIR = LOCAL_STORAGE_DIR / "transactions"
TD_ZONES_DIR = LOCAL_STORAGE_DIR / "td_zones_files"
PERSO_TASKS_DIR = LOCAL_STORAGE_DIR / "dsrc_perso_tasks"
PERSO_DIR = LOCAL_STORAGE_DIR / "personalisation"       # one journal per OBE, never a key
RSE_HOST_UUID_PATH = LOCAL_STORAGE_DIR / "rse_host_uuid.txt"


def prepare_data_dir() -> None:
    """Create the data folders and copy the default settings that are missing. Never overwrites a file."""
    for folder in (SETTINGS_DIR, CAMPAIGN_LOG_DIR, TRANSACTIONS_DIR, TD_ZONES_DIR, PERSO_TASKS_DIR,
                   *(LOG_DIR / sub for sub in LOG_SUBDIRS)):
        folder.mkdir(parents=True, exist_ok=True)
    for default in DEFAULT_SETTINGS_DIR.rglob("*"):
        target = SETTINGS_DIR / default.relative_to(DEFAULT_SETTINGS_DIR)
        if default.is_dir():
            target.mkdir(exist_ok=True)
        elif not target.exists():
            shutil.copy2(default, target)


prepare_data_dir()
