# BAC L2: resynchronising the line after a failed exchange

Status: built (2026-12-18). Code: `bac_l2/bac_l2_host2beacon.py`.

## The incident (TGBV on PCP-5CD0283281, 2026-12-17)

From `C:\ProgramData\rse_dsrc_lib\logs\beacon_logs\261217_bac_l2.log`:

1. Until 18:55 the beacon service's 5 s status polls (`01h`, `02h`) work.
2. 18:55:21: the `02h` reply arrives with a good CRC, but its reception takes 91 ms (about 5 ms normally). The
   host sends its ACK; the beacon resends the message anyway, so for the beacon the ACK came too late.
   `_receive_eot_char` then gets a non-EOT char and raises, without a log line.
3. 18:55:27: the next poll reads that resent reply, byte by byte, as the answers to its ENQ
   (`02 F3 E2 E0 8E ...`). From then on the beacon's retries pile up in the input buffer.
4. 18:57:54: one read finds hundreds of queued ENQs, then an ACK where a message should start: "ENQ conflict",
   then "Message did not start with DLE/STX: 0x06".
5. Every exchange after that starts from that junk. The polls and the "Read configuration" commands fail for
   40 minutes, until the beacon service restarts.

Likely trigger: a short stall of the RSE host (heavy disk and CPU work at that time). The TGBV settings give the
BAC L2 timers 1000 bit-times (`SOURCE_MAX_RESPONSE_MAX_UNIT_INTERVALS`, `DEST_MAX_REQUEST_MAX_UNIT_INTERVALS`):
8.7 ms at 115200 baud, 17 ms for the EOT. One Windows hiccup is enough to miss them.

## The bug

One missed exchange should cost one failed command. It costs everything after it, because nothing clears the
line: bytes left from the failed exchange (resent messages, the beacon's repeated ENQs) are read as the start of
the next one, which fails too and leaves more bytes behind.

## The fix

New functions, each with one job; the existing exchange functions keep their logic.

1. `BacHost._drain_line(quiet_s) -> bytes`: reads and drops whatever arrives until a whole `quiet_s` read
   returns nothing; returns the bytes dropped. At most `MAX_DRAIN_ROUNDS` (40) reads, so a beacon that never stops
   talking cannot hang the host (10 s at 0.25 s).
2. `BacHost._resync_line()`: drains with a quiet window of `max(T1 + T2, RESYNC_MIN_QUIET_S)` (0.25 s; the
   TGBV's T1 + T2 is 17 ms, shorter than the beacon's retries), then logs a WARNING with the count and the first
   64 bytes dropped: "Line resynced after a failed exchange, N bytes dropped: 0x...".
3. `send_command_and_await_response` calls `_resync_line()` when the exchange raises any `Exception`, then raises
   it again: the command still fails, the next one starts on a quiet line. A failed command costs 0.25 s more.
4. `_receive_eot_char` logs an ERROR with the char that came instead of the EOT (empty: nothing within T1 + T2).

Tests: `tests/test_bac_l2_resync.py` replays the incident's junk (the resent `02h` reply, 300 ENQs, an ACK) on a
fake serial port; no beacon needed.

On the RSE host: a resync shows as the WARNING above in `logs\beacon_logs\<date>_bac_l2.log`. The running beacon
service keeps the old code until it restarts.

Not in this fix:
- Wider TGBV timers: `check` the allowed T1 / T2 range in TGB_VOIE_DS_Ind2A before changing the settings.
- Matching replies to command IDs (TODO.md, "Responses are not matched to command IDs"): a different bug, a late
  reply read as the answer to the next command.
