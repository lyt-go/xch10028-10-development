"""业务路由汇总：专用代签路由与通用资源路由共同挂载。

专用路由先注册，固定路径（如 /api/drawing-proxy/...）优先于通用的
/api/{module} 动态分派；通用资源路由仍覆盖全部模块的标准 CRUD 与动作。
"""
from __future__ import annotations

from app.routers import proxy, resource

ROUTERS = [proxy, resource]
