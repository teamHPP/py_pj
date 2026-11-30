"""기능 3(월별·기간 보고서) 담당의 테스트. 선택 "보고서를 텍스트 파일로 저장"
(report.save_report 와 보고서 명령의 --save)을 확인한다.

다른 기능 3 테스트 파일과 나눠, 같은 기능 3의 다른 PR과 같은 줄을 고치지 않게 했다.
"""

import copy
import os
import unittest

from helpers import StoreCase

from moim import cli
from moim.features import report

KIM = "김민수"


def expense(eid, date, amount, memo="저녁"):
    """테스트용 지출 한 건. 기능 1의 add_expense 를 거치지 않고 store.data["expenses"] 에 바로 넣는다."""
    return {"id": eid, "date": date, "payer": KIM, "amount": amount, "members": [KIM],
            "category": "식비", "memo": memo, "deleted": False, "weights": None, "recurring_id": None}


def read(path):
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


class SaveReportTest(StoreCase):
    def test_saves_text_with_bom_and_final_newline(self):
        text = "2026-11 지출 보고서\n합계 9,000원 (1건)"
        got = report.save_report(text, self.path("r.txt"))
        self.assertEqual(got, os.path.abspath(self.path("r.txt")))     # 저장한 절대 경로를 돌려줌
        with open(got, "rb") as f:
            raw = f.read()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))                # 메모장용 UTF-8 BOM
        self.assertEqual(read(got), text + "\n")                        # 글 그대로 + 줄바꿈 하나
        report.save_report(text + "\n", self.path("r2.txt"))
        self.assertEqual(read(self.path("r2.txt")), text + "\n")        # 이미 줄바꿈이 있으면 더 붙이지 않음

    def test_overwrite_and_make_folder(self):
        p = self.path(os.path.join("새 폴더", "보고서.TXT"))           # 없는 폴더는 만들고, 확장자 대소문자 무관
        report.save_report("처음", p)
        report.save_report("다시", p)
        self.assertEqual(read(p), "다시\n")
        self.assertEqual([n for n in os.listdir(os.path.dirname(p)) if n.endswith(".tmp")], [])   # 임시 파일 안 남음

    def test_bad_input(self):
        for text, path in ((None, "r.txt"), (123, "r.txt"), ("글", "r.csv"), ("글", "r"), ("글", None)):
            with self.subTest(text=text, path=path), self.assertRaises(ValueError):
                report.save_report(text, path if path is None else self.path(path))
        self.assertFalse(os.path.exists(self.path("r.csv")))


class SaveCommandTest(StoreCase):
    def setUp(self):
        super().setUp()
        self.store.data["expenses"].extend([expense(1, "2026-10-05", 1000), expense(2, "2026-11-12", 9000)])

    def run_cmd(self, *argv):
        out = []
        changed = cli.run(cli.build_parser().parse_args(["report", *argv]), self.cfg, self.store, out.append)
        return changed, out

    def test_every_report_command_saves_what_it_prints(self):
        cases = {"month.txt": ["month", "2026-11"],
                 "period.txt": ["period", "--month", "2026-11"],
                 "months.txt": ["months", "2026-10", "2026-11"],
                 "search.txt": ["search", "--word", "저녁"],
                 "top.txt": ["top", "-n", "1"]}
        for name, argv in cases.items():
            with self.subTest(cmd=argv[0]):
                p = self.path(name)
                before = copy.deepcopy(self.store.data)
                changed, out = self.run_cmd(*argv, "--save", p)
                self.assertFalse(changed)                               # 보고서는 자료를 바꾸지 않음
                self.assertEqual(self.store.data, before)
                self.assertEqual(out[-1], f"보고서를 저장했습니다: {os.path.abspath(p)}")
                self.assertEqual(read(p), out[0] + "\n")                # 화면에 찍은 글과 같은 내용
                out[-1].encode("cp949")

    def test_without_save_writes_no_file(self):
        changed, out = self.run_cmd("month", "2026-11")
        self.assertEqual(len(out), 1)
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".txt")], [])

    def test_bad_extension(self):
        with self.assertRaises(ValueError):
            self.run_cmd("month", "2026-11", "--save", self.path("r.csv"))


if __name__ == "__main__":
    unittest.main()
