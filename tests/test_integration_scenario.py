"""팀 공동 작업: 통합 시나리오 테스트. 담당: 양정현.

한 달치 자료로 입력(exp import-lines) → 분류(cat add·apply) → 보고서(report month) →
정산(settle show) → 내보내기(io export-csv·verify)를 실제 CLI 명령으로 이어서 실행해,
보고서 합계·정산표 낸 돈 합계·내보낸 파일 합계가 모두 같은지 확인한다(완성 지표).

이은경 리뷰(#82) 제안 반영: settle transfers(minimal_transfers) 목록대로 송금하면
사람마다 잔액이 0이 되는지, 그리고 월말·월초 경계 지출까지 넣어도 세 합계와 잔액 합이
맞는지(공고문 "월말 경계" 문제 상황)를 추가로 확인한다.

GeneratedMonthScenarioTest: 손으로 적은 몇 줄이 아니라 제공 자료인 tools/gen_data.py가
만든 실제 한 달치 자료(명부·지출·은행 거래내역)로 같은 체인을 돌린다. 기능 5(budget
import-bank)로 들어온 지출까지 합쳐도 세 합계가 맞는지 추가로 확인한다.
"""

import os
import subprocess
import sys
import unittest

from helpers import NAMES, StoreCase

from moim import cli
from moim.common.queries import category_of, period_total
from moim.features import settle, transfer_io

KIM, LEE, PARK = NAMES
MONTH = "2026-11"
START, END = "2026-11-01", "2026-11-30"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DATA = os.path.join(ROOT, "tools", "gen_data.py")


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

    def test_settlement_via_minimal_transfers_zeroes_balance(self):
        # 이은경 리뷰 제안: minimal_transfers 목록대로 송금을 기록하면 사람마다 잔액이 0이 돼야 한다
        path = self.path("expenses.csv")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(f"2026-11-02,{KIM},30000,{KIM};{LEE};{PARK}\n2026-11-10,{LEE},9000,{LEE};{PARK}\n")
        self.run_cmd("exp", "import-lines", path)

        rows = settle.balances(self.store, START, END)
        self.assertEqual(settle.balance_sum(rows), 0)
        changed, out = self.run_cmd("settle", "transfers", "--month", MONTH)
        self.assertFalse(changed)   # settle transfers는 조회만, 저장 안 함
        for frm, to, amount in settle.minimal_transfers(rows):
            settle.record_transfer(self.store, END, frm, to, amount)

        rows_after = settle.balances(self.store, START, END)
        for name, row in rows_after.items():
            self.assertEqual(row["balance"], 0, f"{name} 잔액이 0이 아님: {row}")

    def test_month_boundary_totals_still_match(self):
        # 이은경 리뷰 제안: 월말·월초 경계 지출까지 넣어도 세 합계와 잔액 합이 맞아야 한다(공고문 월말 경계 문제)
        path = self.path("expenses.csv")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(
                f"2026-10-31,{KIM},5000,{KIM};{LEE}\n"    # 10월: 빠져야 함
                f"2026-11-01,{LEE},7000,{LEE};{PARK}\n"   # 11월 1일: 포함
                f"2026-11-30,{PARK},9000,{KIM};{PARK}\n"  # 11월 말일: 포함
                f"2026-12-01,{KIM},11000,{KIM};{LEE}\n"   # 12월: 빠져야 함
            )
        self.run_cmd("exp", "import-lines", path)

        report_total = period_total(self.store, START, END)
        rows = settle.balances(self.store, START, END)
        settle_total = sum(r["paid"] for r in rows.values())
        export_path = self.path("export.csv")
        self.run_cmd("io", "export-csv", export_path, "--month", MONTH)
        same, file_sum, record_sum = transfer_io.verify_export(self.store, export_path, START, END)

        self.assertEqual(report_total, 7000 + 9000)
        self.assertEqual(settle_total, report_total)
        self.assertEqual(record_sum, report_total)
        self.assertTrue(same)
        self.assertEqual(settle.balance_sum(rows), 0)


class GeneratedMonthScenarioTest(StoreCase):
    """제공 자료인 tools/gen_data.py가 만든 실제 한 달치 자료로 전체 체인을 돌린다.

    손으로 적은 몇 줄짜리 자료(IntegrationScenarioTest)와 달리, 명부(members.txt)·지출
    (expenses.csv)·은행 거래내역(bank_YYYYMM.csv)을 공식 생성기로 만들어 입력(exp
    import-lines + budget import-bank) → 분류 → 보고서 → 정산 → 내보내기를 돌린다.
    """

    def run_cmd(self, *argv):
        out = []
        changed = cli.run(cli.build_parser().parse_args(list(argv)), self.cfg, self.store, out.append)
        return changed, "\n".join(out)

    def test_generated_month_scenario_all_totals_match(self):
        gen_out = self.path("gen")
        subprocess.run(
            [sys.executable, GEN_DATA, gen_out, "--month", MONTH, "--seed", "7"],
            check=True, cwd=ROOT,
        )

        # 1. 입력: 명부 반영 + 지출 여러 줄 입력(기능 1) + 은행 거래내역 가져오기(기능 5)
        self.run_cmd("member", "load", os.path.join(gen_out, "members.txt"))
        changed, out = self.run_cmd("exp", "import-lines", os.path.join(gen_out, "expenses.csv"))
        self.assertTrue(changed)

        bank_path = os.path.join(gen_out, f"bank_{MONTH.replace('-', '')}.csv")
        changed, out = self.run_cmd("budget", "import-bank", bank_path, "--treasurer", KIM)
        self.assertTrue(changed)

        # 2. 분류: gen_data.py의 메모 낱말(MEMOS)을 전부 덮는 규칙
        self.run_cmd("cat", "add", "식비", "--keywords", "저녁;점심;간식;음료")
        self.run_cmd("cat", "add", "장소", "--keywords", "대관")
        self.run_cmd("cat", "add", "교통", "--keywords", "택시")
        self.run_cmd("cat", "add", "물품", "--keywords", "현수막;문구")
        changed, out = self.run_cmd("cat", "apply")
        self.assertTrue(all(category_of(e) != "미분류" for e in self.store.data["expenses"]))

        # 3. 보고서 / 4. 정산 / 5. 내보내기 — 완성 지표: 세 합계가 모두 같아야 한다
        self.run_cmd("report", "month", MONTH)
        report_total = period_total(self.store, START, END)

        self.run_cmd("settle", "show", "--month", MONTH)
        rows = settle.balances(self.store, START, END)
        settle_total = sum(r["paid"] for r in rows.values())

        export_path = self.path("export_gen.csv")
        self.run_cmd("io", "export-csv", export_path, "--month", MONTH)
        self.run_cmd("io", "verify", export_path, "--month", MONTH)
        same, file_sum, record_sum = transfer_io.verify_export(self.store, export_path, START, END)

        # 실제로 exp import-lines + budget import-bank 양쪽에서 다 들어왔는지(자료가 비어있지 않은지)
        self.assertGreater(len(self.store.data["expenses"]), 30)
        self.assertEqual(report_total, settle_total)
        self.assertEqual(report_total, record_sum)
        self.assertTrue(same)
        self.assertEqual(file_sum, report_total)


if __name__ == "__main__":
    unittest.main()
