"""业务路由汇总：通用资源路由 + 补录工作单场景路由。"""
from __future__ import annotations

from app.routers import resource, supplement

ROUTERS = [resource, supplement]
