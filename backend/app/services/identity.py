"""同号馆藏编号的实物身份核对领域服务。

解决的问题：同一个馆藏编号（如 BK-0001）可能对应两册不同实物（甲本/乙本），
仅凭编号无法确定修复对象。本服务提供三类凭证与查询：

1. 馆藏核对回执（verify_receipts）：修复师在登记窗口核对实际册后出具，
   回执明确指向某一条古籍登记记录（book.id），修复登记凭回执绑定实物。
2. 编号更正申请/回执（number_corrections）：馆员把误重号的一册更正为新编号，
   申请按申请编号幂等，重复提交不会再次改号，也不会触碰其他同号记录的引用。
3. 同号候选组查询：合并“当前同号”与“曾用该编号、后已更正”的记录，
   供历史修复工序核对实际册时选择。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.store import store

RECEIPT_KIND = "verify_receipts"
CORRECTION_KIND = "number_corrections"

PAGE_PATTERNS = [
    re.compile(r"第\s*([0-9０-９]+)\s*页"),
    re.compile(r"页号\s*[:：]?\s*([0-9０-９]+)"),
    re.compile(r"(?<![0-9])([0-9]{1,4})\s*页"),
]

# 损坏类别归一化：关键词 -> 标准类别（顺序敏感，先具体后笼统）。
DAMAGE_KEYWORDS: list[tuple[str, str]] = [
    ("虫蛀", "虫蛀"),
    ("虫蚀", "虫蛀"),
    ("蛀孔", "虫蛀"),
    ("虫", "虫蛀"),
    ("书口开裂", "书口开裂"),
    ("开裂", "开裂"),
    ("裂开", "开裂"),
    ("断线", "线装断裂"),
    ("书脊散开", "书脊散开"),
    ("书脊开裂", "书脊开裂"),
    ("封面脱落", "封面脱落"),
    ("封面全脱落", "封面脱落"),
    ("水渍", "水渍"),
    ("水浸", "水渍"),
    ("霉斑", "霉斑"),
    ("发霉", "霉斑"),
    ("霉", "霉斑"),
    ("酸化", "酸化"),
    ("发脆", "酸化脆化"),
    ("脆化", "酸化脆化"),
    ("粘连", "书叶粘连"),
    ("黏连", "书叶粘连"),
    ("残损", "残损"),
    ("缺页", "缺页"),
]


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_compact() -> str:
    return datetime.now().strftime("%Y%m%d")


def normalize_number(value: Any) -> str:
    return str(value or "").strip()


def pick_value(values: dict[str, Any], keys: list[str], default: Any = "") -> Any:
    """按候选键名取第一个非空值，兼容不同前端/测试的字段命名。"""
    for key in keys:
        if key in values and str(values.get(key) if values.get(key) is not None else "").strip() != "":
            return values.get(key)
    return default


def parse_page(row: dict[str, Any]) -> str | None:
    """从结构化页号或损坏描述中解析页码，返回整数字符串。"""
    explicit = normalize_number(row.get("页号"))
    if explicit:
        match = re.search(r"[0-9０-９]+", explicit)
        if match:
            return str(int(match.group(0).translate(str.maketrans("０１２３４５６７８９", "0123456789"))))
    text = str(row.get("损坏描述", "") or "")
    for pattern in PAGE_PATTERNS:
        match = pattern.search(text)
        if match:
            raw = match.group(1)
            return str(int(raw.translate(str.maketrans("０１２３４５６７８９", "0123456789"))))
    return None


def damage_category(row: dict[str, Any]) -> str:
    """归一化损坏类别；优先使用显式字段，否则从描述关键词推断。"""
    explicit = normalize_number(
        row.get("损坏类别") or row.get("损坏类型") or row.get("damage_type")
    )
    if explicit:
        for keyword, category in DAMAGE_KEYWORDS:
            if keyword in explicit:
                return category
        return explicit
    text = f"{row.get('损坏描述', '')} {row.get('当前状态', '')}"
    for keyword, category in DAMAGE_KEYWORDS:
        if keyword in text:
            return category
    return "其他损坏"


def same_page_segment(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """两笔工序是否指向同册（由调用方先比对 book_id）同页同类损坏。"""
    page_a, page_b = parse_page(a), parse_page(b)
    if page_a is None or page_b is None or page_a != page_b:
        return False
    return damage_category(a) == damage_category(b)


class IdentityService:
    """馆藏编号冲突、核对回执与更正幂等的领域服务。"""

    # ---------- 同号查询 ----------

    def current_number_groups(self) -> dict[str, list[dict[str, Any]]]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for book in store.rows("book"):
            number = normalize_number(book.get("馆藏编号"))
            if number:
                groups.setdefault(number, []).append(book)
        return groups

    def duplicate_numbers(self) -> dict[str, list[int]]:
        """当前仍存在多条记录共用的编号 -> 古籍记录 id 列表。"""
        return {
            number: [int(b["id"]) for b in books]
            for number, books in self.current_number_groups().items()
            if len(books) > 1
        }

    def correction_history(self) -> list[dict[str, Any]]:
        return store.docs(CORRECTION_KIND)

    def candidate_books(self, number: str) -> list[dict[str, Any]]:
        """返回某编号可指向的全部实物记录：当前同号 + 曾用该号后已更正者。"""
        number = normalize_number(number)
        candidates: list[dict[str, Any]] = []
        seen: set[int] = set()
        for book in store.rows("book"):
            if normalize_number(book.get("馆藏编号")) == number:
                item = dict(book)
                item["_身份关系"] = "当前同号"
                candidates.append(item)
                seen.add(int(book["id"]))
        for corr in self.correction_history():
            if normalize_number(corr.get("原馆藏编号")) != number:
                continue
            book = store.find("book", int(corr["book_id"]))
            if book is None or int(book["id"]) in seen:
                continue
            item = dict(book)
            item["_身份关系"] = f"原编号 {number}，已更正为 {corr.get('新馆藏编号')}"
            item["_更正回执编号"] = corr.get("回执编号")
            candidates.append(item)
            seen.add(int(book["id"]))
        return candidates

    def conflict_snapshot(self, number: str) -> dict[str, Any]:
        """单个编号的冲突快照，供核对弹窗与修复登记窗渲染候选实物。"""
        number = normalize_number(number)
        current = self.current_number_groups().get(number, [])
        candidates = self.candidate_books(number)
        return {
            "馆藏编号": number,
            "当前同号数": len(current),
            "存在冲突": len(current) > 1,
            "候选实物": [self._candidate_view(item) for item in candidates],
            "当前同号记录ids": [int(b["id"]) for b in current],
        }

    @staticmethod
    def _candidate_view(book: dict[str, Any]) -> dict[str, Any]:
        return {
            "book_id": book["id"],
            "古籍记录id": book["id"],
            "馆藏编号": book.get("馆藏编号", ""),
            "书名": book.get("书名", ""),
            "著者": book.get("著者", ""),
            "版本年代": book.get("版本年代", ""),
            "册数": book.get("册数", ""),
            "保存状态": book.get("保存状态", ""),
            "登记员": book.get("登记员", ""),
            "status": book.get("status", ""),
            "身份关系": book.get("_身份关系", "当前同号"),
            "更正回执编号": book.get("_更正回执编号"),
        }

    def all_conflicts(self) -> list[dict[str, Any]]:
        result = []
        for number, ids in sorted(self.duplicate_numbers().items()):
            snapshot = self.conflict_snapshot(number)
            result.append(snapshot)
        return result

    # ---------- 馆藏核对回执 ----------

    def list_receipts(self) -> list[dict[str, Any]]:
        return list(store.docs(RECEIPT_KIND))

    def get_receipt(self, receipt_no: str) -> dict[str, Any] | None:
        receipt_no = normalize_number(receipt_no)
        return next(
            (r for r in self.list_receipts() if normalize_number(r.get("回执编号")) == receipt_no),
            None,
        )

    def issue_receipt(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        """为指定古籍记录出具馆藏核对回执；编号必须与该记录当前编号一致（或省略）。"""
        book_id = pick_value(values, ["book_id", "古籍记录id", "古籍id", "记录id", "entry_id"])
        try:
            book_id_int = int(str(book_id).strip())
        except (TypeError, ValueError):
            return None, "核对回执缺少有效的古籍记录 id（book_id）"
        book = store.find("book", book_id_int)
        if book is None:
            return None, f"古籍记录 {book_id_int} 不存在，无法出具馆藏核对回执"

        number = normalize_number(pick_value(values, ["馆藏编号", "number", "编号"]))
        current_number = normalize_number(book.get("馆藏编号"))
        if not number:
            number = current_number
        elif number != current_number:
            return None, (
                f"核对编号 {number} 与古籍记录 #{book_id_int}《{book.get('书名', '')}》"
                f"当前馆藏编号 {current_number} 不一致；请选择实际册后再核对"
            )

        candidates = self.current_number_groups().get(number, [])
        verifier = str(pick_value(values, ["核对人", "修复师", "核对员", "操作员", "verifier"], "修复师")).strip()
        note = str(pick_value(values, ["核对说明", "备注", "说明", "note"], "")).strip()
        stamp = now_text()
        receipts = store.docs(RECEIPT_KIND)
        seq = len(receipts) + 1
        receipt_no = f"HDHZ-{today_compact()}-{seq:04d}"
        receipt = {
            "回执编号": receipt_no,
            "receipt_no": receipt_no,
            "类型": "馆藏核对回执",
            "状态": "已核对",
            "馆藏编号": number,
            "古籍记录id": int(book["id"]),
            "book_id": int(book["id"]),
            "书名": book.get("书名", ""),
            "著者": book.get("著者", ""),
            "版本年代": book.get("版本年代", ""),
            "册数": book.get("册数", ""),
            "保存状态": book.get("保存状态", ""),
            "实物身份": f"《{book.get('书名', '')}》{book.get('版本年代', '')}，册数：{book.get('册数', '') or '—'}",
            "核对人": verifier,
            "核对时间": stamp,
            "核对说明": note or "登记窗口现场核对实物与著录一致",
            "同号候选数": len(candidates),
            "同号候选ids": [int(b["id"]) for b in candidates],
        }
        # append_doc 会复用外层写事务（若有），否则自行开启凭证事务，避免嵌套写锁。
        store.append_doc(RECEIPT_KIND, receipt)
        return receipt, None

    def append_reconciliation_receipt(
        self,
        *,
        original_number: str,
        book: dict[str, Any],
        verifier: str,
        note: str,
        source_order: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """为历史工序的现场核对结果补开回执；保留工序原编号作为核对时引用。"""
        receipts = store.docs(RECEIPT_KIND)
        seq = len(receipts) + 1
        receipt_no = f"HDHZ-{today_compact()}-{seq:04d}"
        receipt = {
            "回执编号": receipt_no,
            "receipt_no": receipt_no,
            "类型": "馆藏核对回执（历史工序现场核对）",
            "状态": "已核对",
            "馆藏编号": normalize_number(original_number),
            "核对时当前编号": normalize_number(book.get("馆藏编号")),
            "古籍记录id": int(book["id"]),
            "book_id": int(book["id"]),
            "书名": book.get("书名", ""),
            "著者": book.get("著者", ""),
            "版本年代": book.get("版本年代", ""),
            "册数": book.get("册数", ""),
            "保存状态": book.get("保存状态", ""),
            "实物身份": f"《{book.get('书名', '')}》{book.get('版本年代', '')}，册数：{book.get('册数', '') or '—'}",
            "核对人": verifier or "馆员",
            "核对时间": now_text(),
            "核对说明": note or "历史修复工序现场核对实际册",
            "来源工序id": int(source_order["id"]) if source_order else None,
            "同号候选数": len(self.candidate_books(original_number)),
        }
        store.append_doc(RECEIPT_KIND, receipt)
        return receipt

    # ---------- 编号更正（幂等） ----------

    def correct_number(
        self, book_id: int, values: dict[str, Any]
    ) -> dict[str, Any]:
        """更正某条古籍记录的馆藏编号。

        同一申请编号重复提交、或同一 book_id 以相同新编号重复提交，均回放原回执，
        不再改号；任何校验失败都不产生写入。
        """
        with store.edit("book"):
            return self._correct_number_in_tx(book_id, values)

    def _correct_number_in_tx(self, book_id: int, values: dict[str, Any]) -> dict[str, Any]:
        book_rows = store.rows("book")
        book = next((b for b in book_rows if int(b["id"]) == int(book_id)), None)
        if book is None:
            return {"ok": False, "message": f"古籍记录 {book_id} 不存在或已归档"}

        app_no = str(
            pick_value(
                values,
                ["申请编号", "申请单号", "correction_id", "application_id", "idem_key", "idempotency_key"],
                "",
            )
        ).strip()
        new_number = normalize_number(
            pick_value(values, ["新馆藏编号", "新编号", "new_number", "new_馆藏编号"])
        )
        if not new_number:
            # 专用更正接口里允许直接用“馆藏编号”表达更正后的目标编号。
            fallback = normalize_number(values.get("馆藏编号"))
            if fallback and fallback != normalize_number(book.get("馆藏编号")):
                new_number = fallback
        operator = str(
            pick_value(values, ["更正人", "操作员", "馆员", "登记员", "operator"], "馆员")
        ).strip()
        reason = str(pick_value(values, ["原因", "更正原因", "备注", "remark", "note"], "")).strip()
        old_number = normalize_number(book.get("馆藏编号"))

        corrections = store.docs(CORRECTION_KIND)

        # 1) 显式申请编号幂等：回放原更正回执。
        if app_no:
            prior = next(
                (c for c in corrections if normalize_number(c.get("申请编号")) == app_no),
                None,
            )
            if prior is not None:
                return self._replay_correction(prior, book, duplicated=True)

        # 2) 内容幂等：同一册已成功更正为同一目标编号，视为同一申请的重复提交。
        if new_number and new_number == old_number:
            prior = next(
                (
                    c for c in corrections
                    if int(c.get("book_id", -1)) == int(book_id)
                    and normalize_number(c.get("新馆藏编号")) == new_number
                    and c.get("状态") == "已更正"
                ),
                None,
            )
            if prior is not None:
                return self._replay_correction(prior, book, duplicated=True)
            return {
                "ok": False,
                "message": f"新馆藏编号 {new_number} 与当前编号相同，无需更正",
                "entry": book,
            }

        if not new_number:
            return {"ok": False, "message": "缺少新馆藏编号（新馆藏编号），无法更正"}

        # 3) 唯一性校验：不得占用其他古籍记录的编号（保护甲本等其他同号记录）。
        occupant = next(
            (
                b for b in book_rows
                if int(b["id"]) != int(book_id) and normalize_number(b.get("馆藏编号")) == new_number
            ),
            None,
        )
        if occupant is not None:
            return {
                "ok": False,
                "message": (
                    f"更正未执行：新馆藏编号 {new_number} 已被古籍记录 #{occupant['id']}"
                    f"《{occupant.get('书名', '')}》占用，请先核对实物或改用其他编号"
                ),
                "entry": book,
                "conflict": {
                    "馆藏编号": new_number,
                    "占用记录id": int(occupant["id"]),
                    "占用书名": occupant.get("书名", ""),
                },
            }

        stamp = now_text()
        seq = len(corrections) + 1
        receipt_no = f"GZHZ-{today_compact()}-{seq:04d}"
        if not app_no:
            app_no = f"GZAPP-{today_compact()}-{seq:04d}"

        # 关键写入：只改本册记录的编号；所有修复工序通过 book_id 绑定实物，不会串位。
        book["馆藏编号"] = new_number
        book["编号更正"] = {
            "申请编号": app_no,
            "回执编号": receipt_no,
            "原馆藏编号": old_number,
            "新馆藏编号": new_number,
            "更正人": operator,
            "原因": reason,
            "更正时间": stamp,
        }
        correction = {
            "申请编号": app_no,
            "回执编号": receipt_no,
            "类型": "馆藏编号更正回执",
            "状态": "已更正",
            "book_id": int(book["id"]),
            "书名": book.get("书名", ""),
            "原馆藏编号": old_number,
            "新馆藏编号": new_number,
            "更正人": operator,
            "原因": reason,
            "更正时间": stamp,
            "更正前status": book.get("status", ""),
        }
        store.append_doc(CORRECTION_KIND, correction)

        message = (
            f"馆藏编号更正成功：{old_number} → {new_number}；"
            f"更正回执 {receipt_no} 已出具并标明古籍记录 #{book['id']}《{book.get('书名', '')}》。"
            f"同一更正申请重复提交不会再次改号，也不会影响其他同号册的引用。"
        )
        return {
            "ok": True,
            "message": message,
            "entry": book,
            "receipt": correction,
            "correction": correction,
            "duplicated": False,
        }

    @staticmethod
    def _replay_correction(prior: dict[str, Any], book: dict[str, Any], *, duplicated: bool) -> dict[str, Any]:
        return {
            "ok": True,
            "duplicated": duplicated,
            "receipt": prior,
            "correction": prior,
            "entry": book,
            "message": (
                f"更正申请 {prior.get('申请编号')} 已受理并成功，更正回执 {prior.get('回执编号')}；"
                f"本次为重复提交，未再次改号（{prior.get('原馆藏编号')} → {prior.get('新馆藏编号')}），"
                f"甲本等其他古籍记录及其修复引用保持不变。"
            ),
        }


identity_service = IdentityService()
