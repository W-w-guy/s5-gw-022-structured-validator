# -*- coding: utf-8 -*-
"""StructuredOutputValidator：结构化输出校验器（纯函数，不调用模型）。

契约（工单原文）：
    StructuredOutputValidator.validate(raw_text, schema) -> ValidationResult
    status 为 valid / invalid_json / schema_mismatch
    errors 每项含 JSON Pointer 路径、错误类型、简短说明，最多返回 20 条

流水线：
    1) 提取：去 ```json 围栏 -> 去前后说明文字 -> 只取第一个完整顶层对象
    2) json.loads
    3) 按 draft 2020-12 校验（官方 jsonschema 优先；缺库则退回内置 lite 引擎）
    4) 附加检查：字符串值超过 schema 未声明的默认上限 8000 字符视为不合格

为什么双轨：买家机器上 jsonschema 版本不可控（4.10.3 / 4.26.0 都出现过），
没有官方库时整包不该崩。两条路径结论一致由 tests/test_contract.py 交叉验证。
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import engine as E
import lite_schema as L

try:                                   # 官方库可选
    import jsonschema as _JS
    from jsonschema import Draft202012Validator as _D2020
    try:
        from importlib.metadata import version as _v
        _JS_VER = _v("jsonschema")
    except Exception:
        _JS_VER = "unknown"
except Exception:                      # pragma: no cover - 只在缺库时走
    _JS = None
    _D2020 = None
    _JS_VER = None

STATUS_VALID = "valid"
STATUS_INVALID_JSON = "invalid_json"
STATUS_SCHEMA_MISMATCH = "schema_mismatch"


@dataclass
class ValidationError:
    """一条校验错误。pointer 是 RFC 6901 的 JSON Pointer（根为空串）。"""
    pointer: str
    error_type: str
    message: str
    missing_field: str = None

    def to_dict(self):
        d = {"pointer": self.pointer, "error_type": self.error_type,
             "message": self.message}
        if self.missing_field is not None:
            d["missing_field"] = self.missing_field
        return d


@dataclass
class ValidationResult:
    """校验结果。status 三态；errors 已按 pointer 排序并截到 MAX_ERRORS。"""
    status: str
    errors: list = field(default_factory=list)
    value: object = None
    extract_note: str = "raw"
    engine: str = ""
    truncated: bool = False
    parsed_ok: bool = False
    errors_total: int = 0

    @property
    def valid(self):
        return self.status == STATUS_VALID

    def to_dict(self):
        return {"status": self.status,
                "errors": [e.to_dict() if hasattr(e, "to_dict") else e for e in self.errors],
                "extract_note": self.extract_note,
                "engine": self.engine,
                "truncated": self.truncated,
                "errors_total": self.errors_total}


def _official_errors(instance, schema):
    """官方 jsonschema 的原始错误 -> 统一结构。

    ★ AC2 的关键：required 错误的 absolute_path 指向「拥有该 required 的
      那个 object」，也就是缺失字段的**父路径**。这里再显式走
      parent_pointer 兜一层，避免某些版本把字段名塞进 path。
    """
    out = []
    v = _D2020(schema)
    for err in v.iter_errors(instance):
        parts = list(err.absolute_path)
        tag = err.validator
        missing = None
        if tag == "required":
            msg = str(err.message)
            # "‘name’ is a required property" —— 取出缺失字段名
            for tok in ("'", '"', "‘", "’", "“", "”"):
                msg = msg.replace(tok, "")
            if "is a required property" in msg:
                missing = msg.split(" is a required property")[0].strip()
            if E.POINTER_TO_PARENT_ON_REQUIRED:
                # required 错误的 path 已指向「拥有该 required 的 object」，
                # 也就是缺失字段的父路径。不能再减一层（那会指到祖父）。
                ptr = E.to_pointer(parts)
            else:
                ptr = E.to_pointer(parts + ([missing] if missing else []))
        elif tag == "additionalProperties":
            # ★ 实测差异：官方 jsonschema 的 absolute_path 指向**父对象**，
            # 多余字段名只在 message 里（"('extra' was unexpected)"）；
            # 内置 lite 引擎给的是父路径 + 字段名。两轨必须统一成
            # 「指向多余字段本身」，否则同一份 fixture 两个引擎结论不同。
            m = re.search(r"'([^']+)'", str(err.message))
            if m:
                parts = parts + [m.group(1)]
            ptr = E.to_pointer(parts)
        else:
            ptr = E.to_pointer(parts)
        out.append({"path_parts": parts, "pointer": ptr,
                    "validator": tag, "message": str(err.message),
                    "missing": missing})
    return out


def _lite_errors(instance, schema):
    lv = L.LiteValidator(schema)
    raw = lv.validate(instance)
    out = []
    for r in raw:
        parts = r["path"]
        tag = r["validator"]
        missing = r.get("missing")
        if tag == "required" and E.POINTER_TO_PARENT_ON_REQUIRED:
            ptr = E.to_pointer(parts)
        else:
            ptr = E.to_pointer(parts + ([missing] if missing else []))
        out.append({"path_parts": parts, "pointer": ptr, "validator": tag,
                    "message": r["message"], "missing": missing})
    return out


def _walk_strings(instance, schema, path, acc):
    """收集所有字符串值及其在 schema 中对应的 maxLength 声明。

    用于「schema 未声明上限时默认 8000」这条附加检查。
    """
    if isinstance(schema, dict):
        if "$ref" in schema:
            return
        if isinstance(instance, str):
            acc.append((path, instance, schema.get("maxLength")))
            return
        if isinstance(instance, dict):
            props = schema.get("properties") or {}
            for k, v in instance.items():
                sub = props.get(k)
                _walk_strings(v, sub if isinstance(sub, dict) else {}, path + [k], acc)
            return
        if isinstance(instance, list):
            items = schema.get("items")
            for i, v in enumerate(instance):
                _walk_strings(v, items if isinstance(items, dict) else {}, path + [i], acc)
            return
    if isinstance(instance, str):
        acc.append((path, instance, None))


class StructuredOutputValidator:
    """无状态校验器。可反复调用，validate 不修改内部状态。"""

    engine_pref = "auto"        # auto / official / lite

    def __init__(self, engine_pref="auto"):
        if engine_pref not in ("auto", "official", "lite"):
            raise ValueError("engine_pref 只能是 auto/official/lite")
        self.engine_pref = engine_pref

    def validate(self, raw_text, schema):
        schema = schema or {}
        cand, note = E.extract_json_text(raw_text)
        if cand is None:
            return ValidationResult(STATUS_INVALID_JSON, [], None, note,
                                    self._engine_name(), False, False, 0)
        try:
            value = json.loads(cand)
        except Exception as ex:
            trunc = E.looks_truncated(cand)
            msg = str(ex)
            if trunc and E.TRUNCATION_IS_INVALID_JSON:
                msg = "输入被截断：" + msg
            return ValidationResult(STATUS_INVALID_JSON, [], None, note,
                                    self._engine_name(), trunc, False, 0)

        raws = self._raw_errors(value, schema)
        errs = []
        for r in raws:
            et = E.error_type_of(r["validator"])
            er = ValidationError(pointer=r["pointer"], error_type=et,
                                 message=E.brief_message(et, r["pointer"], r["message"]),
                                 missing_field=r.get("missing"))
            errs.append(er)
        # 附加检查：默认字符串上限
        acc = []
        _walk_strings(value, schema, [], acc)
        for path, s, declared in acc:
            if declared is None and len(s) > E.DEFAULT_STRING_MAX:
                et = "string_too_long"
                ptr = E.to_pointer(path)
                errs.append(ValidationError(
                    pointer=ptr, error_type=et,
                    message=E.brief_message(et, ptr,
                                            "长度 %d > 默认上限 %d" % (len(s), E.DEFAULT_STRING_MAX))))

        errs.sort(key=lambda e: (e.pointer.count("/"), e.pointer, e.error_type))
        total = len(errs)
        status = STATUS_VALID if not errs else STATUS_SCHEMA_MISMATCH
        return ValidationResult(status, errs[:E.MAX_ERRORS], value, note,
                                self._engine_name(), False, True, total)

    # ---------- 内部 ----------
    def _engine_name(self):
        if self.engine_pref == "lite":
            return "lite"
        if self.engine_pref == "official":
            return "jsonschema-%s" % _JS_VER
        return "jsonschema-%s" % _JS_VER if _D2020 is not None else "lite"

    def _raw_errors(self, value, schema):
        want = self.engine_pref
        if want in ("auto", "official") and _D2020 is not None:
            return _official_errors(value, schema)
        return _lite_errors(value, schema)


def have_official():
    return _D2020 is not None


def official_version():
    return _JS_VER
