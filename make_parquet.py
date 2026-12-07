# -*- coding: utf-8 -*-
"""make_parquet.py — توليد نسخ Parquet سريعة من ملفات الطلبات.

يُشغَّل من وكيل الجهاز الداخلي بعد كل سحب، أو يدويًا:
    python make_parquet.py
ينتج: data.parquet (بدون أعمدة الهوية) + ups_requests.parquet
اللوحة تفضّل Parquet — فتح أسرع وذاكرة أقل على Streamlit Cloud.
"""
from __future__ import annotations

import os

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
BLS_COLS = [
    "طلب الخدمة", "السنة", "نوع الخدمة", "وصف المرحلة", "الجهة",
    "تاريخ الطلب", "تاريخ الطلب ميلادي", "رقم الرخصة", "سنة الرخصة",
    "تاريخ المراجعة", "تاريخ المراجعة ميلادي", "رقم الطلب",
]
PII_DROP = ["رقم الهوية", "نوع الهوية", "المالك"]
UPS_COLS = ["رقم الطلب", "رقم الرخصة", "تاريخ الطلب", "اسم المستفيد", "الحي", "حالة الطلب", "نوع الخدمة"]


def convert(xlsx: str, parquet: str, cols: list[str]) -> int:
    src = os.path.join(BASE, xlsx)
    if not os.path.exists(src):
        print(f"تخطي (غير موجود): {xlsx}")
        return 0
    df = pd.read_excel(src, dtype=str)
    keep = [c for c in cols if c in df.columns and c not in PII_DROP]
    df = df[keep].fillna("")
    out = os.path.join(BASE, parquet)
    tmp = out + ".tmp"
    df.to_parquet(tmp, index=False)
    os.replace(tmp, out)
    print(f"{parquet}: {len(df):,} صف × {len(keep)} عمود — {os.path.getsize(out)/1e6:.2f} MB")
    return len(df)


def main() -> int:
    convert("data.xlsx", "data.parquet", BLS_COLS)
    convert("ups_requests.xlsx", "ups_requests.parquet", UPS_COLS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
