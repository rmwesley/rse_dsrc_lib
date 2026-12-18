# BAC: matching replies to commands (design note)

Status: built (2026-12-18), tested on the TGBV. Code: `bac_l2/bac_l2_host2beacon.py`, `bac_l7/pertel_bac_l7.py`.
Follows [bac_l2_resync.md](bac_l2_resync.md). TODO.md items it closes: "Responses are not matched to command
IDs" (BAC L7, done) and probably "The transaction right after a BST timeout also times out" (`check`).

## How BAC works

- **L2 is a symmetric link, not request/response.** Either station starts a transfer with ENQ; on a conflict the
  beacon is the primary station and goes first [TGB_VOIE_DS Ind2A 4.1.1.6.1]. A frame is DLE STX, content,
  DLE ETX, CRC-16; the receiver ACKs it (or NAKs a bad CRC) and the sender ends with EOT. A sender that gets no
  ACK in time sends the frame again. So repeated frames and frames the beacon starts on its own are normal.
- **L7 is request/response.** The host sends one command; the reply is the command code, the return code
  ("cr"), then data only when cr = `00h` [Ind2A 4.1.2.5 p.35] (`02h` has no cr, DEV-BAC-003). The first byte
  of a reply names the command it answers: no message id is needed while one command is pending at a time.
- **The VST is the beacon's own timing.** `03h` starts the BST; the `03h` reply (the VST) comes whenever an OBE
  answers, so the host waits for it with no timeout (`_pertel_start_bst_emission_and_await_vst`).

## What the code does today

`BacHost.send_command_and_await_response` runs one whole exchange in a row: ENQ, our frame, ACK, EOT, then waits
for the beacon's ENQ and reads **the next frame as the answer**. The queue it puts the frame in is keyed by the
command we sent, not by the frame's first byte (`async_response_queue_dict_by_command_id`). Anything else on the
line breaks the exchange or, worse, passes as the answer:

| On the line | Today | Seen |
|---|---|---|
| a frame resent: our ACK came late | the next answer, or junk before it | TGBV 2026-12-17 (resync now) |
| a late VST after a BST timeout (`04h` stopped it) | read as the `04h` reply | TODO "Responses are not matched" |
| a reply to a command we gave up on | read as the next command's reply | possible after any timeout |

## Decision (Wesley, 2026-12-18)

Request/response pairs are the right design: BAC L7 is request/response, and the "asynchronous" part is only
L2's ENQ/ACK handshake. So no reader thread, no new layers and no message id. The host checks that a frame is
the reply it waits for, and drops stale ones. The existing classes already are the L2 layer: `BacMsgTransfer`
sends a frame, `BacMsgReceiver` reads one. Only `BacHost` changes.

## The change

1. **Match on the first byte.** `send_command_and_await_response` reads frames (the existing
   `_wait_for_transfer_req_from_dest` + `_receive_message`) until one starts with the command's code, within the
   command's timeout. Every other frame is logged ("Stale frame 0x.. dropped") and dropped. Two small functions:
   `is_reply_to(frame, command_code) -> bool` (module level) and `BacHost._await_reply(command_code, timeout)`.
2. **Delete the queues** `MessageQueuesDict` and `async_response_queue_dict_by_command_id`: they only passed a
   frame from one function to the next, keyed by the command sent, which is why a late VST passed as the `04h`
   reply.
3. **Delete dead code**: `async_message_loop` and `send_command_and_block_until_response` (unused), commented-out
   blocks, the duplicate `load_bac_l2_settings` in `ops1955_bac_l7.py`.

Each step is its own commit (8bf74a6, 5aaf4be, 2e22606, d9aaa69), each tested on the TGBV: after a restart the
`16h` at start and the `01h`/`02h` polls got their replies with no error. `tools/restart_task.py` in rse_remote
restarts the beacon service of a Task Scheduler setup.

Dropped: a reader thread (too complex for no reason) and an `_is_repeat` check (a resent frame is already
dropped as "not the reply"; it only matters for a same-code repeat, see Limits).

## Limits

- A stale frame with the **same** code as the pending command (an old `02h` while a new `02h` waits) passes as
  the answer. Harm: slightly old data. The resync makes it rare; a message id would be the only
  full fix, and BAC has none.
- Matching by code needs the code table to be right: `check` TODO "Command 0x17 strips 1 byte while 0x03 strips
  2" before relying on `17h` replies.

## Open questions (`check` in the beacon documents)

1. Does the TGB/TGBV send frames on its own besides the VST (alarms, `send_OK_state_alarms` in the GEA DLL
   settings)? Which codes? Ind2A, NTLOG0156D (DLLPM), NTLOG0226B (DLLBM).
2. The beacon's retransmission time and retry count after a missing ACK and the
   allowed T1 / T2 range (TODO "TGBV BAC L2 timers").
3. The OPS1955: does it repeat frames and start transfers the same way [Bed-47000000325-04 2.1]?
