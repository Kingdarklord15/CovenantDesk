# 0001 — Reference circular and v1 scope

**Status:** accepted

## Context

SEBI has revised the debenture trustee rules several times (2020, 2022, 2023, Aug 2025,
Sep 2026). Timelines and formats changed between versions; e.g. the trustee's quarterly
security cover certificate deadline is 75 days (90 for the last quarter) in the Sep 2026
master circular.

## Decision

- The single reference is the **Master Circular for Debenture Trustees dated 28 September 2026**.
  Any rule the code relies on cites its page in that document.
- v1 auto-tests **financial covenants** (Annex-VIA category 2) and **security cover**. Other
  categories (reserves, rating triggers, negative covenants) are extracted and listed but not
  tested automatically.
- Output is monitoring analysis for a person. The code never declares an event of default.

## Consequences

When SEBI revises the circular again, the page references and deadlines need a review. Older
quarters may have been filed under older formats; the certificate parser has to cope with that.
