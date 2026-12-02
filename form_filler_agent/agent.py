#!/usr/bin/env python3
"""Customs Bond 资料识别、入档与填表 Agent（面试 Demo）。

一条命令完成：资料包 → 填好的 PDF + filled.json + empty.json + 运行日志。

用法：
    python agent.py \
      --package "C:/Users/Lenovo/Desktop/Customs_Bond/2026092404BrightCrate Global LLC" \
      --template "C:/Users/Lenovo/Desktop/Customs_Bond/Customs_Bond_Client_Application_Fillable.pdf" \
      --outdir "C:/Users/Lenovo/Desktop/Customs_Bond/form_filler_agent/output"
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import date
from pathlib import Path

import recognizer
import filler

BASE = Path(__file__).resolve().parent
 

def count_profile_values(node) -> int:
    """统计档案里有实际值的叶子节点（地址子项等嵌套节点也计入）。"""
    if isinstance(node, dict):
        if "value" in node:
            return 1 if node.get("value") not in (None, "") else 0
        return sum(count_profile_values(v) for v in node.values())
    return 0


def setup_logger(outdir: Path) -> logging.Logger:
    logger = logging.getLogger("bond_agent")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s",
                            "%Y-%m-%d %H:%M:%S")
    fh = logging.FileHandler(outdir / "run.log", encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    return logger


def main() -> int:
    # Windows 下 stdout 默认跟随控制台代码页（cp936），回归测试按 utf-8 捕获子进程
    # 输出会解码失败并拿到 None，因此日志与 JSON 一律显式走 utf-8。
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--package", required=True, help="客户资料包目录")
    ap.add_argument("--template", required=True, help="空白申请表 PDF")
    ap.add_argument("--outdir", default=str(BASE / "output"), help="输出目录")
    args = ap.parse_args()

    # 预检：路径不存在必须明确失败，绝不产出任何 PDF（否则等于凭空生成）
    pkg_path = Path(args.package)
    tpl_path = Path(args.template)
    if not pkg_path.exists() or not pkg_path.is_dir():
        print(f"ERROR: 资料包目录不存在或不是目录: {args.package}", file=sys.stderr)
        return 2
    if not tpl_path.exists() or not tpl_path.is_file():
        print(f"ERROR: 模板 PDF 不存在: {args.template}", file=sys.stderr)
        return 2

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    log = setup_logger(outdir)
    t0 = time.time()

    log.info("=== Customs Bond 填表 Agent 启动 ===")
    log.info(f"资料包: {args.package}")
    log.info(f"模板:   {args.template}")

    # FR-1 遍历 + 单文件解析
    files = recognizer.traverse(args.package)
    log.info(f"[FR-1] 发现 {len(files)} 份文件")
    if not files:
        log.error("[FR-1] 资料包为空，终止（不生成空白 PDF）")
        print("ERROR: 资料包内无可解析文件，已终止", file=sys.stderr)
        return 3
    parsed = []
    for item in files:
        rec = recognizer.read_file(item)
        parsed.append(rec)
        log.info(f"[FR-1] {rec['rel']} | 类型={rec['kind']} | "
                 f"解析={rec['method']} | {rec['elapsed_ms']}ms | {rec['status']}"
                 + (f" | {rec['error']}" if rec.get("error") else ""))

    # FR-2/FR-3 识别与入档
    profile = recognizer.build_profile(parsed, date.today(), args.template)
    recognizer.write_json(outdir / "company_profile.json", profile)
    filled_keys = sum(count_profile_values(profile[section])
                      for section in ("company", "person", "contact", "documents"))
    log.info(f"[FR-3] 档案生成完成，共 {filled_keys} 个有值档案字段（含地址子项）"
             f" -> company_profile.json")

    # FR-4 映射配置
    mapping = json.loads((BASE / "mapping.json").read_text(encoding="utf-8"))
    log.info(f"[FR-4] 载入映射配置 {len(mapping['fields'])} 条规则")

    # FR-5 填表
    report = filler.fill(args.template, profile, mapping,
                         outdir / "Customs_Bond_Client_Application_Filled.pdf")
    log.info(f"[FR-5] 写入 {report['filled_count']}/{report['total_fields']} 个字段，"
             f"留空 {report['empty_count']} 个")
    if report["truncated"]:
        log.info(f"[FR-5] 超长截断 {len(report['truncated'])} 处")
    log.info(f"[FR-6] 敏感字段已掩码: {report['sensitive_masked_fields']}")

    recognizer.write_json(outdir / "filled.json", report)
    recognizer.write_json(outdir / "empty.json", {
        "total_empty": report["empty_count"],
        "fields": report["empty"],
    })

    log.info(f"=== 完成，耗时 {round(time.time()-t0, 2)}s ===")
    print(json.dumps({
        "ok": True,
        "total_fields": report["total_fields"],
        "filled": report["filled_count"],
        "empty": report["empty_count"],
        "output_pdf": report["output"],
        "outdir": str(outdir),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
