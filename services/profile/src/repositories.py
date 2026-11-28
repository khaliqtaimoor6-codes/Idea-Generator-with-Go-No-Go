"""Data-access layer: the only code that talks SQL."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.models import (
    Approval,
    Conversation,
    DimensionScoreRow,
    Idea,
    IdeaVersion,
    ProfileRow,
    RunRow,
    User,
    VerdictRow,
)


class UserRepo:
    def __init__(self, s: Session) -> None:
        self.s = s

    def by_email(self, email: str) -> User | None:
        return self.s.scalar(select(User).where(User.email == email))

    def get(self, user_id: str) -> User | None:
        return self.s.get(User, user_id)

    def add(self, user: User) -> User:
        self.s.add(user)
        self.s.commit()
        return user


class ProfileRepo:
    def __init__(self, s: Session) -> None:
        self.s = s

    def get(self, user_id: str) -> ProfileRow | None:
        return self.s.get(ProfileRow, user_id)

    def save(self, row: ProfileRow) -> ProfileRow:
        self.s.add(row)
        self.s.commit()
        return row


class IdeaRepo:
    def __init__(self, s: Session) -> None:
        self.s = s

    def get(self, idea_id: str) -> Idea | None:
        return self.s.get(Idea, idea_id)

    def list_for_user(self, user_id: str) -> list[Idea]:
        return list(self.s.scalars(select(Idea).where(Idea.user_id == user_id)
                                   .order_by(Idea.created_at.desc())))

    def add(self, idea: Idea, first: IdeaVersion) -> Idea:
        self.s.add_all([idea, first])
        self.s.commit()
        return idea

    def versions(self, idea_id: str) -> list[IdeaVersion]:
        return list(self.s.scalars(select(IdeaVersion).where(IdeaVersion.idea_id == idea_id)
                                   .order_by(IdeaVersion.version)))

    def version(self, idea_id: str, version: int) -> IdeaVersion | None:
        return self.s.scalar(select(IdeaVersion).where(IdeaVersion.idea_id == idea_id,
                                                       IdeaVersion.version == version))

    def latest_version_number(self, idea_id: str) -> int:
        return self.s.scalar(select(func.max(IdeaVersion.version))
                             .where(IdeaVersion.idea_id == idea_id)) or 0

    def add_version(self, v: IdeaVersion) -> IdeaVersion:
        self.s.add(v)
        self.s.commit()
        return v

    def add_verdict(self, v: VerdictRow, scores: list[DimensionScoreRow]) -> VerdictRow:
        self.s.add(v)
        self.s.flush()
        for sc in scores:
            sc.verdict_id = v.id
        self.s.add_all(scores)
        self.s.commit()
        return v

    def latest_verdict(self, idea_id: str, version: int | None = None) -> VerdictRow | None:
        q = (select(VerdictRow).join(IdeaVersion, VerdictRow.version_id == IdeaVersion.id)
             .where(IdeaVersion.idea_id == idea_id))
        if version is not None:
            q = q.where(IdeaVersion.version == version)
        return self.s.scalar(q.order_by(IdeaVersion.version.desc(), VerdictRow.id.desc()).limit(1))

    def conversation(self, idea_id: str) -> Conversation:
        conv = self.s.get(Conversation, idea_id)
        if conv is None:
            conv = Conversation(idea_id=idea_id, turns=[])
            self.s.add(conv)
        return conv

    def append_turn(self, idea_id: str, turn: dict[str, Any]) -> Conversation:
        conv = self.conversation(idea_id)
        conv.turns = [*conv.turns, turn]  # reassign so JSON change is tracked
        self.s.commit()
        return conv


class RunRepo:
    def __init__(self, s: Session) -> None:
        self.s = s

    def get(self, run_id: str) -> RunRow | None:
        return self.s.get(RunRow, run_id)

    def save(self, row: RunRow) -> RunRow:
        self.s.add(row)
        self.s.commit()
        return row

    def add_approval(self, a: Approval) -> Approval:
        self.s.add(a)
        self.s.commit()
        return a

    def approval(self, approval_id: int) -> Approval | None:
        return self.s.get(Approval, approval_id)

    def approvals(self, run_id: str) -> list[Approval]:
        return list(self.s.scalars(select(Approval).where(Approval.run_id == run_id)))
