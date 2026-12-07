# -*- coding: utf-8 -*-
"""اختبارات نموذج الطلبات الموحّد — تعمل دون البوابة أو المتصفح."""
import os
import sys
import unittest

import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from requests_app import model


class BlsClassifyTests(unittest.TestCase):
    def test_previously_unclassified_stages_now_classified(self):
        # مراحل كانت تسقط في «غير محدد» قبل إعادة الهيكلة (تدقيق 2026-12)
        self.assertEqual(model.classify_bls_stage("تم تحرير قرار فني"), "منجز")
        self.assertEqual(model.classify_bls_stage("تم تحرير شهادة اتمام بناء"), "منجز")
        self.assertEqual(model.classify_bls_stage("تحويل الطلب للمساح"), "تحت الإجراء")
        self.assertEqual(model.classify_bls_stage("رفض رئيس البلدية للقرار الفني"), "معاد للمستفيد")
        self.assertEqual(model.classify_bls_stage("رفض رئيس البلدية لشهادة اتمام بناء"), "معاد للمستفيد")

    def test_unknown_and_blank(self):
        self.assertEqual(model.classify_bls_stage("مرحلة مجهولة"), "غير محدد")
        self.assertEqual(model.classify_bls_stage(""), "غير محدد")
        self.assertEqual(model.classify_bls_stage(None), "غير محدد")


class UpsBucketTests(unittest.TestCase):
    def test_buckets_cover_known_statuses(self):
        for s in model.UPS_STATUSES_KNOWN:
            self.assertNotEqual(model.ups_bucket(s), "غير مصنّف", s)

    def test_inprog_includes_extra(self):
        df = pd.DataFrame({"حالة الطلب": ["جاري تجهيز الطلب", "توزيع الطلب", "مكتمل", "قيد العمل - المهندس"]})
        self.assertEqual(list(model.ups_inprog_mask(df)), [True, True, False, True])
        self.assertEqual(list(model.ups_active_mask(df)), [True, True, False, True])


class VerifyTests(unittest.TestCase):
    def test_bls_buckets_sum_to_shown(self):
        df = pd.DataFrame({
            "طلب الخدمة": ["1", "2", "3"],
            "نوع الخدمة": ["اصدار رخصة بناء الكترونية"] * 2 + ["تحديث صك"],
            "وصف المرحلة": ["تم الاطلاع", "مرفوض", "جديد"],
        })
        df["تصنيف"] = df["وصف المرحلة"].map(model.classify_bls_stage)
        shown = df[~df["نوع الخدمة"].isin(model.EXCLUDED_SERVICES)]
        checks = model.verify_bls(df, shown)
        self.assertTrue(all(c["النتيجة"] == "✅" for c in checks), checks)

    def test_ups_duplicate_key_flagged(self):
        df = pd.DataFrame({"رقم الطلب": ["A", "A"], "حالة الطلب": ["مكتمل", "مكتمل"]})
        checks = model.verify_ups(df)
        self.assertEqual(checks[0]["النتيجة"], "⚠️")


if __name__ == "__main__":
    unittest.main()
