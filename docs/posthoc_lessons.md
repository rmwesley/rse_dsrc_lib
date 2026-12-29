# PostHoc: what we do not copy

PostHoc is Kapsch's personalisation tool. Our tools exist to be **simple and easy to maintain**; this page says what goes
wrong in PostHoc and which rule each failure gives us. It holds for every tool of ours that touches a device: beacon, OBE,
SAM card, scanner, printer.

Sources: **[W]** Wesley, from using it (2026-12-29). **[M]** installation manual 8633 803-098 v6.2, by section.
**[O]** operator's manual 8633 803-109 v6.2. Both are in `C:\specs\applications\posthoc\`.

## What goes wrong
| Failure | Source |
|---|---|
| The barcode scanner must be in serial mode, on a fixed COM port. Another port or an unplugged scanner crashes the whole tool | [W], serial mode: [M 4.9.1] |
| The HobIT (Kapsch 5310, `HobitDeviceSettings`) needs a second fixed COM port. The error names a `COMx`, not which of the two devices is missing | [W] |
| Which port belongs to which device is only shown in a hidden window: Ctrl+Alt+F9, then C F G. The manual calls it "intentionally a little bit difficult to open" | [W], keys: [M 7.1] |
| OBUs with other firmware can land on another COM port. The manual's answer: force the port number by hand in the Device Manager | [M 13.5] |
| It is "intentionally" designed not to show detailed errors to the operator: they see "Personalization failed!", the cause is in a log | [M 13.1] |
| After an error late in the personalisation, the next try says "This device seems to have been personalized already!" | [M 13.1] |
| Another program that holds the scanner: nothing happens, and the operator must guess why | [O 3.3.1] |
| One program also does orders, labels, two printers and UPS shipments. At the first start the manual expects an error about the shipment printer, and the right printer name is copied out of that error | [M 4.7, 4.8, 7, 7.1] |
| The working rule becomes "don't touch it if it works" | [W] |

## Our rules
1. **Find a device by what it is, never by a port number.** Ask Windows for its USB identity, or ask the device itself. A
   port number is only a manual override.
2. **Unplugged is normal.** Say it, wait, and go on when it is back. No crash, no restart by hand.
3. **An error says which device, what was expected, what was found and what to do.** Shown to the person in front of
   it, not only in a log. "TGBV not found: no USB serial adapter on this PC. Plug it in; I keep trying." and not
   "could not open port 'COM1'".
4. **One missing device stops only what needs it.** Without a printer, an OBE can still be personalised.
5. **No hidden settings.** The app shows which device it uses and where it found it.
6. **Do not need a device that is not needed.** A scanner in keyboard mode types into a field like a person: no port, no
   driver, and a person can type the number when it is broken.
7. **One job per program.** Personalisation, labels and shipping are separate programs that pass data. Shipping never
   comes into the personalisation.
8. **Doing it again is always safe**, and finishes what was interrupted ([design](kapsch_personalisation_design.md)).
9. **Few dependencies.** Each one is one more thing that breaks and that someone must understand.

A new feature that breaks a rule needs a written reason.

## Where we stand
| Device | Found by itself? | Unplugged and back? | Clear error? |
|---|---|---|---|
| OPS1955 | yes ([how](ops1955_port_discovery.md)) | not checked; a stopped one is not noticed ([TODO](../TODO.md)) | yes, when its port is not found |
| TGBV, port `"auto"` | yes ([how](tgbv_port_discovery.md)) | yes, on any port | yes |
| TGBV, port `"COM1"` | no: a person chose the port | yes, if it comes back on the same port | no: the bare text of pyserial |
