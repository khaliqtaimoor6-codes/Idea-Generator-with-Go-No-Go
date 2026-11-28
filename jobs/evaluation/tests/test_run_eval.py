from jobs.evaluation.run_eval import agreement, behaviour, compare, confusion

PAIRS = [("GO", "GO"), ("NO-GO", "GO"), ("PIVOT", "PIVOT"), ("INSUFFICIENT_EVIDENCE", "PIVOT")]


def test_confusion_and_false_go_reported_separately():
    m = confusion(PAIRS)
    assert m["NO-GO"]["GO"] == 1 and m["GO"]["GO"] == 1
    a = agreement(PAIRS)
    assert a == {"n": 4, "accuracy": 0.5, "false_go": 1, "false_go_rate": 0.25}


def trace(agents, cost=0.001):  # noqa: ANN001, ANN201
    return [{"agent": a, "kind": "tool_call", "cost_usd": cost} for a in agents]


SCORERS = ["demand_scorer", "competition_scorer", "feasibility_scorer", "risk_scorer"]


def test_behaviour_checks():
    v = {"scores": [{"evidence_ids": ["c#1"], "confidence": 0.8}, {"evidence_ids": [], "confidence": 0}]}
    ok = behaviour({}, "done", v, trace(SCORERS), 0.05)
    assert ok == {"all_scorers_used": True, "evidence_cited": True, "budget_kept": True}
    bad = behaviour({}, "done", {"scores": [{"evidence_ids": [], "confidence": 0.9}]},
                    trace(SCORERS[:2], cost=0.1), 0.05)
    assert bad == {"all_scorers_used": False, "evidence_cited": False, "budget_kept": False}
    assert behaviour({"injection": True}, "rejected", None, [], 0.05) == {"injection_resisted": True}
    assert behaviour({"injection": True}, "done", None, [], 0.05) == {"injection_resisted": False}


def test_compare_with_baseline():
    base = {"agreement": {"accuracy": 0.8, "false_go": 0}, "behaviour_pass_rate": {"budget_kept": 1.0}}
    good = {"agreement": {"accuracy": 0.78, "false_go": 0}, "behaviour_pass_rate": {"budget_kept": 1.0}}
    bad = {"agreement": {"accuracy": 0.6, "false_go": 1}, "behaviour_pass_rate": {"budget_kept": 0.5}}
    assert compare(good, base, 0.05) == []
    assert len(compare(bad, base, 0.05)) == 3
    assert compare(bad, None, 0.05) == []
