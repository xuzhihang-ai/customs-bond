"""边界测试：残缺资料 / 冲突值 / 格式变体，验证不编造与单文件容错。"""
from pathlib import Path
from datetime import date
import json
import sys

import pymupdf

# 与 agent.py 一致：中文输出统一 utf-8，供 run_all_tests.py 按 utf-8 捕获。
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import recognizer
import filler

BASE = Path(__file__).resolve().parent / "edge_package"
BASE.mkdir(exist_ok=True)


def pdf_at(dirpath, name, text):
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((40, 50), text, fontsize=9)
    d.save(dirpath / name)
    d.close()


def pdf(name, text):
    pdf_at(BASE, name, text)


# 残缺包：没有 EIN、没有 SSN、章程里地址有两种拼写（冲突）
pdf("articles.pdf", """ENTITY: Cascade Ridge Ventures Inc
STATE OF WASHINGTON
File No. W20240112233
Entity Name: Cascade Ridge Ventures Inc
Entity Type: Inc - WA
Date Filed: 01/22/2024
Initial Street Address of Principal Office of LLC
712 MARKET ST
SEATTLE, WA 98101
Agent Name: ANDERSON LEE GRANT
One Manager
""")
pdf("notice.pdf", """Initial Business Filing Approved
Entity Name: Cascade Ridge Ventures Inc
Entity Type: Inc - WA
Entity No.: W20240112233
Date Filed: 01/22/2024
712 MARKET ST
SEATTLE, WA 98101
""")
(BASE / "contact.txt").write_text(" cousin.lease@example.org \n\n2065557788\n", encoding="utf-8")
(BASE / "broken.pdf").write_bytes(b"%PDF-1.4 this is not a valid pdf")  # 单文件失败

recs = [recognizer.read_file(i) for i in recognizer.traverse(BASE)]
print("== 文件解析 ==")
for r in recs:
    print(f"  {r['rel']}: {r['status']} / {r['method']}")

profile = recognizer.build_profile(recs, date.today())
print("== 关键字段 ==")
for sec in ("company", "person", "contact", "documents"):
    for k, v in profile[sec].items():
        val = v.get("value") if isinstance(v, dict) else v
        if sec in ("company", "person") and val is not None:
            print(f"  {sec}.{k}: {val!r}")

# 断言：不编造
assert profile["company"]["ein"] is None, "不应编造 EIN"
assert profile["person"]["ssn"] is None, "不应编造 SSN"
assert profile["company"]["legal_name"]["value"] == "Cascade Ridge Ventures Inc"
assert profile["company"]["formation"]["value"] == "WA"
assert profile["company"]["registration_number"]["value"] == "W20240112233"
assert profile["company"]["address"]["street"]["value"] == "712 MARKET ST"
assert profile["company"]["address"]["city_state_zip"]["value"] == "SEATTLE, WA 98101"
assert profile["contact"]["email"]["value"] == "cousin.lease@example.org"
assert any(r["status"] == "failed" for r in recs), "坏文件应被记录为失败但不中断"

mapping = json.loads((Path(__file__).resolve().parent.parent / "mapping.json").read_text(encoding="utf-8"))
TPL = Path(__file__).resolve().parent.parent.parent / "Customs_Bond_Client_Application_Fillable.pdf"
out = BASE.parent / "edge_output"
out.mkdir(exist_ok=True)
report = filler.fill(TPL, profile, mapping, out / "filled.pdf")
vals = {x["field_id"]: x["value"] for x in report["filled"]}
print(f"== 填表: {report['filled_count']} 填 / {report['empty_count']} 空 ==")
assert "b010" not in vals, "EIN 字段必须留空"
assert "b013" not in vals, "SSN 字段必须留空"
assert vals["b001"] == "CASCADE RIDGE VENTURES INC"
assert "b011" not in vals, "EIN 缺失时 CBP 派生值必须留空，不得编造"
print("PASS: 残缺资料不编造、坏文件不中断、冲突资料按证据抽取")

# ---- FR-1：__MACOSX 与 .DS_Store 必须被忽略 ----
(BASE / "__MACOSX").mkdir(exist_ok=True)
(BASE / "__MACOSX" / "._articles.pdf").write_bytes(b"%PDF-1.4 mac resource fork")
(BASE / ".DS_Store").write_bytes(b"\x00\x00")
rels = [i["rel"] for i in recognizer.traverse(BASE)]
assert not any(r.startswith("__MACOSX") or r.endswith(".DS_Store") or "/._" in r
               for r in rels), f"应忽略 mac 元数据: {rels}"
print(f"PASS FR-1: 忽略 __MACOSX / .DS_Store，实际解析 {len(rels)} 份")

# ---- 无 filing 标签：成立日期留空，不拿裸日期或 DOB 顶替 ----
NODATE = BASE.parent / "nodate_package"
NODATE.mkdir(exist_ok=True)
pdf_at(NODATE, "articles.pdf", """ENTITY: Silver Fir Import LLC
STATE OF WASHINGTON
Entity Name: Silver Fir Import LLC
Entity Type: Limited Liability Company - WA
Document No.: S20261234567
2200 FOURTH AV
SEATTLE, WA 98121
One Manager
Counter copy printed 09/09/2026
""")
(NODATE / "id.txt").write_text("MOORE\nJANE ALICE\nWA\nSSN: 111-22-3333\nDOB: 05/06/1980\n",
                               encoding="utf-8")
nd = recognizer.build_profile([recognizer.read_file(i) for i in recognizer.traverse(NODATE)],
                              date.today(), TPL)
assert nd["company"]["formation_date"] is None, "无 Date Filed 标签时不得把裸日期当成立日期"
nd_vals = {x["field_id"]: x["value"] for x in
           filler.fill(TPL, nd, mapping, out / "nodate_filled.pdf")["filled"]}
assert "b006" not in nd_vals and "b007" not in nd_vals, "b006/b007 应随成立日一起留空"
print("PASS 无标签日期: b006/b007 留空，未把 DOB 或打印日当成立日期")

# ---- 非 LLC 类型 / 只有 PO Box / 无 principal office 证据 ----
CORP = BASE.parent / "corp_package"
CORP.mkdir(exist_ok=True)
pdf_at(CORP, "articles.pdf", """COMMONWEALTH OF MASSACHUSETTS
ARTICLES OF INCORPORATION
Entity Name: Bay State Robotics Inc
Entity Type: Corporation
Entity No.: C2233445566
Date Filed: 03/05/2026
PO BOX 991
CAMBRIDGE, MA 02139
""")
cp = recognizer.build_profile([recognizer.read_file(i) for i in recognizer.traverse(CORP)],
                              date.today(), TPL)
assert cp["company"]["entity_type"]["value"] == "Corporation (MA)", "非 LLC 也要按证据补注册州"
assert cp["company"]["address"]["street"] is None, "PO Box 不是街道地址"
cp_vals = {x["field_id"]: x["value"] for x in
           filler.fill(TPL, cp, mapping, out / "corp_filled.pdf")["filled"]}
assert cp_vals["b003"] == "CORPORATION (MA)"
assert "b017" not in cp_vals, "b017 要求物理地址，PO Box 必须留空"
assert "b020" not in cp_vals, "资料没写 principal office 时不得默认地址类型是 Office"
print("PASS 非LLC/PO Box: 类型补州有据，b017/b020 按证据留空")

# ---- 同 ZIP 冲突：主值取多数写法，而不是文件顺序里的首次命中 ----
MAJ = BASE.parent / "majority_package"
MAJ.mkdir(exist_ok=True)
pdf_at(MAJ, "first.pdf", """Entity Name: Majority Test LLC
Entity Type: Limited Liability Company - CA
File No. C9988776655
X1 FIRST ST
LOS AGENELS, CA 90015
""")
pdf_at(MAJ, "second.pdf", """IRS Notice
Employer ID Number 12-3456789
X1 FIRST ST
LOS ANGELES, CA 90015
X1 FIRST ST
LOS ANGELES, CA 90015
""")
maj = recognizer.build_profile([recognizer.read_file(i) for i in recognizer.traverse(MAJ)],
                               date.today())
csz = maj["company"]["address"]["city_state_zip"]
assert csz["value"] == "LOS ANGELES, CA 90015", "主值应取出现最多的写法，而非笔误"
assert any(a["value"] == "LOS AGENELS, CA 90015" for a in csz["alternatives"]), "少数写法仍要保留"
print("PASS 冲突取多数: 主值 = LOS ANGELES, CA 90015，笔误进 alternatives")
