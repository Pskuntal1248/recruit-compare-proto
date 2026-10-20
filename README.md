# recruit-compare-proto (offline feasibility prototype)

Feasibility prototype for the Gravity recruitment-comparison agent. Synthetic
resumes only. No real CVs, no gateway/model calls, no Slack sends, no uploads.

## What it is
A real LangGraph agent (`src/agent.py:graph`) implementing the proposed flow:
ingest -> confirm requirements -> extract (cached) -> assess (cached) ->
code scoring -> worksheet, plus decision-recording and Slack-share modes.

## What the probes proved locally (9/9 + eval)
- Requirement-confirmation gate: nothing is assessed before confirmation.
- Budget stop mid-batch -> resume in a NEW process does only the missing work;
  a full-cache rerun makes zero model calls (conditional on version-key match).
- Named failures, never silent: unsupported format + low-quality parse rows.
- Hidden-text (white-on-white) injection dropped; injected text never reaches output.
- Two-column PDF reading order reconstructed; states identical to the txt twin.
- Decisions: validated, append-only, timestamped, auditable; candidate profiles untouched.
- Slack share: offline skip, approval-reject fallback, accept path, no assumed channel.
- Eval harness: 35/35 fixture labels (plumbing vs rule-based stub, NOT semantic
  quality); repeat-run stability measured; noisy-stub mode proves the harness
  detects state/rank instability.
- `gravity validate` passes (manifest + entrypoint + aarch64 lockfile).

## Found while building (the harness earned its keep)
- First probe run caught a cache-key collision: the assessment key lacked the
  requirement id, so per-requirement assessments overwrote each other. Fixed in
  `pipeline.assess_key`; probes 3a/3b verify per-requirement accounting.

## Real-model wiring (added for the GitHub/gravity-dev phase)
The graph dispatches to the real Gravity gateway when `GRAVITY_LLM_URL` +
`GRAVITY_RUN_TOKEN` are present (any `gravity run` / `gravity dev` after
`gravity login`): requirements proposal, extraction and assessment go through
the gateway model with structured outputs; Slack tools resolve via the
platform `gravity` package hosted or the section-4 MCP client locally.
Without those env vars the deterministic stub runs instead (offline probes).
THE REAL MODEL PATH IS IMPLEMENTED BUT UNTESTED - first live run is his
`gravity dev`, and prompt/parse drift there is expected and fixture-checked.
The `resumes` file input normalizes the plausible arrival shapes; the actual
hosted multi-file shape is still unknown - unknown shapes become named-failure
rows, not crashes.

## Run it locally with real models (his machine)
    gravity login                       # his account, his gateway token
    gravity dev                         # dashboard: form, live timeline, approvals
# or: gravity run --input jd="..." --input resumes=<file>
# slack.send pauses for approval; decline keeps the report in Gravity only.
# Synthetic fixtures are included; his own files stay on his machine.

## Boundaries (NOT proven here - need approval-gated live access)
- `gravity run` refuses without `gravity login` (gateway token): real model
  calls, real slack.send, real approval UX, and the hosted file-input arrival
  shape (multi-file/bundle mechanism) are all untested.
- Hosted run-timeout limit: docs conflict (AGENT_STANDARD 10-900s vs README 10-28800s).
- Hosted approval expiry unstated (4-min timeout documented for local held calls).
- Semantic extraction/matching quality: stub is a deterministic test double.

## Layout
- `src/agent.py` - graph; `src/pipeline.py` - version keys, stub, PROPOSAL scoring;
  `src/parse.py` - parsing/visibility/layout; `src/filestore.py` - local store.
- `fixtures/` - synthetic resumes (incl. two-column PDF, injection PDF), JD, labels.
- `tests/run_all.py` - probes; `eval/run_eval.py` - labelled-fixture eval.
- `manifest.yaml`, `requirements.txt`, `requirements.lock` (validate output).

## Run it
    uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
    .venv/bin/python fixtures/gen_fixtures.py
    .venv/bin/python tests/run_all.py
    .venv/bin/python eval/run_eval.py
    .venv/bin/gravity validate
