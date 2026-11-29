"""팀 공동 작업: 통합 시나리오 테스트. 담당: 양정현.

한 달치 자료로 입력(exp import-lines) → 분류(cat add·apply) → 보고서(report month) →
정산(settle show) → 내보내기(io export-csv·verify)를 실제 CLI 명령으로 이어서 실행해,
보고서 합계·정산표 낸 돈 합계·내보낸 파일 합계가 모두 같은지 확인한다(완성 지표).

기본 필수만으로 도는 시나리오다. 아직 merge 안 된 확장 기능(report search, settle
minimal_transfers, budget import_bank, transfer_io backup/restore)은 쓰지 않는다.
"""

import unittest

from helpers import NAMES, StoreCase

from moim import cli
from moim.common.queries import category_of, period_total
from moim.features import settle, transfer_io

KIM, LEE, PARK = NAMES
MONTH = "2026-11"
START, END = "2026-11-01", "2026-11-30"


class IntegrationScenarioTest(StoreCase):
    def run_cmd(self, *argv):
        out = []
        changed = cli.run(cli.build_parser().parse_args(list(argv)), self.cfg, self.store, out.append)
        return changed, "\n".join(out)

    def test_month_scenario_totals_match(self):
        # 1. 입력: 한 달치 지출을 파일로 한꺼번에 입력
        path = self.path("expenses.csv")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(
                f"2026-11-02,{KIM},30000,{KIM};{LEE};{PARK},회의 후 저녁\n"
                f"2026-11-05,{LEE},12000,{LEE};{PARK},점심 김밥\n"
                f"2026-11-10,{PARK},45000,{KIM};{LEE};{PARK},세미나실 대관\n"
                f"2026-11-15,{KIM},8000,{KIM};{LEE},택시비\n"
                f"2026-11-22,{LEE},15000,{LEE};{PARK},간식 구입\n"
            )
        changed, out = self.run_cmd("exp", "import-lines", path)
        self.assertTrue(changed)
        self.assertIn("추가했습니다: 5건", out)

        # 2. 분류: 규칙을 넣고 전체 지출을 다시 분류
        self.run_cmd("cat", "add", "식비", "--keywords", "저녁;점심;간식")
        self.run_cmd("cat", "add", "장소", "--keywords", "대관")
        self.run_cmd("cat", "add", "교통", "--keywords", "택시")
        changed, out = self.run_cmd("cat", "apply")
        self.assertTrue(changed)
        self.assertEqual(len(self.store.data["expenses"]), 5)
        self.assertTrue(all(category_of(e) != "미분류" for e in self.store.data["expenses"]))

        # 3. 보고서: 이 달 합계(공통 조회 함수 period_total로 직접 확인)
        changed, out = self.run_cmd("report", "month", MONTH)
        self.assertFalse(changed)
        report_total = period_total(self.store, START, END)

        # 4. 정산: 사람마다 낸 돈의 합
        changed, out = self.run_cmd("settle", "show", "--month", MONTH)
        self.assertFalse(changed)
        rows = settle.balances(self.store, START, END)
        settle_total = sum(r["paid"] for r in rows.values())

        # 5. 내보내기: 내보낸 파일 합계와 기록 합계 대조
        export_path = self.path("export.csv")
        changed, out = self.run_cmd("io", "export-csv", export_path, "--month", MONTH)
        self.assertFalse(changed)
        changed, out = self.run_cmd("io", "verify", export_path, "--month", MONTH)
        self.assertFalse(changed)
        same, file_sum, record_sum = transfer_io.verify_export(self.store, export_path, START, END)

        # 완성 지표: 보고서 합계 = 정산표 낸 돈 합계 = 내보낸 파일 합계
        self.assertEqual(report_total, settle_total)
        self.assertEqual(report_total, record_sum)
        self.assertTrue(same)
        self.assertEqual(file_sum, report_total)
        self.assertEqual(report_total, 30000 + 12000 + 45000 + 8000 + 15000)

    def test_deleted_expense_excluded_from_every_total(self):
        # 삭제된 지출은 보고서·정산·내보내기 어디서도 세지 않아야 한다(규약 6-1)
        path = self.path("expenses.csv")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(f"2026-11-02,{KIM},30000,{KIM};{LEE}\n2026-11-05,{LEE},12000,{LEE};{PARK}\n")
        self.run_cmd("exp", "import-lines", path)
        eid = self.store.data["expenses"][0]["id"]
        self.run_cmd("exp", "delete", str(eid))

        report_total = period_total(self.store, START, END)
        rows = settle.balances(self.store, START, END)
        settle_total = sum(r["paid"] for r in rows.values())
        export_path = self.path("export.csv")
        self.run_cmd("io", "export-csv", export_path, "--month", MONTH)
        same, file_sum, record_sum = transfer_io.verify_export(self.store, export_path, START, END)

        self.assertEqual(report_total, 12000)
        self.assertEqual(settle_total, 12000)
        self.assertTrue(same)
        self.assertEqual(file_sum, 12000)


if __name__ == "__main__":
    unittest.main()
