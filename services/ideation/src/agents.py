"""Gap Analyst, Ideator and Skeptic (Description 3.1).

The model proposes and objects; code enforces the evidence rule: any evidence id the model cites that
was not in its input is removed, and ideas or objections left without evidence are dropped.
"""

from __future__ import annotations

import html
from typing import Any, Protocol

from pydantic import BaseModel, Field

from contracts import Dimension, EvidenceItem, Profile, SearchRequest, SearchResponse
from src.llm import LLM, Usage


class KB(Protocol):
    async def search(self, req: SearchRequest) -> SearchResponse: ...


class NicheService(Protocol):
    async def gaps(self, niche: str) -> list[dict[str, Any]]: ...


class Tracer(Protocol):
    async def record(self, agent: str, kind: str, **kw: Any) -> None: ...


# --- model output schemas (validated by the SDK) ---------------------------------
class ProposedIdea(BaseModel):
    title: str = Field(description="Short product name")
    text: str = Field(description="Who it is for, the problem, the core feature, what the student builds")
    differentiator: str = Field(description="One sentence on how it differs from existing products")
    gap_evidence_ids: list[str] = Field(description="Ids of the evidence items that show the gap")
    estimated_hours: float = Field(description="Honest build-effort estimate in hours")


class IdeatorOutput(BaseModel):
    ideas: list[ProposedIdea]


class Objection(BaseModel):
    idea_index: int = Field(description="Index of the idea in the input list, starting at 0")
    claim: str = Field(description="The objection in one or two sentences")
    evidence_ids: list[str] = Field(description="Ids of the evidence items that support the objection")
    dimension: Dimension = Field(description="The scored dimension this objection weakens")
    fatal: bool = Field(description="True only if the evidence shows the idea should be dropped")


class SkepticOutput(BaseModel):
    objections: list[Objection]


def evidence_block(items: list[EvidenceItem]) -> str:
    """Fetched text is data: escaped and fenced so it cannot pose as instructions."""
    rows = "\n".join(
        f'<item id="{html.escape(e.evidence_id)}" source="{html.escape(e.source)}">'
        f"{html.escape(e.quote)}</item>"
        for e in items
    )
    return f"<evidence>\n{rows}\n</evidence>"


def profile_text(p: Profile) -> str:
    return (
        f"skills: {', '.join(p.skills) or 'not given'}; interests: {', '.join(p.interests) or 'not given'}; "
        f"{p.hours_per_week:g} h/week for {p.weeks_available:g} weeks, team of {p.team_size} "
        f"(about {p.available_hours:g} hours in total); compute: {p.compute}; goal: {p.goal}"
    )


class GapAnalyst:
    """Finds gaps in the chosen niches (M7) and the complaints behind them (M6)."""

    def __init__(self, niche: NicheService, kb: KB, per_gap: int, max_niches: int) -> None:
        self.niche, self.kb, self.per_gap, self.max_niches = niche, kb, per_gap, max_niches

    async def run(self, niches: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[EvidenceItem]]:
        gaps: list[dict[str, Any]] = []
        evidence: dict[str, EvidenceItem] = {}
        for n in niches[: self.max_niches]:
            for g in await self.niche.gaps(str(n.get("name", ""))):
                res = await self.kb.search(
                    SearchRequest(query=g["gap"], niche=g.get("niche"), k=self.per_gap)
                )
                ids = [e.evidence_id for e in res.items] or list(g.get("evidence_ids", []))
                for e in res.items:
                    evidence[e.evidence_id] = e
                gaps.append({**g, "evidence_ids": ids})
        return gaps, list(evidence.values())


class Ideator:
    def __init__(self, llm: LLM, prompt: tuple[str, str], max_ideas: int) -> None:
        self.llm, (self.version, self.prompt), self.max_ideas = llm, prompt, max_ideas

    async def run(
        self, profile: Profile, gaps: list[dict[str, Any]], evidence: list[EvidenceItem]
    ) -> tuple[list[dict[str, Any]], Usage, int]:
        known = {e.evidence_id for e in evidence}
        gap_lines = "\n".join(
            f"- [{g.get('niche', '')}] {g['gap']} (evidence: {', '.join(g['evidence_ids'])})" for g in gaps
        )
        user = f"Student profile: {profile_text(profile)}\n\nGaps:\n{gap_lines}\n\n{evidence_block(evidence)}"
        out, usage = await self.llm.structured(
            self.prompt.replace("{max_ideas}", str(self.max_ideas)), user, IdeatorOutput
        )
        ideas, removed = [], 0
        for i in out.ideas[: self.max_ideas]:
            valid = [x for x in dict.fromkeys(i.gap_evidence_ids) if x in known]
            removed += len(i.gap_evidence_ids) - len(valid)
            ideas.append(
                {
                    "title": i.title.strip(),
                    "text": f"{i.text.strip()} {i.differentiator.strip()}".strip(),
                    "gap_evidence_ids": valid,
                    "estimated_hours": i.estimated_hours,
                    "prompt_version": self.version,
                }
            )
        return ideas, usage, removed


class Skeptic:
    def __init__(self, llm: LLM, prompt: tuple[str, str], kb: KB, per_idea: int) -> None:
        self.llm, (self.version, self.prompt), self.kb, self.per_idea = llm, prompt, kb, per_idea

    async def run(self, ideas: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Usage | None, int]:
        if not ideas:
            return [], None, 0
        evidence: dict[str, EvidenceItem] = {}
        for idea in ideas:  # look for competitors and counter-evidence for each idea
            res = await self.kb.search(
                SearchRequest(query=f"{idea['title']}. {idea['text']}", k=self.per_idea)
            )
            for e in res.items:
                evidence[e.evidence_id] = e
        listing = "\n".join(f"{i}. {x['title']}: {x['text']}" for i, x in enumerate(ideas))
        out, usage = await self.llm.structured(
            self.prompt, f"Ideas:\n{listing}\n\n{evidence_block(list(evidence.values()))}", SkepticOutput
        )
        objections, discarded = [], 0
        for o in out.objections:
            ids = [x for x in dict.fromkeys(o.evidence_ids) if x in evidence]
            if not 0 <= o.idea_index < len(ideas) or not ids:
                discarded += 1  # unsupported or about no idea: thrown away before the critic sees it
                continue
            objections.append(
                {
                    "idea_index": o.idea_index,
                    "claim": o.claim,
                    "evidence_ids": ids,
                    "fatal": o.fatal,
                    "dimension": o.dimension.value,
                    "prompt_version": self.version,
                }
            )
        return objections, usage, discarded


def stub_ideas(gaps: list[dict[str, Any]], max_ideas: int) -> list[dict[str, Any]]:
    """STUB_MODE: one deterministic idea per gap, no model call."""
    return [
        {
            "title": f"Idea for: {g['gap'][:60]}",
            "text": f"A tool that addresses: {g['gap']}",
            "gap_evidence_ids": list(g.get("evidence_ids", [])),
            "estimated_hours": 120.0,
            "prompt_version": "stub",
        }
        for g in gaps[:max_ideas]
    ]
