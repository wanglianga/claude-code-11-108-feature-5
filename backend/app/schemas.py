from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str


class PlayerIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=50)
    club: str = Field(min_length=1, max_length=50)
    seed: int
    carry_in: float = 0.0


class CheckinIn(BaseModel):
    player_id: int


class ApproveIn(BaseModel):
    games: list[tuple[int, int]]  # 每台的两位选手 id
    bye: int | None = None
    label: str = ""
    note: str = ""


class ConfirmIn(BaseModel):
    player_id: int


class PlayerReportIn(BaseModel):
    player_id: int
    result: str = Field(pattern="^(p1_win|draw|p2_win)$")


class RefereeReportIn(BaseModel):
    result: str = Field(pattern="^(p1_win|draw|p2_win)$")


class RuleIn(BaseModel):
    result: str = Field(pattern="^(p1_win|draw|p2_win)$")
    reason: str = ""


class CorrectIn(BaseModel):
    result: str = Field(pattern="^(p1_win|draw|p2_win)$")
    reason: str = Field(min_length=1)


class MoveIn(BaseModel):
    step_no: int = Field(ge=1, le=200)
    color: str = Field(pattern="^(black|white)$")
    coord: str = Field(min_length=2, max_length=4)


class PolicyIn(BaseModel):
    # 二选一：delay_seconds>0 为时间政策；否则按 hold_last 步数控住最新若干步
    delay_seconds: int = Field(default=0, ge=0, le=86400)
    hold_last: int = Field(default=0, ge=0, le=50)


class PauseIn(BaseModel):
    reason: str = Field(min_length=1, max_length=200)


class ReviseIn(BaseModel):
    coord: str = Field(min_length=2, max_length=4)
    reason: str = Field(min_length=1, max_length=200)


class ReleaseIn(BaseModel):
    reason: str = Field(default="裁判长批准公开全谱", max_length=200)
