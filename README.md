# Description
This is a general RSE DSRC app package.
It can be used as a standalone packag for DSRC testing thanks to the `main.py` module.
But it is recommended to build a **Beacon Device Management** app on top of the DSRC package.
So that data is centralized for multiple `rse_dsrc_app` installations.
The local host RSE machines would thus share beaconId or other unique identifiers with the server.
For that purpose, a unique UUIDv7 is set once the **RseDsrcL7App()** is instantiated for the first time!
It is kept under `local_file_storage/rse_host_uuid.txt` by default (this dir is ignored by git).


Required PIP packages for running beacon code:
- pycrate
- baudot
- iso3166
- axxes_asn_compiles
- custom_its_decoders
- obu_dsrc_security
- pycryptodome
- logging
- threading

Required PIP packages for DSRC personalization code:
- All beacon code dependencies!
- requests (for accessing HTTP Kapsch USET module)

Required PIP packages for transaction data manager app:
- pymongo

Required packages for beacon proxy MQTT communication:
- paho-mqtt
- aiomqtt

Required dependencies for deploying FastAPI app:
- fastapi[standard]

Required dependencies for EFC decoder:
- pycrate
- axxes_asn_compiles
- requests_pkcs12
- baudot

Required dependencies for Toll Domain zones geography info app:
- pyshp
- shapely

# Rememeber to copy the `master_keys.json` file!
TODO: Securely handle secrets instead of keeping them in plaintext on a json file!!

# Rememeber to set the MK_PATH environment variable!
This is the variable containing the path to the masterkey sets used for DSRC key derivation.
To do so, either run the main class or run the following command on PowerShell:
`$env:MK_PATH = Resolve-Path '..\master_keys.json' | select -ExpandProperty Path`

You can also directly set this environment variable in Python code like so:
`os.environ['MK_PATH'] = r"..\master_keys.json"`

This is exactly the code that is executed in the `main.py` module to set the `MK_PATH` environment variable

# Installing dependencies
For the time being we cannot run scripts.
So manually install dependencies with `pip`, which can be run directly as a command or via `python -m pip`.
I recommend to crate a Python `.venv/` (can be done through VSCode) and then execute:
`.\.venv\Scripts\pip.exe install fastapi[standard] pymongo pycrate pycryptodome baudot iso3166 pyserial pyshp shapely requests`

# OBU DSRC Security (Key derivation)
Add the path to the `obu_dsrc_security` module to the **PYTHONPATH** environment variable.
Also add it to Pylance's extra paths lists so Pylance's type hinting and autocomplete functionalities work properly in VSCode!

# ASN PER decoding & encoding (dencoding procedures) dependencies
## pycrate ASN compiles
Add the path to the `axxes_asn_compiles` module to the **PYTHONPATH** environment variable.
## Custom Intelligent Transport System decoders
Add the path to the `custom_its_decoders` module to the **PYTHONPATH** environment variable.

# Usage exemples
## Doing a hardcoded DSRC reading by executing main.py
To execute main.py on the windows command line (cmd) or on PowerShell, just run:
`.venv\Scripts\python.exe main.py`

# Deploying the Main FastAPI application with all subapps
To deploy the Main FastAPI app on localhost:8000, just run:
`.venv\Scripts\fastapi.exe dev .\main_app.py`
Or deploy it with uvicorn:
` .\.venv\Scripts\python.exe -m uvicorn main_app:app --host 127.0.0.1 --port 8001`
For some reason, the `beacon_client_app` is deployed if the main app is not named `app` when deploying with FastAPI.

# Deploying the EFC decoding FastAPI in development mode
To deploy the EFC decoding FastAPI on localhost:8000, just run:
`.venv\Scripts\fastapi.exe dev .\main_app.py`
or even `.venv\Scripts\fastapi.exe dev main_app.py --port 8001` if the port 8000 is occupied.

The main UI (HMI) is contained in the index.html file and it is served in the root.
So just go to localhost:8000 in your browser to view the index.
To view FastAPI's Swagger UI instead, visit localhost:8000/docs.

# Deploying the Beacon Client API in development mode
To deploy the RSE FastAPI on localhost:8000, just run:
`.venv\Scripts\fastapi.exe dev .\beacon_client_api_main.py`
This API includes the /beacon router as well as routers for the Beacon Proxy Server to
use and communicate with to consult the state of the beacon/rse device or even synchronize data.

# Deploying the RSE FastAPI in development mode
To deploy the RSE FastAPI on localhost:8000, just run:
`.venv\Scripts\fastapi.exe dev .\rse_api_main.py`
This API includes only the /beacon router only

# Web and GUI front-end development
All the files for the multiple Web and GUI frontends are located in the `fronts/` directory.
They are split in `web/` and `gui/` directories for clarity.

# Using PIP to install packages in the venv
To install packages, just run:
`.venv\Scripts\python.exe main.py`

# Test BacL2 Beacon
The `Test_BacL2_beacon` beacon, shown in the `beacon_manager_config.json` config file uses a Virtual COM port.
To set it up in Windows, use the Null-modem emulator (com0com) serial port driver.
Use its `setupg` utility to manage the virtual COM ports.