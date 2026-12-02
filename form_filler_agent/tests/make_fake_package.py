"""生成一份与真实案例完全不同的假客户资料包，用于验证识别逻辑的通用性。

假公司：Northwind Harbor Trading LLC（纽约州，与 BrightCrate/加州完全不同）
"""
from pathlib import Path

import pymupdf

BASE = Path(__file__).resolve().parent / "fake_package"
BASE.mkdir(parents=True, exist_ok=True)


def write_pdf(name: str, text: str) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((40, 50), text, fontsize=9, fontname="helv")
    doc.save(BASE / name)
    doc.close()


write_pdf("Northwind Harbor Trading LLC——公司章程.pdf", """STATE OF NEW YORK
Department of State
ARTICLES OF ORGANIZATION
NY LIMITED LIABILITY COMPANY

N20260318742
Limited Liability Company Name
Northwind Harbor Trading LLC
Initial Street Address of Principal Office of LLC
Principal Address
1280 BROADWAY AVE
NEW YORK, NY 10001
Initial Mailing Address of LLC
Mailing Address
1280 BROADWAY AVE
NEW YORK, NY 10001

Agent for Service of Process
Agent Name
WEBBER MARCUS DANIEL
Agent Address
1280 BROADWAY AVE
NEW YORK, NY 10001

Purpose Statement
The purpose of the limited liability company is to engage in any lawful act or activity.

Management Structure
The LLC will be managed by
One Manager

Electronic Signature
By signing, I affirm under penalty of perjury that the information herein is true and correct.
MARCUS DANIEL WEBBER
Organizer Signature
03/14/2025
Date
STATE OF NEW YORK
File No.: N20260318742
Date Filed: 3/14/2025
""")

write_pdf("Northwind Harbor Trading LLC——申请通知书.pdf", """New York Department of State
Initial Business Filing Approved
Entity Name: Northwind Harbor Trading LLC
Entity Type: Limited Liability Company - NY
Entity No.: N20260318742
Document Type: Initial Filing
File Date: 03/14/2025
1280 BROADWAY AVE
NEW YORK, NY 10001
""")

write_pdf("Northwind Harbor Trading LLC——EIN.pdf", """Notice CP575G
Employer ID Number 83-1746029
Page 1/1
Department Of the Treasury
Internal Revenue Service
Philadelphia, PA 19255-0023

NORTHWIND HARBOR TRADING LLC
MARCUS DANIEL WEBBER SOLE MBR
1280 BROADWAY AVE
NEW YORK, NY 10001

April 02, 2025
Your EIN is 83-1746029
""")

(BASE / "Northwind Harbor Trading LLC——SSN.txt").write_text(
    "WEBBER\nMARCUS DANIEL\nNY\n02/18/1979\n"
    "1280 BROADWAY AVE, NEW YORK, NY 10001\n"
    "SSN: 512-44-9081\nDOB: 02/18/1979\n", encoding="utf-8")

(BASE / "邮箱电话.txt").write_text(
    "northwind.harbor.trade@example.com----pw----\n\n2125550147\n", encoding="utf-8")

print(f"generated {len(list(BASE.iterdir()))} files in {BASE}")
