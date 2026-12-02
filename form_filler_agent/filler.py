"""第 3 步：按映射配置把档案写入 PDF AcroForm，并生成 filled.json / empty.json。

关键行为：
- 目标 PDF 预填了另一家公司的样表值（含"会变动"标记），填表前先清空全部字段。
- 只写映射配置里、且档案里有依据的字段；其余留空并写入 empty.json。
- 输出 PDF 仍为可编辑 AcroForm。
- 敏感号码（SSN / 证件号）在填充值与报告中均掩码，仅保留后四位。
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pymupdf

from sensitive import mask_sensitive

AP_N_RE = re.compile(r"/N\s+(\d+)\s+0\s+R")


def transform(name: str, raw, profile: dict) -> str:
    """转换规则集中实现；映射配置只声明规则名。"""
    v = "" if raw is None else str(raw)
    if name == "none":
        return v
    if name == "upper":
        return v.upper()
    if name == "lower":
        return v.lower()
    if name == "iso_date":
        return v
    if name == "formation_place":
        return f"{v}, USA"
    if name == "years_in_business":
        try:
            y = int(v[:4])
            return str(max(0, date.today().year - y))
        except (ValueError, IndexError):
            return ""
    if name == "cbp_importer_from_ein":
        # EIN 12-3456789 -> CBP 进口商编号 12-345678900（保留连字符，追加 00）
        return v + "00"
    if name == "mask_ssn":
        return mask_sensitive(v)
    if name == "city_state_zip_country":
        addr = profile.get("company", {}).get("address", {})
        city = (addr.get("city_state_zip") or {}).get("value", "")
        country = (addr.get("country") or {}).get("value", "")
        return f"{city}, {country}".upper() if city else ""
    if name == "yes_no":
        return "Yes" if v.lower() in ("yes", "true", "1") else ("No" if v else "")
    return v


def get_path(data: dict, dotted: str):
    cur = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    if isinstance(cur, dict):
        # 复合节点（如 address）没有 value 时返回 dict 本身，供组合转换使用。
        return cur.get("value", cur)
    return cur


def _reason(field_id: str, rules: dict) -> str:
    """按 mapping.empty_reason_rules 精确归入文档要求的三类。"""
    na = rules.get("not_applicable", {})
    nc = rules.get("needs_client", {})
    dm = rules.get("data_missing", {})
    if field_id in na.get("fields", []):
        return "不适用"
    if field_id in nc.get("fields", []) or field_id[:1] in nc.get("sections", []):
        return "需客户确认"
    if field_id in dm.get("fields", []):
        return "资料缺失"
    return "资料缺失"


def fill(template: str | Path, profile: dict, mapping: dict,
         output_pdf: str | Path) -> dict:
    """清空样表值 → 写入可填字段 → 保存 → 返回填充报告。"""
    template, output_pdf = Path(template), Path(output_pdf)
    doc = pymupdf.open(template)
    widgets = {}
    for page in doc:
        for w in page.widgets() or []:
            widgets[w.field_name] = (page, w)

    # 清空全部字段（目标 PDF 预填了另一家公司样表值，必须先擦除）。
    # 两个层面都要清：/V 字段值 + /AP/N 外观流。
    # PyMuPDF 对空字符串不会写回 /V，且 widget.update() 不会重绘空白 AP，
    # 因此直接把 /V 置 null、把 AP/N 流内容清空，才能真正擦掉视觉残留。
    cleared_ap = 0
    for _page, w in widgets.values():
        if doc.xref_get_key(w.xref, "V")[0] != "null":
            doc.xref_set_key(w.xref, "V", "null")
        ap = doc.xref_get_key(w.xref, "AP")
        if ap and ap[0] == "dict":
            m = AP_N_RE.search(ap[1])
            if m:
                try:
                    doc.update_stream(int(m.group(1)), b"")
                    cleared_ap += 1
                except Exception:
                    pass

    fields = mapping["fields"]
    rules = mapping.get("empty_reason_rules", {})
    filled, empty = [], []
    truncated = []

    def field_label(page, w) -> str:
        """取字段上方的表单标签，便于评审抽查空字段时有据可查。"""
        try:
            blocks = page.get_text("blocks")
            best, besty = "", -1e9
            for b in blocks:
                if b[3] <= w.rect.y0 + 2 and b[0] < w.rect.x1 and b[2] > w.rect.x0:
                    if b[3] > besty:
                        best, besty = b[4], b[3]
            return best.strip().split("\n")[0][:90]
        except Exception:
            return ""

    def clip(fid: str, value: str, rule: dict | None, w) -> str:
        """截断上限取「配置 maxlen」与「PDF 字段 MaxLen」的较小值，避免超长被引擎静默截断。"""
        limits = [n for n in ((rule or {}).get("maxlen"), getattr(w, "text_maxlen", 0) or 0)
                  if n and n > 0]
        maxlen = min(limits) if limits else None
        if maxlen and len(value) > maxlen:
            truncated.append({"field_id": fid, "original_length": len(value),
                              "truncated_to": maxlen,
                              "original_preview": value[:40] + ("..." if len(value) > 40 else "")})
            value = value[:maxlen]
        return value

    def write_field(w, value: str):
        w.field_value = value
        w.update()

    for fid, (page, w) in sorted(widgets.items()):
        rule = fields.get(fid)
        label = field_label(page, w)
        raw = get_path(profile, rule["path"]) if rule else None
        value = transform(rule["transform"], raw, profile) if rule and raw not in (None, "") else None
        # 转换后为空（如地址复合节点缺城市行）等同于没有依据，不能算"已填"
        if value is not None and not str(value).strip():
            value = None

        if value is not None:
            value = clip(fid, str(value), rule, w)
            write_field(w, value)
            src = None
            node = profile
            for part in rule["path"].split("."):
                node = node.get(part) if isinstance(node, dict) else None
                if node is None:
                    break
            if isinstance(node, dict):
                src = node.get("source")
                # 复合节点（如 address）无自身 source 时，汇总子字段来源，保证每条都有 source
                if src is None:
                    sub = [v.get("source") for v in node.values() if isinstance(v, dict) and v.get("source")]
                    # 子来源本身可能已是 "A + B" 复合串，拆开再去重，避免文件名重复
                    files = sorted({part.strip() for s in sub
                                    for part in str(s.get("file", "")).split(" + ") if part.strip()})
                    if files:
                        src = {"file": " + ".join(files), "locator": "composite"}
            if src is None and rule["path"] == "_runtime.today":
                src = {"file": template.name, "locator": "Date of completion = 本次运行日期"}

            confidence = node.get("confidence") if isinstance(node, dict) else None
            derived = bool(rule.get("derived") or
                           (isinstance(node, dict) and node.get("derived")))
            note = node.get("note") if isinstance(node, dict) else None
            if rule["transform"] == "city_state_zip_country":
                # b019 由 city_state_zip + country 组合；置信度取两者较低值，
                # 并继承 country 的 derived 标记（国家可能是从州名推定的）。
                addr = profile.get("company", {}).get("address", {})
                city_node = addr.get("city_state_zip") or {}
                country_node = addr.get("country") or {}
                confs = [n.get("confidence") for n in (city_node, country_node)
                         if isinstance(n.get("confidence"), (int, float))]
                confidence = min(confs) if confs else None
                derived = bool(country_node.get("derived"))
                note = country_node.get("note") or note
            elif rule["transform"] == "formation_place":
                # b004 的州别来自文件，", USA" 是按美国州名补出的派生部分。
                derived = True
                note = note or ("state extracted from filing; ', USA' appended "
                                "because the source is a US state")
            elif rule["path"] == "_runtime.today":
                # 运行日期由程序生成，不存在识别不确定性。
                confidence = 1.0
                note = note or "runtime value: date of this run"

            filled.append({
                "field_id": fid,
                "page": page.number + 1,
                "value": mask_sensitive(value) if rule["transform"] == "mask_ssn" else value,
                "source": src,
                "derived": derived,
                "transform": rule["transform"],
                "confidence": confidence,
                "note": note,
            })
            continue

        empty.append({"field_id": fid, "page": page.number + 1, "label": label,
                      "reason": "资料缺失" if rule else _reason(fid, rules)})

    doc.save(output_pdf, garbage=3, deflate=True)
    doc.close()
    report = {
        "template": str(template),
        "output": str(output_pdf),
        "total_fields": len(widgets),
        "filled_count": len(filled),
        "empty_count": len(empty),
        "truncated": truncated,
        "sensitive_masked_fields": [f["field_id"] for f in filled
                                    if f["transform"] == "mask_ssn"],
        "filled": filled,
        "empty": empty,
    }
    return report
