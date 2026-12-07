# -*- coding: utf-8 -*-
"""model.py — نموذج الطلبات الموحّد: التصنيف + تدقيق الأعداد.

مصدرا الطلبات:
- BLS (شاشة 8510): المفتاح «طلب الخدمة»، التصنيف من «وصف المرحلة».
- UPS (بوابة رخص البناء): المفتاح «رقم الطلب»، التصنيف من «حالة الطلب».

قاعدة التدقيق: مجموع فئات التصنيف يجب أن يساوي عدد الصفوف المعروضة،
و«غير محدد» يجب أن يكون صفرًا، والهدف أن تكون المقارنة مرئية لا ضمنية.
"""
from __future__ import annotations

import pandas as pd

# ---------------------------------------------------------------- BLS
STAGES_DONE = [
    "تم الاطلاع", "إعتماد رئيس البلدية لشهادة اتمام بناء", "اعتماد رئيس الجهة",
    "تم تنفيذ التعديل", "منجز",
    "أعتماد رئيس القسم الفنى للقرار الفنى",
    "اعتماد رئيس القسم الفني شهادة اتمام بناء", "تم السداد",
    # إصلاح تدقيق 2026-12: كانت تسقط في «غير محدد»
    "تم تحرير قرار فني", "تم تحرير شهادة اتمام بناء",
]
STAGES_RETURNED = [
    "طلب تعديل من المستفيد", "ارسلت الى المستفيد",
    "طلب وثائق", "ارجاع طلب",
    "رد الى المهندس", "رفض شهادة اتمام بناء",
    # إصلاح تدقيق 2026-12: رفض رئيس البلدية يعيد الطلب للاستكمال
    "رفض رئيس البلدية للقرار الفني", "رفض رئيس البلدية لشهادة اتمام بناء",
]
STAGES_REJECTED = ["مرفوض"]
STAGES_STOPPED = ["ايقاف"]
STAGES_NEW = ["جديد"]
STAGES_IN_PROGRESS = [
    "تحويل الى المراقب الفني", "تحويل الى المهندس",
    "تحويل لبلدية",
    "ارجاع طلب تقرير فنى الى رئيس القسم الفنى",
    "ارجاع من المساح", "اصدار تقرير فني للطلب المحول", "إصدار تقرير فني للطلب المحول",
    "تحويل الطلب للقسم الفني", "تحويل الطلب للمراقب الفني",
    "تحويل الطلب للمراقب الفنى لاصدار شهاده اتمام البناء",
    "تحويل الطلب لمدير الإدارة المركزية لرقابة المباني والمنشآت",
    "تحويل الى رئيس قسم الرخص (المشرف)", "استلام معد المحضر الفنى",
    # إصلاح تدقيق 2026-12
    "تحويل الطلب للمساح",
]

_STAGE_CATEGORY: dict[str, str] = {}
for _s in STAGES_DONE:
    _STAGE_CATEGORY[_s] = "منجز"
for _s in STAGES_RETURNED:
    _STAGE_CATEGORY[_s] = "معاد للمستفيد"
for _s in STAGES_REJECTED:
    _STAGE_CATEGORY[_s] = "مرفوض"
for _s in STAGES_STOPPED:
    _STAGE_CATEGORY[_s] = "ايقاف"
for _s in STAGES_NEW:
    _STAGE_CATEGORY[_s] = "جديد"
for _s in STAGES_IN_PROGRESS:
    _STAGE_CATEGORY[_s] = "تحت الإجراء"

BLS_CATEGORIES = ["منجز", "معاد للمستفيد", "مرفوض", "ايقاف", "تحت الإجراء", "جديد", "غير محدد"]

# خدمات خارج نطاق مؤشر «رخص البناء» — تُستبعد من العرض افتراضيًا لكن
# عددها يُعرض صراحة (كانت تُسقط بصمت: 6,047 صفًا = 44% من الملف).
EXCLUDED_SERVICES = [
    "اصدار شهادة الإشغال", "تجزئة أو دمج", "تحديث صك", "قرار مساحى",
    "اصدار قرار مساحي حكومي", "تصريح مظلات السيارات داخل حد الملكية",
]


def classify_bls_stage(stage) -> str:
    if stage is None or (isinstance(stage, float) and pd.isna(stage)):
        return "غير محدد"
    return _STAGE_CATEGORY.get(str(stage).strip(), "غير محدد")


# ---------------------------------------------------------------- UPS
UPS_CLOSED = ("مكتمل", "مرفوض", "ملغي")  # نفس تعريف ups_core.CLOSED_STATUSES
UPS_INPROG_EXTRA = ["جاري تجهيز الطلب", "توزيع الطلب"]
UPS_STATUSES_KNOWN = [
    "مكتمل", "استكمال التعديلات", "مرفوض", "قيد العمل - المهندس",
    "بانتظار السداد", "ملغي", "قيد العمل - مشرف رخص البناء",
] + UPS_INPROG_EXTRA


def ups_inprog_mask(frame: pd.DataFrame, col: str = "حالة الطلب") -> pd.Series:
    return frame[col].str.contains("قيد العمل", na=False) | frame[col].isin(UPS_INPROG_EXTRA)


def ups_active_mask(frame: pd.DataFrame, col: str = "حالة الطلب") -> pd.Series:
    return ~frame[col].isin(UPS_CLOSED)


def ups_bucket(status: str) -> str:
    """فئة KPI لطلب UPS."""
    s = str(status).strip()
    if s == "مكتمل":
        return "مكتمل"
    if s in UPS_INPROG_EXTRA or "قيد العمل" in s:
        return "قيد العمل"
    if s in ("بانتظار السداد", "استكمال التعديلات", "مرفوض", "ملغي"):
        return s
    return "غير مصنّف"


# ---------------------------------------------------------------- Verification
def check(name: str, ok: bool, detail: str) -> dict:
    return {"البند": name, "النتيجة": "✅" if ok else "⚠️", "التفصيل": detail}


def verify_bls(df_file: pd.DataFrame, df_shown: pd.DataFrame, key: str = "طلب الخدمة") -> list[dict]:
    """تدقيق أعداد BLS: ملف → معروض → فئات."""
    out = []
    total_file = len(df_file)
    if key in df_file.columns:
        uniq = int(df_file[key].astype(str).str.strip().nunique())
        out.append(check("مفتاح «طلب الخدمة» فريد بلا تكرار", uniq == total_file,
                         f"صفوف الملف {total_file:,} — قيم فريدة {uniq:,} — تكرار {total_file - uniq:,}"))
    excluded = total_file - len(df_shown) if "نوع الخدمة" in df_file.columns else 0
    out.append(check("الخدمات المستبعدة معلنة (لا إسقاط صامت)", True,
                     f"معروض {len(df_shown):,} من {total_file:,} — مستبعد خارج النطاق {excluded:,}"))
    if "تصنيف" in df_shown.columns:
        counts = df_shown["تصنيف"].value_counts().to_dict()
        ssum = int(sum(counts.values()))
        out.append(check("مجموع فئات التصنيف = المعروض", ssum == len(df_shown),
                         " + ".join(f"{k} {int(v):,}" for k, v in counts.items())))
        unspec = int(counts.get("غير محدد", 0))
        detail = "لا مراحل غير مصنّفة"
        if unspec:
            top = (df_shown[df_shown["تصنيف"] == "غير محدد"]["وصف المرحلة"]
                   .value_counts().head(5).to_dict() if "وصف المرحلة" in df_shown.columns else {})
            detail = f"مراحل غير مصنّفة: {top}"
        out.append(check("«غير محدد» = صفر", unspec == 0, detail))
    return out


def verify_ups(df: pd.DataFrame, key: str = "رقم الطلب") -> list[dict]:
    out = []
    total = len(df)
    uniq = int(df[key].astype(str).str.strip().nunique()) if key in df.columns else 0
    out.append(check("مفتاح «رقم الطلب» فريد بلا تكرار", uniq == total,
                     f"صفوف {total:,} — قيم فريدة {uniq:,} — تكرار {total - uniq:,}"))
    if "حالة الطلب" in df.columns:
        buckets = df["حالة الطلب"].map(ups_bucket).value_counts().to_dict()
        ssum = int(sum(buckets.values()))
        out.append(check("مجموع بطاقات KPI = الإجمالي", ssum == total,
                         " + ".join(f"{k} {int(v):,}" for k, v in buckets.items())))
        un = int(buckets.get("غير مصنّف", 0))
        detail = "كل الحالات معروفة"
        if un:
            known = set(UPS_STATUSES_KNOWN)
            extra = df[~df["حالة الطلب"].isin(known)]["حالة الطلب"].value_counts().head(5).to_dict()
            detail = f"حالات جديدة غير معروفة: {extra}"
        out.append(check("لا حالات غير مصنّفة", un == 0, detail))
        active = int(ups_active_mask(df).sum())
        out.append(check("النشط فعليًا = غير (مكتمل/مرفوض/ملغي)", True,
                         f"نشط {active:,} — أرشيف مغلق {total - active:,}"))
    return out
