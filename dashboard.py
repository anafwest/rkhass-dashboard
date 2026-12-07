# -*- coding: utf-8 -*-
"""dashboard.py — لوحة مؤشر أداء رخص البناء (نقطة الدخول).

أُعيدت الهيكلة: المنطق في حزمة requests_app (نموذج طلبات موحّد،
تحميل مخزّن مؤقتًا عبر Parquet، تدقيق أعداد، مركز مزامنة).
هذا الملف مسؤول فقط عن: إعداد الصفحة + التنقل + شريط المزامنة.
"""
import os

import streamlit as st

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(PROJECT_DIR)

st.set_page_config(page_title="مؤشر أداء رخص البناء", page_icon="🏗️",
                   layout="wide", initial_sidebar_state="collapsed")

from requests_app import ui  # noqa: E402

st.markdown(ui.CSS, unsafe_allow_html=True)

for _k, _v in {"filter_stage": "الكل", "ups_stage": "الكل", "show_filters": False,
               "ups_show_filters": False, "page": "main"}.items():
    st.session_state.setdefault(_k, _v)

st.markdown('<div class="section-title">📊 لوحات التحليل الداخلية</div>', unsafe_allow_html=True)
_nav = {"main": "🏗️ لوحة BLS", "ups": "📦 لوحة UPS"}
_cols = st.columns(2)
for _i, (_key, _label) in enumerate(_nav.items()):
    with _cols[_i]:
        if st.button(_label, key=f"nav_{_key}", width="stretch",
                     type="primary" if st.session_state.page == _key else "secondary"):
            st.session_state.page = _key
            st.rerun()

# شريط المزامنة: حالة جهاز السحب الداخلي + زر «طلب سحب جديد»
try:
    @st.fragment(run_every="60s")
    def _sync_bar():
        ui.sync_panel()
    _sync_bar()
except Exception:
    ui.sync_panel()

if st.session_state.page == "ups":
    from requests_app import ups_page
    ups_page.render()
else:
    from requests_app import bls_page
    bls_page.render()
