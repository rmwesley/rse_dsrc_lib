# OPS-1955: finding the BAC port automatically (design note)

Status: stage 1 built (2026-12-17). Goal: `OPS1955.json` no longer needs a hand-typed `COMx`.

## Sources

- **[PM]** Bed-47000000325-04, Programmer's Manual "API Layer7 & BAC Interface Specification", text extract
  `Bed-47000000325-04.pdfium.txt` (6209 lines). Cited as section, page and extract lines (Lnnn).
- **[CIM]** Bed-47000000154-03, Configuration & Integration Manual, OPS-1955 SW variant L7_IF (text extract).
- **[INS]** Ins-34026190010-05, Installation Manual OPS-1955 GT_IF & L7 (text extract).
- **[C0C]** com0com's own documentation as installed here: `C:\Program Files (x86)\com0com\ReadMe.txt` and the
  `setupc help` text (read from the strings in `setupc.exe` / `setup.dll`; `setupc` itself needs elevation).
- **[PC]** Read-only observations on this RSE host (registry, `netstat`, pyserial), 2026-12-17.
- The Kapsch PDFs are in `C:\dsrc_apps\dsrc_docs\09 - Documentation antenne\Kapsch OPS1955\`.

"Stated" = written in a source. "Inferred" = my conclusion, to be checked.

## 1. What is on the RSE host

Stated:
- The OPS-1955 L7_IF software is one Windows service ("Kapsch OPS-1955 Layer 7 CEN") that serves the device,
  plugged in by USB, to the host through local TCP and UDP sockets [CIM 1.1, p.11-12, L335-336].
- It has two host interfaces: L7 over Ethernet, and BAC over RS232. "If both components are located on the same
  PC, the interconnection can be realized using virtual serial ports" [CIM 1.2.2, p.13, L404-409]. The OPS
  "features a virtual and a real COM port on the host computer" [PM 2, p.107, L4113-4115].
- A transaction runs on one interface at a time: Ethernet transactions are refused while BAC is used, and the
  other way round [CIM 1.1 table, p.12; PM 2, p.107, L4139-4140].
- The service reads `Kapsch_OPS1955_config.ini`, default folder `C:\Program Files (x86)\Kapsch\OPS1955`
  [INS 2.3 step 14, p.29, L704-716]. Changes need a service restart [CIM 1.4.3, p.16]. `[BAC]` keys:
  `active` (true/false), `port`, `baudrate`, `parity`, `stopbits`; the documented example is `port = OPSCOM`
  [CIM 1.4.3, p.17, L570-580; INS p.29, L708-714].
- The BAC installer asks "which RS-232 COM port" the BAC host uses [INS 2.3 step 2 and 5, p.25-26, L656-666].
  No Kapsch document here names com0com.

Observed [PC]:
- Service key `HKLM\SYSTEM\CurrentControlSet\Services\Kapsch OPS-1955 Layer 7 CEN`, `ImagePath` =
  `"C:\Program Files (x86)\Kapsch\OPS1955\Kapsch_OPS-1955_Layer_7_CEN.exe" "...\OPS1955_fpga.bit" OPS-1955`.
  The ini sits next to the exe and has `[BAC] active = true, port = OPSCOM, 115200, even, 2`.
- com0com is installed (`C:\Program Files (x86)\com0com`) with two pairs:

  | id | PortName | other values | in SERIALCOMM |
  |---|---|---|---|
  | CNCA0 | OPSCOM | ExclusiveMode, HiddenMode | no |
  | CNCB0 | COM13 | PlugInMode=0 | yes (`\Device\com0com20`) |
  | CNCA1 | COM14 | | yes (`\Device\com0com11`) |
  | CNCB1 | COM15 | | yes (`\Device\com0com21`) |

  COM13 is the port in today's `OPS1955.json`. CNCA1/CNCB1 is a second pair (old sniffer snippets use
  COM14/COM15), so "take any com0com port" is wrong: discovery must start from the ini's port name.
- `python -m serial.tools.list_ports` (lib venv) lists COM1, COM3, COM10, COM12 only: **no com0com port at all**.
  `com0com.inf` installs the ports in class `CNCPorts`, not `Ports`; pyserial enumerates the `Ports` and `Modem`
  classes (inferred from pyserial's Windows code, check).
- The service listens on TCP 4997, TCP 4998 and UDP 4993 although BAC is active.

## 2. Question 1: finding the peer port through com0com

Stated by [C0C]:
- A pair has identifiers `CNCA<n>` and `CNCB<n>` ("install <n> ... a pair of linked ports with identifiers
  CNCA<n> and CNCB<n>"); output of one is input of the other (ReadMe, Introduction).
- `PortName=<name>` sets the port name; default is the identifier.
- `HiddenMode` hides a port "as it is possible for port enumerators"; `ExclusiveMode` hides it while it is open;
  `PlugInMode` hides it until the paired port is open.
- `setupc list` shows "for each port its identifier and parameters". `setup.dll` keeps the parameters under
  `System\CurrentControlSet\Services\<service>\Parameters\<identifier>` (its own key format string), which
  matches the registry here.

What each source gives:

| source | gives | pairing | usable by the beacon service |
|---|---|---|---|
| com0com registry `HKLM\SYSTEM\CurrentControlSet\Services\com0com\Parameters\CNCxn\PortName` | every port name, hidden ones too, keyed by identifier | yes: CNCA<n> <-> CNCB<n> | yes, plain read of HKLM (`winreg`, standard library) |
| `setupc list` | same, as text | yes | no: needs elevation (UAC prompt on this PC) |
| `HKLM\HARDWARE\DEVICEMAP\SERIALCOMM` | visible open-able COM names and kernel device names | no (device-name pattern `com0com1n`/`com0com2n` looks like A/B + n, undocumented: check) | yes, but misses hidden OPSCOM |
| pyserial `serial.tools.list_ports` | COM ports of class Ports/Modem | no | sees no com0com port here |

Most robust: the com0com `Parameters` registry key. It is written by com0com's own setup, names hidden ports,
holds the pair index, and needs no elevation. SERIALCOMM is only a cross-check that the peer name is a live
device. The steps:

1. Read `ImagePath` of the Kapsch service (Windows service registry layout), take the exe folder, read
   `Kapsch_OPS1955_config.ini` there.
2. Read `[BAC]`: `active` must be true; keep `port`, `baudrate`, `parity`, `stopbits`.
3. Read all `Parameters\CNC[AB]<n>` keys; name = `PortName`, else the identifier.
4. Find the identifier whose name equals `[BAC] port` (case-insensitive), swap A/B, return that port's name.

## 3. Question 2: confirming with a harmless probe

Stated [PM]:
- **DDE_CTR 02h**: allowed in all modes, "implemented for compatibility", the reply is 02h followed by 28 bytes
  of 00h; it changes nothing [PM 2.2.1 Table 106, p.118, L4389-4432; 2.2.3.2, p.121, L4506-4521].
- CD_MONITOR 01h reports state, mode and "transaction in progress", but only in STOP or MAINTENANCE
  [PM 2.1.10, p.117; 2.2.3.1, p.120, L4477-4505]. Not usable in TRANSPARENT.
- DDE_CONFIG 16h gives the version, but Table 106 says all modes and 2.2.3 says STOP/MAINTENANCE only
  (conflict, already noted in `ops1955_bac_l7.read_version_and_config`).
- Not harmless: CD_MODE 00h (changes mode, stops BSTs) [p.119], CD_CONFIG 15h (changes channel and baud rate
  at once) [p.121-122, L4522-4560], CD_RESET 65h [p.128, L4813-4850].
- USB unplugged: "on all BAC requests will be responded with return code 03h (Transceiver not o.k.)" [PM 2.3,
  p.132, L4995-5012].

So the probe is **DDE_CTR 02h**: it works in every mode, cannot disturb a running beacon, and a framed BAC reply
proves a BAC stack sits on the other end. Reply `02h + 28 x 00h` = OPS-1955 service up with the device; a reply
carrying 03h = service up, device unplugged (inferred from 2.3: the exact 02h reply layout in that case is not
stated, check).

How the lib sends it: `Ops1955BacL7.read_supervision` already sends 02h in TRANSPARENT. Two gaps in
`bac_l2/bac_l2_host2beacon.py` block a short probe:
- `BacHost.__init__` opens the port from `load_bac_l2_settings()`; a probe needs to open a given port.
- `_send_request_to_transfer_msg_to_dest` retries ENQ up to 255 times with T1 = 20000 / 115200 = 0.17 s each,
  about 44 s before it gives up. The probe needs a bound (e.g. 3 ENQ, under 1 s), passed by the caller.

Nobody answers ENQ on a com0com port whose peer is closed (service stopped), so the probe ends in that bounded
timeout, which is the right answer.

## 4. Question 3: the TCP/UDP route (no COM at all)

Stated [PM, CIM]:
- Part A "Layer7 Ethernet" is the main host interface of the OPS-1955 [PM 1, p.18]. Kapsch ships a host C
  driver, the `etc_*` API (`etc_Init`, `etc_Write`, `etc_Read`, `etc_Poll`, `etc_DeInit`, `etc_Version`,
  `etc_Keep_Alive`) [PM 1.2.1-1.2.8, p.25-34, L899-1225]. For the OPS, `etc_Init(ipAddress, dsrcTxPortNo,
  dsrcRxPortNo, trxPortNo, licPortNo, blockingRead)`: DSRC over UDP, TRX and LiC commands over TCP, `localhost`
  when on the same PC [PM 1.2.2, p.26-27, L944-993]. The DLL is `licetc_gen.dll` (32-bit) with
  `licetc_gen.h` in the Development folder of the driver package.
- Ports: UDP 4993/4994 (DSRC, interface 3), TCP 4997 (TRX, interface 4), TCP 4998 (LiC, interface 5), logs
  11112-11115; the host is the client [CIM 1.3 Table 6, p.14, L420-446]. Ini keys `[TRX] port`, `[LIC] port`,
  `[DSRC] RX_port / TX_port`; empty = these defaults [CIM 1.4.3, p.16-17].
- Appendix A1: "When the Layer7 driver cannot be used for any reason", the wire protocol can be implemented
  directly [PM 3.1, p.133, L5019-5025]. It is fully given: GMS2 header (class 2 bytes, length 4 bytes
  big-endian, type 2 bytes), class 0x100F, types 0x1301-0x1304 on interface 3 and 0x1401 / 0x1501 on 4 / 5
  [L5026-5113]; inner structure (version 3, padding 1, class 1, instance 1, message id 2, length 2, data)
  [Table 143, p.135, L5114-5162]; interface 3 adds a 4-byte sequence number with ACK/NAK and retransmission,
  max 2048 bytes; DSRC downlink carries 3 control bytes (flow control priority, LID, flow control), uplink 1
  (LID) [p.135-137, L5140-5266]; byte-level examples and a full setup trace [3.1.5-3.1.7, p.144-154] and an
  init sequence [A2, p.155-160, L5971-6205].
- **It is not the BAC message set.** L7 uses LiC 24xx/27xx, TRX 14xx and DSRC 0-18 messages
  (Get/Set/Action_Request per Link_ID, Notify_Application_Beacon, Ready_Application) [PM 1.3.1, p.35-37];
  BAC uses CD_* commands carrying LSDUs [PM 2.2]. Some L7 messages must not be used together with BAC
  [PM 2, p.107, L4128-4137].
- Harmless L7 probes exist: Read LiC Version (2772) and Echo [PM 1.3.2.26-27, p.61], Read TRX ID [1.3.3.9,
  p.71].

Inferred:
- A pure-socket transport is implementable from the manual, but it is a **new driver**, not a new transport under
  the BAC driver: the beacon then owns link ids and the BST/VST cycle, the host sends T-APDUs per LID. That is a
  different split than BAC (`CD_WAKEUP` / `CD_OBE` / `CD_END`), and the TGBV has no such interface.
- No document in the Kapsch set describes a separate "TCP wrapper" for BAC. What Kapsch offers over TCP is
  this L7 Ethernet interface (and, in the GT_IF variant, the Generic Tolling Interface on TCP 4999). The
  changelog line "v02.18 Added BAC interface support" (driver `readme.txt`) suggests BAC was added on top of the
  same L7 stack. So the "wrapper that hides the COM logic" is most likely the L7 Ethernet API itself. The
  `kapsch_tcp_ip_config.tcp_port: 10001` in `OPS1955.json` feeds the GEA BCM DLL's IP init
  (`gea_bcm_dll_wrapper.py`, removed 2026-12-23), not a Kapsch interface (check where 10001 came from).
- Nothing to discover on that route: `127.0.0.1` and the ports from the same ini (or defaults).

## 5. Question 4: recommendation

**Stage 1 (do now): `port: "auto"` = com0com discovery from the Kapsch ini, confirmed by DDE_CTR 02h.** Small,
standard library only (`winreg`, `configparser`), keeps the working BAC driver, follows COM renumbering at every
start. An explicit `"COMx"` keeps working as today.

**Stage 2 (only if com0com must go): an L7 Ethernet driver** from [PM Part A + Appendix A1], as a separate
driver next to `Ops1955BacL7`, chosen by `chosen_communication_mode`. Not needed for port discovery.

### Library API (stage 1)

New module `rse_dsrc_lib/bac_l7/ops1955_discovery.py`, standard library only, one job per function:

```python
KAPSCH_L7_SERVICE = "Kapsch OPS-1955 Layer 7 CEN"
KAPSCH_INI_NAME = "Kapsch_OPS1955_config.ini"

@dataclass(frozen=True)
class KapschBacSettings:          # the [BAC] section
    active: bool
    port: str                     # e.g. "OPSCOM"
    baudrate: int
    parity: str                   # pyserial letter: "E", "O", "N"
    stopbits: float

def kapsch_ini_path(service_name: str = KAPSCH_L7_SERVICE) -> Path: ...
def read_kapsch_bac_settings(ini_path: Path) -> KapschBacSettings: ...
def com0com_port_names() -> dict[str, str]: ...            # {"CNCA0": "OPSCOM", "CNCB0": "COM13", ...}
def com0com_peer_name(port_name: str, names: dict[str, str]) -> str: ...
def ops1955_host_serial_config(bac: KapschBacSettings, peer: str) -> dict: ...  # pyserial kwargs
```

The caller shows the order (no function does two jobs):

```python
ini = kapsch_ini_path()
bac = read_kapsch_bac_settings(ini)
peer = com0com_peer_name(bac.port, com0com_port_names())
serial_config = ops1955_host_serial_config(bac, peer)
```

Probe, in `bac_l7/ops1955_bac_l7.py`:

```python
async def answers_as_ops1955(host: BacHost, timeout_s: float = 1.0) -> bool: ...   # DDE_CTR 02h
```

Built (stage 1):
- `BacHost._serial_config()` returns the settings' pyserial arguments; `Ops1955BacL7` overrides it with
  `resolve_serial_config`, which discovers the port for `"auto"`.
- Instead of the probe, `check_service_running` reads the service state (`sc query`, no admin rights): a stopped
  service leaves its end of the pair closed.
- `tools/check_ops1955_port.py` prints each step.

Still TODO (TODO.md, "BAC L7"): a caller-given ENQ retry bound (today a fixed 255, about 44 s on a silent
port), then the DDE_CTR 02h probe above.

Settings file then holds:

```json
"beacon_host_serial_config": { "port": "auto" }
```

With `"auto"`, baud rate, parity and stop bits come from the Kapsch ini too. Line settings also written in the
JSON must match the ini, so the two ends cannot disagree; the shipped file keeps them, so rse_remote's installer
`--com-port` (which only swaps the port text) still gives a working named port. `"COM13"` plus line settings =
no discovery.

### Failure messages

Each names what was checked and what to do:

- `OPS1955 port auto: service "Kapsch OPS-1955 Layer 7 CEN" is not installed. Install the OPS-1955 Layer 7
  software with the BAC interface, or set beacon_host_serial_config.port to a COM port.`
- `OPS1955 port auto: <ini path> not found next to the service program.`
- `OPS1955 port auto: [BAC] active is not true in <ini path>. Set active = true and restart the service.`
- `OPS1955 port auto: com0com is not installed (no HKLM\SYSTEM\CurrentControlSet\Services\com0com\Parameters).`
- `OPS1955 port auto: the service's BAC port "<name>" is not a com0com port. A real serial cable cannot be
  found automatically: set beacon_host_serial_config.port by hand.`
- `OPS1955 port auto: com0com port <id> ("<name>") has no peer <peer id>.`
- `OPS1955 port auto: <peer> is open in another program.`
- `OPS1955 port auto: <peer> (com0com peer of <name>) did not answer DDE_CTR 02h within 1.0 s. Is the service
  "Kapsch OPS-1955 Layer 7 CEN" running?`
- `OPS1955: service answers on <peer> but reports "transceiver not OK" (03h). Is the OPS-1955 plugged in by USB?
  (Bed-47000000325-04 2.3)`
- `beacon_host_serial_config differs from the Kapsch service's [BAC]: baudrate 9600 (Kapsch ini: 115200). Make
  OPS1955.json match it.`

## 6. Getting the Kapsch install into this state

Adding the BAC interface (Layer7 + BacInterface) to an installed Kapsch product, and putting back a missing
[BAC] section, is RSE host setup, not beacon code: rse_remote's `docs/kapsch_ops1955_setup.md` and its
`tools/kapsch_ops1955_setup.py`. `check_ops1955_port` above tells when the host is ready.

## Open questions (need Kapsch documents)

1. Answered: the Kapsch installer installs com0com. Its MSI ("Kapsch OPS1955 CEN Installation" 03.01.00.84.3,
   the copy Windows keeps after installing) holds `com0com_32_setup.exe`, `com0com_64_setup.exe` and
   `com0com_install.bat`, features `Files_BacCom0Com_32/64`, the `BAC_INTERFACE` property and an
   `UninstallCom0Com` action; on this PC com0com 2.2.2.0 was last written the day of the Kapsch install. The
   batch file (which likely names OPSCOM) is in the MSI's compressed CAB and is not kept on disk, so the name
   and the CNCA0 slot are not proven: discovery reads them instead of assuming them.
2. The "TCP wrapper": which document (number) describes it, and is it Kapsch's? Not in this document set.
3. The exact BAC reply to DDE_CTR 02h when the OPS is unplugged (2.3 says 03h on all requests, but 02h has no
   return-code byte).
4. DDE_CONFIG 16h: all modes (Table 106) or STOP/MAINTENANCE only (2.2.3)?
5. Can a LiC request on TCP 4998 (e.g. Read LiC Version) run while BAC is in TRANSPARENT without disturbing it?
   [CIM] only states that transactions are exclusive.
