# -*- coding: utf-8 -*-
"""网关侧接入：路由配置了 schema_id 时自动校验，响应头回填 x_gw.schema_valid。

工单原文：「网关在路由配置了 schema_id 时自动执行校验，响应 x_gw.schema_valid 回填结果。」

本模块只是最小可跑的内存网关，用来证明校验器能真的挂到请求链路上，
不是把校验器写成一个孤立函数就交差。真实网关（FastAPI 中间件）的对接点
写在 README 的「如何接入真实网关」一节。
"""
from __future__ import annotations

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import engine as E
from validator import StructuredOutputValidator, STATUS_VALID

HEADER_SCHEMA_VALID = "x_gw.schema_valid"
HEADER_SCHEMA_ID = "x_gw.schema_id"


class Gateway:
    """极简网关：注册 schema -> 配置路由 -> 处理请求。

    设计取舍：不引入 web 框架。买家要验的是「配置了 schema_id 就会校验、
    响应头会回填」，用纯函数模拟请求/响应即可复跑，也便于单元测试。
    """

    def __init__(self, engine_pref="auto"):
        self.schemas = {}
        self.routes = {}
        self.validator = StructuredOutputValidator(engine_pref)
        self.calls = 0

    def register_schema(self, schema_id, schema):
        self.schemas[schema_id] = schema
        return self

    def set_route(self, path, schema_id=None):
        self.routes[path] = {"schema_id": schema_id}
        return self

    def handle(self, path, raw_text):
        """返回 (status_code, headers, body)。

        未配置 schema_id 的路由原样透传，不加 x_gw.* 头——这一点要能被断言，
        否则「所有响应都带头」会让「按配置生效」这条规则等于没测。
        """
        self.calls += 1
        route = self.routes.get(path)
        if route is None:
            return 404, {}, {"error": "route_not_found", "path": path}
        sid = route.get("schema_id")
        if sid is None:
            return 200, {}, {"raw": raw_text, "schema_id": None}
        schema = self.schemas.get(sid)
        if schema is None:
            return 500, {}, {"error": "schema_not_registered", "schema_id": sid}
        res = self.validator.validate(raw_text, schema)
        headers = {HEADER_SCHEMA_VALID: res.status, HEADER_SCHEMA_ID: sid}
        body = {"status": res.status,
                "errors": [e.to_dict() for e in res.errors]}
        if res.status != STATUS_VALID:
            # 网关策略：校验不过不放行下游。返回 422 而不是 200，
            # 这样「校验生效」在 HTTP 层就能看出来。
            return 422, headers, body
        return 200, headers, body
