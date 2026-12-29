# TGBV: finding its serial port

The TGBV has an RS232 port, so the PC reaches it through an RS232-to-USB adapter (ours is from StarTech). Windows gives the
adapter a COM number, which can change with another USB socket or another adapter.

## Two ways, chosen in `settings/rse_drivers/TGBV.json`
| `beacon_host_serial_config.port` | What happens |
|---|---|
| `"auto"` (default of a new install) | the lib looks for the beacon each time it opens the port, also after it was unplugged |
| a name, like `"COM1"` | that port is opened, nothing is searched |

Use a name when the search cannot work: a built-in RS232 port of the PC, two TGBVs on one PC, or another USB serial device
that must never receive a question. Existing installs keep the port in their own file. The other line settings (speed,
parity, stop bits) come from the file in both cases.

The code is separate: `TgbvBacL7._serial_config()` chooses, `bac_l7/tgbv_discovery.py` searches. A named port never reaches
the search.

## How "auto" works
1. **List the USB serial adapters.** Bluetooth, built-in and com0com ports are left out.
2. **Ask each one for the beacon's state** (command 01h: any mode, changes nothing). Only a reply with the right frame, the
   right CRC and the right command code counts.
3. **Take the one that answers.** None or several: an error that says what was found on each port and what to do.

**Why not recognise the adapter itself?** Windows shows the maker of its chip, not StarTech: ours says "Prolific USB-to-Serial"
(067B:2303), and that chip is in many cables. A replacement can have another chip. The beacon's answer stays the same.

Something that is not a beacon gets fewer than 100 single bytes (05h) and is left alone after about 2 seconds.

## Check it
Stop the beacon service (it holds the port), then from the parent folder of the repo:
```powershell
.\rse_dsrc_lib\.venv\Scripts\python.exe -m rse_dsrc_lib.tools.check_tgbv_port
```
