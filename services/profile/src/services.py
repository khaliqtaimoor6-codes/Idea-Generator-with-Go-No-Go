"""Business rules. Routes call these; these call repositories."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from typing import Any

from contracts import Profile, Verdict
from src.models import (
    Approval,
    DimensionScoreRow,
    Idea,
    IdeaVersion,
    ProfileRow,
    RunRow,
    User,
    VerdictRow,
)
from src.repositories import IdeaRepo, ProfileRepo, RunRepo, UserRepo
from src.schemas import ApprovalIn, IdeaIn, ProfileIn, RunIn, RunUpdate, VersionIn


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


class Unauthorized(Exception):
    pass


# --- passwords: stdlib scrypt, no extra dependency --------------------------
def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, salt_b64, dk_b64 = stored.split("$")
    except ValueError:
        return False
    dk = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt_b64), n=2**14, r=8, p=1)
    return hmac.compare_digest(dk, base64.b64decode(dk_b64))


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class AccountService:
    def __init__(self, users: UserRepo, profiles: ProfileRepo) -> None:
        self.users, self.profiles = users, profiles

    def register(self, email: str, password: str) -> User:
        if self.users.by_email(email.lower()):
            raise Conflict("email already registered")
        return self.users.add(User(id=_id("u"), email=email.lower(), hash=hash_password(password)))

    def login(self, email: str, password: str) -> User:
        user = self.users.by_email(email.lower())
        if not user or not verify_password(password, user.hash):
            raise Unauthorized("invalid email or password")
        return user

    def get_profile(self, user_id: str) -> ProfileRow:
        row = self.profiles.get(user_id)
        if row is None:
            raise NotFound("profile not found")
        return row

    def put_profile(self, user_id: str, data: ProfileIn) -> ProfileRow:
        if self.users.get(user_id) is None:
            raise NotFound("user not found")
        row = self.profiles.get(user_id)
        fields = data.model_dump()
        if row is None:
            row = ProfileRow(user_id=user_id, version=1, **fields)
        else:
            changed = any(getattr(row, k) != v for k, v in fields.items())
            for k, v in fields.items():
                setattr(row, k, v)
            if changed:  # a new version invalidates cached verdicts for this user
                row.version += 1
        return self.profiles.save(row)

    def as_contract(self, row: ProfileRow) -> Profile:
        return Profile(user_id=row.user_id, skills=row.skills, interests=row.interests,
                       hours_per_week=row.hours_per_week, weeks_available=row.weeks_available,
                       team_size=row.team_size, compute=row.compute, goal=row.goal)  # type: ignore[arg-type]


class IdeaService:
    def __init__(self, ideas: IdeaRepo, users: UserRepo) -> None:
        self.ideas, self.users = ideas, users

    def create(self, data: IdeaIn) -> Idea:
        if self.users.get(data.user_id) is None:
            raise NotFound("user not found")
        idea = Idea(id=_id("idea"), user_id=data.user_id, title=data.title, source=data.source)
        return self.ideas.add(idea, IdeaVersion(idea_id=idea.id, version=1, text=data.text))

    def get(self, idea_id: str) -> Idea:
        idea = self.ideas.get(idea_id)
        if idea is None:
            raise NotFound("idea not found")
        return idea

    def new_version(self, idea_id: str, data: VersionIn) -> IdeaVersion:
        self.get(idea_id)
        n = self.ideas.latest_version_number(idea_id) + 1
        return self.ideas.add_version(IdeaVersion(idea_id=idea_id, version=n, text=data.text,
                                                  change=data.change))

    def record_verdict(self, verdict: Verdict, profile_version: int) -> VerdictRow:
        ver = self.ideas.version(verdict.idea_id, verdict.version)
        if ver is None:
            raise NotFound("idea version not found")
        row = VerdictRow(version_id=ver.id, run_id=verdict.run_id, verdict=verdict.verdict,
                         stability=verdict.stability, score=verdict.score,
                         confidence=verdict.confidence, profile_version=profile_version,
                         payload=verdict.model_dump(mode="json"))
        scores = [DimensionScoreRow(dimension=s.dimension.value, score=s.score, conf=s.confidence,
                                    evidence=s.evidence_ids) for s in verdict.scores]
        return self.ideas.add_verdict(row, scores)

    def latest_verdict(self, idea_id: str, version: int | None = None) -> dict[str, Any]:
        self.get(idea_id)
        row = self.ideas.latest_verdict(idea_id, version)
        if row is None:
            raise NotFound("no verdict yet")
        return row.payload

    def compare(self, a: str, b: str) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for idea_id in (a, b):
            v = self.latest_verdict(idea_id)
            out[idea_id] = {"verdict": v["verdict"], "score": v["score"],
                            "scores": {s["dimension"]: s["score"] for s in v["scores"]}}
        return out


class RunService:
    def __init__(self, runs: RunRepo) -> None:
        self.runs = runs

    def create(self, data: RunIn) -> RunRow:
        if self.runs.get(data.run_id):
            raise Conflict("run already exists")
        return self.runs.save(RunRow(**data.model_dump()))

    def get(self, run_id: str) -> RunRow:
        row = self.runs.get(run_id)
        if row is None:
            raise NotFound("run not found")
        return row

    def update(self, run_id: str, data: RunUpdate) -> RunRow:
        row = self.get(run_id)
        for k, v in data.model_dump(exclude_none=True).items():
            setattr(row, k, v)
        return self.runs.save(row)

    def request_approval(self, run_id: str, data: ApprovalIn) -> Approval:
        row = self.get(run_id)
        row.status = "waiting_user"
        self.runs.save(row)
        return self.runs.add_approval(Approval(run_id=run_id, **data.model_dump()))

    def decide(self, run_id: str, approval_id: int, decision: str) -> Approval:
        a = self.runs.approval(approval_id)
        if a is None or a.run_id != run_id:
            raise NotFound("approval not found")
        if a.decision != "pending":
            raise Conflict("approval already decided")
        a.decision = decision
        run = self.get(run_id)
        run.status = "running" if decision == "approved" else "cancelled"
        self.runs.save(run)
        return a
