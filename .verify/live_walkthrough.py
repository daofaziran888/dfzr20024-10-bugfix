"""对运行中的后端做 BK-0001 叙述主场景（同册分支）的 HTTP 端到端核验。"""
import json
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8000"
failures = []


def call(method, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def check(name, condition, detail=""):
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + (f"  -- {detail}" if detail and not condition else ""))
    if not condition:
        failures.append(name)


# 1. 冲突快照
_, snap = call("GET", "/api/book/conflicts?%E9%A6%86%E8%97%8F%E7%BC%96%E5%8F%B7=BK-0001")
check("冲突快照识别两笔 BK-0001", snap.get("存在冲突") and snap.get("当前同号数") == 2, str(snap)[:300])

# 2. 无回执的歧义修复登记被拒
_, d = call("POST", "/api/restore", {"values": {
    "古籍编号": "BK-0001", "损坏描述": "第8页虫蛀", "修复方案": "补洞"}})
check("无回执歧义登记被拒绝并提示核对回执",
      d.get("ok") is False and "核对回执" in d.get("message", "") and d.get("conflict", {}).get("需要回执") is True,
      d.get("message", "")[:200])

# 3. 为甲本出具回执
_, d = call("POST", "/api/book/verify", {"book_id": 1, "馆藏编号": "BK-0001", "核对人": "李修复师"})
check("甲本馆藏核对回执出具", d.get("ok") and d["receipt"]["古籍记录id"] == 1 and d["receipt"]["回执编号"].startswith("HDHZ-"),
      json.dumps(d, ensure_ascii=False)[:300])
receipt_no = d["receipt"]["回执编号"]

# 4. 凭回执登记新甲本第8页工序 N
_, d = call("POST", "/api/restore", {"values": {
    "古籍编号": "BK-0001", "损坏描述": "第8页虫蛀（新登记）", "修复方案": "补虫孔",
    "修复师": "赵师傅", "页号": "8", "损坏类别": "虫蛀", "核对回执编号": receipt_no}})
check("凭回执登记新工序并绑定甲本(id=1)",
      d.get("ok") and d["entry"]["实际古籍id"] == 1 and d["entry"]["工序状态"] == "待领取",
      json.dumps(d, ensure_ascii=False)[:300])
nid = d["entry"]["id"]

# 5. 领取新工序
_, d = call("POST", f"/api/restore/{nid}/actions", {"action": "领取", "values": {"修复师": "赵师傅"}})
check("新甲本工序可领取并进入处理中", d.get("ok") and d["entry"]["工序状态"] == "处理中", d.get("message", ""))

# 6. 更正乙本编号
_, d = call("POST", "/api/book/5/correct-number", {
    "申请编号": "CORR-LIVE-YI", "新馆藏编号": "BK-0001-乙", "更正人": "王馆员"})
check("乙本编号更正成功并出回执", d.get("ok") and not d.get("duplicated") and d["receipt"]["回执编号"].startswith("GZHZ-"),
      d.get("message", ""))

# 7. 重复同一更正申请
_, d = call("POST", "/api/book/5/correct-number", {
    "申请编号": "CORR-LIVE-YI", "新馆藏编号": "BK-0001-乙"})
check("重复更正申请幂等回放、不再改号", d.get("ok") and d.get("duplicated") is True, d.get("message", ""))

# 8. 编号状态
_, jia = call("GET", "/api/book/1")
_, yi = call("GET", "/api/book/5")
check("甲本仍为 BK-0001、乙本为 BK-0001-乙",
      jia.get("馆藏编号") == "BK-0001" and yi.get("馆藏编号") == "BK-0001-乙",
      f"{jia.get('馆藏编号')} / {yi.get('馆藏编号')}")

# 9. 历史 H 原编号保留且待核对
_, h = call("GET", "/api/restore/4")
check("历史H保留原编号BK-0001且实物待核对",
      h.get("古籍编号") == "BK-0001" and h.get("实物核对状态") == "待核对" and h.get("领取人") == "张师傅",
      json.dumps({k: h.get(k) for k in ("古籍编号", "实物核对状态", "工序状态", "领取人")}, ensure_ascii=False))

# 10. H 现场核对到甲本 → 同页段重复认定
_, d = call("POST", "/api/restore/4/verify-object", {
    "book_id": 1, "核对人": "王馆员", "核对说明": "比对第8页虫孔确认为甲本"})
check("H核对为甲本并判定同册同页同类重复",
      d.get("ok") and "同册同页同类损坏" in d.get("message", "") and "重复工单" in d.get("message", ""),
      d.get("message", "")[:300])

# 11. 合并 N 到 H
_, d = call("POST", "/api/restore/4/actions", {
    "action": "合并重复工序", "values": {"重复id": nid, "合并说明": "同一第8页虫蛀"}})
check("重复新单合并进历史H", d.get("ok"), d.get("message", ""))

# 12. H 结案一次
_, d = call("POST", "/api/restore/4/complete", {"修复成果": "第8页虫孔补缀托裱完成"})
check("历史H结案且成果归属甲本", d.get("ok") and d["entry"]["工序状态"] == "已结案" and d["entry"]["实际古籍id"] == 1,
      d.get("message", ""))

# 13. 被合并的 N 不能再结案
_, d = call("POST", f"/api/restore/{nid}/complete", {"修复成果": "重复完成"})
check("被合并N不能再次结案（无双完成）", d.get("ok") is False and "合并" in d.get("message", ""), d.get("message", ""))

# 14. 没有任何工序绑定乙本 id=5
_, listing = call("GET", "/api/restore?size=200")
bound_yi = [it["id"] for it in listing["items"] if int(it.get("实际古籍id") or -1) == 5]
check("同册分支下无修复成果误转到乙本", bound_yi == [], f"bound to yi: {bound_yi}")

# 15. 回执中心包含本次核对回执
_, receipts = call("GET", "/api/identity/receipts")
nos = {r["回执编号"] for r in receipts["items"]}
check("回执中心可查甲本回执与H现场核对回执", receipt_no in nos and len(nos) >= 2, str(sorted(nos)))

print()
if failures:
    print(f"LIVE WALKTHROUGH FAILURES: {len(failures)} -> {failures}")
    raise SystemExit(1)
print("LIVE WALKTHROUGH ALL PASSED")
