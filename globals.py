"""Every file and folder rse_dsrc_lib uses. Standard library only; no module builds a path on its own.

Two kinds:
- shipped with the code (PACKAGE_DIR): web fronts, ASN compile configs; read-only once installed;
- machine data (DATA_DIR): settings of this PC, logs, transactions, campaigns, the RSE host id.
"""
import pathlib

PACKAGE_DIR = pathlib.Path(__file__).resolve().parent
BASE_DIR = PACKAGE_DIR          # old name, kept for snippets and tools

# --- Shipped with the code -------------------------------------------------------------------------------------------
WEB_FRONTEND_DIR = PACKAGE_DIR / "fronts" / "web"
ASN_COMPILES_DIR = PACKAGE_DIR / "local_file_storage" / "asn_compiles"

# --- Machine data ----------------------------------------------------------------------------------------------------
DATA_DIR = PACKAGE_DIR

SETTINGS_DIR = DATA_DIR / "settings"
TD_TRANSACTION_CONFIG_PATH = SETTINGS_DIR / "td_transaction_config.json"
BEACON_MANAGER_CONFIG_PATH = SETTINGS_DIR / "beacon_manager_config.json"
DEFAULT_TD_PATH = SETTINGS_DIR / "default_td.txt"

LOG_DIR = DATA_DIR / "logs"

LOCAL_STORAGE_DIR = DATA_DIR / "local_file_storage"
CAMPAIGN_LOG_DIR = LOCAL_STORAGE_DIR / "campaigns"
TRANSACTIONS_DIR = LOCAL_STORAGE_DIR / "transactions"
TD_ZONES_DIR = LOCAL_STORAGE_DIR / "td_zones_files"
RSE_HOST_UUID_PATH = LOCAL_STORAGE_DIR / "rse_host_uuid.txt"

TRANSACTIONS_DB_PATH = pathlib.Path("transactions.db")     # still the current folder; moves to DATA_DIR next
