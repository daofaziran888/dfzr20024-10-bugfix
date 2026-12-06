"""同号馆藏编号实物身份核对与修复引用歧义治理的场景测试。

覆盖题目叙述的完整链路：
- 重复登记 BK-0001 的冲突提示与确认闸门；
- 馆藏核对回执标明实际古籍记录，修复单凭回执绑定；
- 编号更正申请幂等，重复提交不再改号、不影响甲本引用；
- 历史已领取第8页工单保留原编号并处于待核对/可核对状态；
- 同册同页同类损坏不得重复认定完成、成果不串到乙本；
- 确属两册时两册均可继续处理。
"""
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.main import app  # noqa: E402
from app.store import store  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    """每个场景使用全新的临时 SQLite 仓库与种子数据，结束后还原全局 store 路径。"""
    original_path = store.path
    db_path = tmp_path / "identity-scene.sqlite3"
    monkeypatch.setenv("WORKBENCH_DB", str(db_path))
    store.__init__()
    try:
        yield TestClient(app)
    finally:
        monkeypatch.delenv("WORKBENCH_DB", raising=False)
        store.path = original_path


def _setup_bk0001_legacy_scene():
    """构造遗留状态：两笔已确认 BK-0001（甲本 id=1 / 乙本 id=5）+ 历史第8页虫蛀工单 H(id=4)。"""
    with store.edit("book"):
        books = store.rows("book")
        jia = next(b for b in books if int(b["id"]) == 1)
        assert jia["馆藏编号"] == "BK-0001"
        jia["书名"] = "大般若波罗蜜多经卷第一百三十四（甲本）"
        jia["保存状态"] = "第8页虫蛀，边角残损"
        books.append({
            "id": 5, "status": "已确认", "pending": False, "abnormal": False,
            "书名": "大般若波罗蜜多经卷第一百三十四（乙本）", "著者": "玄奘译",
            "版本年代": "南宋绍兴二年（1132）", "册数": "1", "馆藏编号": "BK-0001",
            "保存状态": "第8页虫蛀；馆员现场确认与甲本为不同实物", "登记员": "王明",
        })
    with store.edit("restore"):
        rows = store.rows("restore")
        rows.append({
            "id": 4, "status": "已确认", "pending": False, "abnormal": False,
            "古籍编号": "BK-0001",
            "损坏描述": "第8页虫蛀，虫孔连片，页角缺损",
            "修复方案": "补虫孔、托裱第8页", "修复师": "张师傅",
            "预计工时": "60", "开始日期": "2026-09-20",
            "当前状态": "已领取，待现场核对实际册",
            "页号": "8", "损坏类别": "虫蛀",
            "工序状态": "已领取", "领取人": "张师傅",
            "领取时间": "2026-10-08 09:30:00",
            "实物核对状态": "待核对", "实际古籍id": None,
            "页段重复": False, "重复关联id": [], "重复判定": "",
            "修复成果": "", "结案时间": "",
        })
    return {"jia": 1, "yi": 5, "h": 4}


def _post_restore(client, number="BK-0001", desc="第8页虫蛀", receipt=None, **extra):
    values = {
        "古籍编号": number, "损坏描述": desc, "修复方案": "补洞托裱",
        "修复师": "赵师傅", "页号": "8", "损坏类别": "虫蛀",
    }
    if receipt:
        values["核对回执编号"] = receipt
    values.update(extra)
    return client.post("/api/restore", json={"values": values})


# ---------- 1. 冲突提示、确认闸门、回执与更正幂等（API 全链路） ----------

def test_duplicate_conflict_gate_receipt_and_idempotent_correction(client):
    # 先登记甲本并走完确认，此时编号唯一。
    r = client.post("/api/book", json={"values": {
        "书名": "冲突测试甲本", "著者": "佚名", "版本年代": "清刻本",
        "馆藏编号": "BK-IDT-A", "登记员": "测试员"}})
    assert r.json()["ok"] is True
    jia_id = r.json()["entry"]["id"]
    assert client.post(f"/api/book/{jia_id}/actions", json={"action": "提交确认"}).json()["ok"]
    assert client.post(f"/api/book/{jia_id}/actions", json={"action": "提交古籍"}).json()["ok"]

    # 重复登记同号乙本：明确返回冲突结构化信息（草稿仍可登记，冲突被标记）。
    r = client.post("/api/book", json={"values": {
        "书名": "冲突测试乙本", "著者": "佚名", "版本年代": "清刻本",
        "馆藏编号": "BK-IDT-A", "登记员": "测试员"}})
    d = r.json()
    assert d["ok"] is True
    assert "冲突" in d["message"] and d["conflict"]["存在冲突"] is True
    yi_id = d["entry"]["id"]
    assert d["entry"]["同号冲突"] is True

    # 冲突查询列出两册。
    r = client.get("/api/book/conflicts", params={"馆藏编号": "BK-IDT-A"})
    snap = r.json()
    assert snap["当前同号数"] == 2
    assert {c["book_id"] for c in snap["候选实物"]} == {jia_id, yi_id}

    # 未核对/更正前，乙本不能提交为已确认有效馆藏。
    r = client.post(f"/api/book/{yi_id}/actions", json={"action": "提交古籍"})
    d = r.json()
    assert d["ok"] is False and "冲突拦截" in d["message"]

    # 同号歧义下修复登记无回执被拒绝，并携带候选与回执要求。
    r = _post_restore(client, number="BK-IDT-A", desc="第8页虫蛀")
    d = r.json()
    assert d["ok"] is False
    assert "核对回执" in d["message"] and d["conflict"]["需要回执"] is True

    # 为甲本出具馆藏核对回执，回执标明具体记录。
    r = client.post("/api/book/verify", json={
        "book_id": jia_id, "馆藏编号": "BK-IDT-A", "核对人": "李修复师"})
    d = r.json()
    assert d["ok"] is True
    receipt_no = d["receipt"]["回执编号"]
    assert d["receipt"]["古籍记录id"] == jia_id
    assert receipt_no.startswith("HDHZ-")

    # 凭回执登记甲本新工序成功并绑定。
    r = _post_restore(client, number="BK-IDT-A", receipt=receipt_no)
    d = r.json()
    assert d["ok"] is True, d
    assert d["entry"]["实际古籍id"] == jia_id
    assert d["entry"]["核对回执编号"] == receipt_no

    # 回执列表可查。
    r = client.get("/api/identity/receipts")
    assert r.json()["total"] >= 1

    # 馆员更正乙本编号，收到更正回执。
    r = client.post(f"/api/book/{yi_id}/correct-number", json={
        "申请编号": "CORR-IDT-001", "新馆藏编号": "BK-IDT-A-YI",
        "更正人": "王馆员", "原因": "现场确认两册为不同实物"})
    d = r.json()
    assert d["ok"] is True and d["duplicated"] is False
    corr_no = d["receipt"]["回执编号"]
    assert corr_no.startswith("GZHZ-")

    # 同一更正申请重复提交：回放原回执，不再次改号。
    r = client.post(f"/api/book/{yi_id}/correct-number", json={
        "申请编号": "CORR-IDT-001", "新馆藏编号": "BK-IDT-A-YI"})
    d = r.json()
    assert d["ok"] is True and d["duplicated"] is True
    assert corr_no in d["message"]

    # 无申请编号的重复表单提交（内容幂等）同样回放。
    r = client.post(f"/api/book/{yi_id}/correct-number", json={"新馆藏编号": "BK-IDT-A-YI"})
    d = r.json()
    assert d["ok"] is True and d["duplicated"] is True

    # 甲本编号与引用未被改动；更正记录只有一条申请。
    assert client.get(f"/api/book/{jia_id}").json()["馆藏编号"] == "BK-IDT-A"
    assert client.get(f"/api/book/{yi_id}").json()["馆藏编号"] == "BK-IDT-A-YI"
    corrs = store.docs("number_corrections")
    assert len([c for c in corrs if c.get("申请编号") == "CORR-IDT-001"]) == 1

    # 不能把乙本改成甲本仍占用的编号。
    r = client.post(f"/api/book/{yi_id}/correct-number", json={
        "申请编号": "CORR-IDT-BAD", "新馆藏编号": "BK-IDT-A"})
    d = r.json()
    assert d["ok"] is False and "占用" in d["message"]
    assert client.get(f"/api/book/{yi_id}").json()["馆藏编号"] == "BK-IDT-A-YI"

    # 冲突消除后乙本可以正常提交古籍。
    r = client.post(f"/api/book/{yi_id}/actions", json={"action": "提交确认"})
    assert r.json()["ok"] is True
    r = client.post(f"/api/book/{yi_id}/actions", json={"action": "提交古籍"})
    assert r.json()["ok"] is True
    assert r.json()["entry"]["status"] == "已确认"


# ---------- 2. 叙述主场景：核对为同册同页同类 → 合并，只完成一次，不串乙本 ----------

def test_narrative_same_volume_merge_single_completion(client):
    ids = _setup_bk0001_legacy_scene()

    # 冲突列表恰为甲、乙两笔 BK-0001。
    snap = client.get("/api/book/conflicts", params={"馆藏编号": "BK-0001"}).json()
    assert snap["当前同号数"] == 2
    assert {c["book_id"] for c in snap["候选实物"]} == {1, 5}

    # 修复登记窗先核对甲本并取得回执，再登记第8页新工序 N。
    receipt = client.post("/api/book/verify", json={
        "book_id": 1, "馆藏编号": "BK-0001", "核对人": "李修复师"}).json()["receipt"]
    r = _post_restore(client, desc="第8页虫蛀（另一位修复师新登记）",
                      receipt=receipt["回执编号"], 修复师="赵师傅")
    assert r.json()["ok"], r.json()
    nid = r.json()["entry"]["id"]

    # 新甲本工序可领取，领取后身份已明、进入处理中。
    d = client.post(f"/api/restore/{nid}/actions",
                    json={"action": "领取", "values": {"修复师": "赵师傅"}}).json()
    assert d["ok"] and d["entry"]["工序状态"] == "处理中"

    # 馆员更正乙本编号并收到回执；重复提交同一申请不改号。
    d = client.post("/api/book/5/correct-number", json={
        "申请编号": "CORR-BK0001-YI", "新馆藏编号": "BK-0001-乙",
        "更正人": "王馆员"}).json()
    assert d["ok"] and d["receipt"]["回执编号"]
    d2 = client.post("/api/book/5/correct-number", json={
        "申请编号": "CORR-BK0001-YI", "新馆藏编号": "BK-0001-乙"}).json()
    assert d2["duplicated"] is True
    assert client.get("/api/book/1").json()["馆藏编号"] == "BK-0001"
    assert client.get("/api/book/5").json()["馆藏编号"] == "BK-0001-乙"

    # 历史 H 保留原编号与原领取事实，状态为待核对，且领取/核对按钮对应动作可办。
    h = client.get(f"/api/restore/{ids['h']}").json()
    assert h["古籍编号"] == "BK-0001"
    assert h["领取人"] == "张师傅" and h["工序状态"] == "已领取"
    assert h["实物核对状态"] == "待核对"
    # 再次领取（幂等动作）仍明确可办。
    d = client.post(f"/api/restore/{ids['h']}/actions",
                    json={"action": "领取", "values": {"修复师": "张师傅"}}).json()
    assert d["ok"] and "待现场核对实际册" in d["message"]

    # 现场核对 H：实际册是甲本 → 与 N 同册同页同类，判定同页段重复。
    d = client.post(f"/api/restore/{ids['h']}/verify-object", json={
        "book_id": 1, "核对人": "王馆员",
        "核对说明": "比对第8页虫孔位置与纸张纹路，确认为甲本"}).json()
    assert d["ok"], d
    assert "同册同页同类损坏" in d["message"] and "重复工单" in d["message"]
    h = client.get(f"/api/restore/{ids['h']}").json()
    assert h["实际古籍id"] == 1 and h["工序状态"] == "重复待处理"
    n = client.get(f"/api/restore/{nid}").json()
    assert n["页段重复"] is True and ids["h"] in n["重复关联id"]

    # 合并重复工序：把新单 N 并入保留原编号/原事实的历史单 H。
    d = client.post(f"/api/restore/{ids['h']}/actions", json={
        "action": "合并重复工序", "values": {"重复id": nid, "合并说明": "同一第8页虫蛀"}},
    ).json()
    assert d["ok"], d
    n_after = client.get(f"/api/restore/{nid}").json()
    assert n_after["工序状态"] == "已合并" and n_after["合并到id"] == ids["h"]

    # 仅 canonical H 结案一次，成果归属甲本。
    d = client.post(f"/api/restore/{ids['h']}/complete",
                    json={"修复成果": "第8页虫孔补缀、托裱完成，验收合格"}).json()
    assert d["ok"], d
    h_final = client.get(f"/api/restore/{ids['h']}").json()
    assert h_final["工序状态"] == "已结案" and h_final["实际古籍id"] == 1
    assert h_final["修复成果"]

    # 被合并的 N 不能再单独结案，也不存在第二次完成认定。
    d = client.post(f"/api/restore/{nid}/complete", json={"修复成果": "重复完成"}).json()
    assert d["ok"] is False and "合并" in d["message"]

    # 乙本（id=5）从未被任何修复单绑定，成果没有误转。
    for rid in (ids["h"], nid):
        row = client.get(f"/api/restore/{rid}").json()
        assert row["实际古籍id"] == 1
    assert not any(
        int(r.get("实际古籍id", -1)) == 5 for r in store.rows("restore")
    )


# ---------- 3. 同册分支但不合并：第二笔结案被拦截 ----------

def test_same_volume_second_completion_blocked(client):
    ids = _setup_bk0001_legacy_scene()
    receipt = client.post("/api/book/verify", json={
        "book_id": 1, "馆藏编号": "BK-0001"}).json()["receipt"]
    nid = _post_restore(client, receipt=receipt["回执编号"]).json()["entry"]["id"]

    # H 核对到甲本，构成同页段重复。
    d = client.post(f"/api/restore/{ids['h']}/verify-object",
                    json={"book_id": 1, "核对人": "王馆员"}).json()
    assert d["ok"] and "同册同页同类损坏" in d["message"]

    # 新单先结案成功。
    d = client.post(f"/api/restore/{nid}/complete",
                    json={"修复成果": "甲本第8页修复完成"}).json()
    assert d["ok"] and d["entry"]["工序状态"] == "已结案"

    # 历史 H 再结案必须被拦截：同一页段不能完成两次。
    d = client.post(f"/api/restore/{ids['h']}/complete",
                    json={"修复成果": "甲本第8页再次修复"}).json()
    assert d["ok"] is False
    assert "完成两次" in d["message"] or "已结案" in d["message"]
    assert client.get(f"/api/restore/{ids['h']}").json()["工序状态"] == "重复待处理"


# ---------- 4. 确属两册：H 核对到乙本，两册工序均可继续并结案 ----------

def test_different_volumes_both_can_proceed(client):
    ids = _setup_bk0001_legacy_scene()
    receipt = client.post("/api/book/verify", json={
        "book_id": 1, "馆藏编号": "BK-0001"}).json()["receipt"]
    nid = _post_restore(client, receipt=receipt["回执编号"],
                         desc="第8页虫蛀（甲本新工序）").json()["entry"]["id"]
    client.post(f"/api/restore/{nid}/actions", json={"action": "领取"}).json()

    # 乙本更正为唯一编号。
    client.post("/api/book/5/correct-number", json={
        "申请编号": "CORR-BK0001-YI-B", "新馆藏编号": "BK-0001-乙"}).json()

    # 现场核对 H 实际是乙本（候选组包含“原编号 BK-0001 已更正为 BK-0001-乙”的记录）。
    candidates = client.get("/api/book/verify-candidates",
                            params={"馆藏编号": "BK-0001"}).json()["候选实物"]
    assert any(c["book_id"] == 5 and "已更正为 BK-0001-乙" in c["身份关系"] for c in candidates)

    d = client.post(f"/api/restore/{ids['h']}/verify-object", json={
        "book_id": 5, "核对人": "王馆员",
        "核对说明": "现场核对实物为乙本，虫蛀位置与甲本不同"}).json()
    assert d["ok"], d
    assert "未发现同册同页同类重复工单" in d["message"]
    h = client.get(f"/api/restore/{ids['h']}").json()
    assert h["实际古籍id"] == 5 and h["工序状态"] == "处理中"
    assert h["古籍编号"] == "BK-0001"  # 原编号仍保留

    # 两册各自领取/结案，互不拦截。
    d = client.post(f"/api/restore/{ids['h']}/complete",
                    json={"修复成果": "乙本第8页虫蛀修复完成"}).json()
    assert d["ok"] and d["entry"]["实际古籍id"] == 5
    d = client.post(f"/api/restore/{nid}/complete",
                    json={"修复成果": "甲本第8页虫蛀修复完成"}).json()
    assert d["ok"] and d["entry"]["实际古籍id"] == 1

    rows = {r["id"]: r for r in store.rows("restore")}
    assert rows[ids["h"]]["实际古籍id"] == 5
    assert rows[nid]["实际古籍id"] == 1
    assert rows[ids["h"]]["工序状态"] == "已结案"
    assert rows[nid]["工序状态"] == "已结案"


# ---------- 5. 核对必须限定在同号候选内，不能静默归册 ----------

def test_verify_object_rejects_foreign_book(client):
    ids = _setup_bk0001_legacy_scene()
    # BK-0002 是种子中的另一编号古籍（id=2），不属于 BK-0001 候选。
    d = client.post(f"/api/restore/{ids['h']}/verify-object",
                    json={"book_id": 2, "核对人": "王馆员"}).json()
    assert d["ok"] is False and "候选" in d["message"]
    h = client.get(f"/api/restore/{ids['h']}").json()
    assert h.get("实际古籍id") is None and h["实物核对状态"] == "待核对"


# ---------- 6. 既有基线接口在唯一编号下不受回执闸门影响 ----------

def test_unique_number_restore_still_works_without_receipt(client):
    # 全新临时库中种子 BK-0001 只有 id=1 一条。
    r = client.post("/api/restore", json={"values": {
        "古籍编号": "BK-0001", "损坏描述": "书脊开裂", "修复方案": "重装书脊"}})
    d = r.json()
    assert d["ok"] is True, d
    assert d["entry"]["实际古籍id"] == 1
    assert d["entry"]["实物核对状态"] == "编号唯一"


# ---------- 7. 先更正乙本、再为唯一剩余的甲本凭回执登记（叙述实际时序） ----------

def test_receipt_honored_after_duplicate_corrected_to_unique(client):
    ids = _setup_bk0001_legacy_scene()
    # 馆员先更正乙本编号；此后 BK-0001 当前只剩甲本一条。
    d = client.post("/api/book/5/correct-number", json={
        "申请编号": "CORR-ORDER-1", "新馆藏编号": "BK-0001-乙"}).json()
    assert d["ok"] is True
    snap = client.get("/api/book/conflicts", params={"馆藏编号": "BK-0001"}).json()
    assert snap["当前同号数"] == 1

    # 另一位修复师在登记窗核对甲本并取得回执。
    receipt = client.post("/api/book/verify", json={
        "book_id": 1, "馆藏编号": "BK-0001", "核对人": "赵师傅"}).json()["receipt"]

    # 此时编号当前唯一，但携带回执的提交必须按回执绑定并标记“已核对”，
    # 不能走“编号唯一”的自动分支而丢掉回执事实。
    r = _post_restore(client, receipt=receipt["回执编号"], 修复师="赵师傅")
    d = r.json()
    assert d["ok"] is True, d
    entry = d["entry"]
    assert entry["实际古籍id"] == 1
    assert entry["实物核对状态"] == "已核对"
    assert entry["核对回执编号"] == receipt["回执编号"]
    assert entry["核对人"] == "赵师傅"

    # 伪造/不存在的回执编号即使在唯一编号下也必须拒绝。
    r = _post_restore(client, receipt="HDHZ-NOPE-9999")
    d = r.json()
    assert d["ok"] is False and "回执" in d["message"]

