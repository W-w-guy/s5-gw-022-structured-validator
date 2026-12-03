# -*- coding: utf-8 -*-
"""AC1：带代码围栏和前后说明文字的合法 JSON 被判定为 valid（单元测试）。

原文关键串：代码围栏 / 前后说明文字 / valid。
三条断言各自对一种包装：只有围栏、只有说明文字、两者都有。
只测「两者都有」是不够的——围栏剥离与说明文字剥离是两段独立逻辑，
合并成一个用例时，其中一段坏掉另一段仍能兜住，测试不会红。
"""
from __future__ import annotations

import pytest

SCHEMA = {
    "type": "object",
    "required": ["sku", "title"],
    "properties": {"sku": {"type": "string"}, "title": {"type": "string"}},
}

PAYLOAD = '{"sku":"SAMPLE-900","title":"示例商品"}'


def test_plain_json_is_valid(v):
    """无任何包装的纯 JSON。"""
    assert v.validate(PAYLOAD, SCHEMA).status == "valid"


def test_code_fence_only(v):
    """带 ```json 代码围栏 -> valid。"""
    raw = "```json\n" + PAYLOAD + "\n```"
    r = v.validate(raw, SCHEMA)
    assert r.status == "valid"
    assert "fence_stripped" in r.extract_note


def test_prose_around_only(v):
    """没有围栏，但 JSON 前后都有说明文字 -> valid。"""
    raw = "好的，结果如下：" + PAYLOAD + " 以上，请查收。"
    r = v.validate(raw, SCHEMA)
    assert r.status == "valid"
    assert "prose_stripped" in r.extract_note


def test_fence_and_prose_together(v):
    """AC1 原文场景：代码围栏 + 前后说明文字同时存在 -> valid。"""
    raw = ("好的，下面是结构化结果：\n"
           "```json\n" + PAYLOAD + "\n```\n"
           "如需调整请告诉我。")
    r = v.validate(raw, SCHEMA)
    assert r.status == "valid"
    assert "fence_stripped" in r.extract_note and "prose_stripped" in r.extract_note


def test_fence_without_language_tag(v):
    """``` 后没有 json 标签也要能剥。"""
    raw = "```\n" + PAYLOAD + "\n```"
    assert v.validate(raw, SCHEMA).status == "valid"


def test_braces_inside_string_do_not_break_scan(v):
    """字符串值里含花括号，不能被当成结构边界（否则提取会截错）。"""
    raw = '说明：{"sku":"SAMPLE-901","title":"示例{括号}商品"} 完。'
    r = v.validate(raw, SCHEMA)
    assert r.status == "valid"
    assert r.value["title"] == "示例{括号}商品"


def test_escaped_quote_inside_string(v):
    """转义引号不能提前结束字符串。"""
    raw = '{"sku":"SAMPLE-902","title":"示例\\"引号\\"商品"}'
    r = v.validate(raw, SCHEMA)
    assert r.status == "valid"
    assert '引号' in r.value["title"]


def test_first_top_level_object_only(v):
    """前后各有一个对象时只取第一个（工单：只取第一个完整的顶层对象）。"""
    raw = '{"sku":"SAMPLE-903","title":"第一"} 然后又给了 {"sku":"X","title":"第二"}'
    r = v.validate(raw, SCHEMA)
    assert r.status == "valid"
    assert r.value["title"] == "第一"


def test_fenced_valid_fixture_from_disk(v, fixtures, schemas):
    """从磁盘夹具里取 AC1 的正式样例（V04），确保夹具与实现都没漂移。"""
    f = next(x for x in fixtures if x["id"] == "V04")
    r = v.validate(f["raw"], schemas[f["schema_key"]])
    assert r.status == f["expect"]["status"] == "valid"
