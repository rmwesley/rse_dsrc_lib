# OBE authentication: what works per toll domain

State on 2026-12-14. No key value, PAN or plate belongs in this file.

The RSE sends GET_STAMPED with a nonce (RndRSE) and a key ref. The OBE signs the attributes with its AuK of that
ref. The RSE derives the same AuK from the master key (MAuK) and compares (`verify_obe_auth` in
`dsrc_l7/dsrc_l7_rse.py`).

## The key ref: what the norms say
The RSE chooses the key in GET_STAMPED (`keyRef`, 0..255), and the OBE signs with the AuK of that ref
(EN 15509:2014 B.2.1 a). The response does not repeat the ref, so the RSE checks with the one it requested.

The norms define two roles for the authentication keys:

| Role | EN 15509 / ISO 14906 | ISO 12813 (CCC) | Who can check it |
|---|---|---|---|
| Authentication: is this OBE genuine? | `AuKey_Op`, MAC_TC | `KeyRef_Auth` | Toll Charger and TSP |
| Non-repudiation: proof for a claim or a dispute | `AuKey_Iss`, MAC_TSP | `KeyRef_NonRep` | TSP only |

- Sources: EN 15509 Table 3 and A.4; ISO 14906:2011 B.3.3.5 and B.3.4; ISO 12813:2019 Annex G, Table G.1.
- They are **two separate GET_STAMPED**, each checked with its own key. One key never checks the other's result.
- R-PASS Annex 7 does this: `KeyRef_Auth` at Presentation, `KeyRef_NonRep` at Status in one of its transactions.
- **No norm gives the numbers 111 and 115.** The TSP decides which key has which role (EN 15509 A.4). OBEs store
  AuthenticationKey1..8 under 111-118, so 111 is key 1 and 115 is key 5. `check` with AXXES: 111 =
  authentication, 115 = non-repudiation (Wesley remembers this pair).

The library requests 111 and checks with the requested ref. It never requests the non-repudiation MAC.

## Why TIS never passed before
The check used a fixed 115 while the request asked for 111. It only passed when both refs hold the same master
key. Contracts of the key config where they do:

| TD | 111 = 115 |
|---|---|
| DE, CH, BE, NL, TSYST, CEA, RGE, FR1, FR2 | all contracts |
| IT_CEN | 5 of 6 |
| EasyGo | 2 of 5 |
| TIS, TIS_VL, TIS_INCONNU, VIA-T2 | none |

So authentication passed on the CCC domains and on some EasyGo contracts, and never on TIS.

## Per toll domain

| TD | Authentication | Why |
|---|---|---|
| CCC domains (DE, CH, BE, NL, ...) | works | DE confirmed on the beacon. The others worked before (Wesley), not retested |
| EasyGo | works (Wesley) | Not testable with the test OBE: it has a TIS contract without access-credential data, so it refuses the level 1 requests (`ret=2`). Expected, not a bug |
| TIS, TIS_VL | works | Failed before because the check used 115 instead of the requested 111 |
| VIA-T2 | fails | No key ref (111-118) matches, with either norm. The keys come from an external provider, not AXXES (SFTRF? to confirm) |
| IT_CEN | fails with the test OBE | The test OBE has a TIS contract. Not studied further |

The TIS master keys are therefore **valid**, at least for contract `B28031000779` on model `0003`/`7403`.

## Test OBE
Model `0003`/`7403`. Each TD picks the first contract of the VST that the key config knows for it.

| AID | EID | EFC-CM | Used by | Security data in the VST |
|---|---|---|---|---|
| 1 | 4 | `B28031000779` | TIS, TIS_VL, EasyGo, IT_CEN | EFC-CM only (level 0) |
| 1 | 1 | `850041000202` | VIA-T2 | EFC-CM only (level 0) |
| 29 | 8 | - | none | EFC-CM, AC_CR key ref, RndOBE |

Norm and key refs that reproduce the authenticator. The request always asks for 111:

| TD | Norm in the config | Match |
|---|---|---|
| TIS, TIS_VL | TIS_decimal | TIS_decimal with 111, 113 or 117 |
| EasyGo, IT_CEN | EN15509 | TIS_decimal with 114 or 118 |
| VIA-T2 | EN15509 | none |

- The contract derives its keys with the TIS norm, also when it is read under EasyGo or IT_CEN.
- In the EasyGo and IT_CEN key sets, the key that the OBE uses as 111 is stored under 114 and 118. `check` whether
  this contract belongs in those TDs at all.

## Which keyset does an element really use?
`tools/find_obe_keysets.py`, for an OBE whose contract is unknown or whose configured keyset is in doubt.
1. Each element with an EFC-CM signs its PaymentMeans once, with key ref 111.
2. The PC tries every master key we know (refs 111 to 118, both norms) on that signature. A wrong keyset costs nothing
   on the OBE (`toll_charging_security/keyset_search.py`, pure).

An element that gives an AC_CR-KeyRef in the VST may want access credentials first, and those are a real try: one, with
its configured keyset or `--keyset`. It may also have no protection: EID 1 of the TRP-4010-00A VLPL (7326h) gives a
KeyRef and a RndOBE, but refuses credentials with status 2, "argument error" (seen on a real OBE, 2026-12-29). Then the
tool asks again without them. The tool stops after two refusals in a row, counted
together with the USET tools (`dsrc_l7/obe_journal.py`). Only accepted credentials end the row. AID 29 (UNI) is not asked: its
signature is made another way.

Several keysets can hold the same key, so several names can match one signature: what counts is that the configured one is
among them, with key 111, the one we asked for.

The answers are data (`dsrc_l7/obe_diagnosis.py`): the command lines print them, the beacon service of rse_remote sends them to
the web app.

`tools/diagnose_obe.py` starts with this same search, for any maker, then answers "which USET key?" for a Kapsch OBE: who can
write to it.

## Yunex OBU-C3081 (manufacturer 0007h)
From Wesley, 2026-12-29, and two OBEs of class 5113h read that day with `diagnose_obe`. The fuller one:

| EID | AID | Contract | TD | Access credentials | Signs with |
|---|---|---|---|---|---|
| 1 | 1 | `850041000202` | VIA-T2 | none asked | a key we do not have (issuer RESSA) |
| 3 | 20 | `B2803100066F` | DE | `Axxes_CCC` accepted | `Axxes_CCC`, 111, EN15509 |
| 4 | 1 | `B28031000A8D` | TIS, TIS_VL | none asked | `Axxes_TIS`, 111, TIS_decimal |
| 7 | 1 | `B28031000A72` | EasyGo | `Axxes_EG` accepted | `Axxes_EG`, 111, EN15509 |

- **One CCC element at a time** (Wesley): the OBE follows its own GPS and swaps the CCC element, and with it the contract,
  by country. In Germany's case it shows EID 3, `B2803100066F`. So one run only sees the CCC contract of where the OBE thinks it
  is; the other CCC domains need it to be, or to believe it is, there. Wesley remembers a limit of two active CCC elements, from
  the norm or from BALM: `check`, our norm notes do not have it.
- **No USET key**: those are Kapsch's. Yunex OBEs are managed over the mobile network (GSM), not over DSRC. So
  `personalise_obe` is for Kapsch only, and says so. `diagnose_obe` reads the toll keys and leaves out the USET part.
- **TIS is open**: EN 15509 level 0. The VST gives the EFC-CM alone, no AC_CR-KeyRef and no RndOBE, so there are no access
  credentials to refuse. The OBE still signs: that one uses `Axxes_TIS`, as configured (key 111, norm TIS_decimal).
- **Blocking after refusals** is Kapsch's hacking protection (803952C). We know of none on Yunex. Not tested on its contracts
  that do want access credentials, so `find_obe_keysets` keeps its limit of two refusals for every maker.

## To do
1. Confirm the roles of 111 and 115 with AXXES. If they are the pair, send a second GET_STAMPED with 115 for the
   claim (CCC Status phase) and store that MAC; only a TSP key can check it.
2. Retest EasyGo with an OBE that has a real EasyGo contract, and a CCC domain with an AID 20 OBE.
3. VIA-T2: ask the provider which key set and which derivation norm belong to contract `850041000202`.
