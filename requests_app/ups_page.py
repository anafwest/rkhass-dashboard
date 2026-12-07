# -*- coding: utf-8 -*-
"""ups_page.py — صفحة طلبات UPS (بوابة رخص البناء) بعد إعادة الهيكلة."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime

import pandas as pd
import plotly.express as px
import streamlit as st

from . import loaders, model, ui

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read_json(name: str) -> dict:
    try:
        with open(os.path.join(BASE, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def render() -> None:
    import ups_core as core

    state = _read_json("ups_sync_state.json")
    attempt = _read_json("ups_sync_last_attempt.json")
    publish = _read_json("ups_sync_publish.json")

    df = loaders.load_ups()
    if df is None:
        st.warning("⚠️ ملف ups_requests.xlsx غير موجود — شغّل وكيل السحب على الجهاز الداخلي أولًا (ups_sync_fast.py).")
        return

    verify = loaders.verify_ups_snapshot()
    valid_years = sorted(
        int(re.sub(r"\D", "", v)) for v in df["السنة الهجرية"].unique()
        if v != "غير محدد" and re.sub(r"\D", "", v)
    )
    year_range = f"{valid_years[0]}–{valid_years[-1]} هـ" if valid_years else "غير محدد"
    closed_pre = int((~model.ups_active_mask(df)).sum())
    active_pre = len(df) - closed_pre

    finished = state.get("sync_finished_at") or state.get("last_success")
    pull_ts, age_h = "غير موثّق", None
    if verify["ok"] and finished:
        from zoneinfo import ZoneInfo
        try:
            ts = datetime.fromisoformat(str(finished))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=ZoneInfo("Asia/Riyadh"))
            pull_ts = ts.strftime("%d-%m-%Y %H:%M")
            age_h = (datetime.now(ZoneInfo("Asia/Riyadh")) - ts).total_seconds() / 3600
        except Exception:
            pull_ts = str(finished)

    badge = ui.freshness_badge(pull_ts, age_h) if verify["ok"] else (
        '<span class="badge" style="background:rgba(220,38,38,0.15);color:#fca5a5;'
        'border:1px solid rgba(220,38,38,0.3)">⚠️ لقطة غير موثقة</span>')
    pages = f"{state.get('pages_completed', '؟')}/{state.get('pages_expected', '؟')}" if verify["ok"] else "غير موثّق"
    cov = state.get("coverage")
    cov_txt = f"{float(cov) * 100:.1f}%" if verify["ok"] and isinstance(cov, (int, float)) else "غير موثّقة"

    ui.header_bar(
        "📦 مؤشر أداء رخص البناء — طلبات UPS",
        [f"إجمالي السجلات: {len(df):,} — النشط فعليًا: {active_pre:,} — الأرشيف المغلق: {closed_pre:,} | النطاق الزمني: {year_range}",
         f"آخر سحب مكتمل موثّق: {pull_ts} | الصفحات: {pages} | التغطية: {cov_txt}"],
        badge,
    )
    if not verify["ok"]:
        st.error("⚠️ لا يمكن اعتبار هذه اللقطة سحبًا مكتملًا موثقًا. الأسباب:")
        for issue in verify["issues"]:
            st.markdown(f"- {issue}")
        if attempt:
            st.info(f"آخر محاولة سحب: {attempt.get('started_at', '؟')} — الحالة: {attempt.get('status', '؟')} — الخطأ: {attempt.get('error', 'لا يوجد')}")
        st.info("💡 اضغط «طلب سحب جديد الآن» في شريط المزامنة أعلاه — سينفّذه جهاز السحب الداخلي ويوثّق اللقطة (SHA-256 + تغطية الصفحات).")
    elif age_h is not None and age_h > 24:
        st.warning(f"⚠️ آخر سحب موثّق عمره {int(age_h // 24)} يوم — البيانات المعروضة قد تكون قديمة.")

    total = len(df)
    buckets = df["فئة"].value_counts().to_dict()
    done_u = int(buckets.get("مكتمل", 0)); inprog_u = int(buckets.get("قيد العمل", 0))
    pending_u = int(buckets.get("بانتظار السداد", 0)); amend_u = int(buckets.get("استكمال التعديلات", 0))
    rej_u = int(buckets.get("مرفوض", 0)); cancel_u = int(buckets.get("ملغي", 0))
    unclass_u = int(buckets.get("غير مصنّف", 0))
    active_u = int(model.ups_active_mask(df).sum())
    closed_u = total - active_u
    if unclass_u:
        st.warning(f"⚠️ يوجد {unclass_u:,} طلب بحالة غير مصنّفة — راجع تدقيق الأعداد.")

    ui.kpi_grid([
        ("k-total", total, "📋 إجمالي السجلات", "يشمل الأرشيف المغلق", ""),
        ("k-active", active_u, "🟣 نشط فعليًا", "غير مكتمل/مرفوض/ملغي", ""),
        ("k-done", done_u, "✅ مكتمل", f"{ui.pct(done_u, total)}% من الإجمالي", ""),
        ("k-prog", inprog_u, "⚙️ قيد العمل", f"{ui.pct(inprog_u, total)}% من الإجمالي", ""),
        ("k-ret", amend_u, "🔄 استكمال التعديلات", f"{ui.pct(amend_u, total)}% من الإجمالي", ""),
        ("k-total", pending_u, "💳 بانتظار السداد", f"{ui.pct(pending_u, total)}% من الإجمالي", 'style="color:#2563eb"'),
        ("k-rej", rej_u, "❌ مرفوض", f"{ui.pct(rej_u, total)}% من الإجمالي", ""),
        ("k-stop", cancel_u, "⛔ ملغي", f"{ui.pct(cancel_u, total)}% من الإجمالي", 'style="color:#64748b"'),
    ])
    st.markdown(f"""<div class="metric-row">
        <div class="metric-card"><div class="metric-val">{round(done_u/closed_u*100,1) if closed_u else 0}%</div><div class="metric-lbl">📈 الإنجاز بين المغلقة ({closed_u:,})</div></div>
        <div class="metric-card"><div class="metric-val">{ui.pct(done_u, total)}%</div><div class="metric-lbl">✅ المكتمل من إجمالي السجلات</div></div>
        <div class="metric-card"><div class="metric-val">{ui.pct(active_u, total)}%</div><div class="metric-lbl">🟣 النشط من إجمالي السجلات</div></div>
        <div class="metric-card"><div class="metric-val">{ui.pct(rej_u, total)}%</div><div class="metric-lbl">❌ المرفوض من إجمالي السجلات</div></div>
    </div>""", unsafe_allow_html=True)

    # ---------------- فلاتر ----------------
    if st.button(("◀ إخفاء" if st.session_state.get("ups_show_filters") else "▶ إظهار") + " الفلتر",
                 key="ups-filter-btn", type="primary"):
        st.session_state.ups_show_filters = not st.session_state.get("ups_show_filters", False)
        st.rerun()
    flt_status, flt_service, flt_area, flt_year, search = [], [], [], [], ""
    if st.session_state.get("ups_show_filters"):
        st.markdown('<div class="section-title">🔍 تصفية الطلبات</div>', unsafe_allow_html=True)
        fc1, fc2, fc3, fc4 = st.columns(4)
        with fc1: flt_status = st.multiselect("حالة الطلب", sorted(df["حالة الطلب"].astype(str).unique()), default=None, placeholder="الكل", key="ups_f_status")
        with fc2: flt_service = st.multiselect("نوع الخدمة", sorted(df["نوع الخدمة"].astype(str).unique()), default=None, placeholder="الكل", key="ups_f_svc")
        with fc3: flt_area = st.multiselect("الحي", sorted(df["الحي"].astype(str).unique()), default=None, placeholder="الكل", key="ups_f_area")
        with fc4:
            yopts = sorted(df["السنة الهجرية"].astype(str).unique(),
                           key=lambda v: 0 if v == "غير محدد" else int(re.sub(r"\D", "", v) or 0), reverse=True)
            flt_year = st.multiselect("السنة الهجرية", yopts, default=None, placeholder="الكل", key="ups_f_year")
        search = st.text_input("🔎 بحث برقم الطلب أو رقم الرخصة أو اسم المستفيد", placeholder="مثال: BLS-LR268184", key="ups_search")

    f = df
    if flt_status: f = f[f["حالة الطلب"].isin(flt_status)]
    if flt_service: f = f[f["نوع الخدمة"].isin(flt_service)]
    if flt_area: f = f[f["الحي"].isin(flt_area)]
    if flt_year: f = f[f["السنة الهجرية"].isin(flt_year)]
    if search:
        t = search.strip()
        f = f[f["رقم الطلب"].str.contains(t, case=False, na=False, regex=False)
              | f["رقم الرخصة"].str.contains(t, case=False, na=False, regex=False)
              | f["اسم المستفيد"].str.contains(t, case=False, na=False, regex=False)]

    stage_labels = {"الكل": "📋 الكل", "نشط": "🟣 نشط", "مكتمل": "✅ مكتمل", "قيد العمل": "⚙️ قيد العمل",
                    "استكمال التعديلات": "🔄 استكمال التعديلات", "مرفوض": "❌ مرفوض",
                    "بانتظار السداد": "💳 بانتظار السداد", "ملغي": "⛔ ملغي"}
    stage_counts = {"الكل": total, "نشط": active_u, "مكتمل": done_u, "قيد العمل": inprog_u,
                    "استكمال التعديلات": amend_u, "مرفوض": rej_u, "بانتظار السداد": pending_u, "ملغي": cancel_u}
    stages = list(stage_labels)
    cols = st.columns(len(stages))
    for i, s in enumerate(stages):
        with cols[i]:
            active = st.session_state.get("ups_stage", "الكل") == s
            if st.button(f"{stage_labels[s]} ({stage_counts[s]:,})", key=f"ups_btn_{s}", width="stretch",
                         type="primary" if active else "secondary"):
                st.session_state.ups_stage = s
                st.rerun()
    stage = st.session_state.get("ups_stage", "الكل")
    if stage == "نشط":
        f = f[model.ups_active_mask(f)]
    elif stage == "قيد العمل":
        f = f[model.ups_inprog_mask(f)]
    elif stage != "الكل":
        f = f[f["حالة الطلب"] == stage]
    st.markdown(f'<div class="section-title">📊 عرض: {stage_labels[stage]} — {len(f):,} سجل</div>', unsafe_allow_html=True)

    # ---------------- رسوم ----------------
    st.markdown('<div class="section-title">📈 التوزيعات والاتجاهات</div>', unsafe_allow_html=True)
    cmap = {"مكتمل": "#15803d", "استكمال التعديلات": "#2563eb", "مرفوض": "#dc2626",
            "قيد العمل - المهندس": "#d97706", "بانتظار السداد": "#0891b2", "ملغي": "#94a3b8",
            "قيد العمل - مشرف رخص البناء": "#d97706", "جاري تجهيز الطلب": "#d97706", "توزيع الطلب": "#ca8a04"}
    ur1, ur2, ur3 = st.columns(3)
    with ur1:
        st.markdown('<div class="box"><div class="box-title">🍩 توزيع الطلبات حسب الحالة</div>', unsafe_allow_html=True)
        pie = f["حالة الطلب"].value_counts().reset_index(); pie.columns = ["الحالة", "العدد"]
        fig = px.pie(pie, names="الحالة", values="العدد", hole=0.55, color="الحالة", color_discrete_map=cmap)
        fig.update_layout(height=220, margin=dict(l=5, r=5, t=10, b=5), legend=dict(font=dict(size=9), orientation="h", y=-0.1))
        fig.update_traces(textposition="inside", textinfo="percent", textfont_size=10, marker=dict(line=dict(color="white", width=2)))
        st.plotly_chart(fig, width="stretch"); st.markdown("</div>", unsafe_allow_html=True)
    with ur2:
        st.markdown('<div class="box"><div class="box-title">📊 توزيع الطلبات حسب نوع الخدمة</div>', unsafe_allow_html=True)
        svc = f["نوع الخدمة"].value_counts().reset_index(); svc.columns = ["الخدمة", "العدد"]
        fig = px.bar(svc, x="الخدمة", y="العدد", color="العدد", color_continuous_scale=["#bbf7d0", "#15803d"])
        fig.update_layout(height=220, margin=dict(l=5, r=5, t=10, b=40), showlegend=False,
                          xaxis=dict(tickfont=dict(size=9), tickangle=-30), yaxis=dict(tickfont=dict(size=9)))
        st.plotly_chart(fig, width="stretch"); st.markdown("</div>", unsafe_allow_html=True)
    with ur3:
        st.markdown('<div class="box"><div class="box-title">📈 توزيع الطلبات حسب الحالات الرئيسية والسنة</div>', unsafe_allow_html=True)
        sy = f.groupby(["السنة الهجرية", "حالة الطلب"], observed=True).size().reset_index(name="العدد")
        fig = px.bar(sy, x="السنة الهجرية", y="العدد", color="حالة الطلب", barmode="stack", color_discrete_map=cmap)
        fig.update_layout(height=220, margin=dict(l=5, r=5, t=10, b=5), legend=dict(font=dict(size=8), orientation="h", y=-0.15))
        st.plotly_chart(fig, width="stretch"); st.markdown("</div>", unsafe_allow_html=True)

    ui.verification_expander(model.verify_ups(df), "مفتاح UPS: رقم الطلب")

    st.markdown(f'<div class="section-title">📋 الجدول التفصيلي — {len(f):,} سجل</div>', unsafe_allow_html=True)
    show = f[["رقم الطلب", "رقم الرخصة", "تاريخ الطلب", "اسم المستفيد", "الحي", "نوع الخدمة", "حالة الطلب"]]
    MAX_SHOW = 1000
    if len(show) > MAX_SHOW:
        st.caption(f"يعرض أول {MAX_SHOW:,} سجل من {len(show):,} — ضيّق النتائج بالفلتر أو البحث لعرض الباقي (تحديد العرض يجعل الصفحة أسرع).")
        show = show.head(MAX_SHOW)
    st.dataframe(show, width="stretch", height=400, hide_index=True)
    pub_status = (publish or state.get("publish") or {}).get("status")
    pub_txt = ""
    if verify["ok"] and pub_status == "ok":
        pub_txt = f" | نُشر إلى GitHub: {str(publish.get('commit',''))[:12]}"
    st.markdown(f'<div class="footer">نظام التصاريح الموحد — قسم رخص البناء © {datetime.now().year} | آخر سحب عبر وكيل الجهاز الداخلي (جلسة متصفح موثقة){pub_txt}</div>', unsafe_allow_html=True)
