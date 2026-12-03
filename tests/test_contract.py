# -*- coding: utf-8 -*-
"""契约测试：三态、纯函数、默认上限、网关接入。

这些不是四条 AC 的原文要求，但都是工单【本单范围】写明的行为：
  · status 只有 valid / invalid_json / schema_mismatch 三态
  · 校验器为纯函数，不调用模型、不读文件、不联网
  · 任一字符串值超过 schema 未声明时的默认上限 8000 字符视为不合格
  · 网关在路由配置了 schema_id 时自动执行校验，响应 x_gw.schema_valid 回填结果
"""
from __future__ import annotations

import copy
import json

import pytest

import engine as E
from validator import StructuredOutputValidator, STATUS_VALID, STATUS_INVALID_JSON, STATUS_SCHEMA_MISMATCH
from gateway import Gateway, HEADER_SCHEMA_VALID

SCH = {"type": "object", "required": ["a"], "properties": {"a": {"type": "string"}}}


def test_only_three_statuses(v):
    """三态之外不得出现第四种取值。"""
    allowed = {STATUS_VALID, STATUS_INVALID_JSON, STATUS_SCHEMA_MISMATCH}
    samples = ['{"a":"x"}', "{bad", '{"b":1}', "", "[]", "null", "123"]
    for raw in samples:
        assert v.validate(raw, SCH).status in allowed


def test_pure_function_same_input_same_output(v):
    """纯函数：同一输入连跑 5 次结果逐字段相同。"""
    raw = '说明\n```json\n{"a":"x"}\n```'
    outs = [v.validate(raw, SCH).to_dict() for _ in range(5)]
    assert all(o == outs[0] for o in outs)


def test_pure_function_does_not_mutate_schema_or_input(v):
    """不修改入参（schema 与 raw_text 都要原样）。"""
    sch = copy.deepcopy(SCH)
    raw = '{"a":"x"}'
    before_s = json.dumps(sch, sort_keys=True)
    before_r = raw
    v.validate(raw, sch)
    assert json.dumps(sch, sort_keys=True) == before_s
    assert raw == before_r


def test_default_string_cap_8000_boundary():
    """默认上限 8000：8000 通过、8001 不合格（两条只差 1 个字符）。"""
    sch = {"type": "object", "required": ["body"],
           "properties": {"body": {"type": "string"}}}
    v = StructuredOutputValidator()
    ok = v.validate(json.dumps({"body": "a" * 8000}), sch)
    bad = v.validate(json.dumps({"body": "a" * 8001}), sch)
    assert ok.status == "valid"
    assert bad.status == "schema_mismatch"
    assert [e.error_type for e in bad.errors] == ["string_too_long"]


def test_declared_maxlength_takes_precedence():
    """schema 声明了 maxLength 时按声明的判，不再套 8000。"""
    sch = {"type": "object", "required": ["note"],
           "properties": {"note": {"type": "string", "maxLength": 5}}}
    v = StructuredOutputValidator()
    r = v.validate('{"note":"abcdef"}', sch)
    assert r.status == "schema_mismatch"
    assert len(r.errors) == 1
    assert r.errors[0].error_type == "string_too_long"


def test_gateway_validates_when_schema_configured():
    """配了 schema_id 的路由：合法 -> 200 + x_gw.schema_valid=valid。"""
    gw = Gateway().register_schema("s1", SCH).set_route("/out", "s1")
    code, headers, body = gw.handle("/out", '{"a":"x"}')
    assert code == 200
    assert headers[HEADER_SCHEMA_VALID] == "valid"


def test_gateway_blocks_when_invalid():
    """校验不过不放行下游：422 + 头里带 schema_mismatch。"""
    gw = Gateway().register_schema("s1", SCH).set_route("/out", "s1")
    code, headers, body = gw.handle("/out", '{"b":1}')
    assert code == 422
    assert headers[HEADER_SCHEMA_VALID] == "schema_mismatch"
    assert body["errors"]


def test_gateway_passthrough_without_schema_id():
    """★ 反证：没配 schema_id 的路由不得加 x_gw.* 头。

    只测「配了会校验」是不够的——若实现无条件校验、无条件加头，
    那条测试也会通过，但「按配置生效」这条规则等于没测。
    """
    gw = Gateway().register_schema("s1", SCH).set_route("/free")
    code, headers, body = gw.handle("/free", "not json at all")
    assert code == 200
    assert HEADER_SCHEMA_VALID not in headers
    assert body["schema_id"] is None


def test_gateway_reports_unregistered_schema():
    """路由指向未注册的 schema_id：必须报错，不能静默放行。"""
    gw = Gateway().set_route("/out", "nope")
    code, headers, body = gw.handle("/out", '{"a":"x"}')
    assert code == 500
    assert body["error"] == "schema_not_registered"


def test_gateway_counts_calls():
    """calls 计数：证明网关真的把请求过了一遍，不是直接返回常量。"""
    gw = Gateway().register_schema("s1", SCH).set_route("/out", "s1")
    for _ in range(3):
        gw.handle("/out", '{"a":"x"}')
    assert gw.calls == 3


def test_pointer_helper_rfc6901():
    """engine.to_pointer 的 RFC 6901 语义。"""
    assert E.to_pointer([]) == ""
    assert E.to_pointer(["a"]) == "/a"
    assert E.to_pointer(["a/b"]) == "/a~1b"
    assert E.to_pointer(["c~d"]) == "/c~0d"
    # 转义顺序：先 ~ 后 / 会把 ~0 里的 ~ 再转一遍，必须验证没发生
    assert E.to_pointer(["x~1y"]) == "/x~01y"


def test_engine_switch_by_pref():
    """engine_pref 三值分别落到正确引擎；非法值报错。"""
    assert StructuredOutputValidator("lite")._engine_name() == "lite"
    assert "jsonschema" in StructuredOutputValidator("auto")._engine_name()
    with pytest.raises(ValueError):
        StructuredOutputValidator("bogus")
