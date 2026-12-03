# -*- coding: utf-8 -*-
"""AC3：截断的 JSON 判定为 invalid_json（单元测试）。

原文关键串：截断 / invalid_json。

四种截断形态各一条：缺右花括号、字符串未闭合、停在逗号、停在冒号。
再配一条反证：**结构完整但内容非法**（尾逗号）也必须是 invalid_json，
但它不是截断——用 truncated=False 区分。这条专抓「把所有 invalid_json
都标成 truncated」的偷懒写法。
"""
from __future__ import annotations

from validator import STATUS_INVALID_JSON

SCHEMA = {"type": "object", "required": ["a"], "properties": {"a": {"type": "string"}}}


def _inv(v, raw):
    r = v.validate(raw, SCHEMA)
    assert r.status == STATUS_INVALID_JSON, (raw, r.status)
    assert r.errors == []
    assert r.value is None
    return r


def test_missing_closing_brace(v):
    """截断：缺右花括号。"""
    r = _inv(v, '{"a":"示例"')
    assert r.truncated is True


def test_unclosed_string(v):
    """截断：字符串未闭合。"""
    r = _inv(v, '{"a":"示例')
    assert r.truncated is True


def test_stops_at_comma(v):
    """截断：末尾停在逗号。"""
    r = _inv(v, '{"a":"示例",')
    assert r.truncated is True


def test_stops_at_colon(v):
    """截断：末尾停在冒号。"""
    r = _inv(v, '{"a":')
    assert r.truncated is True


def test_no_json_at_all(v):
    """完全没有 JSON：也算 invalid_json（提取不出对象）。"""
    r = _inv(v, "抱歉，这次没有输出结构化结果。")
    assert r.truncated is False


def test_empty_string(v):
    r = _inv(v, "")
    assert r.truncated is False


def test_trailing_comma_is_invalid_but_not_truncated(v):
    """反证：尾逗号是「结构完整但非法」，不是截断。

    ★ 这条是为了防止实现把「解析失败」一律标成 truncated——
      那样 truncated 字段就失去信息量，只剩 status 有用。
    """
    r = _inv(v, '{"a":"示例",}')
    assert r.truncated is False


def test_single_quotes_invalid(v):
    """单引号不是 JSON。"""
    r = _inv(v, "{'a':'示例'}")
    assert r.truncated is False


def test_unbalanced_bracket_array(v):
    """数组未闭合。"""
    r = _inv(v, '["示例","第二个"')
    assert r.truncated is True


def test_truncated_fixtures_from_disk(v, fixtures, schemas):
    """夹具里 I01~I03 三条截断样例必须都判 invalid_json 且 truncated=True。"""
    for fid in ("I01", "I02", "I03"):
        f = next(x for x in fixtures if x["id"] == fid)
        r = v.validate(f["raw"], schemas[f["schema_key"]])
        assert r.status == f["expect"]["status"] == "invalid_json", fid
        assert r.truncated is True, fid
