# -*- coding: utf-8 -*-
"""AC4：fixture 不少于 20 条且全部单元测试通过（测试输出）。

原文关键串：fixture 不少于 20 条 / 全部单元测试通过。

这里的「全部通过」是逐条与**手写期望值**比对，不是「跑完没抛异常」。
另外三条结构性断言：
  · 工单点名的 5 类形态（合法 / 非法 JSON / 字段缺失 / 类型错误 / 多余字段）都在
  · 官方 jsonschema 与内置 lite 引擎对全部 31 条结论完全一致
  · errors 截断上限 20 条
"""
from __future__ import annotations

import pytest

from validator import StructuredOutputValidator

REQUIRED_CLASSES = {"valid", "invalid_json", "schema_mismatch"}
REQUIRED_SHAPES = {
    "valid": "合法 JSON",
    "invalid_json": "非法 JSON",
    "missing_required": "字段缺失",
    "type_mismatch": "类型错误",
    "unexpected_field": "多余字段",
}


def _run_all(v, fixtures, schemas):
    out = []
    for f in fixtures:
        r = v.validate(f["raw"], schemas[f["schema_key"]])
        out.append((f, r))
    return out


def test_fixture_count_at_least_20(fixtures):
    """AC4：不少于 20 条。实测 31 条，硬编码下限 20 是工单要求。"""
    assert len(fixtures) >= 20
    ids = [f["id"] for f in fixtures]
    assert len(ids) == len(set(ids)), "fixture id 必须唯一"


def test_all_five_shapes_present(fixtures, schemas):
    """工单点名的 5 类形态必须都有样例，不能只做顺境。"""
    present = set()
    for f in fixtures:
        e = f["expect"]
        if e["status"] == "valid":
            present.add("valid")
        elif e["status"] == "invalid_json":
            present.add("invalid_json")
        else:
            present.update(e["types"])
    missing = [v for k, v in REQUIRED_SHAPES.items() if k not in present]
    assert not missing, "缺少形态：%s" % missing


def test_every_fixture_matches_expected(v, fixtures, schemas):
    """逐条比对：状态 + pointer 序列 + 错误类型序列 + 错误条数。"""
    bad = []
    for f, r in _run_all(v, fixtures, schemas):
        e = f["expect"]
        if r.status != e["status"]:
            bad.append((f["id"], "status", r.status, e["status"]))
            continue
        if e["status"] != "schema_mismatch":
            continue
        ptrs = [x.pointer for x in r.errors]
        typs = [x.error_type for x in r.errors]
        if ptrs != e["pointers"]:
            bad.append((f["id"], "pointers", ptrs, e["pointers"]))
        if typs != e["types"]:
            bad.append((f["id"], "types", typs, e["types"]))
        if e["n_errors"] is not None and len(r.errors) != e["n_errors"]:
            bad.append((f["id"], "n_errors", len(r.errors), e["n_errors"]))
    assert not bad, bad


def test_lite_engine_agrees_with_official_on_every_fixture(fixtures, schemas):
    """双轨交叉验证：31 条 fixture 上两个引擎的 (status, pointers, types) 必须相同。

    为什么必须有这条：主路径用官方 jsonschema，退路用内置 lite。若两者
    语义不同，买家机器上有没有装库会得出不同结论——那是最糟的一类缺陷，
    因为本机永远发现不了。
    """
    auto = StructuredOutputValidator("auto")
    lite = StructuredOutputValidator("lite")
    diffs = []
    for f in fixtures:
        sch = schemas[f["schema_key"]]
        a = auto.validate(f["raw"], sch)
        b = lite.validate(f["raw"], sch)
        ka = (a.status, [x.pointer for x in a.errors], [x.error_type for x in a.errors])
        kb = (b.status, [x.pointer for x in b.errors], [x.error_type for x in b.errors])
        if ka != kb:
            diffs.append((f["id"], ka, kb))
    assert not diffs, diffs


def test_lite_engine_alone_also_matches_expected(vl, fixtures, schemas):
    """退路引擎单独跑也要全对——不只是「与 auto 一致」。"""
    bad = []
    for f, r in _run_all(vl, fixtures, schemas):
        e = f["expect"]
        if r.status != e["status"]:
            bad.append((f["id"], r.status, e["status"]))
    assert not bad, bad


def test_error_cap_is_20(v):
    """errors 最多 20 条（工单原文），但 errors_total 要报真实总数。"""
    fields = ["f%02d" % i for i in range(25)]
    sch = {"type": "object", "required": fields,
           "properties": {k: {"type": "string"} for k in fields}}
    r = v.validate("{}", sch)
    assert r.status == "schema_mismatch"
    assert len(r.errors) == 20
    assert r.errors_total == 25


def test_fixture_generator_is_idempotent():
    """夹具生成器与磁盘一致（--check 通过）。

    这条防的是「磁盘上的 fixtures.json 被手改过、生成器没同步」——
    那样 --check 会失败，说明交付件内部自相矛盾。
    """
    import subprocess
    import sys
    import os
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    r = subprocess.run([sys.executable, os.path.join(here, "tools", "gen_fixtures.py"),
                        "--check"], capture_output=True, text=True, encoding="utf-8",
                       creationflags=(0x08000000 if os.name == "nt" else 0))
    assert r.returncode == 0, r.stdout + r.stderr
