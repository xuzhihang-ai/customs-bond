"""第 1 步 + 第 2 步：遍历资料包、识别字段、生成结构化档案。

设计原则：
- 只从原始文件里抽取有明确依据的值，绝不推断缺失字段。
- 每个值带 source（文件路径 + 页码/区域）与 confidence。
- 同一值的冲突候选全部保留并标 conflict，不自行选一个。
- 文本 PDF 直接抽取；图片走 OCR（有引擎则记录引擎名，无引擎则记录未识别，不编造）。
- 单文件失败不中断整批。
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import date
from pathlib import Path

import pymupdf

from sensitive import mask_sensitive

try:
    from PIL import Image
    _HAS_PIL = True
except ImportError:  # pragma: no cover
    _HAS_PIL = False

try:
    import pytesseract  # noqa: F401
    _HAS_OCR = True
except ImportError:
    _HAS_OCR = False

_OCR_ENGINE = "tesseract" if (_HAS_OCR and _HAS_PIL) else "unavailable"


IGNORE_DIRS = {"__MACOSX"}
IGNORE_FILES = {".DS_Store", "Thumbs.db"}

EXT_KIND = {
    ".pdf": "pdf", ".txt": "text", ".md": "text",
    ".png": "image", ".jpg": "image", ".jpeg": "image",
    ".webp": "image", ".bmp": "image", ".tif": "image", ".tiff": "image",
}

# 街道后缀：漏一个就整条地址读不出来（如 "88 KENDALL SQ"）
STREET_SUFFIXES = (
    "ST|STREET|AVE|AVENUE|BLVD|BOULEVARD|DR|DRIVE|RD|ROAD|LN|LANE|WAY|CT|COURT|"
    "PL|PLACE|PKWY|PARKWAY|HWY|HIGHWAY|TER|TERRACE|SQ|SQUARE|CIR|CIRCLE|PLZ|PLAZA|"
    "EXPY|TRAIL|TRL|ALLEY|ROW|RUN|WALK|LOOP|PT|POINT|XING|CROSSING|BEND|RIDGE|"
    "PARK|KEY|CTR|CENTER|GREEN|GREENWAY"
)

# 州名全称 → USPS 缩写。缺表时按首两字母猜会出错（NEVADA→NE、ARIZONA→AR）。
_US_STATES = {
    "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR",
    "CALIFORNIA": "CA", "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE",
    "DISTRICT OF COLUMBIA": "DC", "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI",
    "IDAHO": "ID", "ILLINOIS": "IL", "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS",
    "KENTUCKY": "KY", "LOUISIANA": "LA", "MAINE": "ME", "MARYLAND": "MD",
    "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN", "MISSISSIPPI": "MS",
    "MISSOURI": "MO", "MONTANA": "MT", "NEBRASKA": "NE", "NEVADA": "NV",
    "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ", "NEW MEXICO": "NM", "NEW YORK": "NY",
    "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND", "OHIO": "OH", "OKLAHOMA": "OK",
    "OREGON": "OR", "PENNSYLVANIA": "PA", "RHODE ISLAND": "RI", "SOUTH CAROLINA": "SC",
    "SOUTH DAKOTA": "SD", "TENNESSEE": "TN", "TEXAS": "TX", "UTAH": "UT",
    "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA", "WEST VIRGINIA": "WV",
    "WISCONSIN": "WI", "WYOMING": "WY",
}


def _rel(path: str | Path, root: str | Path) -> str:
    return Path(path).relative_to(Path(root)).as_posix()


def traverse(package_dir: str | Path) -> list[dict]:
    """FR-1：遍历资料包，忽略 __MACOSX / .DS_Store。"""
    package_dir = Path(package_dir)
    results = []
    for dirpath, dirnames, filenames in os.walk(package_dir):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for name in sorted(filenames):
            if name in IGNORE_FILES or name.startswith("._"):
                continue
            p = Path(dirpath) / name
            ext = p.suffix.lower()
            kind = EXT_KIND.get(ext, "unknown")
            results.append({"path": str(p), "rel": _rel(p, package_dir),
                            "ext": ext, "kind": kind})
    return results


def read_file(item: dict) -> dict:
    """单个文件解析；返回 content 分页文本与解析方式。"""
    t0 = time.time()
    rec = {k: item[k] for k in ("rel", "ext", "kind")}
    rec.update({"status": "ok", "method": "", "pages": [], "error": ""})
    try:
        if item["kind"] == "pdf":
            with pymupdf.open(item["path"]) as doc:
                texts = [page.get_text() for page in doc]
                if any(t.strip() for t in texts):
                    rec["method"] = "text_pdf"
                    for i, text in enumerate(texts):
                        rec["pages"].append({"locator": f"p{i+1}", "text": text})
                elif _HAS_OCR and _HAS_PIL:
                    # 扫描版 PDF 没有文本层：逐页渲染后走 OCR。
                    rec["method"] = f"ocr/{_OCR_ENGINE}"
                    for i, page in enumerate(doc):
                        pix = page.get_pixmap(dpi=200, colorspace=pymupdf.csRGB)
                        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                        text = pytesseract.image_to_string(img)
                        rec["pages"].append({"locator": f"p{i+1}", "text": text})
                else:
                    rec["method"] = "ocr/skipped(no-engine)"
                    # 不编造扫描件内容：OCR 不可用时只记录文件存在，不产出文本字段。
                    rec["status"] = "skipped"
                    rec["note"] = "PDF has no text layer; OCR engine unavailable; content not extracted"
        elif item["kind"] == "text":
            rec["method"] = "plain_text"
            text = Path(item["path"]).read_text(encoding="utf-8", errors="replace")
            rec["pages"].append({"locator": "line 1-N", "text": text})
        elif item["kind"] == "image":
            if _HAS_OCR and _HAS_PIL:
                rec["method"] = f"ocr/{_OCR_ENGINE}"
                with Image.open(item["path"]) as img:
                    text = pytesseract.image_to_string(img)
                rec["pages"].append({"locator": "image", "text": text})
            else:
                rec["method"] = "ocr/skipped(no-engine)"
                # 不编造图片内容：OCR 不可用时只记录文件存在，不产出文本字段。
                rec["status"] = "skipped"
                rec["note"] = "OCR engine unavailable; image content not extracted"
        else:
            rec["method"] = "unsupported"
            rec["status"] = "skipped"
    except Exception as exc:  # 单文件失败不中断整批
        rec["status"] = "failed"
        rec["error"] = f"{type(exc).__name__}: {exc}"
    rec["elapsed_ms"] = round((time.time() - t0) * 1000, 1)
    return rec


def _hit(recs: list[dict], pattern: str, group: int = 0,
         flags: int = 0, kind: str | None = None) -> dict | None:
    """在所有文件文本里找第一个匹配，返回带来源的命中。"""
    rx = re.compile(pattern, flags)
    for r in recs:
        if kind and r["kind"] != kind:
            continue
        for pg in r["pages"]:
            m = rx.search(pg["text"])
            if m:
                return {"value": m.group(group).strip(),
                        "source": {"file": r["rel"], "locator": pg["locator"]},
                        "matched": m.group(0).strip()}
    return None


def _val(hit: dict | None, confidence: float = 0.95) -> dict | None:
    if not hit:
        return None
    return {"value": hit["value"], "source": hit["source"],
            "confidence": confidence}


def _fuse(*hits, locator: str = "") -> dict | None:
    """把若干命中合成一条可追溯来源：file 必须是资料包/模板里的真实文件名。"""
    srcs = [h["source"] for h in hits if isinstance(h, dict) and h.get("source")]
    if not srcs:
        return None
    files = sorted({s["file"] for s in srcs})
    return {"file": " + ".join(files), "locator": locator or srcs[0].get("locator", "")}


def _digits(value) -> str:
    return re.sub(r"\D", "", str(value))


def _ws_upper(value) -> str:
    return re.sub(r"\s+", " ", str(value)).strip().upper()


_MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], 1)}


def _state_code(value) -> str:
    raw = _ws_upper(value)
    return _US_STATES.get(raw, raw[:2])


def _to_iso(value) -> str:
    v = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return v
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    if m:
        return f"{int(m.group(3)):04d}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    m = re.fullmatch(r"([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})", v)
    if m and m.group(1).title() in _MONTHS:
        return f"{int(m.group(3)):04d}-{_MONTHS[m.group(1).title()]:02d}-{int(m.group(2)):02d}"
    return v


def _collect(recs: list[dict], pattern: str, group: int = 0, flags: int = 0,
             kind: str | None = None, source_file: str | None = None,
             confidence: float = 0.95) -> list[dict]:
    """收集所有匹配的候选值（带来源），供 FR-3 冲突保留使用。"""
    rx = re.compile(pattern, flags)
    out = []
    for r in recs:
        if kind and r["kind"] != kind:
            continue
        if source_file and r["rel"] != source_file:
            continue
        for pg in r["pages"]:
            for m in rx.finditer(pg["text"]):
                val = m.group(group).strip()
                if val:
                    out.append({"value": val,
                                "source": {"file": r["rel"], "locator": pg["locator"]},
                                "confidence": confidence})
    return out


def _resolve(candidates: list[dict], confidence: float = 0.95,
             normalize=None, transform=None, note: str = "") -> dict | None:
    """FR-3：多候选时保留全部并标 conflict；主值取出现次数最多（并列取首次）。"""
    groups: dict[str, dict] = {}
    for c in candidates:
        raw = str(c.get("value", "")).strip()
        if not raw:
            continue
        value = transform(raw) if transform else raw
        if not value:
            continue
        key = normalize(value) if normalize else value
        key = str(key).strip()
        if not key:
            continue
        g = groups.setdefault(key, {"value": value, "source": c.get("source"),
                                    "count": 0,
                                    "confidence": c.get("confidence", confidence)})
        g["count"] += 1
    if not groups:
        return None
    ordered = list(groups.values())
    best = max(ordered, key=lambda v: v["count"])
    node = {"value": best["value"], "source": best["source"],
            "confidence": best["confidence"]}
    alternatives = [{"value": v["value"], "source": v["source"],
                     "occurrences": v["count"], "confidence": v["confidence"]}
                    for v in ordered if v is not best]
    if alternatives:
        node["conflict"] = True
        node["alternatives"] = alternatives
        node["note"] = note or "multiple conflicting values; kept all candidates per FR-3"
    return node


_LABEL_WORDS = re.compile(r"^(Entity|Document|File|Date|State|Limited|Principal|Initial|Mailing|Agent|Purpose|Management|Attention|Congratulations)", re.I)


def _legal_name_candidates(recs: list[dict]) -> list[dict]:
    """从标签结构收集公司名候选；同一雇主在不同文件里写法不同时保留全部。"""
    out = []
    labels = ("Entity Name", "Limited Liability Company Name")
    for r in recs:
        for pg in r["pages"]:
            lines = pg["text"].splitlines()
            for i, ln in enumerate(lines):
                if not any(ln.strip().lower().startswith(lb.lower() + ":") or
                           ln.strip().lower() == lb.lower() for lb in labels):
                    continue
                after = ln.split(":", 1)[1].strip() if ":" in ln else ""
                if after and not _LABEL_WORDS.match(after):
                    val = after
                else:
                    val = ""
                    for nxt in lines[i+1:i+4]:
                        s = nxt.strip()
                        if s and not _LABEL_WORDS.match(s):
                            val = s
                            break
                # 公司名可能跨行（如 "Sunshine Coast Import\n  Partners LLC"）：
                # 若当前值还没有实体后缀，把后续连续行拼上，直到出现后缀或遇到标签。
                if val and not re.search(r"\b(LLC|Inc|Corp|Company|Partnership|LP|LLP|Ltd)\b", val, re.I):
                    j = i + 1
                    while j < len(lines) and j <= i + 3:
                        s = lines[j].strip()
                        if not s or _LABEL_WORDS.match(s):
                            break
                        if s == val:  # already consumed as the label's next line
                            j += 1
                            continue
                        val = f"{val} {s}"
                        if re.search(r"\b(LLC|Inc|Corp|Company|Partnership|LP|LLP|Ltd)\b", val, re.I):
                            break
                        j += 1
                if val and len(val) > 3 and re.search(r"\b(LLC|Inc|Corp|Company|Partnership|LP|LLP|Ltd)\b", val, re.I):
                    out.append({"value": val, "confidence": 0.98,
                                "source": {"file": r["rel"], "locator": pg["locator"]}})

    # 退路：IRS 通知一类文件没有 Entity Name 标签，公司名是独立成行的全大写抬头。
    # 排除纯类型词组成的行（如 "CA LIMITED LIABILITY COMPANY"），避免把类型当名字。
    stop_words = {"LIMITED", "LIABILITY", "COMPANY", "CORPORATION", "OF", "THE", "ARTICLES",
                  "CERTIFICATE", "ORGANIZATION", "INCORPORATION", "FORMATION", "STATE", "COMMONWEALTH"}
    for r in recs:
        if r["kind"] != "pdf":
            continue
        for pg in r["pages"]:
            for ln in pg["text"].splitlines():
                s = ln.strip()
                if not re.fullmatch(r"[A-Z0-9 .,'&-]+ (LLC|INC|CORP|LTD)\b", s):
                    continue
                if len({w for w in s.split() if w.upper() not in stop_words}) < 2:
                    continue
                out.append({"value": s, "confidence": 0.85,
                            "source": {"file": r["rel"], "locator": pg["locator"]}})
    return out


def recognizer_legal_name(recs: list[dict]) -> dict | None:
    """返回公司名节点；多个不同名称时标 conflict 并保留 alternatives。"""
    return _resolve(_legal_name_candidates(recs), confidence=0.98,
                    normalize=_ws_upper,
                    note="multiple legal-name candidates; kept all candidates per FR-3")


def _phone_hit(recs: list[dict]) -> dict | None:
    """US 电话：兼容 (469) 555-0177 / 469-555-0177 / +1 469 555 0177，归一为 10 位数字。"""
    rx = re.compile(r"(?<!\d)\(?(\d{3})\)?[ .-]?(\d{3})[ .-]?(\d{4})(?!\d)")
    for r in recs:
        for pg in r["pages"]:
            for m in rx.finditer(pg["text"]):
                digits = "".join(m.groups())
                if len(digits) == 10:
                    return {"value": digits,
                            "source": {"file": r["rel"], "locator": pg["locator"]},
                            "matched": m.group(0)}
    return None


def build_profile(recs: list[dict], today: date, template: str = "") -> dict:
    """FR-2 + FR-3：通用抽取，不依赖具体公司名/州/地址；带来源与置信度。"""
    tpl = Path(template).name if template else ""
    profile = {
        "company": {}, "person": {}, "contact": {}, "documents": {},
        "_runtime": {"today": today.isoformat(), "today_display": today.strftime("%m/%d/%Y")},
        "_meta": {"extractor": "label+regex v2 (generic)", "ocr_engine": _OCR_ENGINE,
                  "generated_at": date.today().isoformat()},
    }
    c, p, ct, d = profile["company"], profile["person"], profile["contact"], profile["documents"]

    # ---- 公司：从标签结构抽取，不写死具体值 ----
    # 法定名称：优先州受理通知的 Entity Name，其次章程的 Limited Liability Company Name
    legal = recognizer_legal_name(recs)
    c["legal_name"] = legal

    # 实体类型：Limited Liability Company / Inc / Corporation 等
    # 优先 Entity Type 标签，避免误抓 "Division of Corporations" 这类标题词
    etype = _hit(recs, r"Entity Type:[ \t]*([^\n]+)", group=1, flags=re.I) or \
            _hit(recs, r"^(Limited Liability Company|Limited Liability Partnership|Corporation|Partnership|Inc\b|Sole Proprietor)", group=1, flags=re.I | re.M)
    c["entity_type"] = _val(etype, 0.98)
    if c["entity_type"]:
        # 归一化：去掉标签后缀 "- FL"，Trip 到标准词
        m = re.search(r"(Limited Liability Company|Limited Liability Partnership|Corporation|Partnership|Sole Proprietor|\bInc\b)", c["entity_type"]["value"], re.I)
        if m:
            word = m.group(1)
            c["entity_type"]["value"] = ("Limited Liability Company" if word.lower().startswith("limited liability company")
                                         else word.title() if word.lower() not in ("inc",) else "Inc")
    # 取不到实体类型就留空：按 "LLC" 兜底等于替客户决定公司形式。

    # 注册编号：优先带 File No./Entity No. 标签的；没有标签才退回通用格式。
    reg_candidates = _collect(recs, r"(?:File No\.?|Entity No\.?)[:\s]*([A-Z]\d{9,12})",
                              group=1, flags=re.I, confidence=0.97)
    if not reg_candidates:
        reg_candidates = _collect(recs, r"\b([A-Z]\d{9,12})\b", group=1, confidence=0.97)
    c["registration_number"] = _resolve(
        reg_candidates, 0.97, normalize=_ws_upper,
        note="multiple registration numbers; kept all candidates per FR-3")

    # 成立日期：只认 filing 标签（Date Filed / Filed / File Date）后面的日期。
    # 刻意不留无标签兜底：资料里的裸日期可能是 DOB 或通知日，抓来填 b006 就是编造成立日期。
    date_pattern = (r"(?:Date Filed|Filed|File Date)[:\s]*"
                    r"(\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2}|[A-Z][a-z]+ \d{1,2}, \d{4})")
    c["formation_date"] = _resolve(
        _collect(recs, date_pattern, group=1, flags=re.I, confidence=0.95),
        0.95, transform=_to_iso,
        note="multiple filing dates; kept all candidates per FR-3")

    # 注册州：STATE OF XXX / COMMONWEALTH OF XXX / Entity Type 后缀
    state_candidates = (_collect(recs, r"(?:STATE|COMMONWEALTH) OF ([A-Z][A-Z ]+)",
                                 group=1, flags=re.I, confidence=0.9) +
                        _collect(recs, r"Limited Liability Company\s*-\s*([A-Z]{2})",
                                 group=1, flags=re.I, confidence=0.9) +
                        _collect(recs, r"Entity Type:[^\n]*?\b([A-Z]{2})\b",
                                 group=1, flags=re.I, confidence=0.9))
    state_val = _resolve(
        state_candidates, 0.9, transform=_state_code,
        note="multiple formation states; kept all candidates per FR-3")
    c["formation"] = state_val
    # 按文档 §4 的参考格式给实体类型补注册州，如 "Limited Liability Company (CA)"。
    # 两个成分各有出处：类型来自 Entity Type 行，州来自 STATE/COMMONWEALTH OF 行，不构成新信息。
    if c["entity_type"] and c["formation"]:
        base = re.sub(r"\s*\([A-Z]{2}\)$", "", c["entity_type"]["value"])
        c["entity_type"]["value"] = f"{base} ({c['formation']['value']})"

    ein_candidates = _collect(recs, r"Employer ID Number[:\s]+([\d-]+)",
                              group=1, flags=re.I, confidence=0.99)
    if not ein_candidates:
        ein_candidates = _collect(recs, r"\b(\d{2}-\d{7})\b", group=1, confidence=0.99)
    c["ein"] = _resolve(
        ein_candidates, 0.99, normalize=_digits,
        note="multiple EINs; kept all candidates per FR-3")

    # 地址：街道/城市都收集全部候选，冲突时保留 alternatives（FR-3）。
    # b017 要的是物理街道地址，PO Box 只能进邮寄地址，不能当门牌号填。
    po_box = re.compile(r"\b(?:P\.?\s?O\.?\s*BOX|POST\s+OFFICE\s+BOX|PRIVATE\s+BOX)\b", re.I)
    street_rx = re.compile(rf"^\d+\s+[A-Z0-9][A-Z0-9 .,'-]{{2,}}\s+({STREET_SUFFIXES})\b", re.I)
    street_candidates = []
    for r in recs:
        for pg in r["pages"]:
            for ln in pg["text"].splitlines():
                s = ln.strip()
                if not s or po_box.search(s) or not street_rx.match(s):
                    continue
                street_candidates.append({
                    "value": s,
                    "source": {"file": r["rel"], "locator": pg["locator"]},
                    "confidence": 0.95,
                })
    street_val = _resolve(
        street_candidates, 0.95, normalize=_ws_upper,
        note="multiple street addresses; kept all candidates per FR-3")

    city_val = _resolve(
        _collect(recs, r"([A-Z][A-Z .'-]+,\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?)",
                 group=1, confidence=0.97),
        0.97, normalize=_ws_upper,
        note="multiple city/state/ZIP candidates; kept all candidates per FR-3")
    zipc = None
    if city_val:
        m = re.search(r"\b(\d{5})(?:-\d{4})?$", city_val["value"])
        if m:
            zipc = {"value": m.group(1), "source": city_val["source"]}

    country = _hit(recs, r"\b(USA|United States)\b", flags=re.I)
    if country:
        country_val = _val(country, 0.95)
        country_val["value"] = "USA"
    elif state_val or city_val:
        country_val = {"value": "USA", "source": _fuse(state_val, city_val),
                       "confidence": 0.8, "derived": True,
                       "note": "derived from US state of formation"}
    else:
        # 连注册州/城市都读不到时，"USA" 也无从推定
        country_val = None

    office_hit = _hit(recs, r"(Principal [A-Za-z ]{0,20}Office|Principal Address|Initial Street Address)", group=1)
    c["address"] = {
        "street": street_val,
        "city_state_zip": city_val,
        "zip": _val(zipc, 0.95),
        "country": country_val,
        "type": ({"value": "Office", "source": _fuse(office_hit, street_val), "confidence": 0.8,
                  "derived": True, "note": "address line is the filing document's principal office"}
                 # 只有资料把该地址写成 principal office 时才推定 Office；光有地址行不能
                 # 替客户断定是办公室还是仓库/住宅。
                 if office_hit else None),
    }

    # 以下两项资料包里读不到，依据申请表自身的字段标签与场景设定，来源指向模板文件并在
    # note 里写明是推定，不伪装成从资料抽取。
    c["import_role"] = {
        "value": "Importer",
        "source": {"file": tpl or "(template)",
                   "locator": "field label 'Business / import role (Importer / Broker / Warehouse / Carrier / Other)'"},
        "confidence": 0.9,
        "note": "application scenario (customs bond client application = importer); not stated in the package",
    }
    state_code = c["formation"]["value"] if c["formation"] else ""
    c["nonresident_importer"] = {
        "value": "No" if state_code else None,
        "source": _fuse(state_val, legal),
        "confidence": 0.85, "derived": True,
        "note": f"{state_code or 'unknown'} domestic entity -> not nonresident",
    }
    c["confirms_truthful"] = {
        "value": "Yes",
        "source": {"file": tpl or "(template)",
                   "locator": "field label 'Applicant confirms answers truthful, estimates reasonable? (Yes/No)'"},
        "confidence": 0.6, "note": "requires client confirmation; demo assumes yes",
    }

    # ---- 人员：从 SSN 记录前两行（LAST / FIRST）或 EIN 通知 "NAME SOLE MBR" ----
    # 按内容判定 SSN/身份记录文件（不依赖文件名，兼容 id.txt / ssn_record.txt 等）
    ssn_txt = next((r for r in recs if r["kind"] == "text" and
                    any(re.search(r"\bSSN\b", pg["text"], re.I) for pg in r["pages"])), None)
    first = last = None
    name_src = None
    if ssn_txt and ssn_txt["pages"]:
        lines = [ln.strip() for ln in ssn_txt["pages"][0]["text"].splitlines() if ln.strip()]
        if lines:
            last = lines[0]
            if len(lines) > 1 and not re.match(r"^(SSN|DOB|PA|CA|NY|TX)\b", lines[1], re.I):
                first = lines[1]
        name_src = {"file": ssn_txt["rel"], "locator": "line 1-2"}
    if not (first and last):
        # 退路：EIN 通知里的 "KELLY ELIZABETH JONES SOLE MBR" 式抬头，按文件逐页取，保留来源
        m = _hit(recs, r"([A-Z][A-Z ]{4,})\s+(SOLE MBR|MANAGING MEMBER|MEMBER|PRESIDENT)", group=1)
        if m:
            parts = m["value"].strip().split()
            if len(parts) >= 2:
                first, last = " ".join(parts[:-1]), parts[-1]
                name_src = m["source"]
    if not last:
        last = ""
    full = " ".join(x for x in (first, last) if x)
    p["full_name"] = {
        "value": full,
        "source": name_src if full else None,
        "confidence": 0.93 if full else 0.0,
    }
    # 职务：从 EIN 通知 SOLE MBR 等，或章程 One Manager；取不到就留空，不默认 Member
    role_hit = _hit(recs, r"\b(SOLE MBR|SOLE MEMBER|MANAGING MEMBER|MEMBER|PRESIDENT|MANAGER)\b",
                    group=1, flags=re.I)
    title_map = {"SOLE MBR": "Sole Member", "SOLE MEMBER": "Sole Member",
                 "MANAGING MEMBER": "Managing Member", "MEMBER": "Member",
                 "PRESIDENT": "President", "MANAGER": "Manager"}
    title_val = title_map.get(role_hit["value"].upper()) if role_hit else None
    p["title"] = {
        "value": title_val,
        "source": role_hit["source"] if role_hit else None,
        "confidence": 0.88 if role_hit else 0.0,
    }
    p["authority_basis"] = {
        "value": "Company officer" if title_val else None,
        "source": _fuse(role_hit, legal, locator="management structure / signature block"),
        "confidence": 0.8,
        "derived": True,
        "note": "signer is the entity's sole member/manager, i.e. a company officer",
    }
    # 姓名+职务合并字段：职务无依据时只填有依据的姓名，不补 "Member" 这类推定职务
    owner_label = f"{full} - {title_val}" if (full and title_val) else full
    p["owner_label"] = {"value": owner_label or None,
                        "source": _fuse({"source": name_src}, role_hit), "confidence": 0.9}
    single_hit = _hit(recs, r"(One Manager|Sole Member|SOLE MBR)", group=1, flags=re.I)
    p["ownership"] = {
        "value": "100%" if single_hit else None,
        "source": _fuse(single_hit, locator="management structure"),
        "confidence": 0.75, "derived": True,
        "note": "single member -> 100% (derived, flagged)",
    }
    # SSN 记录：兼容 123-45-6789 / 123456789 / 123 45 6789；档案中一律掩码。
    ssn_candidates = _collect(
        recs, r"(?:SSN|Social Security Number)\s*[:#]?\s*"
              r"(\d{3}[-\s]?\d{2}[-\s]?\d{4})",
        group=1, flags=re.I, confidence=0.99)
    ssn_val = _resolve(ssn_candidates, 0.99, normalize=_digits,
                       note="multiple SSN records; kept all candidates per FR-3")
    if ssn_val:
        masked = mask_sensitive(ssn_val["value"])
        ssn_val["masked"] = masked != ssn_val["value"]
        ssn_val["value"] = masked
        for alt in ssn_val.get("alternatives", []):
            alt["value"] = mask_sensitive(alt["value"])
    p["ssn"] = ssn_val

    # ---- 联系方式 ----
    # 冲突候选只取主命中所在的联系文件，避免把 IRS/州政府电话误当成客户电话。
    email_hit = _hit(recs, r"([\w.+-]+@[\w-]+\.[A-Za-z]{2,})")
    email_candidates = []
    if email_hit:
        email_candidates = _collect(
            recs, r"([\w.+-]+@[\w-]+\.[A-Za-z]{2,})", group=1,
            source_file=email_hit["source"]["file"], confidence=0.99)
    ct["email"] = _resolve(
        email_candidates, 0.99, normalize=lambda s: s.lower(),
        note="multiple emails in the contact file; kept all candidates per FR-3")

    phone_hit = _hit(recs, r"\b(\d{10})\b") or _phone_hit(recs)
    phone_candidates = []
    if phone_hit:
        phone_pattern = r"(?<!\d)\(?(\d{3})\)?[ .-]?(\d{3})[ .-]?(\d{4})(?!\d)"
        phone_candidates = _collect(
            recs, phone_pattern, group=0,
            source_file=phone_hit["source"]["file"], confidence=0.95)
        if not any(_digits(c["value"]) == _digits(phone_hit["value"])
                   for c in phone_candidates):
            phone_candidates.append({"value": phone_hit["value"],
                                     "source": phone_hit["source"],
                                     "confidence": 0.95})
    ct["phone"] = _resolve(
        phone_candidates, 0.95, transform=_digits,
        note="multiple phones in the contact file; kept all candidates per FR-3")

    # ---- 证件/资料存在性（按内容/文件类型判定，不写死中文名） ----
    def flag(key, matcher, label_fn):
        found = next((r for r in recs if matcher(r)), None)
        d[key] = {"value": "Yes" if found else None,
                  "source": {"file": label_fn(found) if found else "n/a", "locator": "file presence"},
                  "confidence": 0.99 if found else 0.0}

    def is_articles(r):
        body = " ".join(pg["text"] for pg in r["pages"]).lower()
        return "articles of organization" in body or "公司章程" in r["rel"]

    def is_ein(r):
        body = " ".join(pg["text"] for pg in r["pages"]).lower()
        return "cp575" in body or "employer id number" in body or "ein" in r["rel"].lower()

    def is_addr_proof(r):
        return r["kind"] == "image" and re.search(r"地址|街景|address|street|lease|utility", r["rel"], re.I)

    flag("articles_of_organization", is_articles, lambda r: r["rel"])
    flag("ein_proof", is_ein, lambda r: r["rel"])
    flag("address_proof", is_addr_proof, lambda r: r["rel"])

    return profile


def write_json(path: str | Path, data) -> None:
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2),
                          encoding="utf-8")
