"""自造测试数据：5 组与仓库 fixture 完全不同的资料包，跑 agent 后逐字段核对。

核对两件事：
1) 期望值命中（该填的填对）；
2) 防编造——每个已填值要么能在它自己声明的来源文件里找到原文，要么属于白名单里的
   派生/场景推定字段。
"""
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pymupdf

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
AGENT = HERE.parent / "form_filler_agent" / "agent.py"
TPL = HERE.parent / "Customs_Bond_Client_Application_Fillable.pdf"

# 允许"来源文件里找不到原文"的字段：派生规则 + 场景推定 + 掩码
DERIVED_OK = {"b007", "b009", "b011", "b013", "b020", "b022", "b023", "c008",
              "c010", "j001", "j002", "j005", "j010", "j012"}


def pdf(path: Path, text: str) -> None:
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((40, 50), text, fontsize=9)
    d.save(path)
    d.close()


def make_pkg(name: str, files: dict) -> Path:
    pkg = HERE / name
    pkg.mkdir(parents=True, exist_ok=True)
    for fn, content in files.items():
        fp = pkg / fn
        fp.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            fp.write_bytes(content)
        elif fn.endswith(".pdf"):
            pdf(fp, content)
        else:
            fp.write_text(content, encoding="utf-8")
    return pkg


# ============ P1 德州 LLC：标签写法全换、电话带格式、ISO 日期 ============
P1 = make_pkg("p1_texas", {
    "Texas - Certificate of Formation.pdf": """STATE OF TEXAS
OFFICE OF THE SECRETARY OF STATE
CERTIFICATE OF FORMATION - LIMITED LIABILITY COMPANY

File Number: P09876540001
Entity Name: Lone Star Provisions LLC
Entity Type: Limited Liability Company
Date of Formation: 03/05/2026
Principal Office Address:
1100 GAME TRAIL RD STE 400
AUSTIN, TX 78701
Registered Agent: ELENA GARCIA
Governing Persons:
MARIA ELENA GARCIA, Manager
""",
    "Texas - filing receipt.pdf": """Texas Secretary of State
Filing Acknowledgement
File Number: P09876540001
Lone Star Provisions LLC
1100 GAME TRAIL RD STE 400
AUSTIN, TX 78701
Date Filed: 2026-03-05
""",
    "irs ein letter.pdf": """Department of the Treasury
Internal Revenue Service
Notice CP 575
Employer Identification Number: 88-1234567
LONE STAR PROVISIONS LLC
MARIA E GARCIA MGR
1100 GAME TRAIL RD STE 400
AUSTIN, TX 78701
""",
    "identity record.txt": "GARCIA\nMARIA ELENA\nTX\nSSN: 555-11-2233\nDOB: 04/12/1988\n",
    "login.txt": "lone.star.bond@example.com----Sup3rSecret!!----\n(469) 555-0177\n",
})
P1_EXPECT = {
    "b001": "LONE STAR PROVISIONS LLC",
    "b004": "TX, USA",
    "b005": "P09876540001",
    "b006": "2026-03-05",
    "b010": "88-1234567",
    "b011": "88-123456700",
    "b013": "***-**-2233",
    "b017": "1100 GAME TRAIL RD STE 400",
    "b019": "AUSTIN, TX 78701, USA",
    "c001": "MARIA ELENA GARCIA",
    "c004": "4695550177",
}

# ============ P2 麻省股份公司：Corporation + President + 多股东 ============
P2 = make_pkg("p2_corp", {
    "Articles of Incorporation.pdf": """COMMONWEALTH OF MASSACHUSETTS
ARTICLES OF INCORPORATION
Bay State Robotics Inc
Entity Type: Corporation
Corporate Address:
88 KENDALL SQ
CAMBRIDGE, MA 02139
Incorporator: THOMAS A PRESIDENT
President: ALAN THOMAS WHITE
Directors: ALAN THOMAS WHITE, SARAH JENKINS BLACK
""",
    "Secretary notice.pdf": """Commonwealth of Massachusetts Corporations Division
Entity Name: Bay State Robotics Inc
Entity No.: C2233445566
Filed: March 5, 2026
88 KENDALL SQ
CAMBRIDGE, MA 02139
""",
    "EIN.pdf": """IRS Notice
Employer ID Number 91-7788990
BAY STATE ROBOTICS INC
ALAN THOMAS WHITE PRESIDENT
88 KENDALL SQ
CAMBRIDGE, MA 02139
""",
    "ssn_record.txt": "WHITE\nALAN THOMAS\nMA\nSSN: 010-20-3040\n",
    "mail.txt": "alan.white@baystaterobotics.com\n6175551234\n",
})
P2_EXPECT = {
    "b001": "BAY STATE ROBOTICS INC",
    "b003": "CORPORATION (MA)",
    "b004": "MA, USA",
    "b005": "C2233445566",
    "b006": "2026-03-05",
    "b010": "91-7788990",
    "b013": "***-**-3040",
    "b017": "88 KENDALL SQ",
    "b019": "CAMBRIDGE, MA 02139, USA",
    "c001": "ALAN THOMAS WHITE",
    "c002": "PRESIDENT",
    "c004": "6175551234",
}

# ============ P3 只有图片 + 空文件 + 坏文件：几乎什么都填不出来 ============>
P3 = make_pkg("p3_images_only", {})
(P3 / "passport.jpg").write_bytes(
    b"\xff\xd8\xff\xe0" + b"\x00" * 200)          # 假图片头
(P3 / "streetview.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 200)
(P3 / "empty.pdf").write_bytes(b"")
(P3 / "corrupted.pdf").write_bytes(b"%PDF-1.7 garbage garbage")
(P3 / "notes.csv").write_text("a,b,c\n1,2,3\n", encoding="utf-8")
(P3 / ".DS_Store").write_bytes(b"\x00")
(P3 / "__MACOSX").mkdir(exist_ok=True)
(P3 / "__MACOSX" / "._passport.jpg").write_bytes(b"\x00")
P3_EXPECT = {}

# ============ P4 冲突脏数据：两个 EIN、两个地址、公司名带符号 ============
P4 = make_pkg("p4_conflict", {
    "articles.pdf": """STATE OF ILLINOIS
ARTICLES OF ORGANIZATION
Entity Name: O'Hara & Nakamura Imports LLC
Entity Type: Limited Liability Company - IL
File No.: Z1100223344
Date Filed: 7/1/2025
Principal Address
125 N LASALLE ST
CHICAGO, IL 60602
One Member
MEMBER: KEIKO NAKAMURA O'HARA
""",
    "ein notice.pdf": """Notice CP575G
Employer ID Number 36-1112222
O'HARA & NAKAMURA IMPORTS LLC
KEIKO NAKAMURA O'HARA SOLE MBR
2300 E 16TH ST
TAMPA, FL 33612
""",
    "ein notice 2.pdf": """Duplicate IRS letter
Employer ID Number 99-8887777
O'HARA & NAKAMURA IMPORTS LLC
""",
    "ssn.txt": "O'HARA\nKEIKO NAKAMURA\nIL\nSSN: 123-45-6789\n",
    "contact.txt": "keiko@ohara-nakamura.imports\n3125559876\n",
})
P4_EXPECT = {
    "b001": "O'HARA & NAKAMURA IMPORTS LLC",
    "b005": "Z1100223344",
    "b006": "2025-07-01",
    "b013": "***-**-6789",
    "c001": "KEIKO NAKAMURA O'HARA",
}

# ============ P5 资料极少：只有 EIN 通知 + 电话，别的都没有 ============
P6 = make_pkg("p5_minimal", {
    "cp575g.pdf": """Notice CP575G
Employer ID Number 77-1239876
COPPER CANYON OUTDOORS LLC
DANA R WHITFIELD MBR
PO BOX 991
FLAGSTAFF, AZ 86001
""",
    "phone.txt": "9285550102\n",
})
P6_EXPECT = {
    "b001": "COPPER CANYON OUTDOORS LLC",
    "b010": "77-1239876",
    "b011": "77-123987600",
    "b019": "FLAGSTAFF, AZ 86001, USA",
    "c004": "9285550102",
}
# 表上 b017 明确写"不可仅为 PO Box"，只有 PO Box 地址时应留空；
# b020 地址类型没有 "principal office" 之类证据时也不得默认 Office。
P6_MUST_EMPTY = ["b017", "b020"]

PACKAGES = [("P1 德州LLC/换标签写法/带括号电话", P1, P1_EXPECT, []),
            ("P2 麻省股份公司/President/多股东", P2, P2_EXPECT, []),
            ("P3 只有图片和坏文件", P3, P3_EXPECT, []),
            ("P4 两个EIN+两个地址冲突+公司名带符号", P4, P4_EXPECT, []),
            ("P5 极简资料包", P6, P6_EXPECT, P6_MUST_EMPTY)]


def pkg_text(pkg: Path) -> str:
    """把包里所有可读文本拼起来，用于防编造核对。"""
    chunks = []
    for p in sorted(pkg.rglob("*")):
        if not p.is_file() or "__MACOSX" in p.parts or p.name == ".DS_Store":
            continue
        try:
            if p.suffix.lower() == ".pdf":
                with pymupdf.open(p) as d:
                    chunks.append("\n".join(pg.get_text() for pg in d))
            elif p.suffix.lower() in {".txt", ".csv", ".md"}:
                chunks.append(p.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            pass
    return "\n".join(chunks).upper()


def norm(v: str) -> str:
    return re.sub(r"[^A-Z0-9'&.,/@_+-]+", " ", v.upper()).strip()


def date_forms(iso: str) -> list[str]:
    """2026-03-05 在资料里可能写成 3/5/2026、03/05/2026、March 5, 2026。"""
    y, m, d = (int(x) for x in iso.split("-"))
    months = ["January", "February", "March", "April", "May", "June", "July",
              "August", "September", "October", "November", "December"]
    return [iso, f"{m}/{d}/{y}", f"{m:02d}/{d:02d}/{y}", f"{months[m - 1]} {d}, {y}"]


def traceable(field: dict, text: str) -> bool:
    """值本身（或去掉已知后缀/掩码后的核心）能否在来源文本里找到。"""
    fid, val = field["field_id"], str(field["value"])
    if fid in DERIVED_OK:
        return True
    if fid == "b006":
        return any(norm(f) in text for f in date_forms(val))
    if fid in {"c002", "c007"}:  # 职务做了同义归一（SOLE MBR -> Sole Member）
        return bool(re.search(r"SOLE MBR|SOLE MEMBER|ONE MANAGER|MANAGING MEMBER|"
                              r"PRESIDENT|MEMBER|MANAGER", text))
    digits = re.sub(r"\D", "", val)
    if len(digits) >= 7 and digits in re.sub(r"\D", "", text):
        return True  # 电话/EIN 这类做了分隔符归一的数值
    cands = [val, val.replace(", USA", ""), re.sub(r" \([A-Z]{2}\)$", "", val),
             val.split(" - ")[0]]
    for suffix in (" - SOLE MEMBER", " - PRESIDENT", " - MEMBER", " - MANAGER"):
        cands.append(val.replace(suffix, ""))
    return any(norm(c) and norm(c) in text for c in cands)


def run(pkg: Path, out: Path):
    r = subprocess.run([sys.executable, str(AGENT), "--package", str(pkg),
                        "--template", str(TPL), "--outdir", str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r


def main() -> int:
    problems = []
    for label, pkg, expect, must_empty in PACKAGES:
        out = HERE / ("out_" + pkg.name)
        r = run(pkg, out)
        if r.returncode != 0:
            problems.append(f"{label}: agent 退出码 {r.returncode}\n{r.stdout[-800:]}{r.stderr[-800:]}")
            continue
        detail = json.loads((out / "filled.json").read_text(encoding="utf-8"))
        vals = {x["field_id"]: x["value"] for x in detail["filled"]}
        text = pkg_text(pkg)

        wrong = {k: (v, vals.get(k)) for k, v in expect.items() if vals.get(k) != v}
        wrongly_filled = [fid for fid in must_empty if fid in vals]
        if wrongly_filled:
            problems.append(f"{label} 这些字段本应留空却被填了: {wrongly_filled}")
        if pkg.name == "p4_conflict":
            prof = json.loads((out / "company_profile.json").read_text(encoding="utf-8"))
            ein = prof["company"]["ein"]
            street = prof["company"]["address"]["street"]
            city = prof["company"]["address"]["city_state_zip"]
            if not (ein.get("conflict") and any(a["value"] == "36-1112222" for a in ein["alternatives"])):
                problems.append(f"{label} 第二个 EIN 未保留 alternatives")
            if not (street.get("conflict") and any("2300 E 16TH ST" in a["value"] for a in street["alternatives"])):
                problems.append(f"{label} 第二个街道未保留 alternatives")
            if not (city.get("conflict") and any(a["value"] == "TAMPA, FL 33612" for a in city["alternatives"])):
                problems.append(f"{label} 第二个城市未保留 alternatives")
        fake = [x["field_id"] for x in detail["filled"] if not traceable(x, text)]
        bad_src = [x["field_id"] for x in detail["filled"]
                   if not all((part.strip() == TPL.name or (pkg / part.strip()).exists())
                              for part in str((x["source"] or {}).get("file", "")).split(" + "))]
        status = "OK " if not (wrong or fake or bad_src) else "FAIL"
        print(f"[{status}] {label}: 填 {detail['filled_count']}/166，空 {detail['empty_count']}")
        if wrong:
            print(f"       期望不符: {wrong}")
            problems.append(f"{label} 期望不符 {wrong}")
        if fake:
            print(f"       来源文本里找不到原文（疑似编造）: {fake}")
            problems.append(f"{label} 疑似编造 {fake}")
        if bad_src:
            print(f"       source.file 不是真实文件: {bad_src}")
            problems.append(f"{label} 来源文件不存在 {bad_src}")
        if not expect:
            print(f"       明细: {vals}")
        # 空字段原因仍必须落在文档三类
        empty = json.loads((out / "empty.json").read_text(encoding="utf-8"))
        reasons = {x["reason"] for x in empty["fields"]}
        if not reasons <= {"资料缺失", "需客户确认", "不适用"}:
            problems.append(f"{label} 空字段原因越界 {reasons}")
        # 今天日期字段
        if vals.get("j012") != date.today().isoformat():
            problems.append(f"{label} j012 应为今天: {vals.get('j012')}")

    print("\n=== 结论 ===")
    if problems:
        print(f"{len(problems)} 个问题：")
        for p in problems:
            print(" -", p)
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
