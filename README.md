# rse_dsrc_lib
Runs a DSRC beacon (RSE): EFC (AID 1) and CCC (AID 20) transactions, campaigns, OBE personalisation, and the web
apps around them. It can run alone (`main.py`); on RSE hosts, rse_remote's beacon service drives it and its sync
service sends the transactions to the central server. On first use, `RseDsrcL7App()` gives the RSE host a UUIDv7
(`local_file_storage/rse_host_uuid.txt` in the data folder).

## Install
Declare `rse-dsrc-lib` as a dependency. Its AXXES libraries are not on PyPI: the application says where they come
from, e.g. in its requirements:
```
rse-dsrc-lib @ git+https://github.com/rmwesley/rse_dsrc_lib@main
obu-dsrc-security @ git+https://github.com/rmwesley/obu_dsrc_security@main
custom-its-decoders @ git+https://github.com/rmwesley/custom_its_decoders@main
axxes-asn-compiles @ git+https://github.com/rmwesley/axxes_asn_compiles@main
```
`pyproject.toml` lists the other dependencies; pip installs them.

## Files: code, data and secrets
All paths are in `globals.py`.
- **Shipped with the code** (read-only once installed): `default_settings/`, `asn_compiles/`, `fronts/web/`.
- **Machine data** in `C:\ProgramData\rse_dsrc_lib`: `settings/`, `logs/`, `transactions.db`,
  `local_file_storage/` (campaign CSVs, transaction files, TD zones, personalisation journals, RSE host id). Importing
  `globals` creates the folders and copies each missing default setting; a setting changed there is never
  overwritten. Change this PC's settings (beacon name, COM port in `settings/rse_drivers/`) in that folder.
  The OPS1955's port is `"auto"`: the host's end of the Kapsch service's com0com pair
  ([docs/ops1955_port_discovery.md](docs/ops1955_port_discovery.md)). `python -m rse_dsrc_lib.tools.check_ops1955_port`
  shows what it finds.
  The TGBV's is `"auto"` too: the USB serial adapter behind which it answers, or a named port like `"COM1"`
  ([docs/tgbv_port_discovery.md](docs/tgbv_port_discovery.md), `python -m rse_dsrc_lib.tools.check_tgbv_port`).
- **Secrets** (master keys, Kapsch configs): obu_dsrc_security reads them from its own secrets folder,
  `C:\ProgramData\obu_dsrc_security`, provisioned by hand. Without it, importing the modules that reach
  `tc_manage_toll_domains` fails: it sets the default Toll Domain at import (TODO.md).

A PC that ran an older version keeps its data in the checkout and the start folder:
`python -m rse_dsrc_lib.migrate_old_data --db <the transactions.db it used>` moves it (dry run first, `--apply` to
move). rse_remote's installer runs it by itself when it finds such a database.

## BAC (serial beacons: TGB/TGBV, OPS1955)
The host talks to the beacon in request/response pairs: one command, then its reply, one command at a time
(`BacHost.send_command`). That is the right design: BAC L7 is request/response, and every reply starts with the
code of the command it answers [TGB_VOIE_DS Ind2A 4.1.2.5]. The "asynchronous" part is only BAC L2's ENQ/ACK
handshake, where either side may start a transfer and the beacon resends a frame it saw no ACK for.

So the host needs no reader thread and no message id. It needs two checks:
- a reply is accepted only if its first byte is the code of the command it waits for; any other frame on the
  line (a resent frame, a late VST, the reply to a command it gave up on) is stale: logged and dropped;
- after a failed exchange the line is drained until quiet, so the next command starts clean.

Where vendor code goes, and why: [docs/drivers.md](docs/drivers.md).
Details: [docs/bac_reply_matching.md](docs/bac_reply_matching.md), [docs/bac_l2_resync.md](docs/bac_l2_resync.md).

## Work on it
```
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ..\axxes_asn_compiles -e ..\custom_its_decoders -e ..\obu_dsrc_security -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
```
`tests/test_imports.py` imports every module from the installed package; modules that need the secrets folder are
skipped with the reason.

Two tools read the code without running it (settings and exceptions: `pyproject.toml`). Both suggest, neither decides:
```powershell
.\.venv\Scripts\vulture.exe      # code nothing uses
.\.venv\Scripts\ty.exe check     # calls that cannot work
```
On Linux, or anywhere with `uv` and without installing them (ty still reads the packages in `.venv`):
```bash
uv tool run vulture
uv tool run ty check
# vulture without the settings of pyproject.toml, every option spelled out:
uv tool run vulture . --exclude .venv,asn_compiles,build --ignore-decorators "@ctx_transaction*"
```

# Usage exemples
## Doing a hardcoded DSRC reading by executing main.py
To execute main.py on the windows command line (cmd) or on PowerShell, just run:
`.venv\Scripts\python.exe main.py`

# Deploying the Main FastAPI application with all subapps
To deploy the Main FastAPI app on localhost:8000, just run:
`.venv\Scripts\fastapi.exe dev .\main_app.py`
Or deploy it with uvicorn:
` .\.venv\Scripts\python.exe -m uvicorn main_app:app --host 127.0.0.1 --port 8001`

# Deploying the EFC decoding FastAPI in development mode
To deploy the EFC decoding FastAPI on localhost:8000, just run:
`.venv\Scripts\fastapi.exe dev .\main_app.py`
or even `.venv\Scripts\fastapi.exe dev main_app.py --port 8001` if the port 8000 is occupied.

The main UI (HMI) is contained in the index.html file and it is served in the root.
So just go to localhost:8000 in your browser to view the index.
To view FastAPI's Swagger UI instead, visit localhost:8000/docs.

# Web front-end development
The web pages are in `fronts/web/`.

# Using PIP to install packages in the venv
To install packages, just run:
`.venv\Scripts\python.exe main.py`

# Test BacL2 Beacon
The `Test_BacL2_beacon` beacon, shown in the `beacon_manager_config.json` config file uses a Virtual COM port.
To set it up in Windows, use the Null-modem emulator (com0com) serial port driver.
Use its `setupg` utility to manage the virtual COM ports.