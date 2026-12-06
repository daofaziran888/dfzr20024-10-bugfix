"""向指定 WORKBENCH_DB 写入题目叙述的遗留场景：两笔已确认 BK-0001（甲/乙）
与一笔已领取、未结案、只写 BK-0001 的第8页虫蛀历史修复单 H。"""
import os
import sys

sys.path.insert(0, "/workspace/backend")

from app.store import store  # noqa: E402

print("db path:", store.path)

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
        "工序状态": "已领取", "领取人": "张师傅", "领取时间": "2026-10-08 09:30:00",
        "实物核对状态": "待核对", "实际古籍id": None,
        "页段重复": False, "重复关联id": [], "重复判定": "",
        "修复成果": "", "结案时间": "",
    })

print("legacy scene ready: jia=1 yi=5 historical restore=4")
