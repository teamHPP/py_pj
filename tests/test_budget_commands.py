"""기능 5 명령 추가: budget status 경보·분류별 예산, unpaid, import-bank, forecast, table. 담당: 김정빈

설정은 helpers 의 월 예산 100,000원, 분류별 예산 {"식비": 50000}, 회비 20,000원, 경보 비율 0.8.
"""

from helpers import NAMES, StoreCase

from moim import cli
from moim.features import budget


class BudgetCommandsMore(StoreCase):
    def run_cmd(self, *argv, cfg=None):
        out = []
        changed = cli.run(cli.build_parser().parse_args(["budget", *argv]), cfg or self.cfg, self.store, out.append)
        return changed, out

    def spend(self, date, amount, category=None):
        self.store.data["expenses"].append(
            {"id": self.store.new_id(), "date": date, "payer": "김민수", "amount": amount, "members": list(NAMES),
             "category": category, "memo": "", "deleted": False, "weights": None, "recurring_id": None})

    def test_status_warn_line(self):
        # 80% = 80,000원: 정확히는 경보 없음, 1원 넘으면 경보, 예산을 넘으면 초과 줄만
        for amount, warn in ((80000, False), (80001, True), (100001, False)):
            self.store.data["expenses"] = []
            self.spend("2026-11-12", amount)
            _, out = self.run_cmd("status", "--month", "2026-11")
            with self.subTest(amount=amount):
                self.assertEqual("경보: 지출이 예산의 80%를 넘었습니다" in out, warn)
        self.store.data["expenses"] = []
        self.spend("2026-11-12", 85001)
        _, out = self.run_cmd("status", "--month", "2026-11", cfg=dict(self.cfg, warn_ratio=0.85))
        self.assertIn("경보: 지출이 예산의 85%를 넘었습니다", out)     # 설정의 경보 비율을 그대로 보여 줌

    def test_status_category_lines(self):
        cfg = dict(self.cfg, budget={"monthly": 100000, "by_category": {"식비": 50000, "교통": 10000, "장소": 30000}})
        self.spend("2026-11-03", 45000, "식비")
        self.spend("2026-11-04", 12000, "교통")
        _, out = self.run_cmd("status", "--month", "2026-11", cfg=cfg)
        self.assertEqual(out[2:], ["  식비: 예산 50,000원 / 지출 45,000원 / 남은 금액 5,000원 (경보)",
                                   "  교통: 예산 10,000원 / 지출 12,000원 / 남은 금액 -2,000원 (초과)",
                                   "  장소: 예산 30,000원 / 지출 0원 / 남은 금액 30,000원"])

    def test_unpaid(self):
        budget.record_payment(self.store, "2026-11-02", "김민수", 20000)
        budget.record_payment(self.store, "2026-11-05", "이서연", 5000)
        changed, out = self.run_cmd("unpaid", "--month", "2026-11")
        self.assertFalse(changed)
        self.assertEqual(out, ["이서연: 낸 회비 5,000원 / 모자란 금액 15,000원",
                               "박지훈: 낸 회비 0원 / 모자란 금액 20,000원"])
        for name in ("이서연", "박지훈"):
            budget.record_payment(self.store, "2026-11-20", name, 20000)
        self.assertEqual(self.run_cmd("unpaid", "--month", "2026-11")[1], ["2026-11 회비를 모두 냈습니다"])
        with self.assertRaises(ValueError):   # 회비 설정이 없으면 오류(통합 실행이 "오류: 이유"로 안내)
            self.run_cmd("unpaid", "--month", "2026-11", cfg={"budget": {"monthly": 1}})

    def bank(self, body):
        path = self.path("bank.csv")
        with open(path, "w", encoding="cp949", newline="") as f:
            f.write("거래일자,거래시각,적요,출금액,입금액,잔액\n" + body)
        return path

    def test_import_bank(self):
        path = self.bank("2026.11.01,09:10,이서연,,20000,20000\n"
                         '2026.11.03,19:42,회의 후 저녁,"48,000",,-28000\n'
                         "2026.11.04,10:00,홍길동,,20000,1\n")
        cfg = dict(self.cfg, treasurer="박지훈")
        changed, out = self.run_cmd("import-bank", path, cfg=cfg)
        self.assertTrue(changed)   # 넣은 것이 있으면 통합 실행이 저장
        self.assertEqual(out, ["지출 1건, 회비 입금 1건, 중복이라 건너뜀 0건",
                               "4번 줄 오류: 명부에 없는 사람입니다: '홍길동'"])
        self.assertEqual(self.store.data["expenses"][0]["payer"], "박지훈")   # 총무는 설정 파일
        changed, out = self.run_cmd("import-bank", path, "--treasurer", "김민수", cfg=cfg)
        self.assertFalse(changed)  # 다시 가져오면 모두 중복이라 저장하지 않음
        self.assertEqual(out[:2], ["지출 0건, 회비 입금 0건, 중복이라 건너뜀 2건", "중복으로 건너뛴 줄: 2, 3"])

    def test_import_bank_treasurer(self):
        path = self.bank('2026.11.03,19:42,음료,"4,000",,1\n')
        self.run_cmd("import-bank", path, "--treasurer", "이서연", cfg=dict(self.cfg, treasurer="박지훈"))
        self.assertEqual(self.store.data["expenses"][0]["payer"], "이서연")   # --treasurer 가 먼저
        with self.assertRaisesRegex(ValueError, "총무 이름이 비어 있습니다"):
            self.run_cmd("import-bank", path, cfg=dict(self.cfg, treasurer=None))

    def test_forecast(self):
        self.spend("2026-11-03", 10000)
        self.spend("2026-11-10", 20000)
        changed, out = self.run_cmd("forecast", "--month", "2026-11", "--date", "2026-11-10")
        self.assertFalse(changed)
        self.assertEqual(out, ["2026-11 지금 속도라면 월말 지출 예상: 90,000원"])

    def test_table(self):
        self.spend("2026-11-03", 60000, "식비")
        self.spend("2026-11-04", 7000, "행사")
        changed, out = self.run_cmd("table", "--month", "2026-11")
        self.assertFalse(changed)
        self.assertEqual(out[0], "2026-11 예산 대비 실제")
        self.assertEqual(out[1].splitlines(), [
            "분류     예산    실제     차이",
            "----  -------  ------  -------",
            "식비   50,000  60,000  -10,000",
            "행사        0   7,000   -7,000",
            "----  -------  ------  -------",
            "전체  100,000  67,000   33,000"])
        out[1].encode("cp949")
