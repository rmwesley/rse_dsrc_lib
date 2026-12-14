import pathlib
BASE_DIR = pathlib.Path(__file__).resolve().parent

LOG_DIR = BASE_DIR / "logs"
CAMPAIGN_LOG_DIR = BASE_DIR / "local_file_storage" / "campaigns"
SETTINGS_DIR = BASE_DIR / "settings"

WEB_FRONTEND_DIR = BASE_DIR / "fronts" / "web"

RSE_HOST_UUID_PATH = BASE_DIR / "local_file_storage" / "rse_host_uuid.txt"
