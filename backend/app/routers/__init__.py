"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from app.routers import cross_module, identity, resource

# identity 的固定路径（/api/book/verify 等）必须先于 resource 的
# /api/{module}/{entry_id} 动态路由注册，避免被整数路径校验抢先拦截。
ROUTERS = [identity, cross_module, resource]
