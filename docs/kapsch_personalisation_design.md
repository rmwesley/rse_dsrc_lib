# Personalising Kapsch OBEs: design

Facts and sources: [kapsch_personalisation.md](kapsch_personalisation.md).
What we do not copy from Kapsch's PostHoc, and our rules: [posthoc_lessons.md](posthoc_lessons.md).

## Goal
Write contract data and change the USET key so that an interruption, at any moment, is **seen, harmless and finished by
running the same thing again**. Never block the OBE, never leave a key on disk.

## Words
- **manufacturer** key (in stock) and **customer** key (with a customer): the two values that exist.
- **current** and **new** key: their roles in one change. "Transport" is not used.

## Where the code goes
| Part | Place | Why |
|---|---|---|
| SET request, GET_NONCE, a request that is never written down | `dsrc_l7/dsrc_l7_rse.py` | any DSRC app may need them |
| Kapsch rules: USET key, key change | `dsrc_l7/kapsch_perso.py` | the OBE vendor's behaviour, in one file |
| Journal: refusals in a row, state of each element | `dsrc_l7/obe_journal.py` | one count for every tool, `find_obe_keysets` too |
| Which elements hold a USET key, deriving a key | `obu_dsrc_security` | it already knows the keys and models |
| Command lines | `tools/personalise_obe.py`, `tools/diagnose_obe.py` (never writes) | thin |
| Who may do it, history, web page | `rse_remote`, later | policy |

The old `dsrc_perso_l7.py`, its service and its web API are gone: all of it called functions that no longer exist.

## Where the USET keys come from (Wesley, 2026-12-23)
1. **A Kapsch SAM card for each operator**: the default. The master keys stay in the card, as with PostHoc.
2. **Local keys: an option, for TEST only.** DANGER: whoever has a USET master key can rewrite every OBE made with it. So it
   is off by default, says so in clear words each time, and refuses any key that is not on the list of TEST keys (by KVC).
3. **Later, maybe: our own key service**, with a SAM card we issue or an HSM.

**Today (2026-12-29)**: our own service, `dsrc_sam`, on the PC that holds a Kapsch SAM card, with TEST keys for the 20B only.
`obu_dsrc_security` is its client. Before `diagnose_obe` or `personalise_obe`, start it there: `python -m dsrc_sam.service`.

The code asks for a key without knowing which of these answers. Whatever the source, the new USET key itself leaves it:
a SET carries it in clear over the radio.

## The key change
Two transactions, so that no slow key service is asked while an OBE waits:
1. **Read**: the VST gives class and AC_CR-KeyRef, attribute 24 the OBU id. Close. Get both keys.
2. **Write**: open again, check it is the same OBE, then for each element that holds a USET key:

| Step | Request | Answer | Then |
|---|---|---|---|
| a. write | SET key := new, signed with **current** | done | b |
| | | refused | b: it may already have the new key |
| b. check | SET key := new, signed with **new** | done | the element has the new key, for certain |
| | | refused | **stop everything**: its key is neither |

**The check is a write that changes nothing**: only an element that already has the new key accepts it, and it writes the
value that is there. So the same two steps change a fresh OBE, repair a half-changed one, and do nothing to a finished one.

Contract data is written first, with the current key; the keys come last, all together, to keep the risky time short.

## Diagnosis: which key each element has
`tools/diagnose_obe.py`, second part (the first reads the toll keys, for any maker), for an OBE that was moved during its
personalisation. **It writes nothing.** A USET key cannot be
read, and only a SET uses it. So the tool signs a SET of an attribute the OBE does not have (86, in no memory map; a GET
checks it first):

| Answer | Meaning |
|---|---|
| 1, access denied | wrong key |
| 2, argument error: the attribute does not exist | **right key**: the OBE checks the credentials first [TRP 4.3.6] |

- **Few refusals.** The key of the element before is tried first. A key change that was cut has one place where the key
  changes, so one refusal, or two when the first element has the second key. After two in a row it sends a command with
  a key known to be good, or stops.
- **EID 1 is left out**: it is VIA-T2, so its key can be of another issuer. `--elements 1` asks it.
- **It proves itself.** If the OBE never gave both answers, the result is "unproven", not a guess. When no key was
  refused, one wrong key is tried on purpose.
- An element that refuses both keys has another key, or one derived from another AC_CR-KeyRef (writable on the 20B).

## Never block the OBE
Three refusals in a row block it, so we **stop after two**. Steps a and b give two at most, only when the key is unknown,
and then we stop. Refusals are kept per OBE in the journal, since nobody knows how long the OBE counts. A command that
succeeds ends the row. After two refusals, a person decides when to try again (`--after-wait`).

## Journal
One JSON file per OBU id in the lib's data folder, written **before** and after each step: element, `writing` or `done`,
the name and check value (KVC) of the key, never the key, refusals, time. It explains an interruption to a person. The OBE stays the truth: a
lost journal only costs the count of refusals.

## Keys stay out of files
A request marked `secret` is not logged at any level (L7, T-APDU, BAC L2) and its values are masked in the transaction
file. A test runs a key change with every log on and searches all output for the keys.

## Tests
A simulated Kapsch OBE, driven through the real encoding: a USET key per element, RndOBE, "No Write", blocking after three
refusals, and leaving the beam after any number of requests. The main test cuts the change at **every** request, runs it
again and expects one key everywhere and no block.

## To check on a real test OBE, in this order
0. `diagnose_obe` on a healthy OBE: does it answer 1 to a wrong key and 2 to the right one? It writes nothing, so it is
   the first thing to try.
1. GET_NONCE, then one attribute written and read back.
2. Step b with the key the OBE has: accepted, nothing changed?
3. One key change there and back, then one interrupted on purpose.
4. The hacking protection time (TODO).
