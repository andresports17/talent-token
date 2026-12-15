# Talent milestones, consent and privacy: plain-language guide

The tools in `tools/milestones/` run on a computer **before** anything goes on the blockchain or on IPFS, which is public and permanent storage. They have three jobs:

1. Never let a minor in.
2. Make sure the talent agreed for themself and can change their mind.
3. Keep personal details off anything public.

## The five talent categories

The order matters, because the blockchain stores the number, not the name.

| # | Machine key | Name |
|---|---|---|
| 0 | `athletics` | Athletics |
| 1 | `academics_professions` | Academics & Professions |
| 2 | `entrepreneurship` | Entrepreneurship |
| 3 | `creative_talent` | Creative Talent |
| 4 | `leadership_service` | Leadership & Service |

## Rule 1: no one under 18, ever

- Age is calculated from the date of birth **on the day of the check**. A stored age is never trusted. Someone who is 17 today is refused, and they can be checked again on or after their 18th birthday.
- Anyone under 18 is **refused at onboarding**, with no exceptions. If a saved record says "18+ passed" but the date of birth says otherwise, they're still refused.
- Leap-day birthdays (29 February) count as 1 March in other years, so nobody gets in a day early.
- The record only keeps **"18+: yes, checked on [date]"**. It never keeps the date of birth.

## Rule 2: the talent's own consent

- Consent has to come from the **talent themself**, from **their own wallet**. Consent from a parent, agent or anyone else is not accepted.
- Each consent records the version of the terms they agreed to, the time and their wallet.
- **Withdrawing consent**: the record is marked "withdrawn" with the time, and the profile is **hidden** right away. No new milestones can be packaged for that talent.

## Rule 3: no personal data in public

Anything going to IPFS goes through the **privacy checker** first. It only allows these public fields: display name, pseudonymous talent reference, category, level, country (two-letter code only), headline, short bio, links (https or ipfs only), picture link and milestones.

It **blocks**:

- email addresses (including tricks like "name [at] site [dot] com")
- phone numbers
- street addresses, P.O. boxes, apartment numbers and ZIP codes
- dates of birth and birth years
- ID numbers: Social Security, passport, driver's licence, tax ID and long account numbers
- exact GPS locations
- any field that isn't on the allowed list

The checker is a safety net. A person should still read every profile before it's published.

## Milestone evidence packages

When a talent reaches a milestone, you give the tool the title, category and evidence. It:

1. Checks the evidence against the **category checklist**:

| Category | Needs at least one of |
|---|---|
| Athletics | official match report, signed club letter, or federation/league record |
| Academics & Professions | transcript, certificate or professional licence, **naming who issued it** |
| Entrepreneurship | business registration or accountant letter, **plus** proof of traction (product link, revenue summary, contract summary or press) |
| Creative Talent | link to the published work, release record, exhibition letter or award |
| Leadership & Service | letter from the organisation, signed service-hours log, or award |

Letters, certificates and registrations must name the organisation that issued them.

2. Takes a **fingerprint (SHA-256)** of each evidence file. The files themselves, and even their file names, stay private and are never uploaded.
3. Writes `proof.json`, which holds only the title, category, talent reference, month achieved and the fingerprints and links.
4. Gives you the **proofHash** for the blockchain.

**About the proofHash.** The blockchain's `proofHash` field holds any 32-byte fingerprint. This tool uses SHA-256 of `proof.json` (the Python standard library doesn't include the keccak-256 hash), so anyone can check it with `sha256sum proof.json` or the tool's `verify` command. If even one character of the proof changes, the fingerprint no longer matches.

## How to use it

From the project folder (all examples are **FICTIONAL**):

```
python3 -m tools.milestones.cli categories
python3 -m tools.milestones.cli onboard --profile tools/milestones/examples/profile_adult.json
python3 -m tools.milestones.cli onboard --profile tools/milestones/examples/profile_minor.json   # refused
python3 -m tools.milestones.cli consent --profile <profile.json> --version v1.0 --out consent.json
python3 -m tools.milestones.cli withdraw --consent consent.json --out consent.json
python3 -m tools.milestones.cli lint-public --file tools/milestones/examples/public_profile.json
python3 -m tools.milestones.cli evidence --spec tools/milestones/examples/milestone_spec.json --out milestone-out
python3 -m tools.milestones.cli verify --proof milestone-out/proof.json --hash 0x...
```

What each result means:

| Result | Meaning |
|---|---|
| `0` | OK |
| `1` | Privacy or validation problem (details are printed) |
| `2` | A file can't be read |
| `3` | **Refused: under 18** |

Tests: `python3 -m pytest tools/milestones -q`. GitHub runs them on every push.

## Keep in mind

- The private profile (which has the date of birth) should stay off GitHub and off IPFS. Keep it somewhere private.
- These tools don't replace the on-chain steps: node vote, automated ID and 18+ check, and the talent's own on-chain consent. They're extra checks before those steps.
- Before using a real person's profile, such as David André's, get written approval of the exact public fields.
