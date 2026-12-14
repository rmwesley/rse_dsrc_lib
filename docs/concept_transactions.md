# Concept: toll domains, transactions and campaigns

Target design of the library's transaction layer. The code does not follow it yet; the steps at the end get there.
Apps (`rse_beacon_proxy`, the test GUI) are written against this design already.

## What is wrong today
- **One global "current TD"** (`tc_manage_toll_domains.set_toll_domain`). Every transaction function, the key
  lookup and the persistence read it, so the TD of a transaction is whatever ran last.
- **The default TD comes from `settings/default_td.txt`, read at import.** A GPS update writes the file and never
  reaches the running app.
- **`EfcLoop` has three loop methods** (`loop_transactions`, `loop_transactions_on_toll_domains`,
  `loop_transactions_with_default_td_and_extra_tds`). Each mixes three things: which TD comes next, how to loop,
  and how to stop. Their stop flags are local variables, and the "default + extras" loop loses the default TD.
- **Transactions do not always close**: an exception partway leaves the OBE session open.

## The design: four separate pieces

| Piece | Answers | Shape |
|---|---|---|
| `TollDomainProfile` | what a TD is | frozen dataclass, loaded from config once, validated at start |
| `TransactionRunner` | how one transaction runs | `await runner.run(profile, set_mmi=...) -> TransactionResult` |
| `TdSchedule` | which TD comes next | `schedule.next_td() -> str`, pure, no I/O except a `TollDomainSource` |
| `Campaign` | how to loop and stop | runner + schedule + pause + `asyncio.Event` to stop |

### TollDomainProfile
```python
@dataclass(frozen=True)
class TollDomainProfile:
    key: str                        # config key: "TIS", "TIS_VL", "VIA-T2", "EasyGo", ...
    label: str                      # short name for display, may be empty
    name: str                       # detailed name for display, may be empty
    transaction: str                # registered transaction name, e.g. "cardme_transaction"
    security_norm: str              # "EN15509" | "TIS_decimal"
    security_level: int             # 0 | 1
    mand_applications: tuple[int, ...]
```
`load_profiles(config, transactions) -> dict[str, TollDomainProfile]` (by key; `transactions` = the registered
names) lives in `toll_charging_security/td_profiles.py`. It replaces the `td_transaction_config.json` reads at
import. An unknown transaction or security norm fails at start, not mid-campaign.

### TransactionRunner and TransactionContext
```python
runner = TransactionRunner(rse_app, CTX_TRANSACTION_REGISTRY)
result = await runner.run(profiles["TIS"])      # set_mmi=True to make the OBE beep
```
- `KeyStore` (`toll_charging_security/key_store.py`: `knows_contract` and `master_keys`, by TD key and contract ref)
  is injected into `RseDsrcL7App`; `load_key_store()` wraps
  `obu_dsrc_security` with the master-key path given as an argument.
- `async with rse_app.transaction(profile) as ctx:` sends BST (AIDs from the profile), reads the VST, and **always**
  closes (ECHO / release) and writes the transaction file on exit, also on exceptions and cancellation.
- Transaction functions get `ctx` (RSE app, profile, VST, EID), never a module global:
  `async def cardme(ctx: TransactionContext, set_mmi: bool) -> None`.
- `TransactionResult` (`dsrc_l7/transaction_runner.py`): td, transaction, outcome (`ok`, `no_obe` for a BST timeout,
  `aborted`, `error`), uuid, VST summary (manufacturer/class, raw obeStatus, EFC-CM), `obe_authentic` and
  error text. `run()` does not raise, except on a cancellation or an unknown transaction name.
- `obe_authentic`: `True`, `False` or `None` (not checked). An `ok` transaction can have an invalid OBE.
- Still missing in the result: `battery_low` (its bit depends on the ISO 14906 edition) and `td_decision` (who chose
  the TD, with `Campaign`).

### TdSchedule and TollDomainSource
The TD is chosen **before** the BST: the BST's AIDs and the keys depend on it. A schedule is asked once per
transaction.
```python
class TollDomainSource(Protocol):          # anything that knows the TD now (GPS, operator, test plan)
    def current_td(self) -> str: ...

class TdSchedule(Protocol):
    def next_td(self) -> str: ...

FixedTd("TIS")                              # one TD
Cycle(["TIS", "DE", "CH", "BE"])            # round robin (today: loop_transactions_on_toll_domains)
FromSource(source)                          # ask a TollDomainSource each time (geolocated TD)
Interleave(FromSource(source), Cycle(["TIS"]), every=3)   # source, source, TIS, source, source, TIS...
```
The library ships the protocol and `FixedTd`; no GPS, HTTP or shapefile code. The geolocated source lives in
`rse_beacon_proxy`: `beacon_proxy.handover.ProxyTdSource` (standard library only, works in 32-bit Python) reads
the TD the Beacon Proxy client decided from its zones and position.

### Campaign
```python
stop = asyncio.Event()
campaign = Campaign(runner, FromSource(ProxyTdSource(fallback_td="TIS")), profiles, pause_s=3.0, set_mmi=False)
async for result in campaign.run(stop):     # one TransactionResult per transaction
    log_result(result)
```
- Stops between transactions when `stop` is set, also during the pause; cancellation is safe because the runner always closes.
- A TD the schedule returns that has no profile gives an `error` result and the campaign goes on.
- Not done yet: the per-loop CSV (identifiers only), as in the roadmap.

## What goes away
`tc_default_td_value_handler.py`, `settings/default_td.txt`, `set_toll_domain` / `reset_toll_domain` /
`update_default_toll_domain` and their globals, `EfcLoop` and its three loops, `fastapi_apps/rse_gps_sync_app.py`,
and `toll_domain_gis_zones/` (ported to `rse_beacon_proxy` as `beacon_proxy.zones`).

## Steps (one commit each, tests green before each)
- [x] `TollDomainProfile` + `load_profiles`; check a config with `tools/show_td_profiles.py`.
- [x] `KeyStore` protocol, injected into `RseDsrcL7App`.
- [x] `obu_dsrc_security` reads the master keys from a path given as an argument, not at import. Importing
  `dsrc_l7` still loads the default keys, until `tc_manage_toll_domains` goes away (last step).
- [x] `rse_app.transaction(profile)` async context manager and `TransactionContext`; check it on a beacon with
  `tools/check_transaction_close.py`. `tc_single_transaction` has the same guard until every function is ported.
- [x] Port `cardme_transaction` (also PISTA) and `tis_vl_transaction` to `(ctx, set_mmi)`, with `@ctx_transaction`.
- [x] Port the CCC ones.
- [ ] Port or drop `kapsch_system_element_transaction` (EID 0, no contract, used by no TD), then delete
  `@dsrc_transaction` and the old path in `tc_single_transaction`.
- [x] `TransactionRunner` + `TransactionResult`; check the outcomes without a beacon with
  `tools/check_transaction_runner.py`, and on a beacon with `tools/run_transactions.py`.
- [x] `TollDomainSource` and `TdSchedule` (`dsrc_l7/td_schedules.py`); check them with `tools/check_td_schedules.py`.
- [x] `Campaign` (`dsrc_l7/campaign.py`); check it without a beacon with `tools/check_campaign.py`, and on a beacon with
  `tools/run_campaign.py`.
- [ ] Per-loop CSV of a campaign.
- [x] `main.py` uses `Campaign`.
- [ ] The apps use `Campaign`; delete what "What goes away" lists.
