"""领域业务异常：路由层捕获后按平台统一契约返回 ``ok=False`` 的 200 响应。"""
from __future__ import annotations

from typing import Any


class BusinessConflict(Exception):
    """同号实物身份冲突等可预期业务冲突，details 携带供前端渲染的结构化信息。"""

    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}
