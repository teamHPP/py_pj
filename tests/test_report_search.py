"""기능 3(월별·기간 보고서) 담당의 테스트. 지출 검색 report.search·search_report 와 명령 `report search` 를 확인한다.

다른 기능 3 테스트 파일과 나눠, 같은 기능 3의 다른 PR과 같은 줄을 고치지 않게 했다.
"""

import copy
import unittest

from helpers import StoreCase

from moim import cli
from moim.features import report

KIM, LEE, PARK = "김민수", "이서연", "박지훈"


def expense(eid, date, payer, amount, members, memo, category="식비", deleted=False):
    """테스트용 지출 한 건. 기능 1의 add_expense 를 거치지 않고 store.data["expenses"] 에 바로 넣는다."""
    return {"id": eid, "date": date, "payer": payer, "amount": amount, "members": members,
            "category": category, "memo": memo, "deleted": deleted, "weights": None, "recurring_id": None}


class SearchCase(StoreCase):
    def setUp(self):
        super().setUp()
        self.store.data["expenses"].extend([
            expense(1, "2026-11-12", KIM, 9000, [KIM, LEE, PARK], "회의 후 저녁"),
            expense(2, "2026-11-13", LEE, 32000, [LEE, PARK], "강당 대관", category="장소"),
            expense(3, "2026-11-20", PARK, 4500, [KIM, PARK], "택시 Taxi", category=None),
            expense(4, "2026-10-05", KIM, 1000, [KIM], "저녁 간식"),
            expense(5, "2026-11-21", KIM, 50000, [KIM, LEE], "저녁", deleted=True)])

    def ids(self, **kw):
        return [e["id"] for e in report.search(self.store, **kw)]


class SearchTest(SearchCase):
    def test_no_condition_is_all_not_deleted_by_date(self):
        self.assertEqual(self.ids(), [4, 1, 2, 3])   # 날짜순, 삭제된 5번 제외

    def test_period_both_ends_included(self):
        self.assertEqual(self.ids(start="2026-11-13", end="2026-11-20"), [2, 3])
        self.assertEqual(self.ids(start="2026-11-13"), [2, 3])
        self.assertEqual(self.ids(end="2026-11-12"), [4, 1])

    def test_person_is_payer_or_member(self):
        self.assertEqual(self.ids(person=PARK), [1, 2, 3])   # 3번은 낸 사람, 1·2번은 참여자
        self.assertEqual(self.ids(person=" 이서연 "), [1, 2])   # 앞뒤 공백 무시
        self.assertEqual(self.ids(person="없는사람"), [])

    def test_amount_range_both_ends_included(self):
        self.assertEqual(self.ids(min_amount=4500, max_amount=9000), [1, 3])
        self.assertEqual(self.ids(min_amount=9001), [2])
        self.assertEqual(self.ids(max_amount=1000), [4])

    def test_memo_word(self):
        self.assertEqual(self.ids(word="저녁"), [4, 1])          # 삭제된 5번 "저녁"은 빠짐
        self.assertEqual(self.ids(word="taxi"), [3])             # 영문 대소문자 무시
        self.assertEqual(self.ids(word="현수막"), [])

    def test_missing_memo_does_not_match_word(self):
        self.store.data["expenses"].append(expense(6, "2026-11-22", KIM, 100, [KIM], None))
        self.assertEqual(self.ids(word="저녁"), [4, 1])
        self.assertIn(6, self.ids())

    def test_all_conditions_and(self):
        self.assertEqual(self.ids(start="2026-11-01", end="2026-11-30", person=KIM, max_amount=9000, word="저녁"), [1])

    def test_result_is_copy_and_store_not_changed(self):
        before = copy.deepcopy(self.store.data)
        found = report.search(self.store, person=KIM)
        found[0]["memo"] = "바꿈"
        self.assertEqual(self.store.data, before)

    def test_bad_input(self):
        cases = [dict(start="2026-11-31"), dict(start="2026-11-30", end="2026-11-01"),   # 시작일 > 끝일
                 dict(person=""), dict(person="  "), dict(person=3),
                 dict(min_amount=-1), dict(min_amount="5000"), dict(max_amount=True), dict(max_amount=1.5),
                 dict(min_amount=9000, max_amount=1000), dict(word=""), dict(word=" "), dict(word=3)]
        for kw in cases:
            with self.subTest(**kw), self.assertRaises(ValueError):
                report.search(self.store, **kw)

    def test_reversed_period_message(self):
        with self.assertRaisesRegex(ValueError, "^시작일이 끝일보다 늦습니다: 2026-11-30 > 2026-11-01$"):
            report.search(self.store, "2026-11-30", "2026-11-01")


class SearchReportTest(SearchCase):
    def test_table(self):
        got = report.search_report(report.search(self.store, word="저녁"))
        self.assertEqual(got,
                         "검색 결과 2건, 합계 10,000원\n"
                         "번호  날짜        낸 사람    금액  분류  메모\n"
                         "----  ----------  -------  ------  ----  ------------\n"
                         "   4  2026-10-05  김민수    1,000  식비  저녁 간식\n"
                         "   1  2026-11-12  김민수    9,000  식비  회의 후 저녁\n"
                         "----  ----------  -------  ------  ----  ------------\n"
                         "      합계        2건      10,000")

    def test_uncategorized_and_big_id(self):
        self.store.data["expenses"] = [expense(1000, "2026-11-12", KIM, 1, [KIM], "", category=None)]
        lines = report.search_report(report.search(self.store)).split("\n")
        self.assertEqual(lines[3].split()[:2], ["1000", "2026-11-12"])   # 번호에 쉼표 없음
        self.assertIn("미분류", lines[3])

    def test_empty(self):
        self.assertEqual(report.search_report([]), "조건에 맞는 지출이 없습니다")


class SearchCommandTest(SearchCase):
    def run_cmd(self, *argv):
        out = []
        changed = cli.run(cli.build_parser().parse_args(["report", "search", *argv]), self.cfg, self.store, out.append)
        return changed, "\n".join(out)

    def test_all_options(self):
        changed, text = self.run_cmd("--month", "2026-11", "--person", KIM, "--min", "5,000", "--max", "30000",
                                     "--word", "저녁")
        self.assertFalse(changed)   # 조회만 하므로 저장 안 함
        self.assertEqual(text, report.search_report(report.search(
            self.store, "2026-11-01", "2026-11-30", person=KIM, min_amount=5000, max_amount=30000, word="저녁")))
        text.encode("cp949")

    def test_start_only_and_no_option(self):
        self.assertTrue(self.run_cmd("--start", "2026-11-13")[1].startswith("검색 결과 2건, 합계 36,500원"))
        self.assertTrue(self.run_cmd()[1].startswith("검색 결과 4건"))

    def test_nothing_found(self):
        self.assertEqual(self.run_cmd("--person", "없는사람"), (False, "조건에 맞는 지출이 없습니다"))

    def test_bad_amount(self):
        for bad in ("abc", "-1"):
            with self.subTest(amount=bad), self.assertRaises(ValueError):
                self.run_cmd("--min", bad)


if __name__ == "__main__":
    unittest.main()
