# M6-M9: LLM investigator, monitoring, sign-off, app

## LLM client

`llm/client.py` talks to any OpenAI-compatible server (Ollama on a laptop, a llama.cpp server)
or the Anthropic API with plain `urllib` - no SDKs. JSON schemas are passed where the server
supports them (it falls back to llama-cpp-python's `json_object` + schema form). Every call is
logged with tokens and seconds, and `CachedLLM` replays identical requests so evals rerun free.
The evals here used Qwen2.5-3B-Instruct (Q4_K_M) on 2 CPU cores.

## M6: investigator

`recon/investigator.py` gives the model read-only tools over one break: try a definition,
measurement, basis, rounding, unit slip or stale quarter. Each tool recomputes with the
engine's own code. The model's conclusion is accepted only if a tool result in that session
reproduced the issuer's figure under that cause; otherwise the verifier says so and the loop
continues (max 12 calls). Compared against the playbook and an unscoped one-shot answer in
[results/investigator_qwen2.5-3b.md](../../results/investigator_qwen2.5-3b.md).

## M7: monitoring

`monitor/projection.py` projects each covenant one quarter ahead with a damped trend and a
normal approximation for breach probability; `monitor/calibration.py` fits isotonic regression
(pool adjacent violators, written out) and reports ECE and Brier. Trained and tested on
simulated histories with adverse jumps ([results/calibration.md](../../results/calibration.md)).
`scripts/watchlist.py` combines both issuers into red / amber / green.

## M8: sign-off

`workflow/signoff.py` is a LangGraph graph: assemble -> triage -> review (interrupt) ->
approve | escalate | clarify -> report. It never decides; it waits for a reviewer and refuses an
approval of red items without a note. Each step is appended to `audit/log.py`, a hash-chained
JSON-lines log whose `verify()` pinpoints edits, deletions and reordering. The pack is an Excel
workbook and a PDF memo carrying the pack fingerprint and the log's head hash.

## M9: app

`app/main.py` (FastAPI, server-rendered): watchlist, issuer pages, sign-off form, audit trail,
evaluation reports. Docker image includes Tesseract.

## Interview questions

**1. Why does the investigator need a verifier if the tools already compute everything?**
Because the model still chooses what to conclude. Without the check it can test "definition",
see it fail, and conclude "definition" anyway. With it, the worst case is "unexplained".

**2. The playbook beats the LLM. Why build the LLM version?**
The playbook only knows the hypotheses written into it. The tool-using agent is the shape that
scales to hypotheses that need judgment (which line item looks reclassified), and the eval shows
what a small local model costs and gets wrong today. Choosing the playbook for production is a
result, not a failure.

**3. What does calibration buy if ranking by headroom is as good?**
Ranking, nothing - the eval shows that honestly. Calibration makes the number mean something
("8% chance") so it can be compared across covenants and issuers and used as a threshold.

**4. Why is the audit log hash-chained but called "evidence, not security"?**
Anyone with the file can rewrite the whole chain. The chain makes tampering detectable once the
head hash is stored somewhere else - here, printed in the signed PDF.

**5. Why does approval with red items need a note rather than being blocked?**
A trustee may have information the engine doesn't (a waiver, a cure). Blocking would push the
decision outside the system; requiring a note keeps it inside the audit trail.
