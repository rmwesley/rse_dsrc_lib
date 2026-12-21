# Beacon drivers: where vendor code lives

A generic library is one whose **users do not see the vendor**. It still contains vendor code: that code has to live
somewhere, once. An operating system ships the printer drivers so that a text editor needs none; this library ships
the beacon drivers so that an app needs none.

## Where does a line of code go?
1. **Would a toll charging app need the same line?** Yes: this library. No (when to send it, to whom, its history, a
   page): the app.
2. **Would it change with another beacon model?** Yes: that model's driver in `bac_l7/`. No: `dsrc_l7/`.
3. **Is it about installing the beacon's PC?** The setup tool, not the library.

| Layer | Knows the vendor? |
|---|---|
| an app (rse_remote, toll charging, Go/NoGo) | no: it names the beacon once, in its configuration |
| `dsrc_l7/`: BST, VST, transactions | no: it calls the driver |
| `bac_l7/`: one driver class per model | yes, that is its job |
| `bac_l2/`: the serial link | no |

## Rules
- **Ask the driver, never test the name.** `if beacon_name == 'TGBV'` outside `bac_l7/` is a leak: the driver should
  answer that question itself.
- **Share the meaning, not the bytes.** `reset_beacon` is `1Eh` on the TGBV and `65h` on the OPS1955, which also loses
  its DSRC settings and gets them back from its driver. One name, as a person wants one thing: a beacon ready again.
- **The interface is only what our code calls**, about five methods. It is not a model of everything a beacon can do.
- **What only one beacon has is described, not generalised**: its driver lists it in `COMMANDS`, and an app shows the
  list without understanding it. A beacon that lacks a command does not list it; it never ignores it silently.
- **No interface before the second real case.** Two drivers show what is common; one only lets us guess.
- **A new model = one driver file and one line in `RSE_DRIVERS`.** If it takes more, something leaked.

Not there yet: see [TODO.md](../TODO.md), "Do first: vendor code outside the drivers".

## Find a leak
Any hit is one, except imports and `RSE_DRIVERS`:
```powershell
git grep -nE "== '(TGBV|OPS1955)'|\._pertel_|kapsch_set_config" -- dsrc_l7
```
