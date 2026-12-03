# -*- coding: utf-8 -*-
"""规则中心：所有可被改坏的判定常量与纯逻辑都在这里。

为什么集中在一处：变异测试只改 pkg/engine.py，规则分散到别的文件后，
变异锚点常常「没命中」，于是看起来变异无效、实际那条防线从没被验证过。

契约（工单原文）：
    StructuredOutputValidator.validate(raw_text, schema) -> ValidationResult
    status 为 valid / invalid_json / schema_mismatch
    errors 每项含 JSON Pointer 路径、错误类型、简短说明，最多返回 20 条
"""
from __future__ import annotations

import json

# ============================ 可变异开关 ============================
# 是否剥离 ```json / ``` 代码围栏（AC1：围栏内的 JSON 必须判 valid）
STRIP_CODE_FENCE = True
# 是否剥离 JSON 前后的说明文字（AC1）
STRIP_PROSE_AROUND = True
# 只取第一个完整的顶层对象/数组（工单原文「只取第一个完整的顶层对象」）
FIRST_TOP_LEVEL_ONLY = True
# JSON Pointer 对「缺少必填字段」是否指向父路径（AC2 的核心语义）
# True  -> "/items/0"（缺失字段 id 所在的 object）
# False -> "/items/0/id"（指向缺失字段本身）
# 注意：required 错误自带的 path 已经指向父 object，所以 True 时直接用，
# 不能再减一层（减了会指到祖父，AC2 会判错）。
POINTER_TO_PARENT_ON_REQUIRED = True
# 截断的 JSON 是否归为 invalid_json（AC3）
TRUNCATION_IS_INVALID_JSON = True
# 字符串默认上限（schema 未声明 maxLength 时生效）
DEFAULT_STRING_MAX = 8000
# errors 最多返回条数
MAX_ERRORS = 20
# JSON Pointer 转义的替换字符（RFC 6901）
POINTER_ESCAPE = (("~", "~0"), ("/", "~1"))

FENCE_OPEN = "```"
FENCE_TAGS = ("```json", "```JSON", "```json5", "```")


def strip_fence(text):
    """去掉 ```json ... ``` 围栏，返回 (围栏内原文, 围栏外是否还有文字)。

    第二个返回值用来区分「只有围栏」与「围栏 + 前后说明文字」——
    AC1 原文两者都要覆盖，如果 note 不区分，测试就分不清哪一段逻辑在生效。
    找不到围栏就原样返回，且 outside=False。
    """
    if not STRIP_CODE_FENCE:
        return text, False
    i = text.find(FENCE_OPEN)
    if i < 0:
        return text, False
    # 行首判断：围栏通常独占一行，但 ```json{...}``` 也可能连写
    rest = text[i + 3:]
    # 吃掉语言标签（json / JSON / json5）
    j = 0
    while j < len(rest) and rest[j].isalpha():
        j += 1
    body = rest[j:]
    k = body.find(FENCE_OPEN)
    if k >= 0:
        inner = body[:k]
        tail = body[k + 3:]
        outside = bool(text[:i].strip()) or bool(tail.strip())
        return inner, outside
    return body, bool(text[:i].strip())


def _scan_balanced(text):
    """从 text 里找出第一个完整的顶层对象或数组，返回其子串；找不到返回 None。

    要点：
      · 字符串内的括号不计入配对
      · 处理反斜杠转义（\\" 不能结束字符串）
      · 遇到「已经闭合」就停，后面的说明文字一律丢弃
    """
    n = len(text)
    start = -1
    for i, ch in enumerate(text):
        if ch in "{[":
            start = i
            break
    if start < 0:
        return None
    open_ch = text[start]
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    in_str = False
    esc = False
    for i in range(start, n):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None


def extract_json_text(text):
    """提取阶段：围栏 -> 前后说明文字 -> 第一个完整顶层对象。

    返回 (candidate, note)。candidate 为 None 表示「提取不出任何对象」。
    note 记录做了哪些处理，便于报告可读（不是判定依据）。
    """
    if text is None:
        return None, "empty"
    notes = []
    body = text
    if STRIP_CODE_FENCE and FENCE_OPEN in body:
        body, outside = strip_fence(body)
        notes.append("fence_stripped")
        if outside and STRIP_PROSE_AROUND:
            notes.append("prose_stripped")
    if STRIP_PROSE_AROUND and "prose_stripped" not in notes:
        cand = _scan_balanced(body)
        if cand is not None and cand != body.strip():
            notes.append("prose_stripped")
        body = cand if cand is not None else body
    if FIRST_TOP_LEVEL_ONLY:
        cand = _scan_balanced(body)
        if cand is not None:
            body = cand
    return body, "+".join(notes) if notes else "raw"


def looks_truncated(text):
    """粗略判断是否被截断：括号/引号未闭合、或末尾是逗号冒号。

    只用于给 reason 分类，真正判定交 json.loads。这样「截断」不会因为
    这条启发式写错而漏判——漏判只是 reason 文案不好，status 仍由解析结果定。
    """
    if not text:
        return False
    depth = 0
    in_str = False
    esc = False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
    if in_str or depth > 0:
        return True
    return text.rstrip().endswith((",", ":", "(", "["))


def escape_pointer_token(token):
    """RFC 6901：~ -> ~0，/ -> ~1。顺序不能反（先 / 再 ~ 会把 ~0 里的 ~ 再转）。"""
    out = str(token)
    for old, new in POINTER_ESCAPE:
        out = out.replace(old, new)
    return out


def to_pointer(path_parts):
    """/a/b ->  '/a/b'；根 -> ''（空串，RFC 6901 规定根为空）。"""
    if not path_parts:
        return ""
    return "/" + "/".join(escape_pointer_token(p) for p in path_parts)


def parent_pointer(path_parts):
    """父路径（path_parts[:-1]）。

    注意：required 错误自带 path 已指向父 object，不要用这个函数处理 required，
    否则会多减一层。它用于「需要从字段路径回退到其所在 object」的其他场合。
    """
    return to_pointer(path_parts[:-1]) if path_parts else ""


ERROR_TYPE_MAP = {
    "required": "missing_required",
    "type": "type_mismatch",
    "additionalProperties": "unexpected_field",
    "maxLength": "string_too_long",
    "minLength": "string_too_short",
    "enum": "not_in_enum",
    "pattern": "pattern_mismatch",
    "minimum": "below_minimum",
    "maximum": "above_maximum",
    "format": "format_mismatch",
}


def error_type_of(validator_tag):
    """把 jsonschema 的 validator 关键字映射成稳定的错误类型名。

    映射表之外的给 unknown_<tag>，而不是丢成空串——否则「多余字段」这类
    新错误永远显示成空类型，看起来像没抓到。
    """
    return ERROR_TYPE_MAP.get(validator_tag, "unknown_" + str(validator_tag))


def brief_message(err_type, pointer, extra=""):
    """简短说明：一条人类可读、可 grep 的句子。"""
    base = {
        "missing_required": "必填字段缺失",
        "type_mismatch": "类型不符",
        "unexpected_field": "schema 未声明的多余字段",
        "string_too_long": "字符串超过允许长度",
        "string_too_short": "字符串短于允许长度",
        "not_in_enum": "取值不在枚举内",
        "pattern_mismatch": "不符合正则约束",
        "below_minimum": "小于最小值",
        "above_maximum": "大于最大值",
        "format_mismatch": "不符合 format 约束",
    }.get(err_type, "校验未通过")
    return "%s（path=%s）%s" % (base, pointer or "/", extra)
