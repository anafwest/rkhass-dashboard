# -*- coding: utf-8 -*-
"""loaders.py — تحميل سريع مخزّن مؤقتًا.

لماذا كان الفتح بطيئًا؟ dashboard القديم كان يعيد قراءة ملفي Excel
(1.4MB + 3.5MB) ومعالجتهما عند كل تفاعل (كل ضغطة زر = rerun كامل).
الحل:
1) Parquet أولًا (أسرع بمراتب من Excel) يُولّده make_parquet.py / الوكيل.
2) @st.cache_data بمفتاح بصمة الملف (mtime+size) — التفاعلات لا تعيد القراءة.
3) أعمدة العرض فقط — لا تُحمّل أعمدة الهوية (رقم الهوية/نوع الهوية/المالك).
"""
from __future__ import annotations

import os
from datetime import datetime

import pandas as pd
import streamlit as st
from zoneinfo import ZoneInfo

from . import model

RIYADH = ZoneInfo("Asia/Riyadh")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# أعمدة BLS اللازمة للعرض فقط (تُستبعد بيانات الهوية من ذاكرة اللوحة)
BLS_DISPLAY_COLS = [
    "طلب الخدمة", "السنة", "نوع الخدمة", "وصف المرحلة", "الجهة",
    "تاريخ الطلب", "تاريخ الطلب ميلادي", "رقم الرخصة", "سنة الرخصة",
    "تاريخ المراجعة", "تاريخ المراجعة ميلادي", "رقم الطلب",
]
UPS_COLS = ["رقم الطلب", "رقم الرخصة", "تاريخ الطلب", "اسم المستفيد", "الحي", "حالة الطلب", "نوع الخدمة"]
PII_COLS = ["رقم الهوية", "نوع الهوية", "المالك"]


def _path(name: str) -> str:
    return os.path.join(BASE, name)


def file_sig(name: str) -> tuple | None:
    p = _path(name)
    if not os.path.exists(p):
        return None
    s = os.stat(p)
    return (s.st_mtime_ns, s.st_size)


def best_source(base_name: str) -> str | None:
    """Parquet إن وُجد وليس أقدم من Excel، وإلا Excel."""
    pq, xl = _path(base_name + ".parquet"), _path(base_name + ".xlsx")
    if os.path.exists(pq) and (not os.path.exists(xl) or os.path.getmtime(pq) >= os.path.getmtime(xl)):
        return pq
    return xl if os.path.exists(xl) else (pq if os.path.exists(pq) else None)


def pulled_at_str(name_noext: str) -> tuple[str, float | None]:
    """(نص آخر سحب، العمر بالساعات) من زمن ملف البيانات."""
    src = best_source(name_noext)
    if not src:
        return "غير معروف", None
    ts = datetime.fromtimestamp(os.path.getmtime(src), RIYADH)
    age_h = (datetime.now(RIYADH) - ts).total_seconds() / 3600
    return ts.strftime("%d-%m-%Y %H:%M"), age_h


def _read_table(src: str, cols: list[str]) -> pd.DataFrame:
    if src.endswith(".parquet"):
        df = pd.read_parquet(src)
        return df[[c for c in cols if c in df.columns]]
    return pd.read_excel(src, dtype=str, usecols=lambda c: c in cols)


def _process_bls(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    ren = {}
    for c in df.columns:
        cs = str(c).strip()
        if cs == "طلب الخدمة":
            ren[c] = "رقم طلب الخدمة"
    df.rename(columns=ren, inplace=True)
    for dcol in ["تاريخ الطلب ميلادي", "تاريخ المراجعة ميلادي"]:
        if dcol in df.columns:
            s = df[dcol].astype(str).str.strip()
            parsed = pd.to_datetime(s, format="%d/%m/%Y", errors="coerce")
            if parsed.isna().all():
                parsed = pd.to_datetime(s, errors="coerce")
            df[dcol] = parsed
    if "تاريخ الطلب ميلادي" in df.columns:
        df["الشهر"] = df["تاريخ الطلب ميلادي"].dt.month
        df["اسم الشهر"] = df["تاريخ الطلب ميلادي"].dt.strftime("%Y-%m")
        df["اليوم"] = df["تاريخ الطلب ميلادي"].dt.day_name()
        if "تاريخ المراجعة ميلادي" in df.columns:
            df["مدة الإنجاز (أيام)"] = (
                df["تاريخ المراجعة ميلادي"] - df["تاريخ الطلب ميلادي"]
            ).dt.days.clip(lower=0)
    if "السنة" not in df.columns and "سنة الرخصة" in df.columns:
        df["السنة"] = df["سنة الرخصة"]
    if "السنة" in df.columns:
        df["السنة"] = df["السنة"].astype(str)
    if "وصف المرحلة" in df.columns:
        df["تصنيف"] = df["وصف المرحلة"].map(model.classify_bls_stage).astype("category")
    for c in ["نوع الخدمة", "الجهة"]:
        if c in df.columns:
            df[c] = df[c].astype("category")
    return df


@st.cache_data(show_spinner="⏳ جارٍ تحميل طلبات BLS…", ttl=None)
def _load_bls_cached(sig: tuple, src: str) -> pd.DataFrame:
    return _process_bls(_read_table(src, BLS_DISPLAY_COLS))


def load_bls() -> pd.DataFrame | None:
    src = best_source("data")
    if not src:
        return None
    return _load_bls_cached(file_sig(os.path.basename(src)), src)


def load_bls_file_meta() -> dict:
    src = best_source("data")
    ts, age = pulled_at_str("data")
    n = None
    if src and src.endswith(".parquet"):
        try:
            import pyarrow.parquet as pq
            n = pq.ParquetFile(src).metadata.num_rows
        except Exception:
            pass
    return {"source": os.path.basename(src) if src else None, "pulled_at": ts, "age_h": age, "rows_hint": n}


@st.cache_data(show_spinner="⏳ جارٍ التحقق من توثيق لقطة UPS…", ttl=None)
def _verify_ups_cached(state_sig: tuple | None, pq_sig: tuple | None, xlsx_sig: tuple | None) -> dict:
    """توثيق سريع للقطة UPS — نفس دلالات ups_core.verify_snapshot_state
    لكن دون قراءة Excel خلية-خلية عند كل تفاعل (كانت 14 ثانية):
    SHA-256 للملف من core.file_sha256 + عدد الصفوف من Parquet المطابق،
    وفحص حقول الحالة حرفيًا كما في core. التحقق العميق (تطبيع كل صف)
    يبقى في جهة السحب (commit_snapshot) وفي verify_counts.py."""
    import json as _json

    import ups_core as core

    try:
        with open(_path("ups_sync_state.json"), encoding="utf-8") as f:
            state = _json.load(f)
    except Exception:
        state = {}
    issues: list[str] = []
    if not state:
        issues.append("لا توجد حالة مزامنة موثقة (ups_sync_state.json)")
    xlsx = _path("ups_requests.xlsx")
    sha = core.file_sha256(xlsx) if os.path.exists(xlsx) else None
    if not os.path.exists(xlsx):
        issues.append("ملف اللقطة غير موجود: ups_requests.xlsx")
    df = load_ups()
    rows = int(len(df)) if df is not None else None
    if state:
        state_sha = state.get("snapshot_sha256") or state.get("sha256")
        state_rows = state.get("rows", state.get("file_rows"))
        if not state_sha:
            issues.append("الحالة لا تحتوي بصمة SHA-256")
        elif sha and state_sha != sha:
            issues.append("بصمة الملف لا تطابق بصمة الحالة")
        if state_rows is None:
            issues.append("الحالة لا تحتوي عدد الصفوف")
        elif rows is not None and int(state_rows) != rows:
            issues.append(f"عدد صفوف الملف {rows} لا يطابق الحالة {state_rows}")
        if state.get("bootstrap") is True:
            issues.append("الحالة مصدرها bootstrap وليست سحبًا حيًا")
        if state.get("data_origin") != "live_sync":
            issues.append("مصدر البيانات ليس سحبًا حيًا موثقًا (data_origin != live_sync)")
        if state.get("verified") is not True:
            issues.append("اللقطة غير معلّمة كموثقة (verified != true)")
        cov = state.get("coverage")
        try:
            if cov is None or float(cov) < 1.0:
                issues.append(f"التغطية غير مكتملة: {cov}")
        except (TypeError, ValueError):
            issues.append("قيمة التغطية غير صالحة")
        pe, pc = state.get("pages_expected"), state.get("pages_completed")
        try:
            if pe is None or pc is None or int(pc) != int(pe):
                issues.append(f"الصفحات المنجزة {pc} لا تطابق المتوقعة {pe}")
        except (TypeError, ValueError):
            issues.append("قيم الصفحات غير صالحة")
        if state.get("cross_page_duplicate_count"):
            issues.append("الحالة تسجل تكرارات بين الصفحات")
        if state.get("blank_ids"):
            issues.append("الحالة تسجل معرّفات فارغة")
        if state.get("conflicting_duplicates"):
            issues.append("الحالة تسجل تكرارات متعارضة")
    return {"ok": not issues, "issues": issues, "rows": rows, "sha256": sha,
            "state_rows": state.get("rows") if state else None}


def verify_ups_snapshot() -> dict:
    return _verify_ups_cached(
        file_sig("ups_sync_state.json"), file_sig("ups_requests.parquet"), file_sig("ups_requests.xlsx")
    )


@st.cache_data(show_spinner="⏳ جارٍ تحميل طلبات UPS…", ttl=None)
def _load_ups_cached(sig: tuple, src: str) -> pd.DataFrame:
    import ups_core as core
    if src.endswith(".parquet"):
        df = pd.read_parquet(src)
        df = df[[c for c in UPS_COLS if c in df.columns]].copy()
        for c in df.columns:
            df[c] = df[c].astype(str).str.strip()
    else:
        df = pd.read_excel(src, dtype=str, keep_default_na=False)
        df = df.copy().fillna("")
        for c in df.columns:
            df[c] = df[c].astype(str).str.strip().replace({"nan": "", "None": ""})
    df["السنة الهجرية"] = df["تاريخ الطلب"].map(core.extract_hijri_year).astype("category")
    df["فئة"] = df["حالة الطلب"].map(model.ups_bucket).astype("category")
    for c in ["نوع الخدمة", "الحي", "حالة الطلب"]:
        if c in df.columns:
            df[c] = df[c].astype("category")
    return df


def load_ups() -> pd.DataFrame | None:
    src = best_source("ups_requests")
    if not src:
        return None
    return _load_ups_cached(file_sig(os.path.basename(src)), src)
