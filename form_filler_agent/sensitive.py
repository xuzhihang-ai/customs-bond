"""敏感号码掩码：SSN / 证件号只保留后四位。"""
from __future__ import annotations

import re

# 兼容 123-45-6789、123456789、123 45 6789
MASK_RE = re.compile(r"(?<!\d)(\d{3})[-\s]?(\d{2})[-\s]?(\d{4})(?!\d)")


def mask_sensitive(value: str) -> str:
    """把 9 位号码掩码为 ***-**-后四位；不匹配的值原样返回。"""
    return MASK_RE.sub(lambda m: f"***-**-{m.group(3)}", str(value))
