from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))  # chief | referee
    display_name: Mapped[str] = mapped_column(String(50))


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)  # 唯一身份
    name: Mapped[str] = mapped_column(String(50))
    club: Mapped[str] = mapped_column(String(50))
    seed: Mapped[int] = mapped_column(Integer, unique=True)  # 稳定种子号
    carry_in: Mapped[float] = mapped_column(Float, default=0.0)  # 带入分（起始项）
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Tournament(Base):
    __tablename__ = "tournaments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    rounds: Mapped[list["Round"]] = relationship(back_populates="tournament")


class Round(Base):
    __tablename__ = "rounds"
    __table_args__ = (UniqueConstraint("tournament_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id"))
    number: Mapped[int] = mapped_column(Integer)
    # preparing -> published -> completed
    status: Mapped[str] = mapped_column(String(20), default="preparing")
    # 批准候选时留下的快照与说明（发布前复核用）
    approved_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    approved_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    cost_diff: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_club: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_attendance: Mapped[list | None] = mapped_column(JSON, nullable=True)
    snapshot_points: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    tournament: Mapped[Tournament] = relationship(back_populates="rounds")
    games: Mapped[list["Game"]] = relationship(back_populates="round")


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("round_id", "player_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    status: Mapped[str] = mapped_column(String(20), default="present")  # present | withdrawn
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class Game(Base):
    __tablename__ = "games"

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id"))
    table_no: Mapped[int] = mapped_column(Integer)
    player1_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    player2_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"), nullable=True)
    is_bye: Mapped[bool] = mapped_column(Boolean, default=False)
    # draft -> pending -> ready -> started -> reported/disputed -> confirmed
    status: Mapped[str] = mapped_column(String(20), default="draft")
    result: Mapped[str | None] = mapped_column(String(20), nullable=True)  # p1_win|draw|p2_win
    result_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    p1_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    p2_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    round: Mapped[Round] = relationship(back_populates="games")
    reports: Mapped[list["Report"]] = relationship(back_populates="game")


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (UniqueConstraint("game_id", "reporter_type", "result"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"))
    reporter_type: Mapped[str] = mapped_column(String(20))  # player1 | player2 | referee
    result: Mapped[str] = mapped_column(String(20))  # p1_win | draw | p2_win
    reporter_name: Mapped[str] = mapped_column(String(50), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    game: Mapped[Game] = relationship(back_populates="reports")


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    actor: Mapped[str] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Board(Base):
    """9×9 棋盘：一局已开赛的非轮空对局至多一个；裁判录子、观众延迟观赛都围绕它。"""
    __tablename__ = "boards"

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(
        ForeignKey("games.id"), unique=True, index=True
    )
    size: Mapped[int] = mapped_column(Integer, default=9)
    # delay_seconds=0 且 hold_last>0 → 步数政策；delay_seconds>0 → 时间政策
    delay_seconds: Mapped[int] = mapped_column(Integer, default=30)
    hold_last: Mapped[int] = mapped_column(Integer, default=0)
    # active | paused | ended
    status: Mapped[str] = mapped_column(String(20), default="active")
    pause_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 赛事结束不自动公开；裁判长批准全谱后才解除延迟
    full_released: Mapped[bool] = mapped_column(Boolean, default=False)
    released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    moves: Mapped[list["Move"]] = relationship(
        back_populates="board", order_by="Move.step_no", cascade="all, delete-orphan"
    )


class Move(Base):
    """步记录仅有：步号、黑白、坐标、服务端确认时刻；不据此判胜负。

    待核步（缺步/冲突落子）confirmed=False，不进入连续谱；
    修订不删原行，而是写 MoveRevision 并在原行留痕。
    """
    __tablename__ = "moves"
    __table_args__ = (UniqueConstraint("board_id", "step_no"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    board_id: Mapped[int] = mapped_column(ForeignKey("boards.id"), index=True)
    step_no: Mapped[int] = mapped_column(Integer)
    color: Mapped[str] = mapped_column(String(5))  # black | white
    coord: Mapped[str] = mapped_column(String(4))  # 9×9：A1..J9（跳过 I）
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # False = 待核（缺口/冲突），不属于已确认连续谱
    confirmed: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # 修订留痕（原坐标仍保留在 revisions 中）
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)
    revision_count: Mapped[int] = mapped_column(Integer, default=0)

    board: Mapped[Board] = relationship(back_populates="moves")


class MoveRevision(Base):
    """落子更正历史：已公开步更正要标修订并重建公开盘，原坐标保留可审计。"""
    __tablename__ = "move_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    move_id: Mapped[int] = mapped_column(ForeignKey("moves.id"), index=True)
    board_id: Mapped[int] = mapped_column(ForeignKey("boards.id"), index=True)
    step_no: Mapped[int] = mapped_column(Integer)
    old_coord: Mapped[str] = mapped_column(String(4))
    new_coord: Mapped[str] = mapped_column(String(4))
    reason: Mapped[str] = mapped_column(String(200), default="")
    was_public: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
