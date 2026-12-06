import pytest
from fastapi.testclient import TestClient

from contracts import Dimension, DimensionScore, EvidenceSummary, GateInputs, Profile, VerdictRequest
from src.config import load_config
from src.engine import apply_challenges, decide, shift_weight, weighted_score
from src.main import app

CFG = load_config()
PORTFOLIO = {"demand_pain": 3.5, "competition": 2.0, "differentiation": 3.0,
             "feasibility": 4.0, "risk": 3.5, "learning": 4.5}


def make_req(values=PORTFOLIO, conf=0.8, goal="portfolio", sources=5, platforms=3,
             effort=100, blocker=None, duplicate=None) -> VerdictRequest:
    return VerdictRequest(
        idea_id="idea_5", run_id="run_1",
        profile=Profile(user_id="u1", hours_per_week=10, weeks_available=12, team_size=2, goal=goal),
        scores=[DimensionScore(dimension=Dimension(d), score=v, confidence=conf,
                               evidence_ids=["card_1#c0"], rubric_version=f"{d}@v1")
                for d, v in values.items()],
        evidence=EvidenceSummary(n_sources=sources, n_platforms=platforms),
        gates=GateInputs(estimated_effort_hours=effort, risk_blocker=blocker,
                         duplicate_product=duplicate),
    )


# --- worked example (Description 5.4) ---------------------------------------
def test_worked_example_score_is_70_5_and_borderline_go():
    v = decide(make_req(), CFG)
    assert v.score == 70.5
    assert v.verdict == "GO"
    assert v.stability == "BORDERLINE"
    assert v.sensitivity["runs"] == 14
    assert any(f["change"] == "weight feasibility -20%" for f in v.sensitivity["flips"])


def test_worked_example_feasibility_weight_shift_gives_69_9():
    w = shift_weight(CFG.weights["portfolio"], "feasibility", -0.2)
    assert sum(w.values()) == pytest.approx(100)
    values = {Dimension(k): x for k, x in PORTFOLIO.items()}
    assert weighted_score(values, w) == pytest.approx(69.87, abs=0.01)


def test_worked_example_competition_3_is_stable_go_at_73_5():
    v = decide(make_req({**PORTFOLIO, "competition": 3.0}), CFG)
    assert (v.verdict, v.stability, v.score) == ("GO", "STABLE", 73.5)
    assert v.what_would_make_go == []


def test_borderline_go_suggests_what_would_make_it_stable():
    v = decide(make_req(), CFG)
    assert v.what_would_make_go
    best = v.what_would_make_go[0]
    assert best.new_verdict == "GO"
    better = make_req({**PORTFOLIO, best.dimension.value: best.new_score_value})
    assert decide(better, CFG).stability == "STABLE"


# --- gates --------------------------------------------------------------------
@pytest.mark.parametrize("sources,platforms", [(2, 2), (3, 1), (0, 0)])
def test_evidence_gate_fails_gives_insufficient(sources, platforms):
    v = decide(make_req(sources=sources, platforms=platforms), CFG)
    assert v.verdict == "INSUFFICIENT_EVIDENCE" and v.gates["evidence"] == "fail"
    assert v.score is None


def test_evidence_gate_edge_passes():
    assert decide(make_req(sources=3, platforms=2), CFG).gates["evidence"] == "pass"


def test_feasibility_gate_states_hours_gap():
    v = decide(make_req(effort=300), CFG)  # team has 10*12*2 = 240 h
    assert v.verdict == "NO-GO" and v.gates["feasibility"] == "fail"
    assert "gap 60 h" in v.reasons[0]


def test_feasibility_gate_edge_exact_hours_passes():
    assert decide(make_req(effort=240), CFG).gates["feasibility"] == "pass"


def test_same_idea_differs_by_student_hours():
    big = make_req(effort=200)
    solo = big.model_copy(update={"profile": big.profile.model_copy(
        update={"team_size": 1, "hours_per_week": 2, "weeks_available": 10})})
    assert decide(big, CFG).verdict == "GO"
    assert decide(solo, CFG).verdict == "NO-GO"


def test_risk_gate_names_blocker():
    v = decide(make_req(blocker="Stores medical records"), CFG)
    assert v.verdict == "NO-GO" and "medical" in v.reasons[0]


def test_duplicate_gate_fails_when_low_differentiation():
    v = decide(make_req({**PORTFOLIO, "differentiation": 2.5}, duplicate="Notion"), CFG)
    assert v.verdict == "NO-GO" and "Notion" in v.reasons[0]


def test_duplicate_gate_passes_with_differentiation_3():
    v = decide(make_req(duplicate="Notion"), CFG)
    assert v.gates["duplicate"] == "pass"


def test_gate_order_evidence_before_feasibility():
    v = decide(make_req(sources=1, effort=10_000), CFG)
    assert v.verdict == "INSUFFICIENT_EVIDENCE"


# --- thresholds, floor, confidence -----------------------------------------
def test_low_confidence_abstains():
    v = decide(make_req(conf=0.3, sources=3), CFG)  # 0.7*0.3 + 0.3*0.6 = 0.39
    assert v.verdict == "INSUFFICIENT_EVIDENCE"
    assert v.confidence == pytest.approx(0.39)


def test_confidence_edge_0_5_is_allowed():
    # 0.7*c + 0.3*1 = 0.5  ->  c = 2/7
    v = decide(make_req(conf=2 / 7), CFG)
    assert v.verdict != "INSUFFICIENT_EVIDENCE"


def test_floor_breach_gives_pivot_even_with_high_score():
    v = decide(make_req({**PORTFOLIO, "feasibility": 5, "learning": 5, "risk": 1.0,
                         "demand_pain": 5, "differentiation": 5}), CFG)
    assert v.score >= 70
    assert v.verdict == "PIVOT" and v.weakest_dimension == Dimension.risk


def test_learning_is_not_floored():
    vals = {**PORTFOLIO, "competition": 3.0, "differentiation": 4.0, "learning": 1.0,
            "feasibility": 5, "demand_pain": 5}  # score 72
    assert decide(make_req(vals), CFG).verdict == "GO"


def test_t_go_edge_exactly_70_is_go():
    vals = {d: 3.5 for d in PORTFOLIO}  # 3.5 * 100 / 5 = 70
    assert decide(make_req(vals), CFG).verdict == "GO"


def test_t_no_edge_exactly_50_is_pivot_and_below_is_no_go():
    assert decide(make_req({d: 2.5 for d in PORTFOLIO}), CFG).verdict == "PIVOT"
    assert decide(make_req({d: 2.0 for d in PORTFOLIO}), CFG).verdict == "NO-GO"


def test_deterministic_same_input_same_output():
    r = make_req()
    assert decide(r, CFG) == decide(r, CFG)


def test_missing_dimension_is_rejected():
    r = make_req()
    r.scores.pop()
    with pytest.raises(ValueError):
        decide(r, CFG)


# --- challenge ------------------------------------------------------------
def test_challenge_lowers_score_and_caps_at_one():
    scores = make_req().scores
    out = apply_challenges(scores, [Dimension.competition] * 3)
    comp = next(s for s in out if s.dimension == Dimension.competition)
    assert comp.score == 1.0 and comp.confidence == pytest.approx(0.6)


def test_config_weights_add_to_100():
    for w in CFG.weights.values():
        assert sum(w.values()) == 100


# --- API --------------------------------------------------------------------
client = TestClient(app)


def test_api_health_ready_verdict_whatif():
    assert client.get("/health").status_code == 200
    assert client.get("/ready").json()["status"] == "ready"
    body = make_req().model_dump(mode="json")
    assert client.post("/verdict", json=body).json()["verdict"] == "GO"
    r = client.post("/whatif", json={"request": body, "dimension": "competition", "new_score": 3.0})
    assert r.json()["version"] == 2 and r.json()["stability"] == "STABLE"


def test_api_challenge_and_bad_input():
    body = make_req().model_dump(mode="json")
    r = client.post("/challenge", json={"request": body, "accepted_objections": ["competition"]})
    assert r.json()["verdict"] in {"PIVOT", "GO"}
    body["scores"] = body["scores"][:5]
    assert client.post("/verdict", json=body).status_code == 422


def _abstain(r: VerdictRequest, *dims: Dimension) -> VerdictRequest:
    for i, s in enumerate(r.scores):
        if s.dimension in dims:
            r.scores[i] = s.model_copy(update={"score": 0.0, "confidence": 0.0, "evidence_ids": []})
    return r


def test_partial_abstention_scores_the_rest_and_says_so():
    v = decide(_abstain(make_req(), Dimension.feasibility), CFG)
    assert v.verdict != "INSUFFICIENT_EVIDENCE"
    assert any("Partial evidence" in x and "feasibility" in x for x in v.reasons)
    assert v.weights["feasibility"] == 0 and sum(v.weights.values()) == pytest.approx(100)
    assert v.score == pytest.approx(67.33, abs=0.01)


def test_abstention_below_min_coverage_still_abstains():
    r = _abstain(make_req(goal="course_project"), Dimension.demand_pain,
                 Dimension.competition, Dimension.differentiation, Dimension.risk)  # 45 of 100 missing
    v = decide(r, CFG)
    assert v.verdict == "INSUFFICIENT_EVIDENCE" and v.score is None
    assert "No evidence-backed score" in v.reasons[0]


def test_min_coverage_edge_exactly_06_is_scored_but_055_is_not():
    six = _abstain(make_req(), Dimension.demand_pain, Dimension.competition,
                   Dimension.risk)  # portfolio: 40 of 100 missing
    assert decide(six, CFG).verdict != "INSUFFICIENT_EVIDENCE"
    more = _abstain(make_req(), Dimension.demand_pain, Dimension.competition,
                    Dimension.differentiation)  # 45 of 100 missing
    assert decide(more, CFG).verdict == "INSUFFICIENT_EVIDENCE"


def test_partial_abstention_never_returns_go_while_a_floored_dimension_is_unknown():
    r = _abstain(make_req({d: 5.0 for d in PORTFOLIO}), Dimension.feasibility)
    v = decide(r, CFG)
    assert v.score is not None and v.score >= CFG.t_go  # the covered dimensions alone reach GO
    assert v.verdict == "PIVOT"  # but the floor cannot be checked for an unknown dimension


def test_a_failed_gate_still_wins_over_an_abstention():
    r = make_req(blocker="illegal")
    r.scores[0] = r.scores[0].model_copy(update={"score": 0.0, "confidence": 0.0, "evidence_ids": []})
    assert decide(r, CFG).verdict == "NO-GO"


def test_portfolio_60_needs_two_changes_and_gets_them():
    v = decide(make_req({d: 3.0 for d in PORTFOLIO}), CFG)  # no single raise is enough
    assert (v.verdict, v.score) == ("PIVOT", 60.0)
    assert v.what_would_make_go and all(" and " in w.change and w.new_score >= 70 for w in v.what_would_make_go)


@pytest.mark.parametrize("goal", ["startup", "portfolio", "course_project"])
@pytest.mark.parametrize("level", [1.0, 2.0, 2.5, 3.0, 3.4])
def test_every_suggestion_really_reaches_go_or_there_is_none(goal, level):
    v = decide(make_req({d: level for d in PORTFOLIO}, goal=goal), CFG)
    if level >= 3.0:
        assert v.what_would_make_go
    for w in v.what_would_make_go:
        assert w.new_verdict == "GO" and w.new_score >= CFG.t_go


def test_advice_never_contains_a_target_score():
    for d in (2.5, 3.0, 3.4):
        for w in decide(make_req({k: d for k in PORTFOLIO}), CFG).what_would_make_go:
            assert not any(ch.isdigit() for ch in w.change)


def test_unscored_dimensions_show_no_score_and_no_passed_gate():
    r = make_req()
    r.scores[:] = [s.model_copy(update={"score": 0.0, "confidence": 0.0, "evidence_ids": []}) for s in r.scores]
    v = decide(r, CFG)
    assert v.score is None and set(v.gates) == {"evidence"}


def test_ready_reports_the_engine_version_used_as_cache_version():
    assert client.get("/ready").json()["config"] == f"{CFG.version}/m11@v3"
