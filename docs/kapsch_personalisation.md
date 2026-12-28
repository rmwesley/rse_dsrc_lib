# Personalising Kapsch OBEs: what the documents say

Personalising = writing an OBE's contract data and keys over DSRC. This page has the facts and where they come from.
No key value belongs here, in a log or in a test.

## Sources
| Short | Document | Where |
|---|---|---|
| [TRP] | Kapsch Product Description TRP-4010, DTS8643 293-629 Ed4 | `C:\specs\obes\kapsch_trp4010_ts3203\` |
| [TS] | Kapsch Device Description PREMID TS3203/1xB, DTS8643 293-621 Ed1 | same |
| [20B] | **TRP-4010-20B AXXES memory map, 803952C (2024): the current OBE** | `C:\specs\obes\kapsch_trp4010_ts3203\` |
| [UNI] | TRP-4010-20B AXXES UNI memory map, 45D100331800-00 (2023) | same |
| [PL], [VLPL] | TRP-4010-00A memory maps (older OBEs), 803598A1 and 803648A4 | with [TRP] |
| [SETUP] | OBUSetupLib design, "Brique DSRC generique - encryption-OBUkey.docx", version 0.2 (2016) | `C:\specs\applications\obusetup\newer_documents_2016-2020\02-conception\`; 2015 version in `C:\specs\applications\obusetup\CDLiv\` |
| [SETUP-CS] | OBUSetupLib code, `OBEPersonnalization_KAPSCH.cs` | `C:\specs\applications\obusetup\CDLiv\Projet\10-OBE_SETUP\OBESTUPLIB\HWBeacon\` |
| [POSTHOC] | PostHoc installation manual 8633 803-098 v6.2, p. 34-35 | `C:\specs\applications\posthoc\` |

The PDFs belong to Kapsch: they are cited, not copied into git. The text versions are next to them.

## The USET key: write access to everything
- USET = "unconditional SET", attribute 124, 16 bytes (3-DES), not readable [TRP 4.3.6, table 4.1; PL 5.1].
- The OBE compares the access credentials of a SET with its SET key first, then with its USET key. If the USET key
  matches, the SET is done **even on a "No Write" attribute** [TRP 4.3.6].
- It is present on every generation: 00A, 20B, UNI [PL, VLPL, 20B, UNI 5.1].
- So whoever knows the USET key can write the contract, the authentication keys, **and the USET key itself**.
- **There is one USET key per element (EID)** [SETUP]. Each can hold another value: see "The danger".
- TIS-VL uses attributes 111 to 118 for its history, so its keys, USET included, are in a Key Element (EID 16)
  [VLPL, UNI 5.1].
- **EID 1 is always VIA-T2** (Wesley, 2026-12-28): that toll domain makes every OBE use it. Its keys, USET included, can be
  of the issuer of that contract (RESSA), not one of our two. The other elements should have ours.
- Element 0 (System Element) has no USET key. Its access key (attribute 120) is a 4-byte password on the 00A [PL 5.2.1],
  which cannot be changed [SETUP], and a 3-DES key on the 20B [20B 5.2.1].

### Calculations
- Access credentials = the first 4 bytes of 3-DES(RndOBE, then four 00 bytes), with the USET key [TRP 4.3.4, SETUP].
- RndOBE comes in the VST, or from GET_NONCE [SETUP].
- USET key = 3-DES(master key part 1, OBUGroupID x 4), then 3-DES(master key part 2, OBUGroupID x 4) [PL 5.2.2]. The
  20B says AC_CR-KeyRef instead [20B 5.2.3]: the same number, sent in the VST. **It is writable on the 20B** (attribute 17):
  after such a write, the keys no longer match what the VST announces.
- OBUSetupLib made the new USET key from the EAcK, twice [SETUP, an AXXES requirement]. Ours are derived from a USET
  master key. The OBE does not care which.

### Names and check values
Kapsch names its master keys (`KEY-2016-017-1-1`) and gives a key check value, KVC (`8E071A`): the first 3 bytes of eight 00
bytes encrypted with the key. A KVC names a key without showing it, so it may be printed and stored. The list is in
`obu_dsrc_security`, `settings/kapsch_master_keys.json`; `tools/list_key_check_values.py` there compares it with our keys.
The 20B and UNI use the KEY-2016-017 set, the older 00A the KEY-2008-022 set.

## Which key an OBE has
An OBE is in one of **two places**, and each has its key (Wesley, 2026-12-23). [SETUP] says the same: "there are 2 sets of
OBE personalization key", the production key "when OBE is in client hands", the provider key "when OBE is in Axxes or
provider hands":

| Place | USET key | Other names |
|---|---|---|
| In stock, new or recycled | **manufacturer** | provider key; `Stock` in our secrets and the Kapsch service; "transport", "stockage" in [SETUP] |
| With a customer | **customer** (AXXES) | `Exploit` in our secrets; "exploitation" in [SETUP]; client, production |

PostHoc, Kapsch's own tool, works with the same two keys, by their index in the key card (SAM) [POSTHOC]. It writes the
contract data first and changes the USET key last, as we do:

| OBE | manufacturer key | customer key |
|---|---|---|
| CEN and UNI (20B) | 258 | 260 |
| CEN only (00A) | 262 | 264 |

**"Transport" is not a third key.** In OBUSetupLib, `TransportData` holds *the current value of the key, before the
change*, whatever the place [SETUP]. It is a role during a rewrite, so we call it the **current** key, next to the **new** key.
To check: [SETUP] also lists a separate storage key, which the service centre may set before stocking OBEs.

## Hacking protection
After **3 application commands in a row with wrong access credentials**, the OBE blocks its DSRC communication "for a
certain time" [TRP 4.3.8 p. 32, TS 4.3.8]. Neither document gives the time. Not to be confused with the 3 seconds an OBE
stays silent after a RELEASE [TRP, RELEASE command].

| Equipment class | OBE | Time |
|---|---|---|
| **7404h** | **TRP-4010-20B (current)** | unknown |
| 7326h | TRP-4010-10A | unknown |
| 7327h | TRP-4010-11A | unknown |
| 7100h | TS3203/10B | unknown |
| 7101h | TS3203/11B | unknown |

Manufacturer ID 0003h for all [TRP, TS: System Element, Equipment Class]. Also unknown: whether the count survives a new
transaction or a sleep, and whether one good command puts it back to 0. Until measured, assume the worst for each.

## The danger: an OBE with mixed keys
The key changes one element at a time. If it stops halfway (the OBE leaves the beam, the beacon fails), some elements
have the new key and others the current one. Every later SET with one key is then refused by some of the elements, and
three refusals block the OBE. Today nothing notes which element has which key.

A SET also carries the new key **in clear over the radio**: personalise only where nobody can listen.
