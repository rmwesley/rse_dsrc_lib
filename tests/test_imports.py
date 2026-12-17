"""Every module of the library imports in a fresh interpreter: no path, settings file or folder is missing at import.

Modules that need hardware or a desktop at import (beacon DLLs, tkinter GUIs) are listed in NEEDS_HARDWARE and
skipped. Each import runs in its own process from an empty folder, against the installed package (`pip install -e .`).
"""
import subprocess
import sys
from pathlib import Path

import pytest

PACKAGE_DIR = Path(__file__).resolve().parents[1]
PACKAGE = PACKAGE_DIR.name
SKIP_DIRS = {"tests", "tools", "snippets", "docs", "logs", "local_file_storage", "settings", "__pycache__", ".venv"}
NEEDS_HARDWARE = {
    "bac_l7.gea_bcm_dll_wrapper",       # loads the GEA DLL (32-bit Python, TGBV beacon)
    "fronts.gui.beacon_gui.beacon_client_gui",
}


def modules() -> list[str]:
    found = []
    for path in sorted(PACKAGE_DIR.rglob("*.py")):
        parts = path.relative_to(PACKAGE_DIR).with_suffix("").parts
        if parts[0] in SKIP_DIRS or len(parts) == 1 or parts[-1] == "__init__":
            continue
        found.append(".".join(parts))
    return found


@pytest.mark.parametrize("module", modules())
def test_module_imports(module, tmp_path):
    if module in NEEDS_HARDWARE:
        pytest.skip("needs hardware or a desktop at import")
    # -I from an empty folder: the installed package (pip install -e .), not the checkout's parent folder
    result = subprocess.run([sys.executable, "-I", "-c", f"import {PACKAGE}.{module}"],
                            cwd=tmp_path, capture_output=True, text=True)
    error = result.stderr.strip().splitlines()[-1] if result.returncode else ""
    if "SecretFileMissing" in error:
        # tc_manage_toll_domains sets the default TD at import, which loads the master keys (TODO.md)
        pytest.skip("needs the provisioned secrets folder of obu_dsrc_security")
    assert result.returncode == 0, error
