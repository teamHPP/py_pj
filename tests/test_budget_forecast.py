"""기능 5 선택: 월말 예측(forecast). 담당: 김정빈

(오늘까지 지출 / 지난 일수) x 그달 일수, 원 단위 사사오입. 지출은 store.data 에 직접 넣는다.
"""

import datetime as dt
import json

from helpers import NAMES, StoreCase

from moim.features import budget


class Forecast(StoreCase):
    def spend(self, date, amount, deleted=False):
        self.store.data["expenses"].append(
            {"id": self.store.new_id(), "date": date, "payer": "김민수", "amount": amount, "members": list(NAMES),
             "category": None, "memo": "", "deleted": deleted, "weights": None, "recurring_id": None})

    def test_basic(self):
        # 11월(30일) 10일까지 30,000원 → 하루 3,000원 x 30일
        self.spend("2026-11-03", 10000)
        self.spend("2026-11-10", 20000)   # 오늘 지출도 넣는다(양끝 포함)
        self.spend("2026-11-11", 99999)   # 내일 지출은 넣지 않는다
        self.assertEqual(budget.forecast(self.store, "2026-11", "2026-11-10"), 90000)
        self.assertEqual(budget.forecast(self.store, "2026-11", dt.date(2026, 11, 10)), 90000)

    def test_days_in_month(self):
        # 2월(28일)·12월(31일)은 그달 일수로 곱한다
        self.spend("2027-02-01", 1000)
        self.spend("2026-12-01", 1000)
        self.assertEqual(budget.forecast(self.store, "2027-02", "2027-02-01"), 28000)
        self.assertEqual(budget.forecast(self.store, "2026-12", "2026-12-01"), 31000)

    def test_round_half_up(self):
        # 10,001 / 3 x 30 = 100,010 (먼저 나누어 내림하면 100,000이 되어 틀림)
        # 1 / 7 x 30 = 4.285… → 4,  1 / 4 x 30 = 7.5 → 8(사사오입)
        self.spend("2026-11-01", 10001)
        self.assertEqual(budget.forecast(self.store, "2026-11", "2026-11-03"), 100010)
        self.store.data["expenses"] = []
        self.spend("2026-11-01", 1)
        self.assertEqual(budget.forecast(self.store, "2026-11", "2026-11-07"), 4)
        self.assertEqual(budget.forecast(self.store, "2026-11", "2026-11-04"), 8)

    def test_only_that_month_and_not_deleted(self):
        self.spend("2026-10-31", 5000)
        self.spend("2026-11-01", 3000)
        self.spend("2026-11-02", 7000, deleted=True)
        self.assertEqual(budget.forecast(self.store, "2026-11", "2026-11-01"), 90000)

    def test_before_and_after_month(self):
        self.spend("2026-11-05", 12345)
        self.assertEqual(budget.forecast(self.store, "2026-11", "2026-10-31"), 0)   # 아직 그달 전
        self.assertEqual(budget.forecast(self.store, "2026-11", "2026-11-30"), 12345)  # 말일: 실제 합계
        self.assertEqual(budget.forecast(self.store, "2026-11", "2027-01-15"), 12345)  # 지난 달: 실제 합계

    def test_no_spending_is_zero(self):
        self.assertEqual(budget.forecast(self.store, "2026-11", "2026-11-15"), 0)

    def test_today_none_uses_today(self):
        today = dt.date.today()
        self.spend(today.isoformat(), 1000)
        self.assertEqual(budget.forecast(self.store, today.strftime("%Y-%m"), None),
                         budget.forecast(self.store, today.strftime("%Y-%m"), today))

    def test_does_not_change_store(self):
        self.spend("2026-11-05", 10000)
        before = json.dumps(self.store.data, sort_keys=True)
        budget.forecast(self.store, "2026-11", "2026-11-10")
        self.assertEqual(json.dumps(self.store.data, sort_keys=True), before)

    def test_bad_input_is_error(self):
        for month, today in (("2026-13", "2026-11-10"), ("11월", "2026-11-10"),
                             ("2026-11", "2026-11-31"), ("2026-11", "어제")):
            with self.subTest(month=month, today=today), self.assertRaises(ValueError):
                budget.forecast(self.store, month, today)
