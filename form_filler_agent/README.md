# Customs Bond 资料识别、入档与填表 Agent（面试 Demo）

把客户资料包里的信息识别出来、存成结构化档案、填进 PDF 申请表；没有依据的字段留空。
一条命令完成：**资料包 → 填好的 PDF + filled.json + empty.json + 运行日志**。

> 交付物对应文档要求：源码 + README、`mapping.json` 映射配置、真实运行产物（PDF + 两份 JSON + 日志）、[`ONE_PAGER.md`](ONE_PAGER.md) 一页说明（档案结构 / 识别方式 / 映射规则 / 已知边界）。

---

## 1. 项目目标与范围

### 1.1 输入与输出

| 项 | 内容 |
|---|---|
| 输入 | 一个客户资料包目录（PDF / TXT / 图片）+ 一份空白可填 PDF 申请表 |
| 输出 | 填好的 PDF、`filled.json`、`empty.json`、`run.log`、`company_profile.json` |
| 运行方式 | 本地命令行，一条命令 |
| 网络 | 不需要；不调用任何第三方服务 |

### 1.2 做什么（对应需求文档 FR-1 ~ FR-6）

1. **FR-1 遍历资料包**：递归读取目录，忽略 `__MACOSX` / `.DS_Store` / `._*`；单文件失败不中断整批。
2. **FR-2 识别**：文本 PDF 直接抽取；扫描 PDF / 图片走 OCR（有引擎时记录引擎名，无引擎时明确标 `ocr/skipped`）；TXT 直接读。
3. **FR-3 入档**：生成 `company / person / contact / documents` 四块结构化档案；每个值带 `source`（文件 + 页码 / 区域）和 `confidence`；同一值出现冲突时保留全部候选。
4. **FR-4 字段映射**：映射写在 `mapping.json`，`field_id → 档案路径 → 转换规则`，代码里不硬编码字段与值的对应关系。
5. **FR-5 填表**：只写档案里有依据的字段；先清空模板里的样表旧值；通过 AcroForm 写入，输出仍是可编辑 PDF；超长按可接受方式截断并记录。
6. **FR-6 报告**：`filled.json` 记录字段、值、来源、是否派生；`empty.json` 记录未填字段及原因（资料缺失 / 需客户确认 / 不适用）；敏感号码掩码。

### 1.3 不做什么（需求文档 §1.2 明确排除）

- **不做与样表的自动比对**。仓库里曾有一个 `--source-form` 功能，已按文档范围整体删除，代码、配置、文档、测试、临时产物中均无残留。
- **不替客户编造**。资料里读不到的值留空；不用 `LLC` / `Member` / `Office` 之类默认值兜底。
- **不把资料上传到第三方**。全程本地处理，不调用外部 API。
- **不把完整 SSN / 证件号写进档案、报告、日志或 PDF**。
- **不在没有 OCR 引擎时假装识别了图片 / 扫描件**。明确记录 `ocr/skipped`。

### 1.4 验收标准

| 验收项 | 标准 | 当前结果 |
|---|---|---|
| 可运行性 | 一条命令产出 PDF + 两份 JSON + 日志，无人工干预 | 通过 |
| 识别与入档 | 关键字段正确；每个值可追溯来源文件 | 31/31 已填值可追溯 |
| 填表完整度 | 文档 §4 预期字段 ≥ 25 个填对；PDF 可编辑 | 31 个填对；166 个可编辑字段 |
| 映射与安全 | 映射配置化；日志与报告不含完整证件号 | 通过 |

---

## 2. 快速开始

### 2.1 环境与依赖

- Python 3.12+（开发环境实测 Python 3.14.6 / Windows 11）
- `pymupdf==2.2`（已锁定主依赖版本，避免不同版本的 AcroForm 行为差异）
- 可选 OCR：`pytesseract` + `Pillow`，以及系统里的 `tesseract` 可执行文件
- 无 OCR 引擎时主流程不受影响，只会把图片 / 扫描 PDF 标为 `ocr/skipped`

```bash
pip install -r requirements.txt
```

### 2.2 一条命令运行

```bash
python agent.py \
  --package  "C:/Users/Lenovo/Desktop/Customs_Bond/2026092404BrightCrate Global LLC" \
  --template "C:/Users/Lenovo/Desktop/Customs_Bond/Customs_Bond_Client_Application_Fillable.pdf" \
  --outdir   "C:/Users/Lenovo/Desktop/Customs_Bond/form_filler_agent/output"
```

### 2.3 产物

| 文件 | 内容 |
|---|---|
| `Customs_Bond_Client_Application_Filled.pdf` | 填好的可编辑 AcroForm PDF |
| `filled.json` | 已填字段：值、页码、来源、是否派生、置信度、转换规则、截断记录 |
| `empty.json` | 未填字段：字段标签、页码、原因分类 |
| `run.log` | 逐文件解析状态、耗时、映射与填表统计 |
| `company_profile.json` | 结构化档案（四块 + 运行元数据） |

### 2.4 测试

```bash
cd form_filler_agent
python tests/run_all_tests.py
```

测试产物写在 `tests/real_output/`、`tests/fake_output/` 等目录下，**不会覆盖正式交付目录 `output/`**。
另有独立自测脚本（不依赖仓库内 fixture）：

```bash
cd ../_selftest
python gen_and_check.py
```

### 2.5 退出码

| 退出码 | 含义 |
|---|---|
| 0 | 成功 |
| 2 | 资料包目录或模板 PDF 不存在 / 不是文件 |
| 3 | 资料包内没有可解析文件（不生成空白 PDF） |

非零退出时不会留下填好的 PDF，避免把失败包装成成功。

---

## 3. 处理流程

```text
资料包目录
   │
   ├─ FR-1 traverse()      遍历、过滤忽略项、识别文件类型
   │
   ├─ FR-2 read_file()     文本 PDF / 扫描 PDF OCR / TXT / 图片 OCR
   │                       单文件记录 method、status、elapsed_ms、error
   │
   ├─ FR-3 build_profile() 按标签结构 + 正则抽取 → company_profile.json
   │                       每个值带 source / confidence；冲突保留 alternatives
   │
   ├─ FR-4 mapping.json    field_id → 档案路径 → 转换规则
   │
   ├─ FR-5 filler.fill()   清空样表 → 写 AcroForm → 截断 → 保存
   │
   └─ FR-6 报告            filled.json / empty.json / run.log
```

| 步骤 | 主要函数 / 文件 | 关键行为 |
|---|---|---|
| 遍历 | `recognizer.traverse` | 递归、排序、忽略 `__MACOSX` / `.DS_Store` / `._*` |
| 解析 | `recognizer.read_file` | 文本 PDF、扫描 PDF OCR、TXT、图片 OCR；失败隔离 |
| 入档 | `recognizer.build_profile` | 通用标签抽取；来源、置信度、冲突候选 |
| 映射 | `mapping.json` + `filler.transform` | 配置化转换；派生值标记 |
| 填表 | `filler.fill` | 两层清空样表；只写有依据字段；截断记录 |
| 报告 | `agent.main` | 写 JSON、日志、退出码 |

---

## 4. 代码结构

| 文件 | 职责 |
|---|---|
| `agent.py` | 入口：参数校验 → 遍历 → 识别 → 入档 → 映射 → 填表 → 报告，写运行日志 |
| `recognizer.py` | FR-1 / FR-2 / FR-3：遍历资料包、文本抽取 / OCR、结构化档案（source + confidence + conflict） |
| `sensitive.py` | 共享敏感号码掩码逻辑；识别器和填表器共用，避免两处规则漂移 |
| `mapping.json` | FR-4：字段映射配置与空字段原因规则，与代码解耦 |
| `filler.py` | FR-5 / FR-6：清空样表、写 AcroForm、生成 `filled.json` / `empty.json`、敏感号掩码 |
| `tests/run_all_tests.py` | 一键回归：真实包、假包、冲突、SSN、扫描 PDF、错误路径、边界 |
| `tests/make_fake_package.py` | 现场生成完全不同的假资料包，验证识别逻辑没有对着样例调参 |
| `tests/test_edge_cases.py` | 残缺包 / 坏文件 / 无标签日期 / PO Box 等边界 |
| `_selftest/gen_and_check.py` | 仓库外独立自测：5 组不同资料包，逐字段核对 + 防编造反查 |
| `ONE_PAGER.md` | 一页说明：档案结构、识别方式、映射规则、已知边界 |

---

## 5. 输入与识别

### 5.1 支持的文件类型

| 类型 | 扩展名 | 处理方式 |
|---|---|---|
| 文本 PDF | `.pdf`（有文本层） | PyMuPDF `page.get_text()` 抽取 |
| 扫描 PDF | `.pdf`（无文本层） | 逐页 200 DPI 渲染后 OCR；无引擎标 `ocr/skipped(no-engine)` |
| 纯文本 | `.txt` / `.md` | UTF-8 读取（错误字符替换，不中断） |
| 图片 | `.png` / `.jpg` / `.jpeg` / `.webp` / `.bmp` / `.tif` / `.tiff` | 有 OCR 引擎时识别；无引擎标 `ocr/skipped(no-engine)` |
| 其他 | 任意 | 标 `unsupported` + `skipped`，不中断整批 |

### 5.2 遍历过滤（FR-1）

- 忽略目录：`__MACOSX`
- 忽略文件：`.DS_Store`、`Thumbs.db`、以 `._` 开头的 macOS 资源文件
- 每个文件独立 `try/except`：一个坏 PDF 只记 `failed`，不影响其他文件
- 输出按相对路径排序，日志可复现

### 5.3 识别策略：标签结构优先，不写死具体公司

所有关键字段都按文档里的**标签结构**抽取，而不是写死「BrightCrate」「California」这类样例值。

| 字段 | 主要识别方式 | 兜底 / 说明 |
|---|---|---|
| 法定公司名 | `Entity Name:`、`Limited Liability Company Name:` 标签后的值；支持跨行公司名 | IRS 通知类文件没有标签时，取独立成行的全大写公司名（排除纯类型词行） |
| 实体类型 | `Entity Type:` 标签；或行首 `Limited Liability Company / Corporation / ...` | 取不到就留空，不用 `LLC` 兜底 |
| 注册编号 | `File No.` / `Entity No.` + 字母开头 9~12 位编号 | 无标签时退回通用编号格式；多候选保留冲突 |
| 成立日期 | 只认 `Date Filed` / `Filed` / `File Date` 后的日期 | 不拿资料里的裸日期（可能是 DOB / 打印日）顶替 |
| 成立州 | `STATE OF XXX` / `COMMONWEALTH OF XXX` / `Entity Type: ... - XX` | 州全称查表转 USPS 缩写（NEVADA → NV，不是 NE） |
| EIN | `Employer ID Number` 标签；或 `\d{2}-\d{7}` 格式 | 多候选按数字归一后保留冲突 |
| 街道 | 行首门牌号 + 街道后缀（ST / AVE / BLVD / SQ / ...） | 排除 `PO BOX`；`PO BOX` 不能当 b017 物理地址 |
| 城市 / 州 / ZIP | `CITY, ST 12345` 格式 | 多候选保留冲突；ZIP 从主城市行提取 |
| 人员姓名 | SSN 记录前两行（LAST / FIRST）；或 EIN 通知 `NAME SOLE MBR` 抬头 | 读不到就留空 |
| 职务 | `SOLE MBR` / `SOLE MEMBER` / `MANAGING MEMBER` / `MEMBER` / `PRESIDENT` / `MANAGER` | 统一映射为 `Sole Member` / `President` 等；读不到留空 |
| 邮箱 | 标准邮箱正则 | 冲突候选只取主命中所在的联系文件 |
| 电话 | 10 位号码；兼容 `(469) 555-0177` / `469-555-0177` / `+1 469 555 0177` | 归一为 10 位数字；避免把 IRS / 州政府电话当客户电话 |
| SSN | `SSN` / `Social Security Number` 标签后的 9 位号码 | 兼容 `123-45-6789` / `123456789` / `123 45 6789`；档案中掩码 |
| 资料存在性 | 按内容判断（`articles of organization`、`cp575`、地址图片） | 不依赖固定文件名 |

### 5.4 归一化规则

| 场景 | 规则 | 示例 |
|---|---|---|
| 日期 | 统一 ISO `YYYY-MM-DD` | `7/1/2025` → `2025-07-01`；`September 9, 2026` → `2026-09-09` |
| 州 | 全称查表转缩写 | `CALIFORNIA` → `CA`；`COMMONWEALTH OF MASSACHUSETTS` → `MA` |
| 电话 | 去掉括号、空格、连字符 | `(469) 555-0177` → `4695550177` |
| EIN / SSN 比较 | 去掉非数字后再比较 | `36-1112222` 与 `361112222` 视为同一值 |
| 公司名比较 | 压缩空白 + 大写后再比较 | 换行 / 多空格不影响冲突判断 |
| 表单输出 | 多数文本字段统一大写（FR-2 允许必要的大写格式调整） | `Sole Member` → `SOLE MEMBER` |

### 5.5 OCR 说明

- 扫描 PDF：先检查是否至少有一页有文本层；完全没有文本层才走 OCR。
- 渲染参数：200 DPI、RGB；逐页 OCR，页码写入 `locator`。
- 有引擎：`method = ocr/tesseract`。
- 无引擎：`method = ocr/skipped(no-engine)`，`status = skipped`，不产出任何字段值。
- 图片同理；无引擎时不编造图片内容。
- 本批真实资料的关键字段由文本 PDF / TXT 覆盖，图片 OCR 不是主路径。

---

## 6. 档案结构 `company_profile.json`

### 6.1 顶层结构

```json
{
  "company": {},
  "person": {},
  "contact": {},
  "documents": {},
  "_runtime": {
    "today": "2026-11-30",
    "today_display": "11/30/2026"
  },
  "_meta": {
    "extractor": "label+regex v2 (generic)",
    "ocr_engine": "unavailable",
    "generated_at": "2026-11-30"
  }
}
```

- `company`：公司名、实体类型、注册编号、成立日期 / 州、EIN、地址、进口角色、非居民判断、真实性确认。
- `person`：主联系人姓名、职务、签署人依据、姓名 + 职务组合、持股、SSN。
- `contact`：邮箱、电话。
- `documents`：章程 / EIN 证明 / 地址证明是否存在。
- `_runtime`：本次运行日期（填 `j012` 用）。
- `_meta`：抽取器版本、OCR 引擎状态、生成日期。

### 6.2 单个值的字段

```json
{
  "value": "12-3456789",
  "source": {"file": "...EIN.pdf", "locator": "p1"},
  "confidence": 0.99
}
```

| 键 | 含义 |
|---|---|
| `value` | 抽取值；没有依据时为 `null` 或节点不存在 |
| `source.file` | 资料包或模板里的真实文件名；复合来源用 ` + ` 连接 |
| `source.locator` | 页码 / 行范围 / `composite` / `image` |
| `confidence` | 规则置信度，不是概率模型输出；用于人工排序复核 |
| `derived` | 该值是否由规则派生（如 EIN → CBP 号、单一成员 → 100%） |
| `note` | 冲突、推定、派生原因等可读说明 |
| `conflict` | 同一值存在多个候选时为 `true` |
| `alternatives` | 冲突候选列表，每项带 `source`、`occurrences`、`confidence` |
| `masked` | SSN 节点是否实际发生掩码 |

### 6.3 冲突示例

真实资料包中同字段可能出现多个候选（示例为真实输出）：

```json
"city_state_zip": {
  "value": "LOS ANGELES, CA 90015",
  "source": {"file": "...EIN.pdf", "locator": "p1"},
  "confidence": 0.97,
  "conflict": true,
  "alternatives": [
    {
      "value": "LOS AGENELS, CA 90015",
      "source": {"file": "...公司章程.pdf", "locator": "p1"},
      "occurrences": 1,
      "confidence": 0.97
    },
    {
      "value": "FREMONT, MI 49412-7600",
      "source": {"file": "...SSN.txt", "locator": "line 1-N"},
      "occurrences": 1,
      "confidence": 0.97
    }
  ],
  "note": "multiple city/state/ZIP candidates; kept all candidates per FR-3"
}
```

### 6.4 SSN 示例

```json
"ssn": {
  "value": "***-**-6773",
  "source": {"file": "...SSN.txt", "locator": "line 1-N"},
  "confidence": 0.99,
  "masked": true
}
```

- 档案里永远不出现完整 9 位 SSN。
- 只有实际发生掩码时才标 `masked: true`。
- `alternatives` 中的 SSN 候选也会掩码。

---

## 7. 冲突处理（FR-3）

需求文档明确要求：同一值出现冲突时，保留全部候选，不能自行选一个。实现分三步：

1. **收集候选**：同一字段在所有文件 / 页中收集全部命中，每个候选带 `source` 和 `confidence`。
2. **归并分组**：按归一化键分组（日期转 ISO、州转缩写、电话去分隔符、EIN / SSN 去非数字、文本压缩空白 + 大写）。
3. **确定主值与候选**：
   - 主值取出现次数最多的写法；
   - 次数并列时取首次命中的写法；
   - 其余不同写法全部放入 `alternatives`，并标 `conflict: true`；
   - 不丢弃任何候选，交人工定稿。

### 7.1 作用范围

| 字段 | 候选范围 | 原因 |
|---|---|---|
| 公司名、注册编号、成立日期 / 州、EIN、街道、城市 / 州 / ZIP | 整个资料包 | 不同文件可能写法不同，必须保留证据 |
| SSN | 整个资料包 | 多条身份记录可能存在差异 |
| 邮箱、电话 | 主命中所在的联系文件 | 避免把 IRS / 州政府电话、通知邮箱误当成客户联系方式 |

### 7.2 设计取舍

- **为什么按字段全局聚合，而不是按地址块绑定？** 资料包里的地址并不总是以「街道 + 城市 + ZIP」完整块出现；如果强行绑定，遇到只有城市行或只有街道行时会丢信息。当前策略优先「不丢证据」，主值仍取多数写法，最终由人工定稿。
- **代价**：`alternatives` 里可能包含其他文档中的地址（例如历史地址、注册代理地址）。这在面试中可以直接说明：候选是给人看的，不是自动决策结果。
- **为什么不用置信度直接选最高？** 规则置信度是人工设定的先验，不等于事实正确率；出现次数更稳定、可解释。置信度保留在报告里供人工排序。

---

## 8. 映射配置与转换

### 8.1 `mapping.json` 结构

```json
{
  "version": "1.0",
  "derived_rules": {
    "cbp_importer_from_ein": "EIN 去掉连字符后追加 '00'",
    "years_in_business": "填表年份 - 成立年份",
    "single_member_ownership": "章程载明 One Manager / Sole Member，推定 100% 持股"
  },
  "fields": {
    "b001": {"path": "company.legal_name", "transform": "upper", "maxlen": 80}
  },
  "empty_reason_rules": {
    "data_missing": {},
    "needs_client": {},
    "not_applicable": {}
  }
}
```

- `fields` 只声明「字段 → 档案路径 → 转换规则」，不写代码。
- `maxlen` 是配置上限；实际截断取 `min(配置 maxlen, PDF 字段 MaxLen)`。
- `derived: true` 标记派生值；`filled.json` 会继承该标记。

### 8.2 31 条字段映射

| field_id | 档案路径 | 转换 |
|---|---|---|
| `b001` | `company.legal_name` | `upper` |
| `b003` | `company.entity_type` | `upper` |
| `b004` | `company.formation` | `formation_place` |
| `b005` | `company.registration_number` | `none` |
| `b006` | `company.formation_date` | `iso_date` |
| `b007` | `company.formation_date` | `years_in_business`（派生） |
| `b009` | `company.import_role` | `upper` |
| `b010` | `company.ein` | `none` |
| `b011` | `company.ein` | `cbp_importer_from_ein`（派生） |
| `b013` | `person.ssn` | `mask_ssn` |
| `b017` | `company.address.street` | `upper` |
| `b019` | `company.address` | `city_state_zip_country` |
| `b020` | `company.address.type` | `upper` |
| `b022` | `company.address.country` | `upper` |
| `b023` | `company.nonresident_importer` | `upper` |
| `c001` | `person.full_name` | `upper` |
| `c002` | `person.title` | `upper` |
| `c003` | `contact.email` | `none` |
| `c004` | `contact.phone` | `none` |
| `c006` | `person.full_name` | `upper` |
| `c007` | `person.title` | `upper` |
| `c008` | `person.authority_basis` | `none` |
| `c009` | `person.owner_label` | `upper` |
| `c010` | `person.ownership` | `none`（派生） |
| `j001` | `documents.articles_of_organization` | `yes_no` |
| `j002` | `documents.ein_proof` | `yes_no` |
| `j005` | `documents.address_proof` | `yes_no` |
| `j010` | `company.confirms_truthful` | `yes_no` |
| `j011` | `person.owner_label` | `upper` |
| `j012` | `_runtime.today` | `none` |
| `j013` | `person.full_name` | `upper` |

### 8.3 转换规则语义

| 规则 | 行为 |
|---|---|
| `none` | 原样输出（邮箱保留原文大小写） |
| `upper` | 转大写；用于表单文本字段 |
| `iso_date` | 输出 ISO 日期；识别阶段已归一 |
| `formation_place` | 成立州 + `, USA`，如 `CA, USA` |
| `years_in_business` | 填表年 − 成立年，最小 0 |
| `cbp_importer_from_ein` | EIN 追加 `00`，如 `12-3456789` → `12-345678900` |
| `mask_ssn` | 只保留后四位，如 `***-**-6773` |
| `city_state_zip_country` | 城市行 + `, USA`，如 `LOS ANGELES, CA 90015, USA` |
| `yes_no` | 存在 / 为真 → `Yes`，否则 `No` |

### 8.4 派生值

| 字段 | 派生内容 | 证据 |
|---|---|---|
| `b007` | 经营年数 | 成立日期 + 填表日期 |
| `b011` | CBP 进口商编号 | EIN + `00` |
| `b019` | 城市行后的国家 | 美国州名 → `USA` |
| `b022` | 国家 | 美国州名 → `USA` |
| `b023` | 非居民判断 | 有美国注册州 → `No` |
| `b004` | 州名后的 `, USA` | 美国州名 |
| `b020` | 地址类型 | 资料写明 `principal office` 才推 `Office` |
| `c008` | 签署人依据 | 职务来自管理层结构 → `Company officer` |
| `c010` | 持股 | 单一成员 → `100%` |

派生值在 `filled.json` 中 `derived: true`，并在 `note` 中说明依据；不会伪装成资料原文。

### 8.5 空字段原因

| 原因 | 含义 | 例子 |
|---|---|---|
| `资料缺失` | 资料包里没有可抽取的依据 | 成立日期无 filing 标签、缺 EIN |
| `需客户确认` | 需要客户回答 / 决定的问题 | `c014` 是否有共同债务人、`c015` 共同债务人信息、`c018` 是否涉及担保人、`c019` 担保人信息 |
| `不适用` | 对当前申请结构不适用 | 单一成员时的 Owner #2 字段、其他部门 / 商号字段 |

规则写在 `mapping.json.empty_reason_rules`：先按具体字段，再按 PDF 章节，最后默认 `资料缺失`。条件性问题在没有客户确认前归入 `需客户确认`，不替客户判断「不适用」。

---

## 9. 填表实现（FR-5）

### 9.1 为什么必须先清空样表

目标 PDF 虽然叫 Fillable，但实际预填了**另一家公司的样表值**（含「会变动」标记）。如果直接写入，会出现脏数据串户。清空必须同时处理两层：

1. **字段值 `/V`**：置 `null`。PyMuPDF 对空字符串不会写回 `/V`，所以不能只写 `""`。
2. **外观流 `/AP/N`**：清空内容。否则视觉上仍显示旧文字，渲染预览还能抽到这些字。

写入时用 `widget.update()` 重建已填字段外观，未填字段保持空白。输出仍是可编辑 AcroForm。

### 9.2 只写有依据的字段

- 字段必须有映射规则；
- 档案路径必须存在且值非空；
- 转换后为空（例如地址复合节点缺城市行）也视为没有依据，留空；
- 留空字段写入 `empty.json`，原因落在三类之一。

### 9.3 截断

- 上限 = `min(配置 maxlen, PDF 字段 MaxLen)`；
- 超长时截断并写入 `filled.json.truncated`：字段 ID、原长度、截断后长度、前 40 字符预览；
- 预览不含完整敏感号码。

### 9.4 输出仍是可编辑 PDF

- 真实包输出 11 页、166 个可编辑 widget；
- 未填字段为空，不是把值画成静态文字；
- 填表报告与 PDF 字段一一对应。

### 9.5 `filled.json` 单条示例

```json
{
  "field_id": "b019",
  "page": 2,
  "value": "LOS ANGELES, CA 90015, USA",
  "source": {
    "file": "...EIN.pdf + ...公司章程.pdf",
    "locator": "composite"
  },
  "derived": true,
  "transform": "city_state_zip_country",
  "confidence": 0.8,
  "note": "derived from US state of formation"
}
```

---

## 10. 安全与隐私（FR-6）

- **SSN / 证件号掩码**：档案、`filled.json`、`run.log`、输出 PDF 一律只留后四位，如 `***-**-6773`。
- **格式兼容**：`123-45-6789`、`123456789`、`123 45 6789` 都能识别并掩码。
- **只在真正改写时标 `masked: true`**：不会出现「标了 masked 但档案里还是全号」。
- **冲突候选也掩码**：`alternatives` 里的 SSN 不会漏出完整号码。
- **日志不含完整证件号**：逐文件日志只记文件名、类型、解析方式、耗时、状态。
- **本地处理**：不联网、不上传、不调用第三方 OCR / LLM 服务。
- **不抽取无关敏感信息**：邮箱电话文件里的密码字段不进入档案、不写日志、不输出。
- **来源可追溯**：每个已填值的 `source.file` 都能在资料包 / 模板里找到同名文件，回归测试逐个校验。

---

## 11. 错误处理与可观测性

| 场景 | 行为 |
|---|---|
| 资料包目录不存在 | 退出码 2，明确报错，不生成 PDF |
| 模板 PDF 不存在 | 退出码 2，明确报错，不生成 PDF |
| 资料包为空 / 无支持文件 | 退出码 3，不生成空白 PDF |
| 单个 PDF 损坏 | 该文件 `status=failed`，记录异常类型与消息；整批继续 |
| 扫描 PDF 无 OCR 引擎 | `method=ocr/skipped(no-engine)`，`status=skipped`；不编造字段 |
| 字段无映射 / 无值 | 写入 `empty.json`，带字段标签与原因 |
| 超长值 | 截断并记录，不静默丢弃 |

日志格式：

```text
2026-11-30 23:47:15 | INFO | [FR-1] 文件名 | 类型=pdf | 解析=text_pdf | 3.9ms | ok
2026-11-30 23:47:15 | INFO | [FR-3] 档案生成完成，共 25 个有值档案字段（含地址子项）
2026-11-30 23:47:15 | INFO | [FR-5] 写入 31/166 个字段，留空 135 个
2026-11-30 23:47:15 | INFO | [FR-6] 敏感字段已掩码: ['b013']
```

> 说明：`25` 是档案里的有值叶子节点数（含地址子项）；`31` 是 PDF 已填字段数。一个档案值可能映射到多个 PDF 字段（例如姓名同时用于 `c001` / `c006` / `j013`），所以两个数字不同。

---

## 12. 测试体系

### 12.1 一键回归

```bash
cd form_filler_agent
python tests/run_all_tests.py
```

| 测试 | 内容 | 结果 |
|---|---|---|
| 真实资料包 | BrightCrate / 加州 LLC（题目样例） | 文档 §4 的 31 个预期字段逐个核对通过 |
| 假资料包 | Northwind Harbor / 纽约 LLC，公司名、州、EIN、地址、人名、电话全部不同 | 30 填 / 136 空 |
| 来源可追溯 | 每个已填值的 `source.file` 都要能在资料包 / 模板里找到同名文件 | 31/31 命中，且 ≥ 25 验收线 |
| 超长截断 | 90 字符公司名 + 超长街道 | 2 处截断已记录 |
| 字段元数据 | `b019` 置信度 / 派生、`j012` 运行日期、`c008` 推定来源 | 均已标注 |
| 冲突保留 | 同 ZIP 下 "LOS AGENELS" 笔误 | 候选保留在 `alternatives` |
| 通用冲突保留 | 两个 EIN / 两个街道 / 两个城市 | EIN、街道、城市均保留 `alternatives` |
| 冲突取多数 | 笔误排在第一个文件，正确写法出现两次 | 主值取多数写法，笔误仍留在 `alternatives` |
| SSN 掩码 | 无连字符输入 `123456789` | 档案中仍为 `***-**-6789`，`masked=true` |
| 扫描 PDF 判定 | 无文本层 PDF | 走 OCR 或明确 `ocr/skipped`，不冒充 `text_pdf` |
| 空字段原因 | 135 条必须落在文档三类 | 资料缺失 / 需客户确认 / 不适用；条件字段归入需客户确认 |
| 刁钻格式包 | FL 州 / 公司名跨行 / 日期 "September 9, 2026" / 文件名不含 ssn | 22 填 / 144 空 |
| 残缺边界包 | 缺 EIN、缺 SSN、坏 PDF、Inc 类型 | 20 填 / 146 空 |
| FR-1 忽略规则 | 资料包里放 `__MACOSX/._*.pdf` 与 `.DS_Store` | 不进入解析列表 |
| 无标签日期 | 章程无 `Date Filed`，另有 DOB 与打印日期 | `b006` / `b007` 留空，不拿裸日期顶替 |
| 非 LLC / PO Box | Massachusetts 股份公司章程，地址只给 `PO BOX 991`，未写 principal office | `b003=CORPORATION (MA)`；`b017`、`b020` 留空 |
| 错误路径 | 资料包不存在 | 非零退出、不产出 PDF |

测试产物目录与正式交付目录隔离：跑回归不会覆盖 `form_filler_agent/output/`。

### 12.2 独立自测

`../_selftest/gen_and_check.py` 用 5 组与仓库 fixture 完全不同的资料包做独立验证：

| 包 | 特点 | 结果 |
|---|---|---|
| P1 德州 LLC | 换标签写法（`File Number:` / `Date of Formation:` / ISO 日期 / `(469) 555-0177`） | 28 填 |
| P2 麻省股份公司 | `COMMONWEALTH OF MASSACHUSETTS`、`Corporation`、`President`、多股东 | 27 填 |
| P3 只有图片和坏文件 | 假图片、空 PDF、坏 PDF、CSV、`.DS_Store` | 4 填，其余留空 |
| P4 两个 EIN + 两个地址冲突 | 公司名带 `&` / `'`，跨文档冲突 | 30 填，冲突候选保留 |
| P5 极简资料包 | 只有 EIN 通知 + 电话，地址只给 PO Box | 10 填；`b017` / `b020` 留空 |

核对两件事：

1. 期望值命中（该填的填对）；
2. 防编造——每个已填值要么能在它自己声明的来源文件里找到原文，要么属于白名单里的派生 / 场景推定字段。

### 12.3 为什么这能证明没有对着样例调参

- 假资料包由脚本现场生成，公司名、州、注册编号、EIN、地址、人名全部不同；
- 自测包使用不同的标签写法、日期格式、电话格式、州全称、公司类型；
- 断言直接检查 `filled.json` 的值和 `source.file`，不是只检查「有没有输出」；
- 边界包专门验证「读不到就留空」，而不是用默认值凑数。

---

## 13. 真实包运行结果

```text
[FR-1] 发现 10 份文件
[FR-3] 档案生成完成，共 25 个有值档案字段（含地址子项）
[FR-4] 载入映射配置 31 条规则
[FR-5] 写入 31/166 个字段，留空 135 个
[FR-6] 敏感字段已掩码: ['b013']
完成，耗时 0.15s
```

| 指标 | 结果 |
|---|---|
| 资料文件 | 10 份（3 份文本 PDF、2 份 TXT、5 张图片） |
| PDF 字段总数 | 166（11 页，可编辑 AcroForm） |
| 已填字段 | 31 |
| 留空字段 | 135 |
| 敏感字段 | `b013` 已掩码为 `***-**-6773` |
| 来源可追溯 | 31/31 |
| 输出 | PDF + `filled.json` + `empty.json` + `run.log` + `company_profile.json` |

关键结果：

- 公司名、实体类型、注册编号、成立日期、EIN、CBP 编号、地址、联系人姓名 / 职务 / 邮箱 / 电话均命中；
- `b007` 经营年数 = 0（2026 年成立，填表年 2026）；
- 地址冲突候选保留（`LOS AGENELS` 笔误、历史地址等）；
- 5 张图片因当前环境无 OCR 引擎标为 `ocr/skipped`，不编造内容；关键字段已由文本文件覆盖。

---

## 14. 已知边界与设计取舍

### 14.1 识别边界

- **无 OCR 引擎时不识别图片和扫描 PDF**：有引擎时扫描 PDF 会逐页 OCR；本批关键字段不依赖图片。
- **成立日期只认 filing 标签**：没有 `Date Filed` / `Filed` / `File Date` 就留空，不拿裸日期（可能是 DOB、打印日）顶替。
- **实体类型、职务取不到就留空**：不用 `LLC` / `Member` 兜底。
- **`b017` 只收真实门牌号**：`PO BOX` 不算物理街道地址。
- **`b020` 地址类型**：只有资料写明 `principal office` 才推 `Office`，否则留空待客户确认。
- **`b009` / `j010` 是场景推定**：`b009`（Importer）按 customs bond 客户申请场景推定；`j010`（确认属实）按 demo 置 Yes，真实场景需客户签署。两者来源写模板字段标签，`note` 说明是推定，不伪装成资料抽取。
- **约 135 个字段留空**：原因严格落在文档三类，每条带字段标签，见 `empty.json`。

### 14.2 格式与显示

- 参考值中的大小写 / 破折号是文档展示格式；实现按表单惯例统一大写（FR-2 允许必要的大写格式调整），语义一致。
- 邮箱保留原文大小写，不做 `upper`，避免邮箱被改写。
- `c009` / `j011` 使用 `姓名 - 职务` 的组合格式；职务无依据时只填姓名，不补推定职务。

### 14.3 冲突策略的代价

- 地址、公司名等按字段全局聚合，`alternatives` 可能包含其他文档中的地址或历史写法；
- 主值取多数写法，不保证一定是「最新」地址；
- 这是刻意选择：优先保留证据、交人工定稿，而不是自动丢弃或自动决策。

### 14.4 模板与映射

- 当前字段 ID 对应这份 11 页 166 字段的申请表；
- 换模板需要更新 `mapping.json` 的 `field_id` 和 `maxlen`，识别与档案逻辑不需要改；
- 换行业 / 换资料格式时，识别规则可能需要补充标签和后缀表。

### 14.5 为什么不用 LLM

- 本任务资料量小、字段结构明确，规则 + 标签抽取可解释、可测试、可复现；
- 本地处理满足隐私要求，不需要把客户资料上传；
- LLM 可以作为后续「非结构化补充识别」的可选模块，但需要单独的隐私评审、提示词版本管理和人工复核；
- 当前方案的目标是「不编造、可追溯、可验收」，不是追求最高召回率。

---

## 15. 二面讲解提纲（Q&A）

### Q1：为什么用 `mapping.json`，而不是把字段写死在代码里？

字段映射是配置，不是逻辑。换模板、调字段、加转换规则只改 JSON；代码只负责「按路径取值 + 执行转换」。这样也方便评审逐条核对 31 条规则。

### Q2：怎么保证不编造？

三层约束：

1. 识别阶段只从原文标签抽取，读不到就 `null`；
2. 填表阶段只写「有映射 + 有值 + 转换后非空」的字段；
3. 测试阶段对每个已填值反查来源文件，并专门构造残缺包验证该留空的字段确实留空。

### Q3：同一字段出现多个值怎么办？

按 FR-3 保留全部候选：主值取出现次数最多的写法（并列取首次），其余进入 `alternatives`，带来源、次数、置信度。不自动丢弃，交人工定稿。

### Q4：为什么清空样表要清两层？

因为 PDF 表单的值有两层：`/V` 是字段值，`/AP/N` 是外观流。只清 `/V`，视觉上还会显示旧文字；只清外观流，字段值还在。PyMuPDF 对空字符串不会写回 `/V`，所以直接把 `/V` 置 `null`，再把外观流内容清空。

### Q5：敏感信息怎么处理？

SSN / 证件号只留后四位；档案、报告、日志、PDF 都不出现完整号码；无连字符 / 空格分隔也能识别并掩码；冲突候选同样掩码；全程本地处理，不上传第三方。

### Q6：怎么证明识别逻辑没有对着样例调参？

仓库内假资料包和仓库外 5 组自测包都使用完全不同的公司名、州、EIN、地址、人名、标签写法；断言检查值是否命中、来源是否真实、该留空的是否留空，而不是只检查「有没有输出」。

### Q7：如果换一家公司 / 换一个州 / 换模板？

- 换公司 / 州：识别规则按标签和州全称表工作，不需要改代码；
- 换模板：更新 `mapping.json` 的字段 ID 与 `maxlen`；
- 换资料格式：补充标签模式、街道后缀、州表等识别规则，并加对应测试。

### Q8：没有 OCR 引擎怎么办？

图片和扫描 PDF 标 `ocr/skipped(no-engine)`，不产出字段值，也不编造内容；文本 PDF / TXT 主路径不受影响。装了 `pytesseract` + `Pillow` + 系统 tesseract 后，扫描 PDF 会逐页 OCR。

### Q9：为什么不做和样表的自动比对？

需求文档 §1.2 明确写了「不做与样表的自动比对」。这个功能既超出范围，也容易把样表里的另一家公司数据带进报告；已整体删除。

### Q10：31 和 25 为什么不一样？

25 是 `company_profile.json` 里有值的叶子节点数（含地址子项）；31 是 PDF 已填字段数。一个档案值可能映射到多个 PDF 字段，例如姓名同时用于 `c001` / `c006` / `j013`，姓名 + 职务用于 `c009` / `j011`。日志已改成明确写「档案字段」，避免混淆。

### Q11：最大的局限是什么？下一步做什么？

- OCR 只做兜底，没有做版面分析和字段级 OCR 校验；
- 地址冲突候选按字段聚合，可能带入历史地址，需要人工定稿；
- 置信度是规则先验，不是校准后的概率；
- 下一步可以做：OCR 结果置信度、地址块绑定、客户确认工作流、模板版本管理、审计日志。

### Q12：现场怎么演示？

```bash
cd form_filler_agent
python tests/run_all_tests.py
python agent.py --package "../2026092404BrightCrate Global LLC" \
  --template "../Customs_Bond_Client_Application_Fillable.pdf" --outdir output
```

演示时打开 `output/filled.json` 看「值 + 来源 + 派生」、`empty.json` 看三类原因、`company_profile.json` 看冲突候选，最后打开 PDF 确认可编辑、样表旧值已清空。

---

## 16. 审计修复记录（可讲）

本轮按需求文档和代码审计做了以下修复：

1. **删除 `--source-form` 功能**：文档 §1.2 明确不做样表自动比对；代码、配置、文档、测试、临时产物全部清理。
2. **通用冲突保留**：公司名、注册编号、成立日期 / 州、EIN、街道、城市、SSN、邮箱、电话都保留 `alternatives`；主值按多数票，不丢候选。
3. **SSN 掩码修复**：新增共享 `sensitive.py`，无连字符 / 空格分隔的 9 位号码同样掩码；`masked` 只在真正改写时为 `true`。
4. **扫描 PDF OCR 兜底**：无文本层 PDF 不再冒充 `text_pdf`；有引擎逐页 OCR，无引擎明确 `ocr/skipped`。
5. **字段元数据补全**：`b019` 组合置信度与派生标记、`b004` / `c008` 派生标记、`j012` 运行日期置信度均已标注。
6. **空字段原因修正**：`c014` / `c015` / `c018` / `c019` 等条件性问题归入「需客户确认」，不替客户判断「不适用」。
7. **日志计数修正**：档案有值字段改为递归统计叶子节点（含地址子项），日志显示 25，与 PDF 的 31 个已填字段区分说明。
8. **测试与交付隔离**：回归测试写到 `tests/real_output/`，不再覆盖正式 `output/`。
9. **依赖锁定**：`pymupdf==2.2`，避免 AcroForm 行为随版本漂移。

---

## 17. 交付清单

- [x] 源码：`agent.py` / `recognizer.py` / `sensitive.py` / `filler.py`
- [x] 映射配置：`mapping.json`
- [x] 真实运行产物：`output/` 下 PDF + `filled.json` + `empty.json` + `run.log` + `company_profile.json`
- [x] 一页说明：`ONE_PAGER.md`
- [x] 回归测试：`tests/run_all_tests.py` 全部通过
- [x] 独立自测：`../_selftest/gen_and_check.py` 全部通过
