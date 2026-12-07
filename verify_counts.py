# -*- coding: utf-8 -*-
"""verify_counts.py — تدقيق أعداد الطلبات المعروضة (يُشغَّل يدويًا أو من الوكيل).

    python verify_counts.py
يتحقق: مفاتيح فريدة بلا تكرار، مجموع فئات التصنيف = المعروض،
«غير محدد/غير مصنّف» = صفر، والخدمات المستبعدة معلنة برقم صريح.
الخروج 0 = كل البنود سليمة.
"""
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd  # noqa: E402

from requests_app import model  # noqa: E402

BASE = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    bad = 0
    print("=" * 64)
    print("تدقيق أعداد الطلبات — BLS")
    bls = pd.read_excel(os.path.join(BASE, "data.xlsx"), dtype=str)
    bls["تصنيف"] = bls["وصف المرحلة"].map(model.classify_bls_stage)
    shown = bls[~bls["نوع الخدمة"].isin(model.EXCLUDED_SERVICES)]
    for c in model.verify_bls(bls, shown):
        print(f"  {c['النتيجة']} {c['البند']}: {c['التفصيل']}")
        bad += c["النتيجة"] != "✅"
    print("=" * 64)
    print("تدقيق أعداد الطلبات — UPS")
    ups = pd.read_excel(os.path.join(BASE, "ups_requests.xlsx"), dtype=str, keep_default_na=False)
    for c in model.verify_ups(ups):
        print(f"  {c['النتيجة']} {c['البند']}: {c['التفصيل']}")
        bad += c["النتيجة"] != "✅"
    print("=" * 64)
    print("النتيجة:", "✅ كل الأعداد متسقة" if bad == 0 else f"⚠️ {bad} بند يحتاج مراجعة")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
