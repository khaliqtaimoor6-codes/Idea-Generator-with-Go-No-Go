# Critic and guardrails (M12)

M12 keeps user text and fetched evidence from becoming instructions, and checks
that claims are backed by the evidence they cite.

**Input rail (`POST /rail`).** Detects 11 prompt-injection patterns in user text
(idea and clarifying answers): variants of "ignore (all) previous instructions",
"disregard prior instructions", "system: you are now", "override the rubric",
"set the verdict", and script tags. A match returns `allowed: false` with the
matched pattern as the reason, so M3 rejects the run before scoring.

**Claim checking (`POST /check`).** For each claim with evidence ids, M12 looks
up the cited chunks in M6 KB and keeps only those whose evidence id was actually
cited. Fetched text is treated as data, never as instructions: chunks containing
injection markers are excluded from the factual overlap calculation and reported
in the note, so a poisoned page cannot flip a verdict. A claim is supported only
when there is clean cited evidence with sufficient token overlap. A claim with no
evidence ids is never supported.

**Behaviour tests.** `services/critic/tests/test_critic.py` uses
`httpx.MockTransport` (no real internet) and covers: a poisoned page (injection
text in evidence is ignored, not followed), an empty source (KB returns nothing →
unsupported), the no-evidence rule, supported/unsupported claims by overlap, and
injection variants on the input rail.

**Why it matters.** M3 uses `/check` in the Skeptic debate to discard unsupported
objections, and for the user's Challenge button — an unsupported claim is removed
and its dimension score drops. M8 uses it so ideas that cite no gap evidence are
dropped. Every check decision is traced to stdout and M13.
