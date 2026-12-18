# BAC: matching replies to commands (design note)

Status: proposal (2026-12-18), no code changed. Code: `bac_l2/bac_l2_host2beacon.py`, `bac_l7/pertel_bac_l7.py`.
Follows [bac_l2_resync.md](bac_l2_resync.md). TODO.md items it closes: "Responses are not matched to command
IDs" (BAC L7), probably "The transaction right after a BST timeout also times out" (`check`), and in stage 2
"Blocking calls in async code".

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

## The design: two layers in the same driver

No new driver: the same BAC protocol, the jobs split by layer.

**L2 link (frames only, knows nothing about commands)**
- `_send_frame(content)`: ENQ / ACK (with the conflict rule), frame, ACK, EOT. Today's `_send_request_message`.
- `_read_frame() -> bytes`: the beacon's ENQ, our ACK, the frame, CRC check, ACK, EOT. Today's
  `_receive_response_message` body, without the queue.
- `_is_repeat(frame) -> bool`: the frame equals the last frame we ACKed and comes within the beacon's
  retransmission time. A repeat is ACKed (so the beacon stops) and dropped.

**L7 matching (commands, knows nothing about ENQ/ACK)**
- One pending command at a time, as today (the caller awaits it).
- `_frame_answers(frame, command_code) -> bool`: `frame[0] == command_code`.
- `_await_reply(command_code, timeout)`: reads frames until one answers the pending command or the timeout
  ends; every other frame is logged ("late or unsolicited 0x.., dropped") and dropped.
- `send_command_and_await_response` = `_send_frame` then `_await_reply`; on any error, `_resync_line()` as now.

What stays: one command at a time; the resync after a failure; the per-command `RESPONSE_TIMEOUT`.

## Stages

1. **Match on the first byte, same threading.** Add `_frame_answers` and `_await_reply` around today's reads;
   key nothing by the requested id any more. Small, testable on the fake serial port of
   `tests/test_bac_l2_resync.py` (replay: a resent `02h` reply, then the real `01h` reply: the `01h` call must
   return the `01h` reply). Then `_is_repeat`.
2. **One reader.** A thread owns the port's reads and puts whole frames in a queue; `_await_reply` awaits the
   queue. This removes the blocking `serial.read` calls from the event loop (TODO "Blocking calls in async
   code") and lets VSTs and unsolicited frames arrive while nothing is pending. Bigger: only after stage 1 runs
   on both beacons.

## Limits

- A stale frame with the **same** code as the pending command (an old `02h` while a new `02h` waits) passes as
  the answer. Harm: slightly old data. `_is_repeat` and the resync make it rare; a message id would be the only
  full fix, and BAC has none.
- Matching by code needs the code table to be right: `check` TODO "Command 0x17 strips 1 byte while 0x03 strips
  2" before relying on `17h` replies.

## Open questions (`check` in the beacon documents)

1. Does the TGB/TGBV send frames on its own besides the VST (alarms, `send_OK_state_alarms` in the GEA DLL
   settings)? Which codes? Ind2A, NTLOG0156D (DLLPM), NTLOG0226B (DLLBM).
2. The beacon's retransmission time and retry count after a missing ACK (bounds for `_is_repeat`) and the
   allowed T1 / T2 range (TODO "TGBV BAC L2 timers").
3. The OPS1955: does it repeat frames and start transfers the same way [Bed-47000000325-04 2.1]?
