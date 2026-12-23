# Personalising Kapsch OBEs: design

Facts and sources: [kapsch_personalisation.md](kapsch_personalisation.md).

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
| Kapsch rules: USET key, refusals, key change, journal | `dsrc_l7/kapsch_perso.py` | the OBE vendor's behaviour, in one file |
| Which elements hold a USET key, deriving a key | `obu_dsrc_security` | it already knows the keys and models |
| Command line | `tools/personalise_obe.py` | thin |
| Who may do it, history, web page | `rse_remote`, later | policy |

The old `dsrc_perso_l7.py`, its service and its web API are gone: all of it called functions that no longer exist.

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
1. GET_NONCE, then one attribute written and read back.
2. Step b with the key the OBE has: accepted, nothing changed?
3. One key change there and back, then one interrupted on purpose.
4. The hacking protection time (TODO).
