# Architecture

CovenantDesk is one Python package, a few scripts that produce the results files, and a
FastAPI app over those files. Nothing in it needs a GPU or an API key; the LLM parts run on a
local model through any OpenAI-compatible server.

```mermaid
flowchart TD
    subgraph Sources["Public filings (data/raw, not in git)"]
        OD[Offer documents<br/>IM, KID, prospectus]
        RES[Quarterly results<br/>Reg 52(4) ratios, balance sheet]
        CERT[Security cover certificates<br/>issuer scans, trustee copies]
        CS[Issuer's covenant<br/>compliance statement]
    end

    OD --> RET[extract.retrieve<br/>BM25 page ranking]
    RET --> LLMX[extract.llm_extract<br/>LLM picks clauses + metrics]
    LLMX --> QV{quote on the page?<br/>threshold in the quote?}
    QV -- no --> REJ[rejected]
    QV -- yes --> RULE[numbers read from the quote by rule]
    RULE --> GOLD[(data/covenants/*.json<br/>reviewed by a person)]

    RES --> RT[ingest.results_table<br/>word positions + SEBI layout]
    CERT --> OCR[ingest.annex_va_ocr<br/>grid, rotation, per-cell OCR]
    CERT --> TS[ingest.trustee_statement]
    RT --> AGREE{printed twice?<br/>must agree}
    AGREE --> PER[metrics.Period<br/>Decimal line items]
    OCR --> CV[certificate.cover<br/>SEBI formula]
    TS --> CV

    GOLD --> ENG[covenants.evaluate<br/>expression + named variants]
    PER --> ENG
    ENG --> TIE[recon.tieout<br/>at printed precision]
    CV --> TIE
    TIE -- break --> PB[recon.playbook<br/>every hypothesis]
    TIE -- break --> INV[recon.investigator<br/>LLM + read-only tools]
    INV --> VER{verifier:<br/>did a tool reproduce it?}

    ENG --> MON[monitor<br/>projection + isotonic calibration]
    MON --> WL[watchlist]
    PB --> WF
    VER --> WF
    WL --> WF[workflow.signoff<br/>LangGraph, interrupt]
    WF -- waits --> HUM((reviewer))
    HUM --> WF
    WF --> AUD[(audit log<br/>hash-chained)]
    WF --> DB[(SQLite / Postgres<br/>runs, tests, sign-offs)]
    WF --> PACK[Excel + PDF pack]
    WL --> APP[FastAPI app / static snapshot]
```

## Layers

| Layer | Package | Rule it follows |
|---|---|---|
| Reading | `ingest`, `extract` | May use OCR or an LLM. Output is never trusted alone: totals must confirm OCR repairs, quotes must be on the page, a figure printed twice must agree. |
| Computing | `metrics`, `covenants`, `certificate` | Pure functions over `Decimal`. A missing input raises `MissingInput`; it is never treated as zero. A zero or negative denominator is `not_meaningful`. |
| Checking | `recon` | Tie-out at the precision the issuer printed. A cause counts only if recomputing reproduces the issuer's figure. |
| Monitoring | `monitor` | Probabilities are calibrated before anyone sees them. |
| Deciding | `workflow`, `audit`, `store`, `report` | The graph never decides; a person does, with a note when anything is red. Every step is logged. |
| Showing | `app` | Reads results files; no computation in the web layer. |

## Why these choices

- **Named definition variants instead of one formula per metric.** Real disagreements are
  about definitions (does net worth deduct deferred tax assets?), so the engine keeps every
  common definition and the playbook can test them. See `docs/notes/M2_metrics.md`.
- **Word positions, not table extraction, for scanned results.** Merged cells defeat grid
  detection; right-aligned numbers under date headers are enough, and the SEBI column order
  fills in dates OCR misses. See `docs/notes/M10_third_issuer_and_open_questions.md`.
- **A verifier, not a smarter prompt.** The model chooses what to test; only a tool result can
  make a conclusion stick. See `docs/notes/M6_M9_investigator_monitoring_signoff.md`.
- **Results files as the interface.** Scripts write Markdown and JSON; the app, the static
  snapshot, the report packs and the README all read the same files, so a number appears in
  one place only.

Decisions with lasting consequences are recorded in `docs/decisions/`.
