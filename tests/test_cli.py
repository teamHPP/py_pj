"""팀 공동 작업 "통합 실행": python -m moim 의 시작점 cli.main. 담당: 김정빈

오류는 Traceback 대신 "오류: 이유" 한 줄과 종료 코드 1, 성공은 0. 콘솔이 못 쓰는 글자는 ? 로 바꿔 출력한다.
"""

import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from moim import cli


class MainTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.config = os.path.join(self.dir, "config.json")
        self.data = os.path.join(self.dir, "data.json")
        with open(self.config, "w", encoding="utf-8") as f:
            json.dump({"budget": {"monthly": 100000}}, f)
        with open(self.data, "w", encoding="utf-8") as f:
            json.dump({"members": [{"name": "이서연", "joined": "2026-09-01", "left": None}], "expenses": []}, f)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def main(self, *argv):
        out, err = [], []
        code = cli.main(["--config", self.config, *argv], out=out.append, err=err.append)
        return code, out, err

    def saved(self):
        with open(self.data, encoding="utf-8") as f:
            return json.load(f)

    def test_success_is_zero_and_saves(self):
        code, out, err = self.main("budget", "pay", "이서연", "20000", "--date", "2026-11-02")
        self.assertEqual((code, err), (0, []))
        self.assertEqual(out, ["회비 입금을 기록했습니다: 1번 2026-11-02 이서연 20,000원"])
        self.assertEqual(self.saved()["payments"][0]["amount"], 20000)

    def test_value_error_is_one_line_and_one(self):
        cases = [
            (["settle", "show"], "오류: 기간을 지정하십시오(--month YYYY-MM 또는 --start, --end)"),
            (["budget", "pay", "홍길동", "20000"], "오류: 명부에 없는 사람입니다: '홍길동'"),
            (["budget", "status", "--month", "2026-13"], None),
        ]
        for argv, message in cases:
            with self.subTest(argv=argv):
                code, out, err = self.main(*argv)
                self.assertEqual((code, out, len(err)), (1, [], 1))
                self.assertTrue(err[0].startswith("오류: "))
                if message:
                    self.assertEqual(err[0], message)

    def test_config_value_missing(self):
        os.remove(self.config)   # 설정 파일이 없으면 기본값: 월 예산 없음
        code, _, err = self.main("budget", "status", "--month", "2026-11")
        self.assertEqual(code, 1)
        self.assertEqual(err, ['오류: 설정 파일에 월 예산이 없습니다("budget": {"monthly": 원})'])

    def test_file_errors(self):
        missing = os.path.join(self.dir, "none.csv")
        code, _, err = self.main("exp", "import-lines", missing)
        self.assertEqual((code, err), (1, [f"오류: 파일이 없습니다: {missing}"]))
        with mock.patch("moim.cli.Store.save", side_effect=PermissionError(13, "거부", self.data)):
            code, _, err = self.main("budget", "pay", "이서연", "20000")
        self.assertEqual((code, err), (1, [f"오류: 파일에 접근할 수 없습니다: {self.data}"]))

    def test_error_does_not_save(self):
        before = self.saved()

        def change_then_fail(args, cfg, store, out):
            store.data["members"].clear()
            raise ValueError("중간에\n실패")

        with mock.patch("moim.cli.run", side_effect=change_then_fail):
            code, _, err = self.main("budget", "balance")
        self.assertEqual((code, err), (1, ["오류: 중간에 실패"]))   # 여러 줄 이유도 한 줄로
        self.assertEqual(self.saved(), before)

    def test_not_implemented(self):
        with mock.patch("moim.cli.run", side_effect=NotImplementedError("이 함수를 구현한다")):
            code, _, err = self.main("budget", "balance")
        self.assertEqual((code, err), (1, ["오류: 아직 만들지 않은 기능입니다: 이 함수를 구현한다"]))

    def test_other_errors_are_not_hidden(self):
        with mock.patch("moim.cli.run", side_effect=KeyError("버그")):
            with self.assertRaises(KeyError):
                self.main("budget", "balance")


class SafePrintTest(unittest.TestCase):
    def test_cp949_console(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp949", newline="\n")
        cli.safe_print("합계 — 30,000원", stream)
        stream.flush()
        self.assertEqual(raw.getvalue().decode("cp949"), "합계 ? 30,000원\n")

    def test_utf8_console_unchanged(self):
        stream = io.StringIO()
        cli.safe_print("합계 — 30,000원", stream)
        self.assertEqual(stream.getvalue(), "합계 — 30,000원\n")


if __name__ == "__main__":
    unittest.main()
