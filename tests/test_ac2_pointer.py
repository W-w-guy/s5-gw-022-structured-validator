# -*- coding: utf-8 -*-
"""AC2：缺少必填字段时 errors 中的 JSON Pointer 指向缺失字段的父路径（单元测试）。

原文关键串：缺少必填字段 / JSON Pointer / 父路径。
「父路径」是这条的核心，也是最容易写错的一层：缺失字段是 id 时，
父路径是 /items/0（id 所在的 object），不是 /items/0/id，也不是 /items。

四个位置各一条：顶层、嵌套一层、嵌套两层、数组元素内。
顶层缺失的父路径按 RFC 6901 是空串 ""，这一点单独立一条断言——
很容易被写成 "/"（后者表示「键名为空字符串的字段」，语义完全不同）。
"""
from __future__ import annotations

SCHEMA = {
    "type": "object",
    "required": ["order"],
    "properties": {
        "order": {
            "type": "object",
            "required": ["lines"],
            "properties": {
                "lines": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["line_no", "sku"],
                        "properties": {"line_no": {"type": "integer"},
                                       "sku": {"type": "string"}},
                    },
                }
            },
        }
    },
}

TOP = {"type": "object", "required": ["sku", "title"],
       "properties": {"sku": {"type": "string"}, "title": {"type": "string"}}}


def _one(r):
    assert r.status == "schema_mismatch"
    assert len(r.errors) == 1, [e.to_dict() for e in r.errors]
    return r.errors[0]


def test_top_level_missing_points_to_empty_root(v):
    """顶层缺字段：父路径是根，RFC 6901 写作空串（不是 "/"）。"""
    e = _one(v.validate('{"sku":"SAMPLE-950"}', TOP))
    assert e.pointer == ""
    assert e.error_type == "missing_required"
    assert e.missing_field == "title"


def test_one_level_missing(v):
    """缺 order.lines：父路径 /order。"""
    e = _one(v.validate('{"order":{}}', SCHEMA))
    assert e.pointer == "/order"
    assert e.missing_field == "lines"


def test_two_level_missing_in_array_item(v):
    """缺 order.lines[0].sku：父路径 /order/lines/0。"""
    e = _one(v.validate('{"order":{"lines":[{"line_no":1}]}}', SCHEMA))
    assert e.pointer == "/order/lines/0"
    assert e.missing_field == "sku"


def test_second_array_item_missing(v):
    """第 2 个元素缺字段：父路径 /order/lines/1（下标必须准）。"""
    e = _one(v.validate(
        '{"order":{"lines":[{"line_no":1,"sku":"SAMPLE-951"},{"line_no":2}]}}', SCHEMA))
    assert e.pointer == "/order/lines/1"
    assert e.missing_field == "sku"


def test_pointer_is_not_the_field_itself(v):
    """反证：pointer 不能是 /order/lines/0/sku（那是「字段本身」不是父路径）。"""
    e = _one(v.validate('{"order":{"lines":[{"line_no":1}]}}', SCHEMA))
    assert e.pointer != "/order/lines/0/sku"
    assert not e.pointer.endswith("/sku")


def test_pointer_escapes_tilde_and_slash(v):
    """RFC 6901 转义：字段名含 / 与 ~ 时写成 ~1 与 ~0。

    这条防的是「字符串直接拼接」写法：把 "/" + "a/b" 拼出来会得到
    "/a/b"，读起来像两层，实际是一层。正确写法是 "/a~1b"。
    """
    s = {"type": "object",
         "properties": {
             "a/b": {"type": "object", "required": ["x"],
                     "properties": {"x": {"type": "string"}}},
             "c~d": {"type": "object", "required": ["y"],
                     "properties": {"y": {"type": "string"}}},
         }}
    r = v.validate('{"a/b":{},"c~d":{}}', s)
    assert r.status == "schema_mismatch"
    got = sorted(e.pointer for e in r.errors)
    assert got == ["/a~1b", "/c~0d"], got


def test_missing_field_name_is_reported(v):
    """errors 里要能直接读出缺了哪个字段，而不是只给一个路径让人自己猜。"""
    e = _one(v.validate('{"order":{}}', SCHEMA))
    assert e.missing_field == "lines"
    assert "lines" in e.message


def test_two_missing_at_same_parent(v):
    """同一父对象下缺两个字段：两条错误，pointer 都是父路径。"""
    r = v.validate("{}", TOP)
    assert r.status == "schema_mismatch"
    assert len(r.errors) == 2
    assert {e.pointer for e in r.errors} == {""}
    assert {e.missing_field for e in r.errors} == {"sku", "title"}


def test_pointer_ac2_fixtures_from_disk(v, fixtures, schemas):
    """夹具 S01/S02/S03 的期望 pointer 与实现一致（防夹具漂移）。"""
    expect = {"S01": "", "S02": "/order/lines/0", "S03": "/order"}
    for fid, ptr in expect.items():
        f = next(x for x in fixtures if x["id"] == fid)
        r = v.validate(f["raw"], schemas[f["schema_key"]])
        assert [e.pointer for e in r.errors] == [ptr], (fid, [e.pointer for e in r.errors])
