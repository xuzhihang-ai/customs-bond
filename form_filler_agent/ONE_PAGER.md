# 一页说明 · Customs Bond 填表 Agent

## 一条命令

```bash
python agent.py --package <资料包目录> --template <空白表单.pdf> --outdir <输出目录>
```

产出：`Customs_Bond_Client_Application_Filled.pdf`、`filled.json`、`empty.json`、`run.log`、`company_profile.json`。
依赖 `pip install -r requirements.txt`（基础只需 PyMuPDF；扫描 PDF/图片 OCR 可选安装 `pytesseract` + `Pillow` 和系统 tesseract）。
实测：真实包 31/166 填且文档 §4 的 31 个预期字段逐个命中、假包 30/166 填、超长包触发 2 处截断，
`python tests/run_all_tests.py` 全部断言通过（含来源可追溯、通用冲突保留、SSN 掩码、扫描 PDF 判定、FR-1 忽略 `__MACOSX`）。

## 档案结构

`company_profile.json` 四块：`company` / `person` / `contact` / `documents`。每个值：

```json
"ein": { "value": "12-3456789",
         "source": {"file": "...EIN.pdf", "locator": "p1"},
         "confidence": 0.99 }
```

- 派生值标 `"derived": true`：CBP 编号（EIN+00）、经营年数、单一成员 100%、非居民判断、地址用途、国别。
- 冲突值保留全部候选：

```json
"city_state_zip": { "value": "LOS ANGELES, CA 90015", "conflict": true,
  "alternatives": [{"value": "LOS AGENELS, CA 90015",
                    "source": {"file": "公司章程.pdf", "locator": "p1"}}] }
```

同一值出现多个候选（同 ZIP 笔误、跨文档多 EIN/多地址等）不自行丢弃：主值取出现次数最多的写法（并列保留首次命中），其余带来源、次数和 confidence 留在 `alternatives`，交人工定稿。

## 识别方式

| 类型 | 方式 |
|---|---|
| 文本 PDF | PyMuPDF 抽取（章程 / 州受理通知 / EIN 通知） |
| 扫描 PDF | 无文本层时逐页渲染走 OCR；无引擎标 `ocr/skipped`，**不编造** |
| TXT | 直接读（SSN 记录 / 邮箱电话） |
| 图片 | 有 tesseract 走 OCR 并记引擎；无引擎标 `ocr/skipped`，**不编造** |

公司名 / 州 / 地址 / 编号全部按**标签结构**抽取，不写死任何具体公司、城市、人名。同一值取不到就留空。

## 映射规则

`mapping.json`：`field_id → 档案路径 → 转换规则`，代码零硬编码。

- 转换：`upper` / `none` / `iso_date` / `formation_place` / `city_state_zip_country` / `yes_no` / `mask_ssn` / `years_in_business` / `cbp_importer_from_ein`；邮箱保留原文不做大小写转换
- 派生（标 `derived`）：EIN→CBP 编号、单一成员→100%、填表年−成立年→经营年数
- 截断上限 = min(配置 maxlen, PDF 字段 MaxLen)，截断写入 `filled.json.truncated`
- 每个已填值的 `source.file` 都是资料包/模板里的真实文件名，回归测试逐个校验；`b009`、`j010`
  这类资料里读不到、只能按场景定的值，来源指向模板字段标签并在 `note` 写明是推定

## 已知边界

- 无 OCR 引擎时不识别图片和扫描 PDF 中的文字；有引擎时扫描 PDF 会逐页 OCR（本批关键字段不依赖图片）。
- `j010`（确认属实）按 demo 置 Yes，真实场景需客户签署。
- 成立日期只认 `Date Filed` / `Filed` / `File Date` 标签，无标签留空；实体类型、职务取不到也留空，不做兜底推断。
- `b017` 只收真实门牌号，`PO BOX` 不算街道地址；`b020` 地址类型只有资料写明 principal office 时才推定 Office，否则留空待客户确认。
- 约 135 个字段留空，原因严格落在文档三类：**资料缺失 / 需客户确认 / 不适用**，每条带字段标签，见 `empty.json`。
- 安全：SSN 在档案、报告、PDF 中一律 `***-**-6773`，仅留后四位；无连字符/空格分隔同样识别并掩码，日志不含完整证件号。
