"""同号馆藏编号实物身份核对接口。

提供：同号冲突查询、馆藏核对回执出具与查询、编号更正（幂等）、
历史修复工序的领取/实物核对/结案等专用入口。通用动作接口
``POST /api/{module}/{id}/actions`` 同样支持这些动作（参数放在 ``values``）。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services.book import BookService
from app.services.identity import identity_service
from app.services.restore import RestoreService

router = APIRouter(prefix="/api", tags=["实物身份核对"])

book_svc = BookService()
restore_svc = RestoreService()


class VerifyPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    # 也允许把字段直接放在请求体顶层。
    book_id: int | None = None
    馆藏编号: str | None = None
    核对人: str | None = None
    核对说明: str | None = None


class CorrectPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    申请编号: str | None = None
    新馆藏编号: str | None = None
    更正人: str | None = None
    原因: str | None = None


class ObjectVerifyPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    book_id: int | None = None
    核对人: str | None = None
    核对说明: str | None = None


class ClaimPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    修复师: str | None = None


class CompletePayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    修复成果: str | None = None


def _merged_values(payload: BaseModel) -> dict[str, Any]:
    values = dict(getattr(payload, "values", {}) or {})
    for field_name in ("book_id", "馆藏编号", "新馆藏编号", "核对人", "核对说明",
                       "申请编号", "更正人", "原因", "修复师", "修复成果"):
        value = getattr(payload, field_name, None)
        if value not in (None, ""):
            values.setdefault(field_name, value)
    return values


# ---------- 同号冲突查询 ----------

@router.get("/book/conflicts")
def book_conflicts(馆藏编号: str | None = None) -> dict[str, Any]:
    """查询同号冲突：传编号返回单编号候选组，不传返回全部当前重号。"""
    if 馆藏编号:
        return identity_service.conflict_snapshot(馆藏编号)
    return {"items": identity_service.all_conflicts(),
            "duplicate_numbers": identity_service.duplicate_numbers()}


@router.get("/cross/book-conflicts")
def cross_book_conflicts(馆藏编号: str | None = None) -> dict[str, Any]:
    return book_conflicts(馆藏编号)


@router.get("/book/verify-candidates")
def verify_candidates(馆藏编号: str) -> dict[str, Any]:
    """修复登记窗核对引用时的候选实物列表（含已更正原编号的历史册）。"""
    snapshot = identity_service.conflict_snapshot(馆藏编号)
    return snapshot


@router.get("/cross/book-candidates")
def cross_book_candidates(馆藏编号: str) -> dict[str, Any]:
    return verify_candidates(馆藏编号)


# ---------- 馆藏核对回执 ----------

@router.post("/book/verify", response_model=ActionResult)
def verify_book(payload: VerifyPayload) -> ActionResult:
    """为选定的实际古籍记录出具馆藏核对回执。"""
    values = _merged_values(payload)
    receipt, error = identity_service.issue_receipt(values)
    if receipt is None:
        return ActionResult(ok=False, message=error or "馆藏核对失败")
    return ActionResult(
        ok=True,
        message=(
            f"馆藏核对回执 {receipt['回执编号']} 已出具："
            f"编号 {receipt['馆藏编号']} 对应实际古籍记录 #{receipt['古籍记录id']}"
            f"《{receipt['书名']}》，修复登记须凭此回执绑定该册。"
        ),
        receipt=receipt,
        entry={"id": receipt["古籍记录id"], "馆藏编号": receipt["馆藏编号"]},
    )


@router.post("/cross/book-verify", response_model=ActionResult)
def cross_verify_book(payload: VerifyPayload) -> ActionResult:
    return verify_book(payload)


@router.post("/book/{book_id}/verify", response_model=ActionResult)
def verify_book_record(book_id: int, payload: VerifyPayload | None = None) -> ActionResult:
    """古籍列表行内「馆藏核对」：直接对指定记录出回执。"""
    values = dict(_merged_values(payload) if payload is not None else {})
    values["book_id"] = book_id
    receipt, message = book_svc.verify_entry(book_id, values)
    if receipt is None:
        return ActionResult(ok=False, message=message)
    return ActionResult(ok=True, message=message, receipt=receipt,
                        entry=book_svc.get_entry(book_id))


@router.get("/identity/receipts")
def list_receipts() -> dict[str, Any]:
    return {"items": identity_service.list_receipts(), "total": len(identity_service.list_receipts())}


@router.get("/identity/receipts/{receipt_no}")
def get_receipt(receipt_no: str) -> dict[str, Any]:
    receipt = identity_service.get_receipt(receipt_no)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"馆藏核对回执 {receipt_no} 不存在")
    return receipt


# ---------- 编号更正（幂等） ----------

@router.post("/book/{book_id}/correct-number", response_model=ActionResult)
def correct_book_number(book_id: int, payload: CorrectPayload) -> ActionResult:
    """更正某册馆藏编号并出具更正回执；同一申请重复提交幂等回放。"""
    result = book_svc.correct_entry(book_id, _merged_values(payload))
    return ActionResult(
        ok=bool(result.get("ok")),
        message=result.get("message", ""),
        entry=result.get("entry"),
        receipt=result.get("receipt"),
        conflict=result.get("conflict"),
        duplicated=bool(result.get("duplicated")),
    )


@router.post("/book/correct-number", response_model=ActionResult)
def correct_book_number_by_body(payload: CorrectPayload) -> ActionResult:
    """无路径 id 的更正入口：book_id 放在 values/顶层。"""
    values = _merged_values(payload)
    book_id = values.get("book_id") or values.get("古籍记录id")
    if book_id in (None, ""):
        return ActionResult(ok=False, message="更正请求缺少 book_id（古籍记录 id）")
    try:
        book_id_int = int(str(book_id).strip())
    except (TypeError, ValueError):
        return ActionResult(ok=False, message=f"book_id {book_id} 不是有效整数")
    result = book_svc.correct_entry(book_id_int, values)
    return ActionResult(
        ok=bool(result.get("ok")),
        message=result.get("message", ""),
        entry=result.get("entry"),
        receipt=result.get("receipt"),
        conflict=result.get("conflict"),
        duplicated=bool(result.get("duplicated")),
    )


# ---------- 修复工序：领取 / 核对实际册 / 结案 ----------

@router.post("/restore/{restore_id}/claim", response_model=ActionResult)
def claim_restore(restore_id: int, payload: ClaimPayload | None = None) -> ActionResult:
    values = _merged_values(payload) if payload is not None else {}
    entry, message = restore_svc.run_action(restore_id, "领取", values)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/restore/{restore_id}/verify-object", response_model=ActionResult)
def verify_restore_object(restore_id: int, payload: ObjectVerifyPayload) -> ActionResult:
    entry, message = restore_svc.run_action(restore_id, "核对实物", _merged_values(payload))
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/restore/{restore_id}/complete", response_model=ActionResult)
def complete_restore(restore_id: int, payload: CompletePayload | None = None) -> ActionResult:
    values = _merged_values(payload) if payload is not None else {}
    entry, message = restore_svc.run_action(restore_id, "结案", values)
    return ActionResult(ok=entry is not None, message=message, entry=entry)
