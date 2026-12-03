# -*- coding: utf-8 -*-
"""零依赖 JSON Schema 校验器（draft 2020-12 的实用子集）。

为什么要有它：本机/买家机上 jsonschema 库的版本不可控（实测 4.26.0 与
4.10.3 都出现过）。主路径用官方库，但没有官方库时必须有退路，否则
「装不上依赖就整包跑不起来」。两条路径的结论必须一致——这一点由
tests/test_contract.py 交叉验证（同一批 fixture 两种引擎逐字段比对）。

支持的关键字：
    type / required / properties / additionalProperties / items / prefixItems
    enum / const / pattern / minLength / maxLength / minimum / maximum
    minItems / maxItems / anyOf / allOf / oneOf / $ref(本地 #/$defs/...)

不支持的关键字会被**显式忽略并记录**在 IGNORED_KEYWORDS 里，不静默通过——
静默通过会让「schema 里写了约束但没生效」看不出来。
"""
from __future__ import annotations

import json
import re

IGNORED_KEYWORDS = {"$schema", "$id", "$comment", "title", "description",
                    "examples", "default", "format", "uniqueItems",
                    "propertyNames", "dependentRequired", "if", "then",
                    "else", "not", "contains", "patternProperties"}

KNOWN_KEYWORDS = {"type", "required", "properties", "additionalProperties",
                  "items", "prefixItems", "enum", "const", "pattern",
                  "minLength", "maxLength", "minimum", "maximum",
                  "minItems", "maxItems", "anyOf", "allOf", "oneOf",
                  "$ref", "$defs", "minProperties", "maxProperties"}

TYPE_MAP = {
    "object": dict, "array": list, "string": str,
    "number": (int, float), "integer": int, "boolean": bool, "null": type(None),
}


def _type_ok(value, tname):
    if tname == "integer":
        # JSON Schema：1.0 也是 integer；bool 不是 integer
        if isinstance(value, bool):
            return False
        if isinstance(value, float):
            return value.is_integer()
        return isinstance(value, int)
    if tname == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if tname == "boolean":
        return isinstance(value, bool)
    py = TYPE_MAP.get(tname)
    if py is None:
        return True
    if tname == "object":
        return isinstance(value, dict)
    if tname == "array":
        return isinstance(value, list)
    return isinstance(value, py)


class LiteValidator:
    """最小可用校验器。errors 结构与官方 jsonschema 对齐（供 validator.py 合并）。"""

    def __init__(self, schema):
        self.schema = schema or {}
        self.defs = self.schema.get("$defs") or {}
        self.ignored = set()
        self._collect_ignored(self.schema)

    def _collect_ignored(self, node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in IGNORED_KEYWORDS:
                    self.ignored.add(k)
                self._collect_ignored(v)
        elif isinstance(node, list):
            for v in node:
                self._collect_ignored(v)

    def validate(self, instance):
        errs = []
        self._walk(instance, self.schema, [], errs)
        return errs

    # ---------- 内部 ----------
    def _resolve(self, ref):
        if not isinstance(ref, str) or not ref.startswith("#/"):
            return None
        node = self.schema
        for tok in ref[2:].split("/"):
            tok = tok.replace("~1", "/").replace("~0", "~")
            if not isinstance(node, dict) or tok not in node:
                return None
            node = node[tok]
        return node

    def _walk(self, inst, sch, path, errs):
        if not isinstance(sch, dict):
            return
        if "$ref" in sch:
            target = self._resolve(sch["$ref"])
            if target is not None:
                self._walk(inst, target, path, errs)
            return

        for comb in ("allOf",):
            for sub in sch.get(comb) or []:
                self._walk(inst, sub, path, errs)
        for comb in ("anyOf", "oneOf"):
            subs = sch.get(comb)
            if not subs:
                continue
            ok = 0
            for sub in subs:
                probe = []
                self._walk(inst, sub, path, probe)
                if not probe:
                    ok += 1
            if ok == 0:
                errs.append(_err(path, "anyOf", "%s 分支均未通过" % comb))
            if comb == "oneOf" and ok > 1:
                errs.append(_err(path, "oneOf", "多个分支同时通过（应为恰好一个）"))

        tname = sch.get("type")
        if isinstance(tname, str):
            if not _type_ok(inst, tname):
                errs.append(_err(path, "type", "期望 %s" % tname))
                return
            if tname == "object" and not inst:
                pass
        elif isinstance(tname, list):
            if not any(_type_ok(inst, t) for t in tname):
                errs.append(_err(path, "type", "期望其一 %s" % tname))
                return

        if "const" in sch and inst != sch["const"]:
            errs.append(_err(path, "const", "不等于常量"))
        if "enum" in sch and inst not in sch["enum"]:
            errs.append(_err(path, "enum", "不在枚举内"))

        if isinstance(inst, str):
            self._check_str(inst, sch, path, errs)
        if isinstance(inst, bool):
            return
        if isinstance(inst, (int, float)):
            if "minimum" in sch and inst < sch["minimum"]:
                errs.append(_err(path, "minimum", "下限 %s" % sch["minimum"]))
            if "maximum" in sch and inst > sch["maximum"]:
                errs.append(_err(path, "maximum", "上限 %s" % sch["maximum"]))
        if isinstance(inst, dict):
            self._check_obj(inst, sch, path, errs)
        if isinstance(inst, list):
            self._check_arr(inst, sch, path, errs)

    def _check_str(self, inst, sch, path, errs):
        if "minLength" in sch and len(inst) < sch["minLength"]:
            errs.append(_err(path, "minLength", "长度 %d" % len(inst)))
        if "maxLength" in sch and len(inst) > sch["maxLength"]:
            errs.append(_err(path, "maxLength", "长度 %d" % len(inst)))
        if "pattern" in sch:
            try:
                if not re.search(sch["pattern"], inst):
                    errs.append(_err(path, "pattern", "不匹配 %s" % sch["pattern"]))
            except re.error:
                errs.append(_err(path, "pattern", "正则本身非法"))

    def _check_obj(self, inst, sch, path, errs):
        req = sch.get("required") or []
        for name in req:
            if name not in inst:
                errs.append(_err(path, "required", "缺少 %s" % name, missing=name))
        props = sch.get("properties") or {}
        for k, v in inst.items():
            if k in props:
                self._walk(v, props[k], path + [k], errs)
                continue
            ap = sch.get("additionalProperties", True)
            if ap is False:
                errs.append(_err(path + [k], "additionalProperties", "多余字段 %s" % k))
            elif isinstance(ap, dict):
                self._walk(v, ap, path + [k], errs)

    def _check_arr(self, inst, sch, path, errs):
        if "minItems" in sch and len(inst) < sch["minItems"]:
            errs.append(_err(path, "minItems", "元素数 %d" % len(inst)))
        if "maxItems" in sch and len(inst) > sch["maxItems"]:
            errs.append(_err(path, "maxItems", "元素数 %d" % len(inst)))
        prefix = sch.get("prefixItems")
        items = sch.get("items")
        for i, v in enumerate(inst):
            if prefix and i < len(prefix):
                self._walk(v, prefix[i], path + [i], errs)
            elif isinstance(items, dict):
                self._walk(v, items, path + [i], errs)


def _err(path, tag, msg, missing=None):
    return {"path": list(path), "validator": tag, "message": msg, "missing": missing}
