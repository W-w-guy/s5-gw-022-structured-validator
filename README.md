# 结构化输出校验器（S5-GW-022）

把模型/上游服务的自由文本输出，校验成结构化的 JSON，并把错误定位到
**JSON Pointer** 上——让网关能告诉调用方「哪个字段错了、错在哪一层」，
而不是只回一句「格式不对」。

纯函数，不调用模型、不读文件、不联网。

## 快速开始

```bash
pip install -r requirements.txt   # 只有 jsonschema 与 PyYAML，均为可选增强
python verify.py                  # 一键全量复跑（约 2 分钟，含变异与闸门自测）
python verify.py --fast           # 跳过变异，约 3 秒
python -m pytest -v tests         # 47 项单元测试
```

`requirements.txt` 里的 `jsonschema` **不装也能跑**（见下文「双轨」），
装了就自动走官方库。

包内 `SHA256SUMS` 覆盖全部 28 个文件（含 `docs/` 下的双平台运行日志），
不列自身。校验：

```bash
sha256sum -c SHA256SUMS
```

## 契约

```python
from validator import StructuredOutputValidator

v = StructuredOutputValidator()                # auto / official / lite
res = v.validate(raw_text, schema)

res.status      # "valid" | "invalid_json" | "schema_mismatch"
res.errors      # [ValidationError(pointer, error_type, message, missing_field), ...]
res.value       # 解析出的对象（status != valid 时也可能有，便于排查）
res.extract_note  # "raw" / "fence_stripped" / "prose_stripped" / 组合
res.errors_total  # 真实错误总数（errors 只保留前 20 条）
```

`errors` 最多 20 条（工单要求），按 pointer 深度排序，浅的先给。

## 三个阶段

**1. 提取** —— 去掉 ```` ```json ```` 代码围栏，去掉 JSON 前后的说明文字，
只取第一个完整的顶层对象或数组。

边界都处理了：围栏没有语言标签也能剥；字符串里的 `{}` 不算结构边界；
转义引号 `\"` 不会提前结束字符串；前面有两个对象时只取第一个。

**2. 解析** —— `json.loads`。失败即 `invalid_json`。

截断（缺右括号、字符串未闭合、停在逗号/冒号）会同时把 `truncated` 置为
`True`，便于上游区分「模型输出被 max_tokens 砍断」与「模型给的就是坏 JSON」。
尾逗号、单引号这类**结构完整但非法**的输入是 `invalid_json` 但
`truncated=False`——这两个字段有信息量差别，测试里各有断言守着。

**3. 校验** —— 按 draft 2020-12 校验，错误映射成稳定的 `error_type`：

| jsonschema 关键字 | error_type |
|---|---|
| required | `missing_required` |
| type | `type_mismatch` |
| additionalProperties | `unexpected_field` |
| maxLength / minLength | `string_too_long` / `string_too_short` |
| enum | `not_in_enum` |
| pattern | `pattern_mismatch` |
| minimum / maximum | `below_minimum` / `above_maximum` |

映射表之外的给 `unknown_<tag>`，不是丢成空串——否则新错误类型会显示成
空类型，看起来像没抓到。

### 「缺少必填字段」的 pointer 指向父路径

这是本单最容易写错的一处。缺 `order.lines[0].sku` 时：

```
pointer = "/order/lines/0"     ← 正确：缺失字段所在的 object
          "/order/lines/0/sku" ← 错误：指向字段本身
          "/order/lines"       ← 错误：多退了一层
```

顶层缺字段的父路径按 RFC 6901 是**空串 `""`**（不是 `"/"`——后者表示
「键名为空字符串的字段」，语义完全不同）。字段名含 `/` 或 `~` 时按
RFC 6901 转义成 `~1` / `~0`，且转义顺序不能反（先 `/` 后 `~` 会把
`~0` 里的 `~` 再转一遍）。

`errors[i].missing_field` 直接给出缺的字段名，不用调用方自己从路径里猜。

## 双轨：官方库优先，内置引擎兜底

买家机器上 `jsonschema` 的版本不可控（实测 4.10.3 与 4.26.0 都出现过），
装不上时整包不该崩。所以：

- `engine_pref="auto"`：有官方库就用官方库，没有则退回 `pkg/lite_schema.py`
- `engine_pref="official"` / `"lite"`：强制指定（测试用）

`lite_schema.py` 是一个零依赖的 draft 2020-12 实用子集：`type` /
`required` / `properties` / `additionalProperties` / `items` / `prefixItems` /
`enum` / `const` / `pattern` / `minLength` / `maxLength` / `minimum` /
`maximum` / `minItems` / `maxItems` / `anyOf` / `allOf` / `oneOf` /
`$ref`（本地 `#/$defs/...`）。

不支持的关键字（`format`、`if/then`、`patternProperties` 等）会被**显式记录**
在 `IGNORED_KEYWORDS` 里，不静默通过——静默通过会让「schema 里写了约束但没生效」
永远看不出来。

**两条路径结论必须一致**，这一点由 `tests/test_ac4_fixtures.py::`
`test_lite_engine_agrees_with_official_on_every_fixture` 守着：31 条 fixture
上逐条比对 `(status, pointers, types)` 三元组。写这条测试时确实抓到过差异——
官方 jsonschema 的 `additionalProperties` 错误，`absolute_path` 指向**父对象**，
多余字段名只在 message 里（`('extra' was unexpected)`）；内置引擎给的是
父路径 + 字段名。两轨统一成「指向多余字段本身」后一致。

## 附加检查：默认字符串上限

工单要求：「任一字符串值超过 schema 未声明时的默认上限 8000 字符视为不合格」。

- schema **没声明** `maxLength` 时：按 8000 判
- schema **声明了**：按声明的判，不再套 8000

边界是 8000 通过、8001 不合格，测试用两条只差 1 个字符的样例锁住
（`test_default_string_cap_8000_boundary`）。

## 网关接入

工单要求：「网关在路由配置了 schema_id 时自动执行校验，响应 x_gw.schema_valid 回填结果。」

`pkg/gateway.py` 是一个不依赖 web 框架的最小网关（`register_schema` /
`set_route` / `handle`），用来证明校验器能真的挂到请求链路上，而不是一个
孤立函数。三条行为各有用例：

- 配了 `schema_id` 且通过 → `200` + `x_gw.schema_valid: valid`
- 配了 `schema_id` 但不过 → `422` + `x_gw.schema_valid: schema_mismatch`（不放行下游）
- **没配 `schema_id`** → `200` 且**不加** `x_gw.*` 头

第三条是反证。只测前两条不够：若实现无条件校验、无条件加头，前两条照样通过，
但「按配置生效」这条规则等于没测。

### 接入真实 FastAPI 网关

```python
from fastapi import FastAPI, Request, Response
from validator import StructuredOutputValidator

app = FastAPI()
v = StructuredOutputValidator()
SCHEMAS = {"product": {...}}      # 由路由配置加载

@app.middleware("http")
async def schema_guard(request: Request, call_next):
    schema_id = ROUTES.get(request.url.path)          # 路由配置里的 schema_id
    if schema_id is None:
        return await call_next(request)               # 没配就透传，不带头
    body = await request.body()
    res = v.validate(body.decode("utf-8"), SCHEMAS[schema_id])
    resp = Response(status_code=200 if res.valid else 422,
                    headers={"x_gw.schema_valid": res.status,
                             "x_gw.schema_id": schema_id})
    if not res.valid:
        resp.body = res.to_dict()
    return resp
```

对接点就一处：`ROUTES` 从你的路由配置里取 `schema_id`，其余是纯函数调用。

## 目录结构

```
pkg/engine.py        规则中心（可变异开关 + 提取/转义/错误映射，纯逻辑）
pkg/validator.py     StructuredOutputValidator（三阶段流水线）
pkg/lite_schema.py   零依赖 schema 校验器（退路）
pkg/gateway.py       最小网关（schema_id 生效 + x_gw 回填）
data/fixtures.json   31 条虚构样例（10 合法 / 7 非法 JSON / 14 schema 不符）
tests/               47 项单元测试（AC1 9 / AC2 9 / AC3 10 / AC4 7 / 契约 12）
tools/gen_fixtures.py  夹具生成器（固定字面量，--check 校验磁盘一致）
tools/mutate.py        变异测试（13 处，全在临时副本里做）
tools/make_zip.py      打包 + 变异残留闸门 + 校验和自洽
tools/packlib.py       排除清单唯一来源（zip 与 SUMS 共用）
tools/pii_scan.py      PII 与客户名称自查
tools/selftest_pii.py  检测器自测（每条模式各一条违规样例）
tools/selftest_gate.py 闸门自测（注入残留必须被拒）
verify.py              一键复跑
```

## 数据

全部虚构。SKU 用 `SAMPLE-001` 这类写法，标题用「示例商品甲/乙/丙」，
邮箱只在保留域（`example.com` / `.invalid`）。不含任何真实个人信息、
企业信息，不含客户名称。见 `DATA_PROVENANCE.md`。

## 已知边界

- `lite_schema.py` 不支持 `format` / `if-then-else` / `patternProperties` /
  `uniqueItems` / `dependency` 类关键字。用到这些的 schema 请装 `jsonschema`
  （`requirements.txt` 已列）；不装时这些关键字会被记录进 `IGNORED_KEYWORDS`
  而不是静默忽略。
- `errors` 上限 20 条。需要看全部时读 `errors_total` 判断是否被截断。
- 附加的「默认 8000 字符」检查只对字符串**值**生效，不检查 field 名长度。
