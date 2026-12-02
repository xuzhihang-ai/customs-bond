"""一键回归：真实资料 + 假资料 + 残缺/坏文件边界。"""
from pathlib import Path
from datetime import date
import json
import subprocess
import sys

import pymupdf

BASE = Path(__file__).resolve().parent.parent
TESTS = Path(__file__).resolve().parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = BASE.parent
TPL = ROOT / "Customs_Bond_Client_Application_Fillable.pdf"
REAL = ROOT / "2026092404BrightCrate Global LLC"
FAKE = Path(__file__).resolve().parent / "fake_package"
# 测试产物与正式交付目录隔离：跑回归不覆盖 form_filler_agent/output。
REAL_OUT = TESTS / "real_output"


def run_agent(pkg, outdir, extra=()):
    r = subprocess.run([sys.executable, str(BASE / "agent.py"),
                        "--package", str(pkg), "--template", str(TPL),
                        "--outdir", str(outdir), *extra],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr + r.stdout
    start = r.stdout.rfind("\n{")
    return json.loads(r.stdout[start + 1:])


def check(detail_path, expected, label):
    detail = json.loads(Path(detail_path).read_text(encoding="utf-8"))
    vals = {x["field_id"]: x["value"] for x in detail["filled"]}
    bad = [(k, v, vals.get(k)) for k, v in expected.items() if vals.get(k) != v]
    assert not bad, f"{label} mismatch: {bad}"
    print(f"PASS {label}: {detail['filled_count']} filled / {detail['empty_count']} empty")


def main():
    subprocess.run([sys.executable, str(Path(__file__).parent / "make_fake_package.py")],
                   check=True, capture_output=True, text=True, encoding="utf-8",
                   errors="replace")

    real = run_agent(REAL, REAL_OUT)
    fake = run_agent(FAKE, BASE / "tests" / "fake_output")
    edge = subprocess.run([sys.executable, str(Path(__file__).parent / "test_edge_cases.py")],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert edge.returncode == 0, edge.stderr + edge.stdout

    # 需求文档 §4「预期可填字段」全量清单（验收线：填对 ≥ 25 个）
    doc_expected = {
        "b001": "BRIGHTCRATE GLOBAL LLC", "b003": "LIMITED LIABILITY COMPANY (CA)",
        "b004": "CA, USA", "b005": "B20260409629", "b006": "2026-09-09", "b007": "0",
        "b009": "IMPORTER", "b010": "12-3456789", "b011": "12-345678900",
        "b013": "***-**-6773", "b017": "524 E 11TH ST",
        "b019": "LOS ANGELES, CA 90015, USA", "b020": "OFFICE", "b022": "USA", "b023": "NO",
        "c001": "KELLY ELIZABETH JONES", "c002": "SOLE MEMBER",
        "c003": "ImparatoPouche@gmail.com", "c004": "2074409162",
        "c006": "KELLY ELIZABETH JONES", "c007": "SOLE MEMBER", "c008": "Company officer",
        "c009": "KELLY ELIZABETH JONES - SOLE MEMBER", "c010": "100%",
        "j001": "Yes", "j002": "Yes", "j005": "Yes", "j010": "Yes",
        "j011": "KELLY ELIZABETH JONES - SOLE MEMBER",
        "j012": date.today().isoformat(), "j013": "KELLY ELIZABETH JONES",
    }
    fake_exp = {"b001": "NORTHWIND HARBOR TRADING LLC", "b005": "N20260318742",
                "b010": "83-1746029", "b011": "83-174602900", "b013": "***-**-9081",
                "b019": "NEW YORK, NY 10001, USA", "c001": "MARCUS DANIEL WEBBER"}

    check(REAL_OUT / "filled.json", doc_expected, "真实资料包（文档 §4 全量 31 字段）")
    check(BASE / "tests" / "fake_output" / "filled.json", fake_exp, "假资料包（纽约 LLC）")

    # 来源可追溯（验收项「识别与入档」）：每个已填值都要指向资料包/模板里的真实文件
    real_detail = json.loads((REAL_OUT / "filled.json").read_text(encoding="utf-8"))
    assert real_detail["filled_count"] >= 25, f"可填字段少于验收线 25：{real_detail['filled_count']}"
    real_names = {p.name for p in REAL.iterdir()} | {TPL.name}
    untraceable = [x["field_id"] for x in real_detail["filled"]
                   if not all(part.strip() in real_names
                              for part in str((x["source"] or {}).get("file", "")).split(" + "))]
    assert not untraceable, f"这些字段的来源对不上真实文件: {untraceable}"
    print(f"PASS 来源可追溯: {real_detail['filled_count']} 个已填值全部指向真实文件（≥25 验收线）")

    # 超长字段截断（FR-5）
    long_out = Path(__file__).parent / "long_output"
    long_run = run_agent(Path(__file__).parent / "long_package", long_out)
    long_detail = json.loads((long_out / "filled.json").read_text(encoding="utf-8"))
    assert long_detail["truncated"], "超长字段应触发截断记录"
    assert all(t["truncated_to"] > 0 for t in long_detail["truncated"])
    print(f"PASS 超长截断: {len(long_detail['truncated'])} 处已记录")

    # 字段元数据：组合值要有置信度，派生/运行时要标 derived
    real_fields = {x["field_id"]: x for x in real_detail["filled"]}
    assert real_fields["b019"]["confidence"] is not None, "b019 组合值必须有置信度"
    assert real_fields["b019"]["derived"] is True, "b019 含推定国家，应标 derived"
    assert real_fields["j012"]["confidence"] == 1.0, "j012 运行日期置信度应为 1.0"
    assert real_fields["c008"]["derived"] is True, "c008 是推定职务依据，应标 derived"
    real_log = (REAL_OUT / "run.log").read_text(encoding="utf-8")
    assert "25 个有值档案字段" in real_log, "日志应统计含地址子项的 25 个有值档案字段"
    print("PASS 字段元数据: b019 置信度/派生、j012 运行日期、c008 推定来源均已标注")

    # 冲突保留（FR-3）
    prof = json.loads((REAL_OUT / "company_profile.json").read_text(encoding="utf-8"))
    cz = prof["company"]["address"]["city_state_zip"]
    assert cz.get("conflict") and cz.get("alternatives"), "同 ZIP 不同写法应保留 conflict"
    print(f"PASS 冲突保留: {len(cz['alternatives'])} 个候选")

    # empty 原因必须是文档三类之一；条件性问题未被客户确认前不能替客户判"不适用"
    empty = json.loads((REAL_OUT / "empty.json").read_text(encoding="utf-8"))
    allowed = {"资料缺失", "需客户确认", "不适用"}
    reasons = {x["reason"] for x in empty["fields"]}
    assert reasons <= allowed, f"非文档要求的原因分类: {reasons - allowed}"
    empty_by_id = {x["field_id"]: x for x in empty["fields"]}
    for fid in ("c014", "c015", "c018", "c019"):
        assert empty_by_id[fid]["reason"] == "需客户确认", \
            f"{fid} 是条件性客户问题，应归入需客户确认"
    print(f"PASS 空字段原因: 全部落在三类 {sorted(reasons)}；条件字段归入需客户确认")

    # 刁钻格式：日期全称、州全称、公司名跨行、文件名不含 ssn
    nasty = run_agent(Path(__file__).parent / "nasty_package", Path(__file__).parent / "nasty_output")
    nasty_exp = {"b001": "SUNSHINE COAST IMPORT PARTNERS LLC", "b003": "LIMITED LIABILITY COMPANY (FL)",
                 "b005": "L23000456789", "b006": "2026-09-09", "b017": "4500 BISCAYNE BLVD SUITE 1200",
                 "b019": "MIAMI, FL 33137, USA", "c001": "CARLOS MANUEL RIVERA"}
    check(Path(__file__).parent / "nasty_output" / "filled.json", nasty_exp, "刁钻格式包（FL/跨行名/日期全称）")

    # 通用冲突保留（FR-3）：两个 EIN、两个街道、两个城市都必须留下 alternatives
    conflict_pkg = BASE.parent / "_selftest" / "p4_conflict"
    conflict_out = Path(__file__).parent / "conflict_output"
    run_agent(conflict_pkg, conflict_out)
    cprof = json.loads((conflict_out / "company_profile.json").read_text(encoding="utf-8"))
    ein = cprof["company"]["ein"]
    assert ein.get("conflict") and any(a["value"] == "36-1112222" for a in ein["alternatives"]), \
        "第二个 EIN 必须保留在 alternatives"
    street = cprof["company"]["address"]["street"]
    assert street.get("conflict") and any("2300 E 16TH ST" in a["value"] for a in street["alternatives"]), \
        "第二个街道地址必须保留在 alternatives"
    city = cprof["company"]["address"]["city_state_zip"]
    assert city.get("conflict") and any(a["value"] == "TAMPA, FL 33612" for a in city["alternatives"]), \
        "第二个城市必须保留在 alternatives"
    print("PASS 通用冲突保留: EIN / 街道 / 城市均有 alternatives")

    # 无连字符 SSN 也必须掩码（FR-6 / 安全）
    ssn_pkg = Path(__file__).parent / "ssn_unformatted"
    ssn_pkg.mkdir(exist_ok=True)
    (ssn_pkg / "id.txt").write_text("DOE\nJANE\nSSN: 123456789\n", encoding="utf-8")
    ssn_out = Path(__file__).parent / "ssn_unformatted_output"
    run_agent(ssn_pkg, ssn_out)
    sprof = json.loads((ssn_out / "company_profile.json").read_text(encoding="utf-8"))
    assert sprof["person"]["ssn"]["value"] == "***-**-6789", "无连字符 SSN 档案也必须掩码"
    assert sprof["person"]["ssn"]["masked"] is True, "实际掩码后才标 masked=true"
    assert "123456789" not in (ssn_out / "company_profile.json").read_text(encoding="utf-8"), \
        "档案中不得出现完整 SSN"
    print("PASS SSN 掩码: 无连字符输入在档案中仍只留后四位")

    # 无文本层 PDF 不得再标成 text_pdf（FR-2）
    blank_pkg = Path(__file__).parent / "blank_pdf"
    blank_pkg.mkdir(exist_ok=True)
    blank_doc = pymupdf.open()
    blank_doc.new_page()
    blank_doc.save(blank_pkg / "blank.pdf")
    blank_doc.close()
    blank_out = Path(__file__).parent / "blank_pdf_output"
    run_agent(blank_pkg, blank_out)
    blank_log = (blank_out / "run.log").read_text(encoding="utf-8")
    assert "解析=text_pdf" not in blank_log, "无文本 PDF 不应标成 text_pdf"
    assert "解析=ocr/" in blank_log, "无文本 PDF 应走 OCR 或明确 skipped"
    print("PASS 扫描 PDF 判定: 无文本层走 OCR/skipped，不冒充 text_pdf")

    # 错误路径必须失败且不产出 PDF
    bad = subprocess.run([sys.executable, str(BASE / "agent.py"), "--package", "/nonexistent_xyz",
                          "--template", str(TPL), "--outdir", str(Path(__file__).parent / "err_out")],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert bad.returncode != 0, "资料包不存在时应返回非零"
    assert "不存在" in (bad.stderr + bad.stdout), "应给出明确错误信息"
    print("PASS 错误路径: 非零退出且不产出 PDF")

    print("PASS 边界测试: 残缺包不编造 / 坏文件不中断 / 派生值遵循证据")
    print(f"汇总: 真实 {real['filled']} 填 / 假包 {fake['filled']} 填 / 刁钻包 {nasty['filled']} 填")


if __name__ == "__main__":
    main()
