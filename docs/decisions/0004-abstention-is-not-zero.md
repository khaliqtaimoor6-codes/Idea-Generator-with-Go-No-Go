# 0004: An abstained dimension means INSUFFICIENT EVIDENCE

Status: Proposed (Taimoor to review and accept)

**Context:** When a scorer timed out, its dimension counted as score 0. In a reproduced run with the feasibility
scorer down, M11 answered NO-GO with score 44.0, which is a guess made from missing data.

**Options:** (1) keep 0, (2) drop the dimension and rescale the weights, (3) abstain.

**Decision:** (3). After the gates, any dimension with no evidence ids and confidence 0 gives INSUFFICIENT EVIDENCE,
and the card names it. A failed gate still wins. Such verdicts are never cached.

**Why:** The Description says the system abstains instead of guessing. The confidence formula alone does not catch one
missing scorer: the other dimensions keep the average above 0.5.

**Cost:** One unavailable scorer blocks a verdict. This adds a rule to Description 5.3, so the report must mention it.

**AI use:** Found and drafted with Claude Code.
