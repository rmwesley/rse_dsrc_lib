# TODO: bugs to fix

The items come from a code read, not from test runs. `check` marks an item that needs a spec or hardware check
before you fix it.

Priorities:
- **P1**: crashes, hangs, or loses transaction data.
- **P2**: runs, but gives wrong results.
- **P3**: dead code and cleanup.

Not reviewed: `bac_l7/gea_bcm_dll_wrapper.py`, `fronts/`, `snippets/`, `check_derived_keys.py`.

Library refactor and new features: see [Library roadmap](#library-roadmap) at the end of this file.

---

## P1: crashes, hangs, data loss

### Transaction loops and startup
- [ ] **Loops raise NameError.** `loop_set_mmi_bool` is read as a global, but it is never defined at module level.
  Read `self.loop_set_mmi_bool` instead.
  [efc_application.py:106](dsrc_l7/efc_application.py#L106), [efc_application.py:139](dsrc_l7/efc_application.py#L139)
- [ ] **The default-TD loop loses the default TD.** `get_current_toll_domain()` returns the last TD the loop set
  (the last extra TD), not the default TD. Read the default TD from `tc_default_td_value_handler`.
  [efc_application.py:126](dsrc_l7/efc_application.py#L126)
- [ ] **`keep_looping = False` in the `except` blocks is a local variable**, so the loops never stop.
  [efc_application.py:85](dsrc_l7/efc_application.py#L85), [efc_application.py:116](dsrc_l7/efc_application.py#L116)
- [ ] **FastAPI startup fails.** `RseInitService.start` awaits the sync `build_and_init_rse_app()`, which it calls
  without `beacon_name`. That function calls `asyncio.run` inside the running loop. On failure, `stop()` calls
  `dsrc_l7_rse.change_trx_mode`, which no longer exists as a module function. The app it builds is also thrown away.
  [dsrc_l7_rse_service.py:14](dsrc_l7/dsrc_l7_rse_service.py#L14), [dsrc_l7_rse_service.py:26](dsrc_l7/dsrc_l7_rse_service.py#L26), [dsrc_l7_rse.py:838](dsrc_l7/dsrc_l7_rse.py#L838)
- [ ] **`asyncio.run` runs inside code that may already be in a loop**: OPS1955 driver creation and
  `BacDriverManager`. [dsrc_l7_rse.py:107](dsrc_l7/dsrc_l7_rse.py#L107), [driver_manager.py:92](bac_l7/driver_manager.py#L92)

### Code not ported to `RseDsrcL7App`
- [ ] **`routers/beacon.py` is out of sync.** It imports `obu_dsrc_perso.dsrc_l7.dsrc_l7_rse` (another package) and
  calls module functions that do not exist (`create_dsrc_l7_rse_instance`, `initialize_transaction`, ...), without
  `await`. It also reads `settings/beacon_manager_config.json`, which does not exist. [beacon.py:7](routers/beacon.py#L7)
- [ ] **`dsrc_perso_l7.py` uses the old module-level API**: `dsrc_l7_rse.last_vst_value`, a two-argument
  `send_req_t_apdu_and_obtain_resp_t_apdu`, `init_and_close_transaction`, and `build_and_init_rse_app()` without
  arguments. It needs an `RseDsrcL7App` instance. [dsrc_perso_l7.py:26](dsrc_l7/dsrc_perso_l7.py#L26), [dsrc_perso_l7.py:54](dsrc_l7/dsrc_perso_l7.py#L54)
- [ ] **`get_ac_cr_key_ref_from_any_cardme_app` raises UnboundLocalError** when no CARDME app is found.
  [dsrc_perso_l7.py:89](dsrc_l7/dsrc_perso_l7.py#L89)
- [ ] **Callers do not match the new `initialize_transaction` return shape.** The uncommitted diff changed the
  return to `(bst_value, (choice, vst))`. `init_and_close_transaction_with_cb` still passes the tuple to its
  callback, and the return type hint still says `tuple[dict, dict]`.
  [dsrc_l7_rse.py:349](dsrc_l7/dsrc_l7_rse.py#L349), [dsrc_l7_rse.py:416](dsrc_l7/dsrc_l7_rse.py#L416)
- [ ] **SET.request is broken in three ways.** `self.t_apdu_container` is never set (AttributeError). `"SET_RQ"` is
  not a serializer selector. The value is wrapped twice (a `('set-request', ...)` tuple inside `encode`).
  [dsrc_l7_rse.py:595-643](dsrc_l7/dsrc_l7_rse.py#L595-L643)

### BAC L2 (serial)
- [ ] **Serial timeouts are set on the wrong object.** The code sets `self.timeout` on `BacHost`, not
  `self.serial.timeout`. As a result, the first ENQ read can block forever (pyserial default `timeout=None`), and
  `serial_rx_unblock_delay` is never applied.
  [bac_l2_host2beacon.py:225](bac_l2/bac_l2_host2beacon.py#L225), [bac_l2_host2beacon.py:249](bac_l2/bac_l2_host2beacon.py#L249)
- [ ] **Every response waits an extra 100 ms.** `_wait_for_transfer_req_from_dest` sleeps 0.1 s after every read,
  including successful ones. It also logs "No transfer request received" at INFO every time.
  [bac_l2_host2beacon.py:263-267](bac_l2/bac_l2_host2beacon.py#L263-L267)
- [ ] **A read timeout raises IndexError.** `read(1)` returns `b''`, and the code then reads `current_char[0]`.
  The 128-byte cap also truncates long frames silently (118 B of payload plus DLE escapes can exceed it).
  [bac_l2_host2beacon.py:397-400](bac_l2/bac_l2_host2beacon.py#L397-L400)
- [ ] **A frame with a bad CRC is returned after 8 failed retries.** Raise after the loop instead.
  [bac_l2_host2beacon.py:430-454](bac_l2/bac_l2_host2beacon.py#L430-L454)
- [ ] **An ENQ conflict drops the request.** `_send_request_message` gets `False` and never sends the message, so
  the caller waits for a response that never comes.
  [bac_l2_host2beacon.py:181](bac_l2/bac_l2_host2beacon.py#L181), [bac_l2_host2beacon.py:233-236](bac_l2/bac_l2_host2beacon.py#L233-L236)
- [ ] **`_wait_for_transfer_req_from_dest` returns `False` on EOT**, but the caller ignores the result and reads a
  message anyway. [bac_l2_host2beacon.py:188-189](bac_l2/bac_l2_host2beacon.py#L188-L189)

### Transaction flow and persistence
- [ ] **A bare `except:` in `initialize_transaction`** catches its own `BeaconManagerException`, and also
  `CancelledError` and `KeyboardInterrupt`. [dsrc_l7_rse.py:368-374](dsrc_l7/dsrc_l7_rse.py#L368-L374)
- [ ] **The leftover-close ECHO goes into the previous transaction's file.** `transaction_data_filename` still
  points to the old transaction when `send_close_transaction_echo` runs.
  [dsrc_l7_rse.py:326-328](dsrc_l7/dsrc_l7_rse.py#L326-L328)
- [ ] **A failed OBE check loses the T-APDU.** If `verify_obe` raises (no master keys, a KeyError on the PAN), the
  exception skips `add_t_apdu_data_to_transaction_data` and the transaction stays open.
  [dsrc_l7_rse.py:480-482](dsrc_l7/dsrc_l7_rse.py#L480-L482)
- [ ] **No transaction function closes on an exception.** An `ObuResponseTimeout` or `CommandRefused` partway
  through leaves the transaction open. The loops only catch `BstTimeout`, `AbortedTransaction` and
  `UnclosedTransactionException`. [dsrc_transactions.py:168](dsrc_l7/dsrc_transactions.py#L168)
- [ ] **The persistence search raises KeyError** when an `actionRequest` does not get an `actionResponse` back,
  and when a GET has no `attrIdList` (the field is OPTIONAL).
  [disk_transaction_persistence.py:79](dsrc_transactions/disk_transaction_persistence.py#L79), [disk_transaction_persistence.py:92](dsrc_transactions/disk_transaction_persistence.py#L92)

### Import time and config
- [ ] **Log folders are not created.** `logs/api_logs` and `logs/proxy_client_logs` must exist on a fresh clone,
  and `dsrc_perso_l7` depends on import order to get `beacon_logs`.
  [main_app.py:35](fastapi_apps/main_app.py#L35), [transactions_data_db_operations.py:20](services/db/transactions_data_db_operations.py#L20), [dsrc_perso_l7.py:20](dsrc_l7/dsrc_perso_l7.py#L20)
- [ ] **`set_toll_domain` at import crashes the whole app** when the default TD has no master keys. It also looks
  up the keys before it checks the config.
  [tc_manage_toll_domains.py:81-86](toll_charging_security/tc_manage_toll_domains.py#L81-L86), [tc_manage_toll_domains.py:108](toll_charging_security/tc_manage_toll_domains.py#L108)
- [ ] **Text settings are read without `.strip()`.** A trailing newline in `default_td.txt` or `beacon_name.txt`
  gives an unknown name.
  [tc_default_td_value_handler.py:11](toll_charging_security/tc_default_td_value_handler.py#L11), [driver_manager.py:47](bac_l7/driver_manager.py#L47)
- [ ] **`tc_td_config_loader.py` reads `settings/toll_domain_security_config.json`, which does not exist.** Nothing
  imports this module. Delete it, or fix it if you still need it.
  [tc_td_config_loader.py:9](toll_charging_security/tc_td_config_loader.py#L9)

---

## P2: wrong results

### DSRC L7
- [ ] **The BST `time` is off by the UTC offset.** `datetime.utcnow().timestamp()` treats the naive UTC datetime as
  local time. `check` ISO 14906 BST `time` (UNIX seconds, UTC). [dsrc_l7_rse.py:382](dsrc_l7/dsrc_l7_rse.py#L382)
- [ ] **The OBE auth keyRef does not match the request.** GET_STAMPED sends `operator_auk_ref` (default 111), but
  the check uses a hardcoded 115. `check` ISO 14906 GetStampedRq `keyRef`.
  [dsrc_l7_rse.py:200](dsrc_l7/dsrc_l7_rse.py#L200), [dsrc_l7_rse.py:732](dsrc_l7/dsrc_l7_rse.py#L732)
- [ ] **`SKIP_CONTRACT_DSRC_AUTH` does not work as intended.** It is a module global, but `main.py` sets it as an
  instance attribute that nothing reads. When it is `True`, `verify_obe_auth` returns `None`, so `authResult`
  becomes NULL. [dsrc_l7_rse.py:196](dsrc_l7/dsrc_l7_rse.py#L196), [main.py:66](main.py#L66)
- [ ] **`verify_obe_auth` assumes the PAN is in `attributeList[0]`.** It fails when attribute 32 is not first.
  [dsrc_l7_rse.py:191](dsrc_l7/dsrc_l7_rse.py#L191)
- [ ] **The RndRSE timestamp can be inconsistent.** Six separate `utcnow()` calls can straddle a minute boundary.
  The nonce also repeats within 2 s (`doubleSecs`). `check` the TD security spec (EN 15509 SessionTime).
  [dsrc_l7_rse.py:140-151](dsrc_l7/dsrc_l7_rse.py#L140-L151)
- [ ] **`send_close_transaction_setmmi_if_transaction_open` is inverted**: it closes only when no transaction is
  open. [dsrc_l7_rse.py:810](dsrc_l7/dsrc_l7_rse.py#L810)
- [ ] **`build_rse_app` raises UnboundLocalError** for any AID other than 1 or 20.
  [dsrc_l7_rse.py:819-828](dsrc_l7/dsrc_l7_rse.py#L819-L828)
- [ ] **The T-APDU UPER log file is always empty.** The logger level is INFO, but every call is `.debug`.
  [dsrc_l7_rse.py:35](dsrc_l7/dsrc_l7_rse.py#L35)

### ASN spec selection
- [ ] **Spec swaps have no effect.** `global efc_asn_compilation` in `dsrc_transactions.py` and
  `activate_compiled_spec` change variables that `dsrc_l7_rse` never reads.
  [dsrc_transactions.py:256](dsrc_l7/dsrc_transactions.py#L256), [dsrc_transactions.py:571](dsrc_l7/dsrc_transactions.py#L571)
- [ ] **The serializer ignores `asn_compile_filename`** and always loads `AXXESv1_2`.
  [dsrc_l7_uper_serialization.py:144](dsrc_l7/dsrc_l7_uper_serialization.py#L144)
- [ ] **`verify_obe` always uses `EfcDsrcGeneric.EfcContainer`, even for AID 20.** `check` whether the CCC attrList
  encoding differs. [dsrc_l7_rse.py:491](dsrc_l7/dsrc_l7_rse.py#L491)

### Transaction selection
- [ ] **`resolve_transaction_profile` never uses the TD's transaction type.** `'default'` always maps to
  `cardme_transaction`, so the TD's `default_transaction_type` is ignored. The `transaction_type_to_handler` map
  also expects keys such as `'CARDME'`, while the config holds handler names. The function never calls
  `set_toll_domain`, so it computes keys for the previous TD.
  [dsrc_transactions.py:480-528](dsrc_l7/dsrc_transactions.py#L480-L528)
- [ ] **`get_attributes_in_list` indexes a tuple as a dict.** `last_rs_t_apdu_val` is a `(choice, val)` tuple, so
  `['getResponse']` raises TypeError. The `except KeyError` branch reads the same key again.
  [dsrc_transactions.py:113-120](dsrc_l7/dsrc_transactions.py#L113-L120)
- [ ] **`get_all_attributes` does not pass `rse_app`.** [dsrc_transactions.py:138](dsrc_l7/dsrc_transactions.py#L138)
- [ ] **In `test_transaction`, `eid` is unbound** when `force_eid=None`. [dsrc_transactions.py:74](dsrc_l7/dsrc_transactions.py#L74)

### BAC L7 (Pertel / TGBV / OPS1955)
- [ ] **The "beacon stopped" check never fires.** It compares byte `[1]` (the error code) with an Enum member, and
  an int never equals an Enum member. The mode is byte `[2]`; compare it with `.value`.
  [dsrc_l7_rse.py:509](dsrc_l7/dsrc_l7_rse.py#L509)
- [ ] **The BeaconID is never read.** `update_beacon_id()` is never called, so the log always shows `000000000000`.
  [dsrc_l7_rse.py:512](dsrc_l7/dsrc_l7_rse.py#L512), [tgbv_bac_l7.py:17](bac_l7/tgbv_bac_l7.py#L17)
- [ ] **BST errors are ignored.** `t_apdu_containing_vst` is set even when the error byte is not 0, so the code
  decodes garbage as a VST. [pertel_bac_l7.py:185-189](bac_l7/pertel_bac_l7.py#L185-L189)
- [ ] **Command 0x17 strips 1 byte while 0x03 strips 2.** `check` the TGB doc (TGB_VOIE_DS_Ind2A).
  [pertel_bac_l7.py:322](bac_l7/pertel_bac_l7.py#L322)
- [ ] **The close-transaction log is inverted.** It warns "OBU timeout" when the code is not 0x09.
  [pertel_bac_l7.py:258-265](bac_l7/pertel_bac_l7.py#L258-L265)
- [ ] **Responses are not matched to command IDs.** The queue key is the requested ID, so a late 0x03 (VST) reply
  after a BST timeout is read as the 0x04 reply. Check `response[0]`.
  [bac_l2_host2beacon.py:165-191](bac_l2/bac_l2_host2beacon.py#L165-L191)
- [ ] **OPS1955 raises UnboundLocalError** when `release_command_config` is neither `UI` nor `ACn`.
  [ops1955_bac_l7.py:110-115](bac_l7/ops1955_bac_l7.py#L110-L115)
- [ ] **`close_and_update_beacon_driver` returns a coroutine that is never awaited**, and the caller throws the
  result away. [driver_manager.py:86](bac_l7/driver_manager.py#L86), [driver_manager.py:96](bac_l7/driver_manager.py#L96)
- [ ] **`RSE_DRIVERS_DIR.glob(...)` is always truthy**, so the "no driver config" check never fires.
  [driver_manager.py:32](bac_l7/driver_manager.py#L32)

### Toll-charging security
- [ ] **The code mixes two master-key dict shapes.** The loader gives `{ref: {'mk_hex_value', 'kcv_hex'}}`, but
  several functions call `bytes.fromhex` on `keys[ref]`, which is a dict.
  [tc_td_key_derivation.py:30](toll_charging_security/tc_td_key_derivation.py#L30), [:90](toll_charging_security/tc_td_key_derivation.py#L90), [:103](toll_charging_security/tc_td_key_derivation.py#L103), [:112](toll_charging_security/tc_td_key_derivation.py#L112), [:169](toll_charging_security/tc_td_key_derivation.py#L169)
- [ ] **`compute_ack_with_efc_cm_only` calls `bytes.fromhex` on a value that is already bytes.**
  [tc_td_key_derivation.py:58](toll_charging_security/tc_td_key_derivation.py#L58)
- [ ] **Undefined names**: `get_all_master_keysets` and `get_master_keys_with_device_contract_ref_on_td`. A dict is
  iterated without `.items()`.
  [tc_td_key_derivation.py:15](toll_charging_security/tc_td_key_derivation.py#L15), [:129](toll_charging_security/tc_td_key_derivation.py#L129), [:163](toll_charging_security/tc_td_key_derivation.py#L163)
- [ ] **`norm` is passed in the `td_name` position** of `force_compute_auk_with_efc_cm_and_auk_ref_only`.
  [tc_dsrc_auth.py:101](toll_charging_security/tc_dsrc_auth.py#L101)
- [ ] **The IT authenticator padding adds a full zero block when the input is already aligned** (the outer `% 8` is
  missing). It also has debug `print`s. `check` the IT spec. [tc_dsrc_auth.py:68](toll_charging_security/tc_dsrc_auth.py#L68)
- [ ] **`get_current_security_norm` returns `None` for an unknown profile**, so nothing raises.
  [tc_manage_toll_domains.py:56-61](toll_charging_security/tc_manage_toll_domains.py#L56-L61)

### GPS / GIS
- [ ] **A GPS update never reaches the running app.** The websocket writes `default_td.txt`, but
  `default_toll_domain_name` is loaded once at import.
  [rse_gps_sync_app.py:19](fastapi_apps/rse_gps_sync_app.py#L19), [tc_manage_toll_domains.py:12](toll_charging_security/tc_manage_toll_domains.py#L12)
- [ ] **`get_td_name_from_gps_coords` builds one polygon from all points.** This ignores `shape.parts` (multi-part
  zones and holes). It also re-reads the shapefile on every GPS message.
  [td_geometry_operations.py:18-20](toll_domain_gis_zones/td_geometry_operations.py#L18-L20)

### Data and sync
- [ ] **The sync start time is ignored within the start day.** sqlite stores a `datetime` parameter as
  `YYYY-MM-DD HH:MM:SS` (with a space), and the code compares it with ISO strings that use `T`. Naive local time is
  also compared with UTC. [db_metadata_persistence.py:96](dsrc_transactions/db_metadata_persistence.py#L96)
- [ ] **`position_info` is built even when the GNSS columns are NULL**, so the interpolation and delta code does
  arithmetic on `None` (HTTP 500).
  [transactions_data_db_operations.py:171](services/db/transactions_data_db_operations.py#L171), [dsrc_transaction_data.py:44](routers/dsrc_transaction_data.py#L44)
- [ ] **Paths depend on the working directory**: `transactions.db`, the GeoJSON output, `perso_tasks_dirpath`, and
  the `rse_management_app` static paths. Build them from `BASE_DIR`.
  [db_metadata_persistence.py:4](dsrc_transactions/db_metadata_persistence.py#L4), [load_td_gis_zones.py:37](toll_domain_gis_zones/load_td_gis_zones.py#L37)
- [ ] **File timestamps and DB timestamps use different clocks.** The filename uses local time and `creation_ts`
  uses UTC. [disk_transaction_persistence.py:49](dsrc_transactions/disk_transaction_persistence.py#L49)

### Concurrency (design, see "Decisions")
- [ ] **Blocking calls in async code.** `time.sleep` in the async loops and all serial I/O block the event loop.
  Under FastAPI, one transaction freezes every endpoint.
- [ ] **Shared pycrate objects.** The pycrate CHOICE objects are module singletons shared by the serializer,
  `verify_obe_auth` and the transaction code. Two concurrent requests overwrite each other's values.

---

## P3: dead code and cleanup
- [ ] No-op statement `self.bac_l7_driver.last_t_apdu_response_datagram`. [dsrc_l7_rse.py:458](dsrc_l7/dsrc_l7_rse.py#L458)
- [ ] The `except UnclosedTransactionException` around decoding can never trigger, and `t_apdu_val[1]` is wrong for
  dict values. [dsrc_l7_rse.py:472-478](dsrc_l7/dsrc_l7_rse.py#L472-L478)
- [ ] `verify_obe` stores `False` for responses that are not stamped. `None` ("not applicable") would be clearer in
  the JSON file. [dsrc_l7_rse.py:493](dsrc_l7/dsrc_l7_rse.py#L493)
- [ ] The log in `send_close_transaction_echo` says "SET_MMI". [dsrc_l7_rse.py:795](dsrc_l7/dsrc_l7_rse.py#L795)
- [ ] The `decode_jval` return type says `dict`, but it returns a tuple. [dsrc_l7_uper_serialization.py:77](dsrc_l7/dsrc_l7_uper_serialization.py#L77)
- [ ] `bytes.join(first_char, [second_char])` logs the wrong bytes. [bac_l2_host2beacon.py:375](bac_l2/bac_l2_host2beacon.py#L375)
- [ ] `BacHost.async_message_loop` is created and never used (except by the block helper).
  [bac_l2_host2beacon.py:152](bac_l2/bac_l2_host2beacon.py#L152)
- [ ] `routers/beacon.py` defines `shutdown` and `get_last_vst` twice, and `/reset-beacon` returns "shut down".
- [ ] In `tc_td_config_loader.assemble_device_contract_ref_hex_str`, `f'{efc_cm:12X}'` pads with spaces, and the
  error message says "too long" for an input that is too short.
- [ ] `ColoredFormatterWrapper.__init__` does not call `super().__init__()`. [main.py:32](main.py#L32)
- [ ] The duplicate `SKIP_CONTRACT_DSRC_AUTH` and `keep_looping` globals in `driver_manager.py` are unused.

---

## Decisions
1. **Transaction cleanup**: `initialize_transaction` becomes an async context manager. Its exit always sends the
   close (ECHO / release) and writes the transaction file, also on exceptions.
2. **No blocking code in async code**: no `time.sleep`, and serial I/O goes through `asyncio.to_thread` or an
   async serial layer.
3. **No shared pycrate state**: no module-level CHOICE singletons. Each transaction gets its own objects, or
   decodes and copies the value before the next call.
4. **No module globals for runtime state** (`loop_set_mmi_bool`, `keep_looping`, `SKIP_CONTRACT_DSRC_AUTH`, the
   compiled spec): they become attributes of `RseDsrcL7App` or of its config.
5. **Master-key shape**: `{ref: {mk_hex_value, kcv_hex}}`. The KCV is needed for key checks and by the other
   libraries. Tooling to import a key from its hex value: see `obu_dsrc_security/TODO.md`.

---

## Library roadmap

`rse_dsrc_lib` needs to be reworked into a true library. Apps live next to it: `rse_beacon_proxy_api`, `rse_beacon_proxy_web`,
`rse_dsrc_test_gui`, `rse_deployment`.

### Split
- [ ] Move `fastapi_apps/`, `routers/` and `services/db/` to `rse_beacon_proxy_api`.
- [ ] Move `fronts/web/` to `rse_beacon_proxy_web` and `fronts/gui/` to `rse_dsrc_test_gui`.
- [ ] Remove `fastapi`, `pymongo`, `pyshp` and `Shapely` from the library dependencies. They belong to the apps.
- [ ] Add a `pyproject.toml`.

### Config out of the library (requirement 5)
- [ ] Remove the import-time reads: `settings/td_transaction_config.json`, `settings/rse_drivers/*.json`,
      `default_td.txt` and `beacon_name.txt`. Pass these values to the constructors (`RseDsrcL7App(config=...)`).
- [ ] Remove the import-time log file handlers. A library only calls `logging.getLogger(__name__)`; the app
      configures the handlers and the levels.
- [ ] Do the same in `obu_dsrc_security`: the TD security config and the master-key path become arguments.

### Shared transaction service (used by both the API and the GUI)
Design and steps: [docs/concept_transactions.md](docs/concept_transactions.md). It replaces the global current TD,
`default_td.txt` and the three `EfcLoop` loops.
- [ ] `TransactionRunner`: runs one transaction by TD name, or with explicit settings (type, attributeIds,
      security level, AIDs, SET_MMI). It returns a result object, not only log lines.
- [ ] `Campaign`: loops on a `TdSchedule` (fixed TD, TD list, or a `TollDomainSource` such as the Beacon Proxy's
      geolocated `ProxyTdSource`), can be stopped, and emits one event per transaction. It writes the per-loop
      CSV (identifiers only).
- [ ] Remove the GPS/zone code (`fastapi_apps/rse_gps_sync_app.py`, `toll_domain_gis_zones/`): the TD from a
      position is decided in `rse_beacon_proxy` (`beacon_proxy.zones`) and handed over through `TollDomainSource`.

### Features
- [ ] Decode `VST.obeConfiguration.obeStatus` into a summary: the raw value in hex plus `battery_low: bool`.
      Log it at INFO for every VST, and at WARNING when the battery is low. Store it in sqlite.
      `check` the bit for each edition:
      ISO 14906:2011 = bit 5 of octet 1, `xxxB xxxx` → mask `0x1000` on the INTEGER;
      ISO 14906:2022 ASN = bit 6, `xxBx xxxx` → mask `0x2000`.
      See `C:\norms\_knowledge\02_efc_aid1.md` "Version traps". Make the mask configurable for each OBU model.
- [ ] If the battery is low, optionally close with SET_MMI "contact operator" (ISO 14906 §6.2.3).
- [ ] CARDME receipt phase: SET ReceiptData (attributes 33/34), after fixing `send_set_request` (P1).
- [ ] National profiles (TIS, VIA-T, ...): no norm notes exist yet in `C:\norms`. Run `doc-crystallize` on them
      before coding TD-specific behavior.
