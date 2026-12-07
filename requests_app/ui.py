# -*- coding: utf-8 -*-
"""ui.py — مكوّنات واجهة مشتركة: التنسيق، الترويسة، KPI، المزامنة، التدقيق."""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from . import sync_control

CSS = """
<style>
    @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+Arabic:wght@300;400;500;600;700;800&display=swap');
    * { font-family: 'Noto Sans Arabic', sans-serif !important; }
    .main { direction: rtl; }
    .stApp { direction: rtl; background: #f0f2f6; }
    .block-container { padding: 0.5rem 1rem !important; max-width: 100% !important; }
    div[data-testid="stSidebar"] { direction: rtl; background: linear-gradient(180deg, #1a3a2a 0%, #0d1f15 100%); }
    div[data-testid="stSidebar"] .stMarkdown { color: #e0e0e0; }
    div[data-testid="stSidebar"] label { color: #c0d0c0 !important; }
    .header-bar { background: linear-gradient(135deg, #0d3320 0%, #1a5c3a 50%, #0d3320 100%); padding: 14px 24px; border-radius: 12px; color: white; margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center; box-shadow: 0 4px 15px rgba(13,51,32,0.3); }
    .header-bar h1 { font-size: 20px; font-weight: 800; margin: 0; letter-spacing: 0.5px; }
    .header-bar .sub { font-size: 11px; opacity: 0.85; margin: 2px 0 0 0; font-weight: 300; }
    .header-bar .badge { background: rgba(255,255,255,0.15); padding: 3px 10px; border-radius: 20px; font-size: 10px; font-weight: 600; }
    .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px; margin-bottom: 12px; }
    .kpi { background: white; border-radius: 10px; padding: 12px 10px; text-align: center; box-shadow: 0 2px 8px rgba(0,0,0,0.04); border: 1px solid #e8ecf0; position: relative; overflow: hidden; transition: transform 0.2s, box-shadow 0.2s; }
    .kpi:hover { transform: translateY(-2px); box-shadow: 0 4px 16px rgba(0,0,0,0.08); }
    .kpi-val { font-size: 26px; font-weight: 800; direction: ltr; display: inline-block; }
    .kpi-lbl { font-size: 11px; color: #64748b; margin-top: 2px; font-weight: 600; }
    .kpi-sub { font-size: 9px; color: #94a3b8; margin-top: 1px; }
    .kpi-bar { height: 3px; border-radius: 0 0 10px 10px; position: absolute; bottom: 0; left: 0; right: 0; }
    .k-total .kpi-val { color: #1e293b; } .k-total .kpi-bar { background: #64748b; }
    .k-active .kpi-val { color: #7c3aed; } .k-active .kpi-bar { background: linear-gradient(90deg, #c4b5fd, #7c3aed); }
    .k-done .kpi-val { color: #15803d; } .k-done .kpi-bar { background: linear-gradient(90deg, #22c55e, #15803d); }
    .k-ret .kpi-val { color: #2563eb; } .k-ret .kpi-bar { background: linear-gradient(90deg, #60a5fa, #2563eb); }
    .k-prog .kpi-val { color: #d97706; } .k-prog .kpi-bar { background: linear-gradient(90deg, #fbbf24, #d97706); }
    .k-rej .kpi-val { color: #dc2626; } .k-rej .kpi-bar { background: linear-gradient(90deg, #f87171, #dc2626); }
    .k-new .kpi-val { color: #7c3aed; } .k-new .kpi-bar { background: linear-gradient(90deg, #a78bfa, #7c3aed); }
    .k-stop .kpi-val { color: #9333ea; } .k-stop .kpi-bar { background: linear-gradient(90deg, #c084fc, #9333ea); }
    .box { background: white; border-radius: 10px; padding: 12px; box-shadow: 0 1px 6px rgba(0,0,0,0.04); border: 1px solid #e8ecf0; margin-bottom: 8px; }
    .box-title { font-size: 13px; font-weight: 700; color: #1e293b; margin-bottom: 8px; padding-bottom: 6px; border-bottom: 2px solid #f1f5f9; }
    .section-title { font-size: 15px; font-weight: 700; color: #0d3320; margin: 12px 0 8px 0; padding-right: 8px; border-right: 4px solid #15803d; padding-left: 8px; }
    .metric-row { display: flex; gap: 12px; margin-bottom: 10px; }
    .metric-card { flex: 1; background: white; border-radius: 10px; padding: 12px; text-align: center; box-shadow: 0 2px 8px rgba(0,0,0,0.04); border: 1px solid #e8ecf0; }
    .metric-val { font-size: 20px; font-weight: 800; color: #15803d; direction: ltr; }
    .metric-lbl { font-size: 10px; color: #64748b; font-weight: 600; }
    .footer { text-align: center; color: #94a3b8; font-size: 10px; padding: 10px 0 4px 0; border-top: 1px solid #e8ecf0; margin-top: 10px; }
    button[kind="secondary"] { background: white !important; color: #0d3320 !important; border: 1px solid #15803d !important; font-size: 13px !important; font-weight: 700 !important; border-radius: 8px !important; }
    button[kind="secondary"]:hover { background: #e8f5ec !important; }
    button[kind="primary"] { background: #0d3320 !important; color: white !important; border: none !important; font-size: 13px !important; font-weight: 700 !important; border-radius: 8px !important; padding: 6px 18px !important; }
    button[kind="primary"]:hover { background: #1a5c3a !important; }
</style>
"""


def header_bar(title: str, lines: list[str], badge_html: str) -> None:
    subs = "".join(f'<p class="sub">{ln}</p>' for ln in lines)
    st.markdown(
        f'<div class="header-bar"><div><h1>{title}</h1>{subs}</div>'
        f'<div style="display:flex;align-items:center;gap:8px">{badge_html}</div></div>',
        unsafe_allow_html=True,
    )


def freshness_badge(pulled_at: str, age_h: float | None, *, stale_after_h: float = 2.0) -> str:
    if age_h is None:
        return ('<span class="badge" style="background:rgba(220,38,38,0.15);color:#fca5a5;'
                'border:1px solid rgba(220,38,38,0.3)">⚠️ لا يوجد سحب موثّق</span>')
    if age_h <= stale_after_h:
        return (f'<span class="badge" style="background:rgba(34,197,94,0.2);color:#22c55e;'
                f'border:1px solid rgba(34,197,94,0.3)">✅ محدّث — آخر سحب: {pulled_at}</span>')
    age_txt = f"{int(age_h // 24)} يوم" if age_h >= 48 else f"{age_h:.1f} ساعة"
    return (f'<span class="badge" style="background:rgba(245,158,11,0.2);color:#fbbf24;'
            f'border:1px solid rgba(245,158,11,0.35)">🕐 آخر سحب: {pulled_at} (منذ {age_txt})</span>')


def kpi_grid(cards: list[tuple[str, int, str, str, str]]) -> None:
    """cards: (css_class, value, label, sub, extra_style_for_value)"""
    html = "".join(
        f'<div class="kpi {cls}"><div class="kpi-val" {style}>{val:,}</div>'
        f'<div class="kpi-lbl">{lbl}</div><div class="kpi-sub">{sub}</div><div class="kpi-bar"></div></div>'
        for cls, val, lbl, sub, style in cards
    )
    st.markdown(f'<div class="kpi-grid">{html}</div>', unsafe_allow_html=True)


def pct(n: int, total: int) -> float:
    return round(n / total * 100, 1) if total else 0.0


def verification_expander(checks: list[dict], key_hint: str) -> None:
    n_ok = sum(1 for c in checks if c["النتيجة"] == "✅")
    with st.expander(f"🔎 تدقيق الأعداد — {n_ok}/{len(checks)} بنود سليمة ({key_hint})", expanded=False):
        st.dataframe(pd.DataFrame(checks), width="stretch", hide_index=True)
        st.caption("التدقيق يُحسب لحظيًا من نفس البيانات المعروضة — أي اختلاف بين مجموع الفئات والإجمالي يظهر هنا فورًا.")


def sync_panel() -> None:
    """شريط المزامنة: حالة جهاز السحب الداخلي + زر طلب سحب جديد."""
    status = sync_control.read_agent_status()
    trigger = sync_control.read_trigger()
    online = sync_control.agent_is_online(status)
    device = status.get("device", "جهاز السحب الداخلي")
    hb = status.get("heartbeat_at") or "لا نبض بعد"
    last_pull = status.get("last_pull_finished_at") or "لا سحب بعد"
    trig_status = trigger.get("status", "—")
    last_trigger_id = status.get("last_trigger_handled") or trigger.get("request_id", "")

    with st.container(border=True):
        c1, c2, c3 = st.columns([2.2, 2.2, 1.4])
        with c1:
            st.markdown(
                f"**🖥️ جهاز السحب (الشبكة الداخلية):** {device} — "
                + ("🟢 متصل" if online else "🔴 لا نبض حديث")
                + f"<br><span style='font-size:11px;color:#64748b'>آخر نبض: {hb}</span>",
                unsafe_allow_html=True,
            )
        with c2:
            srcs = status.get("sources", {}) or {}
            bits = []
            for key, label in (("bls", "BLS"), ("ups", "UPS")):
                s = srcs.get(key, {})
                if s:
                    bits.append(f"{label}: {int(s.get('rows', 0)):,} صف — {s.get('finished_at', '؟')}")
            st.markdown(
                f"**🔄 آخر سحب مكتمل:** {last_pull}<br>"
                f"<span style='font-size:11px;color:#64748b'>{' | '.join(bits) if bits else 'بانتظار أول سحب من الوكيل'}"
                f" • حالة آخر طلب: {trig_status}</span>",
                unsafe_allow_html=True,
            )
        with c3:
            if st.button("🔄 طلب سحب جديد الآن", key="btn_new_pull", type="primary", width="stretch"):
                try:
                    secrets = dict(st.secrets)  # type: ignore[arg-type]
                except Exception:
                    secrets = {}
                ok, msg, req = sync_control.request_new_pull(["bls", "ups"], secrets)
                (st.success if ok else st.error)(msg)
                if ok:
                    st.session_state["last_pull_request"] = req
            st.caption("يُنفّذه جهاز السحب الداخلي خلال دقائق • والسحب التلقائي كل ساعة")
    if status.get("last_pull_status") == "login_required" or status.get("session") == "login_required":
        st.warning("⚠️ **يلزم تسجيل الدخول**: Chrome مفتوح على صفحة الدخول في جهاز السحب — "
                   "أكمل الدخول يدويًا هناك (الرمز بيدك على الجهاز) وسيعيد الوكيل المحاولة تلقائيًا كل "
                   f"{status.get('login_retry_minutes', 10)} دقائق دون أي تدخل آخر.")
    lp = st.session_state.get("last_pull_request")
    if lp and lp.get("request_id") == trigger.get("request_id") and trig_status in {"done", "failed"}:
        (st.success if trig_status == "done" else st.error)(
            f"اكتمل طلب السحب {lp['request_id']} — حدّث الصفحة لعرض البيانات الجديدة."
            if trig_status == "done" else f"فشل طلب السحب {lp['request_id']} — راجع agent_status.json على الجهاز."
        )
