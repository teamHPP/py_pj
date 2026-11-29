"""기능 5 선택: 예산 대비 실제 표(budget_table). 담당: 김정빈

설정은 helpers 의 월 예산 100,000원, 분류별 예산 {"식비": 50000}. 지출은 store.data 에 직접 넣는다.
"""

import json

from helpers import NAMES, StoreCase

from moim.features import budget


class BudgetTable(StoreCase):
    def spend(self, date, amount, category, deleted=False):
        self.store.data["expenses"].append(
            {"id": self.store.new_id(), "date": date, "payer": "김민수", "amount": amount, "members": list(NAMES),
             "category": category, "memo": "", "deleted": deleted, "weights": None, "recurring_id": None})

    def table(self, cfg=None, month="2026-11"):
        return budget.budget_table(self.store, self.cfg if cfg is None else cfg, month)

    def test_basic(self):
        self.spend("2026-11-03", 30000, "식비")
        self.assertEqual(self.table(), [("식비", 50000, 30000, 20000), ("전체", 100000, 30000, 70000)])

    def test_unbudgeted_categories_follow_with_zero_budget(self):
        # 예산 없는 분류는 예산 0 으로 뒤에 붙고(넘으면 차이 음수), 분류 줄 실제 합 = 전체 실제
        cfg = dict(self.cfg, budget={"monthly": 100000, "by_category": {"교통": 10000, "식비": 50000}})
        self.spend("2026-11-03", 7000, "행사")
        self.spend("2026-11-04", 60000, "식비")
        self.spend("2026-11-05", 2000, None)
        rows = self.table(cfg)
        self.assertEqual(rows, [("교통", 10000, 0, 10000), ("식비", 50000, 60000, -10000),
                                ("행사", 0, 7000, -7000), ("미분류", 0, 2000, -2000),
                                ("전체", 100000, 69000, 31000)])
        self.assertEqual(sum(r[2] for r in rows[:-1]), rows[-1][2])

    def test_only_that_month_and_not_deleted(self):
        self.spend("2026-10-31", 1, "식비")
        self.spend("2026-11-01", 20, "식비")
        self.spend("2026-11-30", 300, "식비")
        self.spend("2026-12-01", 4000, "식비")
        self.spend("2026-11-15", 50000, "식비", deleted=True)
        self.assertEqual(self.table()[-1], ("전체", 100000, 320, 99680))

    def test_no_spending(self):
        self.assertEqual(self.table(), [("식비", 50000, 0, 50000), ("전체", 100000, 0, 100000)])
        self.assertEqual(self.table({"budget": {"monthly": 0}}), [("전체", 0, 0, 0)])

    def test_matches_month_and_category_status(self):
        # 같은 달 month_status·category_status 와 숫자가 같다
        self.spend("2026-11-03", 45000, "식비")
        self.spend("2026-11-04", 8000, "교통")
        rows = self.table()
        status = budget.month_status(self.store, self.cfg, "2026-11")
        food = budget.category_status(self.store, self.cfg, "2026-11")["식비"]
        self.assertEqual(rows[-1][1:], (status["budget"], status["spent"], status["remaining"]))
        self.assertEqual(rows[0][1:], (food["budget"], food["spent"], food["remaining"]))

    def test_does_not_change_store(self):
        self.spend("2026-11-03", 30000, "식비")
        before = json.dumps(self.store.data, sort_keys=True)
        self.table()
        self.assertEqual(json.dumps(self.store.data, sort_keys=True), before)

    def test_bad_input_is_error(self):
        with self.assertRaises(ValueError):
            self.table(month="2026-13")
        for cfg in ({}, {"budget": {"monthly": -1}},
                    {"budget": {"monthly": 100000, "by_category": {"식비": -1}}}):
            with self.subTest(cfg=cfg), self.assertRaises(ValueError):
                self.table(cfg)
