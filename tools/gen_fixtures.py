# -*- coding: utf-8 -*-
"""夹具生成器：24 条虚构输出样例，覆盖 5 类形态。

为什么用生成器：期望值是**手写字面量**（不是跑被测实现写回来的），
所以它能独立验证实现。`--check` 只比对「磁盘上的 fixtures.json 与这里的
字面量是否逐字一致」，不做任何计算——否则就变成自证自话。

复核：
    python tools/gen_fixtures.py           # 重新生成（幂等）
    python tools/gen_fixtures.py --check   # 只校验磁盘与字面量一致

样本全部虚构：SKU 用 SAMPLE-xxx，标题用「示例商品」，不含任何真实个人信息。
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "data", "fixtures.json")

SCHEMAS = {
    "product": {
        "type": "object",
        "required": ["sku", "title", "price"],
        "properties": {
            "sku": {"type": "string", "pattern": "^SAMPLE-[0-9]{3}$"},
            "title": {"type": "string", "minLength": 1, "maxLength": 80},
            "price": {"type": "integer", "minimum": 0, "maximum": 10 ** 7},
            "currency": {"type": "string", "enum": ["CNY", "USD"]},
        },
        "additionalProperties": False,
    },
    "nested": {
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
                            "properties": {
                                "line_no": {"type": "integer"},
                                "sku": {"type": "string"},
                                "qty": {"type": "integer", "minimum": 1},
                            },
                        },
                    }
                },
            }
        },
    },
    "array_top": {"type": "array", "items": {"type": "string", "minLength": 1}},
    "declared_max": {
        "type": "object",
        "required": ["note"],
        "properties": {"note": {"type": "string", "maxLength": 10}},
    },
    # body 刻意**不声明** maxLength —— 用来测「schema 未声明时默认上限 8000」
    "free_text": {
        "type": "object",
        "required": ["body"],
        "properties": {"body": {"type": "string"}},
    },
}

# 默认上限的正反两侧：8000 恰好通过、8001 超出。用 ASCII 避免包里堆大段中文。
LONG_AT_LIMIT = "a" * 8000
LONG_OVER_LIMIT = "a" * 8001


def F(fid, klass, skey, desc, raw, status, pointers=(), types=(), n_errors=None):
    return {"id": fid, "class": klass, "schema_key": skey, "desc": desc, "raw": raw,
            "expect": {"status": status, "pointers": list(pointers),
                       "types": list(types), "n_errors": n_errors}}


FIXTURES = [
    # ---------- 合法（AC1：围栏与前后说明文字都要能剥掉） ----------
    F("V01", "valid", "product", "纯 JSON，无任何包装",
      '{"sku":"SAMPLE-001","title":"示例商品甲","price":1990,"currency":"CNY"}',
      "valid"),
    F("V02", "valid", "product", "带 ```json 代码围栏",
      '```json\n{"sku":"SAMPLE-002","title":"示例商品乙","price":2990}\n```',
      "valid"),
    F("V03", "valid", "product", "带 ``` 围栏但无语言标签",
      '```\n{"sku":"SAMPLE-003","title":"示例商品丙","price":3990}\n```',
      "valid"),
    F("V04", "valid", "product", "围栏 + 前后各一段说明文字（AC1 原文场景）",
      '好的，下面是结构化结果：\n```json\n{"sku":"SAMPLE-004","title":"示例商品丁","price":4990}\n```\n如需调整请告诉我。',
      "valid"),
    F("V05", "valid", "product", "无围栏但有前后说明文字",
      '这是结果：{"sku":"SAMPLE-005","title":"示例商品戊","price":5990} 以上。',
      "valid"),
    F("V06", "valid", "array_top", "顶层是数组", '["甲","乙","丙"]', "valid"),
    F("V07", "valid", "product", "字符串值里含花括号（不能被当成结构）",
      '{"sku":"SAMPLE-007","title":"示例{括号}商品","price":700}',
      "valid"),
    F("V08", "valid", "product", "字符串值里含转义引号",
      '{"sku":"SAMPLE-008","title":"示例\\"引号\\"商品","price":800}',
      "valid"),
    F("V09", "valid", "nested", "嵌套对象与数组均合法",
      '{"order":{"lines":[{"line_no":1,"sku":"SAMPLE-009","qty":2},{"line_no":2,"sku":"SAMPLE-010"}]}}',
      "valid"),
    F("V10", "valid", "free_text", "schema 未声明上限时，8000 字符恰好通过（默认上限边界）",
      '{"body":"' + LONG_AT_LIMIT + '"}',
      "valid"),

    # ---------- 非法 JSON（AC3：截断必须判 invalid_json） ----------
    F("I01", "invalid_json", "product", "截断：缺右花括号（AC3 原文场景）",
      '{"sku":"SAMPLE-011","title":"示例商品庚","price":1100',
      "invalid_json"),
    F("I02", "invalid_json", "product", "截断：字符串未闭合",
      '{"sku":"SAMPLE-012","title":"示例商品辛',
      "invalid_json"),
    F("I03", "invalid_json", "product", "截断：末尾停在逗号",
      '{"sku":"SAMPLE-013","title":"示例商品壬",',
      "invalid_json"),
    F("I04", "invalid_json", "product", "尾逗号（JSON 不允许）",
      '{"sku":"SAMPLE-014","title":"示例商品癸","price":1400,}',
      "invalid_json"),
    F("I05", "invalid_json", "product", "单引号（不是合法 JSON）",
      "{'sku':'SAMPLE-015','title':'示例商品子','price':1500}",
      "invalid_json"),
    F("I06", "invalid_json", "product", "空字符串",
      "",
      "invalid_json"),
    F("I07", "invalid_json", "product", "完全没有 JSON 对象",
      "抱歉，我无法按要求输出结构化的结果。",
      "invalid_json"),

    # ---------- schema 不符（AC2：缺必填的 pointer 指向父路径） ----------
    F("S01", "schema_mismatch", "product", "缺顶层必填 price（父路径=根，pointer 为空串）",
      '{"sku":"SAMPLE-016","title":"示例商品丑"}',
      "schema_mismatch", pointers=[""], types=["missing_required"], n_errors=1),
    F("S02", "schema_mismatch", "nested", "缺嵌套必填 sku（父路径=/order/lines/0）",
      '{"order":{"lines":[{"line_no":1,"qty":2}]}}',
      "schema_mismatch", pointers=["/order/lines/0"], types=["missing_required"], n_errors=1),
    F("S03", "schema_mismatch", "nested", "缺深层必填 lines（父路径=/order）",
      '{"order":{}}',
      "schema_mismatch", pointers=["/order"], types=["missing_required"], n_errors=1),
    F("S04", "schema_mismatch", "product", "类型错：price 给成字符串",
      '{"sku":"SAMPLE-017","title":"示例商品寅","price":"1170"}',
      "schema_mismatch", pointers=["/price"], types=["type_mismatch"], n_errors=1),
    F("S05", "schema_mismatch", "product", "类型错：price 给成布尔 true",
      '{"sku":"SAMPLE-018","title":"示例商品卯","price":true}',
      "schema_mismatch", pointers=["/price"], types=["type_mismatch"], n_errors=1),
    F("S06", "schema_mismatch", "product", "多余字段（additionalProperties=false）",
      '{"sku":"SAMPLE-019","title":"示例商品辰","price":1190,"extra":1}',
      "schema_mismatch", pointers=["/extra"], types=["unexpected_field"], n_errors=1),
    F("S07", "schema_mismatch", "product", "枚举外取值",
      '{"sku":"SAMPLE-020","title":"示例商品巳","price":1200,"currency":"EUR"}',
      "schema_mismatch", pointers=["/currency"], types=["not_in_enum"], n_errors=1),
    F("S08", "schema_mismatch", "product", "正则不符（sku 形态不对）",
      '{"sku":"SKU-021","title":"示例商品午","price":1210}',
      "schema_mismatch", pointers=["/sku"], types=["pattern_mismatch"], n_errors=1),
    F("S09", "schema_mismatch", "product", "超过上限（price > 10^7）",
      '{"sku":"SAMPLE-022","title":"示例商品未","price":10000001}',
      "schema_mismatch", pointers=["/price"], types=["above_maximum"], n_errors=1),
    F("S10", "schema_mismatch", "declared_max", "schema 已声明 maxLength=10 且超长",
      '{"note":"abcdefghijk"}',
      "schema_mismatch", pointers=["/note"], types=["string_too_long"], n_errors=1),
    F("S11", "schema_mismatch", "product", "多个错误同时出现（sku 与 currency 都错）",
      '{"sku":"BAD","title":"示例商品申","price":1220,"currency":"JPY"}',
      "schema_mismatch", pointers=["/currency", "/sku"],
      types=["not_in_enum", "pattern_mismatch"], n_errors=2),
    F("S12", "schema_mismatch", "array_top", "数组元素类型错",
      '["甲",3,"丙"]',
      "schema_mismatch", pointers=["/1"], types=["type_mismatch"], n_errors=1),
    F("S13", "schema_mismatch", "free_text",
      "schema 未声明上限时，8001 字符超出默认上限（与 V10 成对，只差 1 个字符）",
      '{"body":"' + LONG_OVER_LIMIT + '"}',
      "schema_mismatch", pointers=["/body"], types=["string_too_long"], n_errors=1),
    F("S14", "schema_mismatch", "product", "同时缺两个必填字段（title 与 price）",
      '{"sku":"SAMPLE-023"}',
      "schema_mismatch", pointers=["", ""], types=["missing_required", "missing_required"],
      n_errors=2),
]


def build():
    return {"schemas": SCHEMAS, "fixtures": FIXTURES}


def main(argv):
    doc = build()
    text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    if "--check" in argv:
        cur = open(OUT, encoding="utf-8").read()
        if cur != text:
            print("MISMATCH: data/fixtures.json 与生成器字面量不一致")
            return 2
        print("OK: fixtures.json 与生成器字面量逐字一致（%d 条）" % len(FIXTURES))
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print("WROTE %s (%d fixtures)" % (OUT, len(FIXTURES)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
