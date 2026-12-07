# -*- coding: utf-8 -*-
"""bls_page.py — صفحة طلبات BLS (شاشة 8510) بعد إعادة الهيكلة."""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from . import loaders, model, ui


def render() -> None:
    df_raw = loaders.load_bls()
    if df_raw is None:
        st.warning("⚠️ لا يوجد ملف بيانات BLS (data.xlsx / data.parquet) — شغّل وكيل السحب على الجهاز الداخلي أولًا.")
        return

    meta = loaders.load_bls_file_meta()
    show_excluded = st.session_state.get("bls_show_excluded", False)
    df = df_raw if show_excluded else df_raw[~df_raw["نوع الخدمة"].isin(model.EXCLUDED_SERVICES)].copy()
    n_file = len(df_raw)
    n_excluded = n_file - (len(df_raw) if show_excluded else len(df_raw[~df_raw["نوع الخدمة"].isin(model.EXCLUDED_SERVICES)]))

    # ---------------- فلاتر ----------------
    if "تاريخ الطلب ميلادي" in df.columns and not df["تاريخ الطلب ميلادي"].isna().all():
        min_date, max_date = df["تاريخ الطلب ميلادي"].min(), df["تاريخ الطلب ميلادي"].max()
        today = max_date
    else:
        min_date, max_date, today = datetime(2023, 1, 1), datetime.now(), datetime.now()

    if st.button(("◀ إخفاء" if st.session_state.get("show_filters") else "▶ إظهار") + " الفلتر",
                 key="filter-btn", type="primary"):
        st.session_state.show_filters = not st.session_state.get("show_filters", False)
        st.rerun()

    sf, ef, flt_svc, flt_ent, flt_year = min_date, max_date, [], [], []
    if st.session_state.get("show_filters"):
        with st.container(border=True):
            st.markdown('<div class="section-title" style="margin:0 0 8px 0;">🔍 تصفية الطلبات</div>', unsafe_allow_html=True)
            c1, c2, c3 = st.columns(3)
            with c1:
                st.markdown("##### 📅 الفترة الزمنية (ميلادي)")
                dr = st.date_input("الفترة من وإلى", [min_date.date(), max_date.date()],
                                   min_value=min_date.date(), max_value=max_date.date(),
                                   label_visibility="collapsed", key="bls_dr")
                if len(dr) == 2:
                    sf = datetime.combine(dr[0], datetime.min.time()); ef = datetime.combine(dr[1], datetime.max.time())
                elif len(dr) == 1:
                    sf = datetime.combine(dr[0], datetime.min.time()); ef = datetime.combine(dr[0], datetime.max.time())
            with c2:
                st.markdown("##### 🔍 تصفية حسب")
                flt_svc = st.multiselect("نوع الخدمة", sorted(df["نوع الخدمة"].dropna().unique()),
                                         default=None, placeholder="الكل", key="bls_svc")
            with c3:
                flt_ent = st.multiselect("الجهة", sorted(df["الجهة"].dropna().unique()),
                                         default=None, placeholder="الكل", key="bls_ent")
                flt_year = st.multiselect("السنة", sorted(df["السنة"].dropna().unique()),
                                          default=None, placeholder="الكل", key="bls_year")
            st.session_state.bls_show_excluded = st.checkbox(
                f"إظهار الخدمات خارج نطاق المؤشر ({int(n_file - len(df_raw[~df_raw['نوع الخدمة'].isin(model.EXCLUDED_SERVICES)])):,} صف: شهادة إشغال/قرار مساحي/تحديث صك…)",
                value=show_excluded, key="bls_exc_cb")

    df_f = df.copy()
    if "تاريخ الطلب ميلادي" in df_f.columns and not df_f["تاريخ الطلب ميلادي"].isna().all():
        df_f = df_f[(df_f["تاريخ الطلب ميلادي"] >= sf) & (df_f["تاريخ الطلب ميلادي"] <= ef)]
    if flt_svc: df_f = df_f[df_f["نوع الخدمة"].isin(flt_svc)]
    if flt_ent: df_f = df_f[df_f["الجهة"].isin(flt_ent)]
    if flt_year: df_f = df_f[df_f["السنة"].isin(flt_year)]

    total = len(df_f)
    cats = df_f["تصنيف"].value_counts().to_dict() if "تصنيف" in df_f else {}
    done = int(cats.get("منجز", 0)); returned = int(cats.get("معاد للمستفيد", 0))
    rejected = int(cats.get("مرفوض", 0)); stopped = int(cats.get("ايقاف", 0))
    in_prog = int(cats.get("تحت الإجراء", 0)); new = int(cats.get("جديد", 0))
    unspecified = int(cats.get("غير محدد", 0))
    total_done = done + returned + rejected + stopped

    avg_duration = 0
    if "مدة الإنجاز (أيام)" in df_f.columns:
        dur = df_f["مدة الإنجاز (أيام)"].dropna()
        pos = dur[dur > 0]
        if len(pos):
            avg_duration = int(pos.sum() / len(pos))

    last_req = (df_raw["تاريخ الطلب ميلادي"].max().strftime("%Y-%m-%d")
                if "تاريخ الطلب ميلادي" in df_raw.columns and not df_raw["تاريخ الطلب ميلادي"].isna().all() else "غير معروف")

    ui.header_bar(
        "🏗️ مؤشر أداء رخص البناء — طلبات BLS",
        [f"أمانة منطقة الرياض — قطاع الغرب | آخر تاريخ طلب: {last_req}",
         f"صفوف ملف البيانات: {n_file:,} — المعروض في المؤشر: {len(df):,} — خارج النطاق (معلن): {n_excluded:,}"],
        ui.freshness_badge(meta["pulled_at"], meta["age_h"]),
    )
    if unspecified:
        st.warning(f"⚠️ يوجد {unspecified:,} طلب بمرحلة غير مصنّفة — راجع «تدقيق الأعداد» بالأسفل.")

    ui.kpi_grid([
        ("k-total", total, "📋 إجمالي الطلبات", "في الفترة المحددة", ""),
        ("k-done", total_done, "✅ منجز", f"{ui.pct(total_done, total)}% من الإجمالي (شامل الكل)", ""),
        ("k-ret", returned, "🔄 معاد للمستفيد", f"{ui.pct(returned, total)}% (محسوب مع منجز)", ""),
        ("k-rej", rejected, "❌ مرفوض", f"{ui.pct(rejected, total)}% (محسوب مع منجز)", ""),
        ("k-stop", stopped, "⏸️ ايقاف", f"{ui.pct(stopped, total)}% (محسوب مع منجز)", ""),
        ("k-prog", in_prog, "⚙️ تحت الإجراء", f"{ui.pct(in_prog, total)}% من الإجمالي", ""),
        ("k-new", new, "🆕 جديد", f"{ui.pct(new, total)}% من الإجمالي", ""),
    ])

    this_year = int((df_f["تاريخ الطلب ميلادي"].dt.year == today.year).sum()) if "تاريخ الطلب ميلادي" in df_f.columns and not df_f["تاريخ الطلب ميلادي"].isna().all() else 0
    st.markdown(f"""<div class="metric-row">
        <div class="metric-card"><div class="metric-val">{avg_duration} يوم</div><div class="metric-lbl">⏱️ متوسط مدة الإنجاز</div></div>
        <div class="metric-card"><div class="metric-val">{ui.pct(total_done, total)}%</div><div class="metric-lbl">📈 نسبة الإنجاز (شامل معاد للمستفيد)</div></div>
        <div class="metric-card"><div class="metric-val">{ui.pct(in_prog, total)}%</div><div class="metric-lbl">⚙️ نسبة تحت الإجراء</div></div>
        <div class="metric-card"><div class="metric-val">{this_year:,}</div><div class="metric-lbl">📅 طلبات سنة {today.year}</div></div>
    </div>""", unsafe_allow_html=True)

    # ---------------- أزرار تصفية سريعة ----------------
    filter_labels = {"الكل": "الكل", "منجز": "✅ منجز", "معاد للمستفيد": "🔄 معاد للمستفيد", "مرفوض": "❌ مرفوض",
                     "ايقاف": "⏸️ ايقاف", "تحت الإجراء": "⚙️ تحت الإجراء", "جديد": "🆕 جديد", "غير محدد": "❓ غير محدد"}
    options = list(filter_labels)
    counts = [total, done, returned, rejected, stopped, in_prog, new, unspecified]
    cols = st.columns(len(options))
    for i, (opt, cnt) in enumerate(zip(options, counts)):
        with cols[i]:
            active = st.session_state.get("filter_stage", "الكل") == opt
            if st.button(f"{filter_labels[opt]} ({cnt:,})", key=f"btn_{opt}", width="stretch",
                         type="primary" if active else "secondary"):
                st.session_state.filter_stage = opt
                st.rerun()
    stage = st.session_state.get("filter_stage", "الكل")
    if stage != "الكل":
        df_f = df_f[df_f["تصنيف"] == stage]
    st.markdown(f'<div class="section-title">📊 عرض: {filter_labels.get(stage, stage)} — {len(df_f):,} سجل</div>', unsafe_allow_html=True)

    # ---------------- الرسوم ----------------
    st.markdown('<div class="section-title">📈 التوزيعات والاتجاهات</div>', unsafe_allow_html=True)
    cmap = {"منجز": "#15803d", "معاد للمستفيد": "#2563eb", "مرفوض": "#dc2626", "ايقاف": "#9333ea",
            "تحت الإجراء": "#d97706", "جديد": "#7c3aed", "غير محدد": "#94a3b8"}
    r1, r2, r3 = st.columns(3)
    with r1:
        st.markdown('<div class="box"><div class="box-title">🍩 توزيع الطلبات حسب التصنيف</div>', unsafe_allow_html=True)
        pie = df["تصنيف"].value_counts().reset_index(); pie.columns = ["الحالة", "العدد"]
        fig = px.pie(pie, names="الحالة", values="العدد", hole=0.55, color="الحالة", color_discrete_map=cmap)
        fig.update_layout(height=220, margin=dict(l=5, r=5, t=10, b=5), legend=dict(font=dict(size=9), orientation="h", y=-0.1))
        fig.update_traces(textposition="inside", textinfo="percent", textfont_size=10, marker=dict(line=dict(color="white", width=2)))
        st.plotly_chart(fig, width="stretch"); st.markdown("</div>", unsafe_allow_html=True)
    with r2:
        st.markdown('<div class="box"><div class="box-title">📊 توزيع الطلبات حسب نوع الخدمة</div>', unsafe_allow_html=True)
        svc = df_f["نوع الخدمة"].value_counts().reset_index(); svc.columns = ["الخدمة", "العدد"]
        fig = px.bar(svc, x="الخدمة", y="العدد", color="العدد", color_continuous_scale=["#bbf7d0", "#15803d"])
        fig.update_layout(height=220, margin=dict(l=5, r=5, t=10, b=40), showlegend=False,
                          xaxis=dict(tickfont=dict(size=9), tickangle=-30), yaxis=dict(tickfont=dict(size=9)))
        st.plotly_chart(fig, width="stretch"); st.markdown("</div>", unsafe_allow_html=True)
    with r3:
        st.markdown('<div class="box"><div class="box-title">🏛️ توزيع الطلبات حسب الجهة</div>', unsafe_allow_html=True)
        ent = df_f["الجهة"].value_counts().reset_index(); ent.columns = ["الجهة", "العدد"]
        fig = px.bar(ent, x="العدد", y="الجهة", orientation="h", color="العدد", color_continuous_scale=["#bbf7d0", "#0d3320"])
        fig.update_layout(height=220, margin=dict(l=5, r=5, t=10, b=5), showlegend=False,
                          yaxis=dict(tickfont=dict(size=9)), xaxis=dict(tickfont=dict(size=9)))
        st.plotly_chart(fig, width="stretch"); st.markdown("</div>", unsafe_allow_html=True)

    r4, r5, r6 = st.columns(3)
    with r4:
        st.markdown('<div class="box"><div class="box-title">📈 الاتجاه الشهري للطلبات</div>', unsafe_allow_html=True)
        if "تاريخ الطلب ميلادي" in df_f.columns and not df_f["تاريخ الطلب ميلادي"].isna().all():
            monthly = df_f.set_index("تاريخ الطلب ميلادي").resample("ME").size().reset_index()
            monthly.columns = ["الشهر", "العدد"]
            monthly["المتوسط"] = monthly["العدد"].rolling(window=3, min_periods=1).mean().round(0)
            fig = make_subplots(specs=[[{"secondary_y": True}]])
            fig.add_trace(go.Bar(x=monthly["الشهر"], y=monthly["العدد"], name="عدد الطلبات", marker_color="#86efac", opacity=0.7), secondary_y=False)
            fig.add_trace(go.Scatter(x=monthly["الشهر"], y=monthly["المتوسط"], name="المتوسط المتحرك", line=dict(color="#15803d", width=2, dash="dot"), mode="lines"), secondary_y=True)
            fig.update_layout(height=210, margin=dict(l=5, r=5, t=10, b=5), legend=dict(font=dict(size=8), orientation="h", y=-0.15))
            st.plotly_chart(fig, width="stretch")
        else:
            st.info("بيانات التاريخ غير متوفرة")
        st.markdown("</div>", unsafe_allow_html=True)
    with r5:
        st.markdown('<div class="box"><div class="box-title">📊 مقارنة التصنيفات حسب السنة</div>', unsafe_allow_html=True)
        if "السنة" in df_f.columns:
            cat = df_f.groupby(["السنة", "تصنيف"], observed=True).size().reset_index(name="العدد")
            fig = px.bar(cat, x="السنة", y="العدد", color="تصنيف", barmode="stack", color_discrete_map=cmap)
            fig.update_layout(height=210, margin=dict(l=5, r=5, t=10, b=5), legend=dict(font=dict(size=8), orientation="h", y=-0.15))
            st.plotly_chart(fig, width="stretch")
        else:
            st.info("بيانات السنة غير متوفرة")
        st.markdown("</div>", unsafe_allow_html=True)
    with r6:
        st.markdown('<div class="box"><div class="box-title">⏱️ متوسط مدة الإنجاز حسب نوع الخدمة</div>', unsafe_allow_html=True)
        if "مدة الإنجاز (أيام)" in df_f.columns and "نوع الخدمة" in df_f.columns:
            dur = df_f[df_f["تصنيف"] == "منجز"].groupby("نوع الخدمة", observed=True)["مدة الإنجاز (أيام)"].mean().dropna().reset_index()
            dur.columns = ["نوع الخدمة", "متوسط المدة"]; dur = dur.sort_values("متوسط المدة")
            fig = px.bar(dur, x="متوسط المدة", y="نوع الخدمة", orientation="h", color="متوسط المدة", color_continuous_scale=["#fef3c7", "#d97706"])
            fig.update_layout(height=210, margin=dict(l=5, r=5, t=10, b=5), showlegend=False, xaxis=dict(title="أيام", tickfont=dict(size=9)))
            st.plotly_chart(fig, width="stretch")
        else:
            st.info("بيانات المدة غير متوفرة")
        st.markdown("</div>", unsafe_allow_html=True)

    r7, r8 = st.columns(2)
    with r7:
        st.markdown('<div class="box"><div class="box-title">📅 توزيع الطلبات حسب أيام الأسبوع</div>', unsafe_allow_html=True)
        if "اليوم" in df_f.columns:
            order = ["Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
            ar = {"Saturday": "السبت", "Sunday": "الأحد", "Monday": "الاثنين", "Tuesday": "الثلاثاء",
                  "Wednesday": "الأربعاء", "Thursday": "الخميس", "Friday": "الجمعة"}
            dc = df_f["اليوم"].value_counts().reindex(order).dropna().reset_index()
            dc.columns = ["اليوم", "العدد"]; dc["اليوم"] = dc["اليوم"].map(ar)
            fig = px.bar(dc, x="اليوم", y="العدد", color="العدد", color_continuous_scale=["#d1fae5", "#065f46"])
            fig.update_layout(height=200, margin=dict(l=5, r=5, t=10, b=5), showlegend=False)
            st.plotly_chart(fig, width="stretch")
        else:
            st.info("بيانات الأيام غير متوفرة")
        st.markdown("</div>", unsafe_allow_html=True)
    with r8:
        st.markdown('<div class="box"><div class="box-title">🔄 توزيع المراحل الأكثر تكراراً</div>', unsafe_allow_html=True)
        stages = df_f["وصف المرحلة"].value_counts().reset_index().head(12); stages.columns = ["المرحلة", "العدد"]
        fig = px.bar(stages, x="العدد", y="المرحلة", orientation="h", color="العدد", color_continuous_scale=["#e0f2fe", "#0369a1"])
        fig.update_layout(height=200, margin=dict(l=5, r=5, t=10, b=5), showlegend=False, yaxis=dict(tickfont=dict(size=8)))
        st.plotly_chart(fig, width="stretch"); st.markdown("</div>", unsafe_allow_html=True)

    if "مدة الإنجاز (أيام)" in df_f.columns:
        st.markdown('<div class="section-title">⏱️ تحليل مدة الإنجاز</div>', unsafe_allow_html=True)
        r9, r10 = st.columns(2)
        with r9:
            st.markdown('<div class="box"><div class="box-title">📈 توزيع مدة الإنجاز (أيام)</div>', unsafe_allow_html=True)
            dv = df_f["مدة الإنجاز (أيام)"].dropna(); dv = dv[dv > 0]
            if len(dv):
                fig = px.histogram(dv, nbins=25, color_discrete_sequence=["#15803d"])
                fig.update_layout(height=200, margin=dict(l=5, r=5, t=10, b=5), xaxis=dict(title="أيام", tickfont=dict(size=9)))
                st.plotly_chart(fig, width="stretch")
            else:
                st.info("لا توجد بيانات مدة إنجاز كافية")
            st.markdown("</div>", unsafe_allow_html=True)
        with r10:
            st.markdown('<div class="box"><div class="box-title">📊 أداء الجهات (متوسط مدة الإنجاز)</div>', unsafe_allow_html=True)
            if "الجهة" in df_f.columns:
                ed = df_f[df_f["تصنيف"] == "منجز"].groupby("الجهة", observed=True)["مدة الإنجاز (أيام)"].agg(["mean", "count"]).dropna().reset_index()
                ed.columns = ["الجهة", "متوسط المدة", "العدد"]
                ed = ed[ed["العدد"] >= 3].sort_values("متوسط المدة")
                if len(ed):
                    fig = px.bar(ed, x="متوسط المدة", y="الجهة", orientation="h", color="متوسط المدة",
                                 color_continuous_scale=["#dcfce7", "#15803d"], text="متوسط المدة")
                    fig.update_traces(texttemplate="%{x:.0f} يوم", textposition="outside", textfont=dict(size=9))
                    fig.update_layout(height=200, margin=dict(l=5, r=40, t=10, b=5), showlegend=False)
                    st.plotly_chart(fig, width="stretch")
                else:
                    st.info("لا توجد بيانات كافية")
            else:
                st.info("بيانات الجهة غير متوفرة")
            st.markdown("</div>", unsafe_allow_html=True)

    ui.verification_expander(model.verify_bls(df_raw.rename(columns={"رقم طلب الخدمة": "طلب الخدمة"}), df, key="طلب الخدمة"),
                             "مفتاح BLS: طلب الخدمة")

    st.markdown('<div class="section-title">📋 الجدول التفصيلي</div>', unsafe_allow_html=True)
    cols_show = [c for c in ["رقم طلب الخدمة", "نوع الخدمة", "وصف المرحلة", "تصنيف", "الجهة",
                             "تاريخ الطلب ميلادي", "تاريخ المراجعة ميلادي", "مدة الإنجاز (أيام)", "السنة"] if c in df_f.columns]
    disp = df_f[cols_show].copy()
    for dcol in ["تاريخ الطلب ميلادي", "تاريخ المراجعة ميلادي"]:
        if dcol in disp.columns:
            disp[dcol] = disp[dcol].dt.strftime("%Y-%m-%d")
    MAX_SHOW = 1000
    if len(disp) > MAX_SHOW:
        st.caption(f"يعرض أول {MAX_SHOW:,} سجل من {len(disp):,} — ضيّق النتائج بالفلتر لعرض الباقي (تحديد العرض يجعل الصفحة أسرع).")
        disp = disp.head(MAX_SHOW)
    st.dataframe(disp, width="stretch", height=250, hide_index=True)
    st.markdown(f'<div class="footer">أمانة منطقة الرياض — قطاع الغرب © {datetime.now().year} | المصدر: {meta["source"]} | آخر سحب: {meta["pulled_at"]}</div>', unsafe_allow_html=True)
