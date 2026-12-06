"""修复工序领域服务：工序时间线、实物身份核对、领取/核对/结案与同页段重复认定。

编号歧义治理规则：

- 新建修复单时，若「古籍编号」在古籍登记中对应多条实物记录（同号冲突），
  必须携带有效的馆藏核对回执（``核对回执编号``），并把单据绑定到回执标明的
  实际古籍记录 ``实际古籍id``；编号唯一时按唯一记录自动绑定。
- 历史工单保留原编号与原处理事实；身份未明时标记 ``实物核对状态=待核对``，
  可执行「领取」「核对实物」，核对时在候选实物中选定实际册。
- 核对后若两笔工序绑定同册、同页、同类损坏，判定为同页段重复：
  不允许两笔分别结案（同一页段损坏不能认定完成两次），可合并重复工序；
  若实际分属两册，则两册各自继续处理，修复成果按 book_id 绑定，绝不会串到另一册。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.errors import BusinessConflict
from app.services.identity import (
    identity_service,
    normalize_number,
    parse_page,
    damage_category,
    same_page_segment,
)
from app.store import store

# 修复工序生命周期阶段（与登记状态 status 正交：status 是登记确认流，
# 工序阶段描述修复作业本身）。
STAGE_PENDING_CLAIM = "待领取"
STAGE_CLAIMED = "已领取"
STAGE_PROCESSING = "处理中"
STAGE_DUPLICATE = "重复待处理"
STAGE_MERGED = "已合并"
STAGE_CLOSED = "已结案"

IDENTITY_PENDING = "待核对"
IDENTITY_VERIFIED = "已核对"
IDENTITY_UNIQUE = "编号唯一"

CUSTOM_ACTIONS = {
    "领取": "claim",
    "领取修复单": "claim",
    "认领": "claim",
    "核对实物": "verify_object",
    "核对实际册": "verify_object",
    "实物核对": "verify_object",
    "核对": "verify_object",
    "结案": "close",
    "完成修复": "close",
    "提交修复成果": "close",
    "修复完成": "close",
    "结案归档": "close",
    "合并重复工序": "merge_duplicate",
    "认定重复并合并": "merge_duplicate",
    "合并": "merge_duplicate",
}


class RestoreService(BaseModuleService):
    MODULE = "restore"
    ENTITY = "修复单"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "损坏描述", "修复方案", "修复师", "预计工时", "开始日期", "当前状态"]
    REQUIRED_FIELDS = ["古籍编号", "损坏描述", "修复方案"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交修复单": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---------- 登记（带馆藏核对回执闸门） ----------

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        start_date = str(values.get("开始日期", "")).strip()
        if start_date:
            try:
                sd = datetime.strptime(start_date, "%Y-%m-%d")
                if sd > datetime.now():
                    return None, [f"开始日期 {start_date} 不能晚于今天"]
            except ValueError:
                return None, [f"开始日期 {start_date} 格式不正确，请使用YYYY-MM-DD格式"]

        book_number = normalize_number(values.get("古籍编号"))
        if not book_number:
            return None, ["古籍编号不能为空"]
        book_rows = [
            r for r in store.rows("book")
            if normalize_number(r.get("馆藏编号")) == book_number
        ]
        if not book_rows:
            return None, [f"古籍编号 {book_number} 在古籍登记中未找到，请先登记古籍"]

        receipt_no = str(
            values.get("核对回执编号")
            or values.get("回执编号")
            or values.get("receipt_no")
            or values.get("馆藏核对回执")
            or ""
        ).strip()
        book_id_hint = values.get("book_id") or values.get("古籍记录id") or values.get("实际古籍id")

        bound_book_id: int | None = None
        identity_state = IDENTITY_UNIQUE
        receipt = identity_service.get_receipt(receipt_no) if receipt_no else None
        if receipt_no and receipt is None:
            raise BusinessConflict(
                f"核对回执编号 {receipt_no} 不存在或已失效，无法凭回执登记修复工序",
                details={"冲突类型": "回执不存在", "回执编号": receipt_no},
            )

        if receipt is not None:
            # 凭回执提交：回执必须与本单编号一致，且标明的实物属于该编号的候选
            # （候选含“曾用该编号、后已更正”的册，兼容先更正乙本再为甲本登记的时序）。
            if normalize_number(receipt.get("馆藏编号")) != book_number:
                raise BusinessConflict(
                    f"核对回执 {receipt_no} 对应的馆藏编号为 {receipt.get('馆藏编号')}，"
                    f"与本单编号 {book_number} 不一致，请重新核对",
                    details={"冲突类型": "回执编号不匹配", "回执编号": receipt_no},
                )
            receipt_book_id = int(receipt.get("古籍记录id", -1))
            candidate_ids = {int(b["id"]) for b in identity_service.candidate_books(book_number)}
            if receipt_book_id not in candidate_ids:
                raise BusinessConflict(
                    f"核对回执 {receipt_no} 标明的古籍记录 #{receipt_book_id} "
                    f"不在编号 {book_number} 的同号候选中，回执与修复引用对不上",
                    details={"冲突类型": "回执候选不匹配", "回执编号": receipt_no,
                             "回执古籍id": receipt_book_id},
                )
            bound_book_id = receipt_book_id
            identity_state = IDENTITY_VERIFIED
        elif len(book_rows) == 1:
            # 编号唯一且未附回执：实物记录无歧义，按唯一记录自动绑定（兼容既有接口）。
            bound_book_id = int(book_rows[0]["id"])
            identity_state = IDENTITY_UNIQUE
        else:
            # 同号冲突且无回执：必须先核对实物并取得馆藏核对回执。
            titles = "、".join(f"#{b['id']}《{b.get('书名', '')}》" for b in book_rows[:5])
            snapshot = identity_service.conflict_snapshot(book_number)
            raise BusinessConflict(
                f"馆藏编号 {book_number} 存在 {len(book_rows)} 条同号古籍记录（{titles}），"
                f"无法确认修复对象是哪一册（同号冲突）。请先在修复登记窗口核对实际册，"
                f"取得标明实际古籍记录的馆藏核对回执，并填写核对回执编号后再提交；"
                f"未核对实物前不能登记指向该编号的有效修复工序。",
                details={"冲突类型": "同号实物歧义", "馆藏编号": book_number,
                         "候选": snapshot["候选实物"], "需要回执": True},
            )

        # 允许调用方显式指定 book_id 做交叉校验（不替代回执）。
        if book_id_hint not in (None, ""):
            try:
                hint_id = int(str(book_id_hint).strip())
                if bound_book_id is not None and hint_id != bound_book_id:
                    raise BusinessConflict(
                        f"提交的古籍记录 id {hint_id} 与核对回执绑定的记录 #{bound_book_id} 不一致，"
                        f"业务对象与馆藏核对回执必须一致",
                        details={"冲突类型": "book_id 与回执不一致",
                                 "提交book_id": hint_id, "回执book_id": bound_book_id},
                    )
            except ValueError:
                return None, [f"book_id {book_id_hint} 不是有效的古籍记录 id"]

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        # 结构化身份与页段字段（不在通用列表列中的扩展事实同样持久化）。
        if values.get("页号") not in (None, ""):
            entry["页号"] = str(values.get("页号")).strip()
        if values.get("损坏类别") not in (None, ""):
            entry["损坏类别"] = str(values.get("损坏类别")).strip()
        entry["实际古籍id"] = bound_book_id
        entry["实物核对状态"] = identity_state
        if receipt is not None:
            entry["核对回执编号"] = receipt["回执编号"]
            entry["核对人"] = receipt.get("核对人", "")
            entry["核对时间"] = receipt.get("核对时间", "")
        entry["工序状态"] = STAGE_PENDING_CLAIM
        entry["领取人"] = ""
        entry["领取时间"] = ""
        entry["页段重复"] = False
        entry["重复关联id"] = []
        entry["重复判定"] = ""
        entry["修复成果"] = ""
        entry["结案时间"] = ""
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    # ---------- 动作分派 ----------

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        custom = CUSTOM_ACTIONS.get(action)
        if custom == "claim":
            return self._claim(entry, values)
        if custom == "verify_object":
            return self._verify_object(entry, values)
        if custom == "close":
            return self._close(entry, values)
        if custom == "merge_duplicate":
            return self._merge_duplicate(entry, values)

        return super()._run_action(entry_id, action, values, remark)

    # ---------- 领取 ----------

    def _claim(self, entry: dict[str, Any], values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("工序状态") == STAGE_MERGED:
            return None, f"修复单 #{entry['id']} 已合并到 #{entry.get('合并到id')}，不能再领取"
        if entry.get("工序状态") == STAGE_CLOSED:
            return None, f"修复单 #{entry['id']} 已结案，无需领取"
        claimant = str(
            values.get("修复师") or values.get("领取人") or values.get("claimant")
            or entry.get("修复师") or "修复师"
        ).strip()
        entry["领取人"] = claimant
        entry["领取时间"] = entry.get("领取时间") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        entry["领取备注"] = str(values.get("备注") or values.get("remark") or "").strip()

        identity_state = self._identity_state(entry)
        entry["实物核对状态"] = identity_state
        if identity_state == IDENTITY_PENDING:
            entry["工序状态"] = STAGE_CLAIMED
            msg = (
                f"修复单 #{entry['id']}（编号 {entry.get('古籍编号')}）已由 {claimant} 领取，"
                f"当前仍待现场核对实际册（同号实物身份未明）；请执行「核对实物」选定甲本/乙本后再处理。"
            )
        else:
            entry["工序状态"] = STAGE_PROCESSING
            bound = store.find("book", int(entry["实际古籍id"])) if entry.get("实际古籍id") else None
            target = f"《{bound.get('书名', '')}》(记录#{bound['id']})" if bound else "唯一编号对应记录"
            msg = f"修复单 #{entry['id']} 已由 {claimant} 领取，实物已绑定{target}，可继续处理并结案。"
        entry["pending"] = True
        return entry, msg

    # ---------- 核对实际册（历史歧义工单的身份认定） ----------

    def _verify_object(self, entry: dict[str, Any], values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("工序状态") == STAGE_MERGED:
            return None, f"修复单 #{entry['id']} 已合并，不能再核对"
        book_id_raw = values.get("book_id") or values.get("古籍记录id") or values.get("实际古籍id")
        if book_id_raw in (None, ""):
            return None, "核对实物需要选择实际古籍记录 id（book_id）"
        try:
            book_id = int(str(book_id_raw).strip())
        except (TypeError, ValueError):
            return None, f"book_id {book_id_raw} 不是有效的古籍记录 id"
        book = store.find("book", book_id)
        if book is None:
            return None, f"古籍记录 #{book_id} 不存在，无法核对"

        original_number = normalize_number(entry.get("古籍编号"))
        candidates = identity_service.candidate_books(original_number)
        candidate_ids = {int(b["id"]) for b in candidates}
        if candidate_ids and book_id not in candidate_ids:
            allowed = "、".join(f"#{b['id']}《{b.get('书名', '')}》" for b in candidates)
            return None, (
                f"古籍记录 #{book_id} 不属于编号 {original_number} 的同号实物候选"
                f"（候选：{allowed}）；不能把工序静默归到任一同号册上"
            )

        verifier = str(values.get("核对人") or values.get("核对员") or values.get("修复师") or "馆员").strip()
        note = str(values.get("核对说明") or values.get("备注") or values.get("remark") or "").strip()
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 原编号与原处理事实保留不改；只追加经核对确认的实物绑定。
        entry["实际古籍id"] = book_id
        entry["实物核对状态"] = IDENTITY_VERIFIED
        entry["核对人"] = verifier
        entry["核对时间"] = stamp
        entry["核对说明"] = note
        entry["核对时馆藏编号"] = normalize_number(book.get("馆藏编号"))
        receipt = identity_service.append_reconciliation_receipt(
            original_number=original_number, book=book, verifier=verifier, note=note, source_order=entry
        )
        entry["核对回执编号"] = receipt["回执编号"]

        overlap = self._find_page_overlaps(entry)
        if overlap:
            other_ids = [int(o["id"]) for o in overlap]
            entry["页段重复"] = True
            entry["重复关联id"] = sorted(set((entry.get("重复关联id") or []) + other_ids))
            entry["重复判定"] = "同册同页同类损坏"
            entry["工序状态"] = STAGE_DUPLICATE
            for other in overlap:
                links = set(other.get("重复关联id") or [])
                links.add(int(entry["id"]))
                other["重复关联id"] = sorted(links)
                other["页段重复"] = True
                other["重复判定"] = "同册同页同类损坏"
            other_desc = "、".join(f"#{o['id']}（{o.get('修复师', '')}）" for o in overlap)
            return entry, (
                f"现场核对完成：修复单 #{entry['id']} 的实际册为古籍记录 #{book_id}"
                f"《{book.get('书名', '')}》。比对发现与修复单 {other_desc} 同为"
                f"《{book.get('书名', '')}》第{parse_page(entry) or '?'}页"
                f"{damage_category(entry)}损坏，判定为【同册同页同类损坏·同页段重复工单】；"
                f"不得对同一页段重复认定完成，请执行「合并重复工序」后统一结案，"
                f"修复成果只归属记录 #{book_id}，不会转到其他同号册。"
            )

        entry["页段重复"] = False
        entry["重复判定"] = ""
        if entry.get("工序状态") not in (STAGE_CLOSED,):
            entry["工序状态"] = STAGE_PROCESSING if entry.get("领取时间") else STAGE_CLAIMED
        return entry, (
            f"现场核对完成：修复单 #{entry['id']} 实际册确认为古籍记录 #{book_id}"
            f"《{book.get('书名', '')}》（当前编号 {book.get('馆藏编号', '')}），"
            f"原编号 {original_number} 与原处理事实保留；未发现同册同页同类重复工单，"
            f"该册修复可继续领取/处理/结案，与其他同号册互不串位。"
        )

    # ---------- 结案（含同页段重复双完成拦截） ----------

    def _close(self, entry: dict[str, Any], values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("工序状态") == STAGE_MERGED:
            return None, f"修复单 #{entry['id']} 已合并到 #{entry.get('合并到id')}，不能单独结案"
        if entry.get("工序状态") == STAGE_CLOSED:
            return entry, f"修复单 #{entry['id']} 已结案，无需重复结案"
        if not entry.get("实际古籍id"):
            return None, (
                f"修复单 #{entry['id']} 尚未核对实际册（仍只写编号 {entry.get('古籍编号')}），"
                f"不能结案：请先执行「核对实物」确认归属哪一册"
            )

        overlap = self._find_page_overlaps(entry, include_closed=True)
        closed_overlap = [o for o in overlap if o.get("工序状态") == STAGE_CLOSED]
        if closed_overlap:
            other = closed_overlap[0]
            return None, (
                f"结案拦截：同一实际册 #{entry['实际古籍id']} 第{parse_page(entry) or '?'}页"
                f"{damage_category(entry)}损坏的修复单 #{other['id']} 已结案，"
                f"不能把同一个页段的损坏认定完成两次；请先「合并重复工序」或核对差异后处理。"
            )

        result_text = str(
            values.get("修复成果") or values.get("完成说明") or values.get("修复结果")
            or values.get("备注") or entry.get("当前状态") or ""
        ).strip()
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        entry["工序状态"] = STAGE_CLOSED
        entry["修复成果"] = result_text
        entry["结案时间"] = stamp
        entry["当前状态"] = result_text or "修复完成，已结案"
        entry["pending"] = False
        entry["abnormal"] = False
        book = store.find("book", int(entry["实际古籍id"]))
        return entry, (
            f"修复单 #{entry['id']} 已结案，修复成果归属古籍记录 #{entry['实际古籍id']}"
            f"《{book.get('书名', '') if book else ''}》；"
            f"同号其他册（如乙本）的记录与引用未被改动。"
        )

    # ---------- 合并重复工序 ----------

    def _merge_duplicate(self, entry: dict[str, Any], values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        merge_to_raw = values.get("合并到id") or values.get("canonical_id")
        duplicate_raw = values.get("重复id") or values.get("合并id") or values.get("被合并id")
        rows = store.rows(self.MODULE)

        canonical = entry
        merged = None
        if merge_to_raw not in (None, ""):
            try:
                canonical = next(r for r in rows if int(r["id"]) == int(str(merge_to_raw).strip()))
            except (StopIteration, ValueError):
                return None, f"合并目标工单 {merge_to_raw} 不存在"
        if duplicate_raw not in (None, ""):
            try:
                merged = next(r for r in rows if int(r["id"]) == int(str(duplicate_raw).strip()))
            except (StopIteration, ValueError):
                return None, f"被合并工单 {duplicate_raw} 不存在"
        elif canonical is not entry:
            # 在 canonical 上调用且未指定被合并方：合并与它重复关联的本单? 不明确，要求显式。
            return None, "合并需要指定被合并的重复工序 id（重复id）"
        else:
            linked = [
                r for r in rows
                if int(r["id"]) in {int(x) for x in (entry.get("重复关联id") or [])}
                and r.get("工序状态") != STAGE_MERGED
            ]
            if not linked:
                return None, f"修复单 #{entry['id']} 没有已认定的同页段重复工单可合并"
            merged = linked[0]

        if canonical["id"] == merged["id"]:
            return None, "不能将工单合并到自身"
        if merged.get("工序状态") == STAGE_MERGED:
            return None, f"修复单 #{merged['id']} 已合并到 #{merged.get('合并到id')}"
        # 合并前确认二者确为同册同页同类，防止误并到不同实物。
        if not (
            merged.get("实际古籍id")
            and canonical.get("实际古籍id")
            and int(merged["实际古籍id"]) == int(canonical["实际古籍id"])
            and same_page_segment(merged, canonical)
        ):
            return None, (
                "合并拦截：两笔工序不满足同册、同页、同类损坏条件，"
                "不能合并；若实际分属甲本/乙本，应分别核对后各自继续处理"
            )

        note = str(values.get("合并说明") or values.get("备注") or "").strip()
        merged["工序状态"] = STAGE_MERGED
        merged["合并到id"] = int(canonical["id"])
        merged["pending"] = False
        merged["abnormal"] = False
        merged["当前状态"] = f"重复工序，已合并到修复单 #{canonical['id']}"
        canonical.setdefault("合并来源ids", []).append(int(merged["id"]))
        canonical["页段重复"] = True
        canonical["重复判定"] = "同册同页同类损坏（已合并）"
        canonical["合并时间"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if note:
            canonical["合并说明"] = note
        if canonical.get("工序状态") == STAGE_DUPLICATE:
            canonical["工序状态"] = STAGE_PROCESSING
        return canonical, (
            f"已将重复修复单 #{merged['id']} 合并到保留原编号与原处理事实的修复单 "
            f"#{canonical['id']}（实际册记录 #{canonical['实际古籍id']}）；"
            f"同一第{parse_page(canonical) or '?'}页{damage_category(canonical)}损坏只保留一份修复成果，"
            f"被合并单保留可追溯记录，不会把成果转到其他同号册。"
        )

    # ---------- 身份/重复派生 ----------

    def _identity_state(self, entry: dict[str, Any]) -> str:
        if entry.get("实际古籍id"):
            return IDENTITY_VERIFIED
        number = normalize_number(entry.get("古籍编号"))
        if number and len(identity_service.current_number_groups().get(number, [])) > 1:
            return IDENTITY_PENDING
        # 曾用编号更正场景：候选组扩展后仍可能有歧义，但当前编号唯一时按原编号歧义处理。
        if number and len(identity_service.candidate_books(number)) > 1:
            return IDENTITY_PENDING
        return IDENTITY_UNIQUE

    def _find_page_overlaps(
        self, entry: dict[str, Any], *, include_closed: bool = False
    ) -> list[dict[str, Any]]:
        """查找与 entry 绑定同册、同页、同类的其他未撤回工序。"""
        book_id = entry.get("实际古籍id")
        if not book_id:
            return []
        result = []
        for other in store.rows(self.MODULE):
            if int(other["id"]) == int(entry["id"]):
                continue
            if other.get("status") == "已撤回":
                continue
            if other.get("工序状态") == STAGE_MERGED:
                continue
            if not include_closed and other.get("工序状态") == STAGE_CLOSED:
                # 核对阶段也应看到已结案的重复单（用于提示），由调用方按需过滤。
                pass
            if not other.get("实际古籍id"):
                continue
            if int(other["实际古籍id"]) != int(book_id):
                continue
            if same_page_segment(entry, other):
                result.append(other)
        return result

    def annotate(self, row: dict[str, Any]) -> dict[str, Any]:
        """列表/详情输出时补全派生的身份与工序状态，供前端展示明确可办状态。"""
        row = dict(row)
        row["实物核对状态"] = row.get("实物核对状态") or self._identity_state(row)
        if not row.get("工序状态"):
            # 兼容种子/历史数据：已确认且有进度的老工单视为处理中；其余待领取。
            row["工序状态"] = STAGE_PROCESSING if row.get("status") == "已确认" else STAGE_PENDING_CLAIM
        if row.get("实际古籍id"):
            book = store.find("book", int(row["实际古籍id"]))
            if book is not None:
                row["实际古籍书名"] = book.get("书名", "")
                row["实际古籍当前编号"] = book.get("馆藏编号", "")
        return row

    def list_entries(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        items, total = super().list_entries(**kwargs)
        return [self.annotate(row) for row in items], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        return self.annotate(entry) if entry else None

    # ---------- 时间线与快照 ----------

    def job_timeline(self) -> list[dict[str, Any]]:
        """返回修复工序时间线数据。"""
        rows = store.rows(self.MODULE)
        timeline = []
        for r in rows:
            annotated = self.annotate(r)
            timeline.append({
                "id": r["id"],
                "古籍编号": r.get("古籍编号"),
                "损坏描述": r.get("损坏描述"),
                "修复师": r.get("修复师"),
                "开始日期": r.get("开始日期"),
                "预计工时": r.get("预计工时"),
                "状态": r.get("status"),
                "当前进度": r.get("当前状态"),
                "工序状态": annotated.get("工序状态"),
                "实物核对状态": annotated.get("实物核对状态"),
                "实际古籍id": r.get("实际古籍id"),
                "页号": parse_page(r),
                "损坏类别": damage_category(r),
                "页段重复": bool(r.get("页段重复")),
            })
        timeline.sort(key=lambda x: str(x.get("开始日期", "")) or "9999", reverse=True)
        return timeline

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        # 关联古籍信息
        book_rows = store.rows("book")
        book_map = {str(b.get("馆藏编号", "")): b for b in book_rows}
        # 关联纸页检测
        paper_rows = store.rows("paper_test")
        paper_by_book: dict[str, int] = {}
        for p in paper_rows:
            bid = str(p.get("古籍编号", ""))
            paper_by_book[bid] = paper_by_book.get(bid, 0) + 1

        related_books = set()
        pending_verify = 0
        duplicate_segments = 0
        for r in rows:
            bid = str(r.get("古籍编号", ""))
            if bid in book_map or r.get("实际古籍id"):
                related_books.add(bid)
            if self._identity_state(r) == IDENTITY_PENDING:
                pending_verify += 1
            if r.get("页段重复"):
                duplicate_segments += 1

        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录", "count": len(rows),
            "by_status": by_status, "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "related_books": len(related_books),
            "related_paper_tests": sum(paper_by_book.values()),
            "pending_object_verify": pending_verify,
            "duplicate_page_segments": duplicate_segments,
            "timeline": self.job_timeline()[:10],
        }
