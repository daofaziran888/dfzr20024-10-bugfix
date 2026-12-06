"""古籍登记领域服务：含年代验证、同号冲突核对、编号更正与跨模块数据暴露。"""
from __future__ import annotations
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.identity import identity_service, normalize_number
from app.store import store


class BookService(BaseModuleService):
    MODULE = "book"
    ENTITY = "古籍"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["书名", "著者", "版本年代", "册数", "馆藏编号", "保存状态", "登记员"]
    REQUIRED_FIELDS = ["书名", "著者", "版本年代"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交古籍": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        version_year = str(values.get("版本年代", "")).strip()
        if version_year:
            year_err = _validate_version_year(version_year)
            if year_err:
                return None, [year_err]
        number = normalize_number(values.get("馆藏编号"))
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False

        # 同号冲突提示：登记允许先建草稿（登记环节不是“有效馆藏记录”），
        # 但必须明确告知已有同号实物，并在提交古籍（成为已确认有效记录）时设闸。
        if number:
            same = [r for r in rows if normalize_number(r.get("馆藏编号")) == number]
            if same:
                titles = "、".join(
                    f"#{r['id']}《{r.get('书名', '')}》" for r in same[:5]
                )
                # 此处的冲突对象是“已存在的同号记录”（新草稿尚未入列），
                # 候选列表供前端直接进入核对/更正流程。
                detail = {
                    "馆藏编号": number,
                    "当前同号数": len(same),
                    "存在冲突": True,
                    "本次登记记录id": entry["id"],
                    "当前同号记录ids": [int(r["id"]) for r in same],
                    "候选实物": [
                        identity_service._candidate_view({**r, "_身份关系": "当前同号"})
                        for r in same
                    ],
                }
                entry["同号冲突"] = True
                entry["冲突馆藏编号"] = number
                entry["冲突详情"] = detail
                entry["登记提示"] = (
                    f"馆藏编号 {number} 已存在 {len(same)} 条同号古籍记录（{titles}），"
                    f"存在实物身份歧义：请核对实物并取得馆藏核对回执，或更正其中一册编号；"
                    f"未完成核对/更正前，本记录不能提交为已确认馆藏。"
                )
        rows.append(entry)
        return entry, []

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if action in ("馆藏核对", "核对实物", "实物核对", "核对"):
            receipt, msg = self.verify_entry(entry_id, values)
            if receipt is None:
                return None, msg
            entry = store.find(self.MODULE, entry_id)
            return entry, msg

        if action in ("更正编号", "编号更正", "更正馆藏编号"):
            # 已处于 run_action 的 book 写事务中，直接走事务内实现，避免嵌套写锁。
            result = identity_service._correct_number_in_tx(entry_id, values)
            if not result.get("ok"):
                return None, result.get("message", "编号更正失败")
            return result.get("entry") or entry, result.get("message", "编号已更正")

        if action == "提交古籍":
            blocked = self._confirmation_conflict(entry)
            if blocked:
                return None, blocked

        result = super()._run_action(entry_id, action, values, remark)
        if result[0] is not None and action == "提交确认":
            # 提交确认（草稿→待确认）时再次明确提示同号冲突，但不阻断内审流转。
            number = normalize_number(entry.get("馆藏编号"))
            if number:
                same = [
                    r for r in store.rows(self.MODULE)
                    if normalize_number(r.get("馆藏编号")) == number
                ]
                if len(same) > 1 and not self._has_verification_receipt(entry):
                    entry["同号冲突"] = True
                    entry["冲突馆藏编号"] = number
                    result = (
                        result[0],
                        f"{self.ENTITY}已提交确认；注意：馆藏编号 {number} 仍有 "
                        f"{len(same)} 条同号记录，提交古籍前须完成实物核对或编号更正",
                    )
        return result

    def _confirmation_conflict(self, entry: dict[str, Any]) -> str | None:
        """提交古籍成为已确认有效记录前的同号身份闸门。"""
        number = normalize_number(entry.get("馆藏编号"))
        if not number:
            return None
        same = [
            r for r in store.rows(self.MODULE)
            if normalize_number(r.get("馆藏编号")) == number
        ]
        if len(same) <= 1:
            return None
        if self._has_verification_receipt(entry):
            return None
        titles = "、".join(f"#{r['id']}《{r.get('书名', '')}》" for r in same[:5])
        return (
            f"冲突拦截：馆藏编号 {number} 同时被 {len(same)} 条古籍记录使用（{titles}），"
            f"同号实物身份未经核对。请先在古籍登记窗口对本册执行「馆藏核对」取得标明本记录的"
            f"馆藏核对回执，或「更正编号」把误重号的一册改为唯一编号；"
            f"未核对实物前不能再产生同号的已确认有效馆藏记录。"
        )

    @staticmethod
    def _has_verification_receipt(entry: dict[str, Any]) -> bool:
        return any(
            int(r.get("古籍记录id", -1)) == int(entry["id"])
            and r.get("状态") == "已核对"
            for r in identity_service.list_receipts()
        )

    def verify_entry(self, entry_id: int, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """为指定古籍记录出具馆藏核对回执（行内「馆藏核对」按钮与专用接口共用）。"""
        values = dict(values or {})
        values.setdefault("book_id", entry_id)
        receipt, error = identity_service.issue_receipt(values)
        if receipt is None:
            return None, error or "馆藏核对失败"
        if store.active.get() is not None:
            # 已处于动作事务中：直接改活动快照，随外层事务一起提交。
            book = store.find(self.MODULE, entry_id)
            if book is not None:
                book["实物核对回执编号"] = receipt["回执编号"]
                book["实物核对时间"] = receipt["核对时间"]
        else:
            with store.edit(self.MODULE):
                book = store.find(self.MODULE, entry_id)
                if book is not None:
                    book["实物核对回执编号"] = receipt["回执编号"]
                    book["实物核对时间"] = receipt["核对时间"]
        return receipt, f"已出具馆藏核对回执 {receipt['回执编号']}，实际古籍记录 #{entry_id}"

    def correct_entry(self, entry_id: int, values: dict[str, Any]) -> dict[str, Any]:
        """编号更正（幂等），独立事务入口；动作路由内请直接调用事务内实现。"""
        return identity_service.correct_number(entry_id, values or {})

    def cross_module_snapshot(self) -> dict[str, Any]:
        """暴露本模块数据供其他模块（修复工序、纸页检测）引用。"""
        rows = store.rows(self.MODULE)
        confirmed = [r for r in rows if r.get("status") == "已确认"]
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "total": len(rows),
            "confirmed": len(confirmed),
            "duplicate_numbers": identity_service.duplicate_numbers(),
            "items": [{"id": r["id"], "馆藏编号": r.get("馆藏编号"),
                        "书名": r.get("书名"), "版本年代": r.get("版本年代")}
                      for r in confirmed[:20]],
        }


def _validate_version_year(version_year: str) -> str | None:
    """验证版本年代不是未来年份。"""
    import re
    current_year = datetime.now().year
    numbers = re.findall(r'\d{3,4}', version_year)
    for num_str in numbers:
        try:
            year = int(num_str)
            if year > current_year:
                return f"版本年代含未来年份 {year}（当前 {current_year}），请核对"
        except ValueError:
            continue
    return None
