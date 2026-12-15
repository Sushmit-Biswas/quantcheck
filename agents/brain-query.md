# Agent Workflow: `brain-query`

Answer technical, mathematical, or architectural questions about QuantCheck strictly from the `brain/` vault and `docs/`, citing exact files and flagging gaps.

## Steps
1. **Locate evidence**: Search `brain/index.md`, `brain/resources/`, `docs/srs/`, `docs/design/`, and `docs/adr/` for relevant notes and decisions.
2. **Synthesize with attribution**:
   - Separate **Confirmed decisions** (in `docs/adr/` or `docs/srs/`) from **Domain research** (in `brain/resources/`) and **Open questions**.
   - Quote exact parameter conventions (e.g., periodic vs. annualized Sharpe in DSR, Pearson vs. excess kurtosis, equities `252` vs. crypto `365`).
3. **Flag missing evidence**: If the vault lacks an answer or contains conflicting assumptions, state explicitly what is missing and recommend a `brain-ingest` or ADR step.

## Output Format
- **Answer**: Direct technical response.
- **Evidence**: File paths and `[[wikilinks]]` consulted.
- **Edge cases / caveats**: Relevant numerical or domain traps.
- **Gaps / uncertainties**: Anything unverified or undecided.
