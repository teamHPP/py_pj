"""기능 3(월별·기간 보고서) 담당의 테스트. 선택 "가장 많이 쓴 날·가장 큰 지출 상위 N개"
(report.top_expenses·biggest_day·top_report 와 명령 `report top`)를 확인한다.

다른 기능 3 테스트 파일과 나눠, 같은 기능 3의 다른 PR과 같은 줄을 고치지 않게 했다.
"""

import copy
import unittest

from helpers import StoreCase

from moim import cli
from moim.features import report

KIM, LEE, PARK = "김민수", "이서연", "박지훈"


def expense(eid, date, payer, amount, memo, category="식비", deleted=False):
    """테스트용 지출 한 건. 기능 1의 add_expense 를 거치지 않고 store.data["expenses"] 에 바로 넣는다."""
    return {"id": eid, "date": date, "payer": payer, "amount": amount, "members": [payer],
            "category": category, "memo": memo, "deleted": deleted, "weights": None, "recurring_id": None}


class TopCase(StoreCase):
    def setUp(self):
        super().setUp()
        self.store.data["expenses"].extend([
            expense(1, "2026-11-12", KIM, 9000, "회의 후 저녁"),
            expense(2, "2026-11-13", LEE, 32000, "강당 대관", category="장소"),
            expense(3, "2026-11-13", PARK, 4500, "택시", category=None),
            expense(4, "2026-11-20", KIM, 9000, "간식"),
            expense(5, "2026-11-21", KIM, 50000, "취소", deleted=True),
            expense(6, "2026-10-05", LEE, 40000, "MT")])


class TopExpensesTest(TopCase):
    def ids(self, *args, **kw):
        return [e["id"] for e in report.top_expenses(self.store, *args, **kw)]

    def test_amount_desc_and_tie_by_date_id(self):
        # 9,000원이 둘이면 날짜가 앞선 1번이 먼저, 삭제된 5번(50,000원)은 빠짐
        self.assertEqual(self.ids("2026-11-01", "2026-11-30"), [2, 1, 4, 3])

    def test_n_and_whole_period(self):
        self.assertEqual(self.ids(None, None, n=2), [6, 2])
        self.assertEqual(self.ids(None, None), [6, 2, 1, 4, 3])     # 기본 5개
        self.assertEqual(self.ids(None, None, n=100), [6, 2, 1, 4, 3])   # 있는 만큼

    def test_period_both_ends_included(self):
        self.assertEqual(self.ids("2026-11-13", "2026-11-20"), [2, 4, 3])
        self.assertEqual(self.ids("2026-12-01", "2026-12-31"), [])

    def test_result_is_copy(self):
        before = copy.deepcopy(self.store.data)
        report.top_expenses(self.store, None, None)[0]["amount"] = 1
        self.assertEqual(self.store.data, before)

    def test_bad_input(self):
        for n in (0, -1, True, 2.0, "3"):
            with self.subTest(n=n), self.assertRaises(ValueError):
                report.top_expenses(self.store, None, None, n)
        with self.assertRaisesRegex(ValueError, "^시작일이 끝일보다 늦습니다: 2026-11-30 > 2026-11-01$"):
            report.top_expenses(self.store, "2026-11-30", "2026-11-01")


class BiggestDayTest(TopCase):
    def test_sum_by_day(self):
        # 11/13 은 32,000 + 4,500 = 36,500 으로 하루 합계가 가장 크다(한 건 금액이 아니라 그날 합계)
        self.assertEqual(report.biggest_day(self.store, "2026-11-01", "2026-11-30"), ("2026-11-13", 36500))
        self.assertEqual(report.biggest_day(self.store, None, None), ("2026-10-05", 40000))

    def test_tie_is_earliest_day_and_deleted_excluded(self):
        self.store.data["expenses"] = [expense(1, "2026-11-20", KIM, 5000, ""), expense(2, "2026-11-10", KIM, 5000, ""),
                                       expense(3, "2026-11-25", KIM, 9000, "", deleted=True)]
        self.assertEqual(report.biggest_day(self.store, None, None), ("2026-11-10", 5000))

    def test_empty_is_none(self):
        self.assertIsNone(report.biggest_day(self.store, "2026-12-01", "2026-12-31"))

    def test_bad_period(self):
        for start, end in (("2026-11-31", None), ("2026-11-30", "2026-11-01")):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                report.biggest_day(self.store, start, end)


class TopReportTest(TopCase):
    def test_text(self):
        self.assertEqual(report.top_report(self.store, "2026-11-01", "2026-11-30", 3),
                         "가장 많이 쓴 날: 2026-11-13 (36,500원)\n"
                         "\n"
                         "큰 지출 상위 3개\n"
                         "순위  번호  날짜        낸 사람    금액  분류  메모\n"
                         "----  ----  ----------  -------  ------  ----  ------------\n"
                         "   1     2  2026-11-13  이서연   32,000  장소  강당 대관\n"
                         "   2     1  2026-11-12  김민수    9,000  식비  회의 후 저녁\n"
                         "   3     4  2026-11-20  김민수    9,000  식비  간식")

    def test_empty(self):
        self.assertEqual(report.top_report(self.store, "2026-12-01", "2026-12-31"), "이 기간에 지출이 없습니다")


class TopCommandTest(TopCase):
    def run_cmd(self, *argv):
        out = []
        changed = cli.run(cli.build_parser().parse_args(["report", "top", *argv]), self.cfg, self.store, out.append)
        return changed, "\n".join(out)

    def test_month_and_n(self):
        changed, text = self.run_cmd("--month", "2026-11", "-n", "3")
        self.assertFalse(changed)   # 조회만 하므로 저장 안 함
        self.assertEqual(text, report.top_report(self.store, "2026-11-01", "2026-11-30", 3))
        text.encode("cp949")

    def test_default_is_whole_period_top5(self):
        self.assertEqual(self.run_cmd()[1], report.top_report(self.store, None, None, 5))

    def test_bad_n(self):
        with self.assertRaises(ValueError):
            self.run_cmd("-n", "0")


if __name__ == "__main__":
    unittest.main()
