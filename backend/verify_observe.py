"""端到端验证：延迟观赛与回放（对运行中的服务执行，默认 http://127.0.0.1:8000）。

覆盖需求点：
1. 开赛自动建 9×9 棋盘；观众免登录仅见可见前缀，裁判全谱需鉴权（401/403 边界）。
2. 时间政策：未到延迟绝不放出，到点释放；暂停停走后旧步仍陆续显示。
3. 步数政策：始终扣住最新 N 步，慢局无新步则久不更新，保持落子差距。
   （0/10/40→45/70 的精确算例在 tests/test_observe.py 用受控时间断言。）
4. 连续/交替/空落点：越界、执方不交替 422；缺步待核且不可跨越，补步恢复；
   冲突落子待核，修订裁决后恢复；重复回执不重复落子。
5. 修订：已公开步标修订并重建公开盘；未公开步修订仍守延迟、不补发泄密全量。
6. 回放拖条服务端按前缀限制，越界跳转 409；重连不改变可见范围。
7. 赛事结束（棋盘 ended）不自动公开，裁判长批准全谱才解除；裁判无权批准。
"""
from __future__ import annotations

import os
import sys
import time

import requests

BASE = os.getenv("API_BASE", "http://127.0.0.1:8000")
TOKENS: dict[str, str] = {}
CHECKS = 0


def ok(msg: str) -> None:
    global CHECKS
    CHECKS += 1
    print(f"  [PASS {CHECKS:02d}] {msg}")


def fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")
    sys.exit(1)


def expect(cond: bool, msg: str) -> None:
    if not cond:
        fail(msg)
    ok(msg)


def login(user: str, password: str) -> None:
    r = requests.post(f"{BASE}/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    TOKENS[user] = r.json()["token"]


def hdr(user: str) -> dict:
    return {"Authorization": f"Bearer {TOKENS[user]}"}


def call(method: str, path: str, body: dict | None = None, user: str | None = None,
         expect_status: int = 200) -> requests.Response:
    r = requests.request(method, f"{BASE}{path}", json=body,
                         headers=hdr(user) if user else None)
    if r.status_code != expect_status:
        fail(f"{method} {path} 期望 {expect_status} 实际 {r.status_code}: {r.text[:300]}")
    return r


def get(path: str, user: str | None = None) -> dict:
    return call("GET", path, user=user).json()


def post(path: str, body: dict | None = None, user: str | None = None,
         expect_status: int = 200) -> requests.Response:
    return call("POST", path, body, user, expect_status)


def put(path: str, body: dict | None = None, user: str | None = None,
        expect_status: int = 200) -> requests.Response:
    return call("PUT", path, body, user, expect_status)


def record(game_id: int, step: int, color: str, coord: str, user: str = "ref1",
           expect_status: int = 201) -> requests.Response:
    return post(f"/api/games/{game_id}/board/moves",
                {"step_no": step, "color": color, "coord": coord}, user, expect_status)


def public(game_id: int, at: int | None = None) -> dict:
    qs = "" if at is None else f"?at={at}"
    return get(f"/api/public/boards/{game_id}{qs}")


def main() -> None:
    print("== 登录、复位并准备一局已开赛对局 ==")
    login("chief", "chief123")
    login("ref1", "ref123")
    post("/api/admin/reset", user="chief")

    r1 = get("/api/rounds/current")["round"]["id"]
    post(f"/api/rounds/{r1}/checkin_all", user="ref1")
    cands = post(f"/api/rounds/{r1}/candidates", user="ref1").json()["candidates"]
    post(f"/api/rounds/{r1}/approve",
         {"games": cands[0]["games"], "bye": cands[0]["bye"], "label": cands[0]["label"]},
         user="ref1")
    post(f"/api/rounds/{r1}/publish", user="chief")

    games = get(f"/api/games?round_id={r1}")
    target = next(g for g in games if not g["is_bye"] and g["table_no"] == 1)
    gid = target["id"]
    post(f"/api/games/{gid}/confirm", {"player_id": target["player1"]["id"]})
    post(f"/api/games/{gid}/confirm", {"player_id": target["player2"]["id"]})

    # 开赛前棋盘不存在
    call("GET", f"/api/games/{gid}/board", user="ref1", expect_status=404)
    post(f"/api/games/{gid}/start", user="ref1")
    board = get(f"/api/games/{gid}/board", user="ref1")
    expect(board["size"] == 9 and board["policy"] == "time" and board["delay_seconds"] == 30,
           "开赛自动创建 9×9 棋盘，默认时间政策延迟 30 秒")

    # 鉴权边界
    call("GET", f"/api/games/{gid}/board", expect_status=401)
    ok("裁判全谱接口未登录返回 401，权限不流向观众")
    plist = get("/api/public/boards")
    expect(any(b["game_id"] == gid for b in plist["boards"]), "公开清单含本局但仅元信息")
    expect(all("moves" not in b for b in plist["boards"]), "公开清单不夹带任何步序坐标")

    pub0 = public(gid)
    expect(pub0["visible_count"] == 0 and pub0["moves"] == [], "开局观众可见前缀为 0，无法偷看最新落子")

    print("\n== 时间政策：到点才释放，暂停停走旧步仍陆续显示 ==")
    put(f"/api/games/{gid}/board/policy", {"delay_seconds": 1, "hold_last": 0}, user="ref1")
    record(gid, 1, "black", "A1")
    expect(public(gid)["visible_count"] == 0, "第 1 步刚确认，延迟未到不可见")
    # 暂停后等待：停走期间旧步仍按固定时长释放
    post(f"/api/games/{gid}/board/pause", {"reason": "设备核对，暂停 2 秒"}, user="ref1")
    pause_view = public(gid)
    expect(pause_view["pause_reason"] == "设备核对，暂停 2 秒", "暂停原因对观众公开")
    record(gid, 2, "white", "B2", expect_status=409)
    ok("暂停期间录子被 409 拒绝")
    time.sleep(1.2)
    expect(public(gid)["visible_count"] == 1, "停走后第 1 步仍到点释放（时间政策不随暂停冻结）")
    post(f"/api/games/{gid}/board/resume", user="ref1")
    record(gid, 2, "white", "B2")
    record(gid, 3, "black", "C3")
    expect(public(gid)["visible_count"] == 1, "第 2、3 步尚未到点，仍只见 1 步")
    time.sleep(1.2)
    expect(public(gid)["visible_count"] == 3, "到点后第 2、3 步释放，共见 3 步")

    print("\n== 步数政策：扣住最新 2 步，慢局久不更新 ==")
    put(f"/api/games/{gid}/board/policy", {"delay_seconds": 0, "hold_last": 2}, user="ref1")
    pv = public(gid)
    expect(pv["visible_count"] == 1 and pv["has_more"] is True,
           "3 步扣末 2 步：只见第 1 步（对应题例 45 秒/70 秒均为 1 步）")
    record(gid, 4, "white", "D4")
    record(gid, 5, "black", "E5")
    expect(public(gid)["visible_count"] == 3, "5 步扣末 2 步：保持 2 步落子差距，见 3 步")
    seen = public(gid)
    time.sleep(1.2)
    again = public(gid)
    expect(again["visible_count"] == seen["visible_count"] == 3,
           "慢局无新步：等待后可见步数不变（久不更新而非全谱放开）")
    put(f"/api/games/{gid}/board/policy", {"delay_seconds": 0, "hold_last": 0},
        user="ref1", expect_status=422)
    put(f"/api/games/{gid}/board/policy", {"delay_seconds": 5, "hold_last": 2},
        user="ref1", expect_status=422)
    ok("两种政策只能二选一：全 0 或同时非 0 均 422")

    print("\n== 连续/交替/空落点/缺步/冲突/重复回执 ==")
    record(gid, 6, "white", "F6")
    # 缺步：跳过第 7 步直接录第 8 步
    r = record(gid, 8, "white", "H8")
    staff = get(f"/api/games/{gid}/board", user="ref1")
    pending = next(m for m in staff["moves"] if m["step_no"] == 8)
    expect(pending["confirmed"] is False, "缺步后第 8 步标记待核，不进入连续谱")
    expect(public(gid)["visible_count"] == staff["confirmed_continuous"] - 2 and
           staff["confirmed_continuous"] == 6, "缺口不可靠最大步号跨越：连续谱仍止于第 6 步")
    # 补第 7 步 → 连续恢复
    record(gid, 7, "black", "G7")
    staff = get(f"/api/games/{gid}/board", user="ref1")
    expect(staff["confirmed_continuous"] == 8 and
           all(m["confirmed"] for m in staff["moves"]), "补齐缺步后连续谱恢复至第 8 步")

    # 冲突落子：同一步号不同坐标
    record(gid, 9, "black", "A9")
    post(f"/api/games/{gid}/board/moves",
         {"step_no": 9, "color": "black", "coord": "B9"}, user="ref1", expect_status=409)
    staff = get(f"/api/games/{gid}/board", user="ref1")
    conflict = next(m for m in staff["moves"] if m["step_no"] == 9)
    expect(conflict["confirmed"] is False and "冲突" in (conflict["note"] or ""),
           "同步冲突坐标 → 409 且标记待核，后续不计入连续谱")
    # 修订裁决冲突步
    post(f"/api/games/{gid}/board/moves/9/revise",
         {"coord": "B9", "reason": "现场核对确认为 B9"}, user="ref1")
    staff = get(f"/api/games/{gid}/board", user="ref1")
    expect(staff["confirmed_continuous"] == 9 and
           next(m for m in staff["moves"] if m["step_no"] == 9)["coord"] == "B9",
           "冲突步经修订裁决后恢复连续谱，坐标更新为 B9")

    # 重复回执不重复落子
    before = get(f"/api/games/{gid}/board", user="ref1")["total_steps"]
    dup = record(gid, 9, "black", "B9").json()
    after = get(f"/api/games/{gid}/board", user="ref1")["total_steps"]
    expect(dup.get("note") and before == after == 9, "重复回执：提示且不产生新行（不重复落子）")

    # 交替与越界校验
    record(gid, 10, "black", "C9", expect_status=422)
    ok("执方不交替（第 10 步应为白方）→ 422")
    record(gid, 10, "white", "I1", expect_status=422)
    record(gid, 10, "white", "A10", expect_status=422)
    ok("坐标越界（I 列不存在 / 行号超 9）→ 422")
    # 空落点：修订到已占用坐标被拒
    post(f"/api/games/{gid}/board/moves/9/revise",
         {"coord": "A1", "reason": "试图改到占用点"}, user="ref1", expect_status=409)
    ok("修订到已占用落点 → 409，空落点规则生效")
    record(gid, 10, "white", "C9")

    print("\n== 修订：已公开标修订并重建公开盘；未公开守延迟不泄密 ==")
    # 当前步数政策 hold_last=2，共 10 步 → 可见 8 步
    staff = get(f"/api/games/{gid}/board", user="ref1")
    expect(staff["visible_count"] == 8, "步数政策下观众可见前 8 步")
    # 修订已公开的第 2 步 B2 → D2（D2 空闲）
    post(f"/api/games/{gid}/board/moves/2/revise",
         {"coord": "D2", "reason": "录笔误，公开盘修订"}, user="ref1")
    pub = public(gid)
    pub_rev = [r for r in pub["revisions"] if r["step_no"] == 2]
    expect(len(pub_rev) == 1 and pub_rev[0]["old_coord"] == "B2" and
           pub_rev[0]["new_coord"] == "D2", "已公开步修订：观众侧标注修订并重建公开盘")
    expect(next(m for m in pub["moves"] if m["step_no"] == 2)["coord"] == "D2",
           "公开盘第 2 步坐标已重建为 D2")
    # 修订未公开的第 9 步 B9 → E9
    post(f"/api/games/{gid}/board/moves/9/revise",
         {"coord": "E9", "reason": "内部核对，尚未公开"}, user="ref1")
    pub = public(gid)
    expect(all(r["step_no"] != 9 for r in pub["revisions"]),
           "未公开步修订不进入观众修订列表，仍守延迟")
    expect("E9" not in requests.get(f"{BASE}/api/public/boards/{gid}").text and
           all(m["step_no"] <= 8 for m in pub["moves"]),
           "未公开坐标 E9 绝不出现在公开响应（不补发全量泄秘）")
    staff = get(f"/api/games/{gid}/board", user="ref1")
    rev9 = next(r for r in staff["revisions"] if r["step_no"] == 9)
    expect(rev9["was_public"] is False, "裁判侧留痕：第 9 步修订时未公开")

    print("\n== 回放受限、越界跳转与重连 ==")
    pub = public(gid)
    vis = pub["visible_count"]
    expect(public(gid, at=0)["moves"] == [], "回放 at=0：空盘，拖条起点受服务端约束")
    expect(public(gid, at=vis)["visible_count"] == vis, "回放 at=可见前缀：合法")
    call("GET", f"/api/public/boards/{gid}?at={vis + 1}", expect_status=409)
    ok("越界跳转超过可见前缀 → 409，接口按前缀限制拖条和刷新")
    # 重连：断线不等于赛事结束，重复拉取范围一致
    reconnect = public(gid)
    expect(reconnect["board_status"] == "active" and
           reconnect["visible_count"] == vis and len(reconnect["moves"]) == vis,
           "重连后可见范围不变，赛事状态仍为进行中")

    print("\n== 赛事结束不自动公开，裁判长批准全谱才解除 ==")
    # 裁判长裁定结赛 → 棋盘自动 ended
    post(f"/api/games/{gid}/rule", {"result": "p1_win", "reason": "终局裁定"}, user="chief")
    ended = public(gid)
    staff = get(f"/api/games/{gid}/board", user="ref1")
    expect(staff["board_status"] == "ended" and ended["board_status"] == "ended",
           "对局确认结赛后棋盘自动结束")
    expect(ended["full_released"] is False and ended["visible_count"] == vis and
           len(ended["moves"]) == vis, "赛事结束本身不解除延迟：扣住的步仍不可见")
    # 裁判（非裁判长）无权批准全谱
    post(f"/api/games/{gid}/board/release", {"reason": "尝试越权"}, user="ref1",
         expect_status=403)
    ok("裁判全谱权限不流给观众/普通裁判：ref1 批准全谱被 403 拒绝")
    post(f"/api/games/{gid}/board/release",
         {"reason": "赛事结束，核准公开全谱"}, user="chief")
    full = public(gid)
    expect(full["full_released"] is True and full["visible_count"] == staff["total_steps"],
           "裁判长批准后全谱解除延迟，观众可见全部步数")
    call("GET", f"/api/public/boards/{gid}?at={staff['total_steps'] + 1}",
         expect_status=409)
    ok("全谱公开后越界跳转仍被 409（回放不得超过实际步号）")

    print("\n== 观众与裁判接口内容范围对照 ==")
    staff = get(f"/api/games/{gid}/board", user="ref1")
    pub = public(gid)
    staff_coords = {m["coord"] for m in staff["moves"]}
    pub_coords = {m["coord"] for m in pub["moves"]}
    expect(pub_coords.issubset(staff_coords), "观众每个坐标都能在裁判全谱中找到")
    expect(len(pub["moves"]) == staff["total_steps"], "批准后两者步数一致；批准前观众严格少于裁判")
    expect(all(set(m.keys()) <= {"step_no", "color", "coord", "confirmed_at",
                                 "revised", "revision_count"} for m in pub["moves"]),
           "公开步字段白名单：无待核备注、无内部标记")
    expect("note" not in requests.get(f"{BASE}/api/public/boards/{gid}").text,
           "公开响应不含内部备注/待核信息字段")

    print(f"\n全部 {CHECKS} 项观赛延迟核对通过 ✅")


if __name__ == "__main__":
    main()
