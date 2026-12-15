"""Persistence for quarterly runs: covenant tests, tie-outs and sign-offs.

SQLite by default (``data/processed/covenantdesk.db``), Postgres when ``DATABASE_URL`` says so
(docker-compose sets it). The schema is managed by Alembic (``migrations/``); ``init_db``
creates it directly for tests and one-off use.

Every run stores what the reviewer was shown (the pack fingerprint) and the audit log's head
hash at sign-off, so a decision can be matched to its evidence later.

Requires the ``db`` extra.
"""

from __future__ import annotations

import os
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    create_engine,
    func,
    select,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_URL = f"sqlite:///{ROOT / 'data' / 'processed' / 'covenantdesk.db'}"


class Base(DeclarativeBase):
    pass


class Run(Base):
    """One issuer-quarter as assembled for review."""

    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    issuer: Mapped[str] = mapped_column(String(80), index=True)
    as_of: Mapped[date] = mapped_column(Date, index=True)
    pack_sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tests: Mapped[list[CovenantTestRow]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    tieouts: Mapped[list[TieoutRow]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    signoffs: Mapped[list[SignoffRow]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class CovenantTestRow(Base):
    __tablename__ = "covenant_tests"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    covenant: Mapped[str] = mapped_column(String(80))
    period_end: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(32))
    value: Mapped[Decimal | None] = mapped_column(Numeric(28, 10))
    headroom: Mapped[Decimal | None] = mapped_column(Numeric(28, 10))
    note: Mapped[str] = mapped_column(Text, default="")
    run: Mapped[Run] = relationship(back_populates="tests")


class TieoutRow(Base):
    __tablename__ = "tieouts"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    figure: Mapped[str] = mapped_column(String(120))
    period_end: Mapped[date] = mapped_column(Date)
    ours: Mapped[str | None] = mapped_column(String(40))
    theirs: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(32))
    explanation: Mapped[str] = mapped_column(Text, default="")
    run: Mapped[Run] = relationship(back_populates="tieouts")


class SignoffRow(Base):
    __tablename__ = "signoffs"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    decision: Mapped[str] = mapped_column(String(32))
    reviewer: Mapped[str] = mapped_column(String(120))
    note: Mapped[str] = mapped_column(Text, default="")
    audit_head: Mapped[str] = mapped_column(String(64))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    run: Mapped[Run] = relationship(back_populates="signoffs")


def engine(url: str | None = None) -> Engine:
    url = url or os.environ.get("DATABASE_URL") or DEFAULT_URL
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, future=True)


def init_db(eng: Engine) -> None:
    Base.metadata.create_all(eng)


def _d(text: str) -> date:
    return date.fromisoformat(text[:10])


def _dec(v: Any) -> Decimal | None:
    return None if v in (None, "", "None") else Decimal(str(v))


def save_run(
    eng: Engine,
    issuer: str,
    as_of: str,
    pack_sha256: str,
    tests: list[dict[str, Any]],
    tieouts: list[dict[str, Any]],
) -> int:
    """Store one issuer-quarter; returns the run id."""
    with Session(eng) as s:
        run = Run(issuer=issuer, as_of=_d(as_of), pack_sha256=pack_sha256)
        run.tests = [
            CovenantTestRow(
                covenant=t["covenant"],
                period_end=_d(t["date"]),
                status=t["status"],
                value=_dec(t.get("value")),
                headroom=_dec(t.get("headroom")),
                note=t.get("note") or "",
            )
            for t in tests
        ]
        run.tieouts = [
            TieoutRow(
                figure=str(t.get("figure")),
                period_end=_d(str(t["date"])),
                ours=None if t.get("ours") is None else str(t["ours"]),
                theirs=None if t.get("theirs") is None else str(t["theirs"]),
                status=str(t.get("status")),
                explanation=str(t.get("explanation") or ""),
            )
            for t in tieouts
        ]
        s.add(run)
        s.commit()
        return run.id


def record_signoff(
    eng: Engine, run_id: int, decision: str, reviewer: str, note: str, audit_head: str
) -> None:
    with Session(eng) as s:
        s.add(SignoffRow(run_id=run_id, decision=decision, reviewer=reviewer, note=note,
                         audit_head=audit_head, decided_at=datetime.now(UTC)))  # fmt: skip
        s.commit()


def history(eng: Engine, issuer: str) -> list[dict[str, Any]]:
    """Every stored run for an issuer, newest first, with its latest decision."""
    with Session(eng) as s:
        runs = s.scalars(select(Run).where(Run.issuer == issuer).order_by(Run.id.desc())).all()
        out = []
        for r in runs:
            last = max(r.signoffs, key=lambda x: x.id, default=None)
            out.append({
                "run_id": r.id,
                "as_of": r.as_of.isoformat(),
                "pack_sha256": r.pack_sha256,
                "tests": len(r.tests),
                "potential_breaches": sum(t.status == "potential_breach" for t in r.tests),
                "cannot_test": sum(t.status == "cannot_test" for t in r.tests),
                "tieout_breaks": sum(t.status == "break" for t in r.tieouts),
                "decision": last.decision if last else None,
                "reviewer": last.reviewer if last else None,
                "audit_head": last.audit_head if last else None,
            })  # fmt: skip
        return out
