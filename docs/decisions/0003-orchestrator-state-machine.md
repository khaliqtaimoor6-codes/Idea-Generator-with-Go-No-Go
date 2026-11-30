# 0003: Hand-written state machines for the orchestrator

Status: Proposed (Taimoor to review and accept)

**Context:** M3 must run Validate and Discover as testable state machines, in parallel, with budgets and user prompts.

**Options:** (1) LangGraph, (2) hand-written async state machines, (3) one agent loop driven by a model.

**Decision:** (2). States are an enum; each handler returns the next state.

**Why:** Every transition can be tested without a model: 43 orchestrator tests run in about 12 s. An audit found
that parallel ideas could hang on two approval prompts at once; one lock shared by the runs fixed it.

**Cost:** Run state lives in memory, so M3 runs one replica and a restart loses the runs in progress.

**AI use:** Drafted and implemented with Claude Code; bugs were reproduced before they were fixed.
