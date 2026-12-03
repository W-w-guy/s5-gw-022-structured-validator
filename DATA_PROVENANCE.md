# 数据来源与可复核性说明（DATA_PROVENANCE）

本包内所有样例均为**虚构**，不含任何真实个人信息、企业信息，不含客户名称。

## 一、数据从哪来

只有一处产出：`tools/gen_fixtures.py`。

它不用随机数、不读外部文件、不调用模型——31 条样例的 `raw` 与 `expect`
全部是**手写字面量**，写死在脚本里。这样做是为了让期望值与被测实现相互独立：

> 如果期望值是「跑一遍实现把结果写回来」，那么实现错了期望值也跟着错，
> 测试永远绿。这是自证自话，不是验证。

`--check` 只做一件事：比对磁盘上的 `data/fixtures.json` 与脚本里的字面量
是否逐字一致，不做任何计算。

```bash
python tools/gen_fixtures.py           # 重新生成（幂等，连跑两次字节相同）
python tools/gen_fixtures.py --check   # 只校验一致性
```

产出规模：

| 类别 | 条数 | 说明 |
|---|---|---|
| `valid` 合法 | 10 | 纯 JSON / 围栏 / 围栏+说明文字 / 说明文字 / 顶层数组 / 字符串含花括号 / 转义引号 / 嵌套 / 默认上限边界 |
| `invalid_json` 非法 JSON | 7 | 缺右括号 / 字符串未闭合 / 停在逗号 / 尾逗号 / 单引号 / 空串 / 无 JSON |
| `schema_mismatch` 不符 | 14 | 缺必填（顶层/嵌套/数组元素/同时缺两个） / 类型错 / 多余字段 / 枚举外 / 正则不符 / 超上限 / 声明超长 / 未声明超长 / 数组元素类型错 |
| **合计** | **31** | 工单要求 ≥20 |

## 二、虚构性怎么保证

| 风险 | 做法 |
|---|---|
| 商品编号 | 统一 `SAMPLE-001` ~ `SAMPLE-023`，不外接任何真实 SKU 体系 |
| 商品标题 | 统一「示例商品甲/乙/丙…」，固定词表 |
| 邮箱 | 只出现在保留域（`example.com` / `example.invalid` / `test.invalid`） |
| 手机号 | 包内不出现；PII 自测里的样例用字符串拼接构造，且用 `000` 开头的不存在号段 |
| 身份证号 | 包内不出现 |
| 企业名 / 品牌名 | 不出现（含客户名称的三种写法都不出现） |
| 长字符串夹具 | 用 `"a" * 8000` / `"a" * 8001`，不是随机内容 |

## 三、怎么自己核一遍

```bash
python tools/selftest_pii.py     # 检测器自测：每条模式各一条违规样例必须命中
python tools/pii_scan.py         # 全树扫描
python tools/gen_fixtures.py --check
```

`selftest_pii.py` 的必要性：如果正则写错，`pii_scan.py` 会恒不命中，
`hits=0` 就变成假绿。「0 命中」只有在检测器被证明有效的前提下才有意义。

`pii_scan.py` 会显式跳过 `SHA256SUMS` 并在输出里打印这一行——十六进制哈希串
可能随机命中手机号正则（实测过同一份代码 24 条哈希时 hits=0、27 条时就命中），
这属于假阳性，跳过必须说清楚，不能静默。

## 四、关键文件校验值

下面是**本包交付时**的 sha256。买家可以用 `sha256sum -c SHA256SUMS`
一次性核全部文件；这里只列与「数据来源」直接相关的几个，便于人工比对。

| 文件 | 字节 | sha256 |
|---|---|---|
| `data/fixtures.json` | 28031 | `d22f9583faee7642984411332a74ccb23a1ec036e4f9ad3262a611b93a63755b` |
| `tools/gen_fixtures.py` | 10383 | `049f0e1a15306099bf4969cc10d2afefabe8c20cf026b7e9271f60ee92e4a1b2` |
| `pkg/engine.py` | 8124 | `a17f876389cf7e2335e7afadc0181ec7d25bfc05a3dd0305d13ab9b67a471863` |
| `pkg/validator.py` | 9560 | `a062a1721ffefbaf4d1b32556ba92a1f904db76271aa0bdf1db2bfe1cb7cee7e` |
| `pkg/lite_schema.py` | 8209 | `52354dda2244e228909f8a4cfa2bdf19b80594b8c44334835fe555b081fd1d3d` |
| `pkg/gateway.py` | 2863 | `a5890d9e0be9a06c8136a3865075f92a15456829b139eb4ac98939187866ac59` |
| `tests/test_ac1_extract.py` | 3261 | `cb321ee59ba34354002bb007dd2600274186c6752ff10050ab5e496f849f6c8a` |
| `tests/test_ac2_pointer.py` | 4822 | `78378c5aa2bae87457fae1ae684a9cf03372058098d32e8c68fe79583444e969` |
| `tests/test_ac3_truncated.py` | 2703 | `5a305a6682ecacee2c15edb1b81af4a169cde8de3b1f9ae66f894f95bf7261c6` |
| `tests/test_ac4_fixtures.py` | 5202 | `e067bc5e65955913711a2704d1b305d1e0c0f4e64ab16c13eea40078d594843a` |
| `tests/test_contract.py` | 5345 | `fae420a9b76447bfc8d03d46aca461dc9db7f4e7e4115468c895e4efe4f4305d` |

> 注：`SHA256SUMS` 覆盖包内**全部** 28 个文件（含 `docs/` 下的双平台运行日志）。
> 上面这张表是其中的子集，值必须与 `SHA256SUMS` 一致。
> 唯一不参与的是 `SHA256SUMS` 自身——列了它，`sha256sum -c` 会恒有 1 条 FAIL。

## 五、这些数据**不是**什么

- 不是生产数据样本。字段名与结构按工单描述设计，不对应任何真实业务表。
- 不是模型真实输出。`raw` 字段模拟的是「模型可能给出的形态」（含围栏、
  前后说明文字、截断），用来测校验器，不是用来测模型。
- 不是规模评测集。31 条覆盖的是**错误类型**，不是**数据分布**。
