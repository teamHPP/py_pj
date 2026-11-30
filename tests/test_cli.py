"""팀 공동 작업 "통합 실행": python -m moim 의 시작점 cli.main. 담당: 김정빈

오류는 Traceback 대신 "오류: 이유" 한 줄과 종료 코드 1, 성공은 0. 콘솔이 못 쓰는 글자는 ? 로 바꿔 출력한다.
"""

import datetime as dt
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from moim import cli
from moim.common import log


class CliCase(unittest.TestCase):
    """임시 폴더의 설정 파일(월 예산 100,000원)과 자료 파일(이서연)로 cli.main 을 실행한다."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.config = os.path.join(self.dir, "config.json")
        self.data = os.path.join(self.dir, "data.json")
        with open(self.config, "w", encoding="utf-8") as f:
            json.dump({"budget": {"monthly": 100000}}, f)
        with open(self.data, "w", encoding="utf-8") as f:
            json.dump({"members": [{"name": "이서연", "joined": "2026-09-01", "left": None}], "expenses": []}, f)

    def tearDown(self):
        log.get_logger(None)   # 로그 처리기를 지운 폴더에서 떼어 둔다
        shutil.rmtree(self.dir, ignore_errors=True)

    def main(self, *argv):
        out, err = [], []
        code = cli.main(["--config", self.config, *argv], out=out.append, err=err.append)
        return code, out, err

    def saved(self):
        with open(self.data, encoding="utf-8") as f:
            return json.load(f)


class MainTest(CliCase):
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


class LogTest(CliCase):
    """실행한 명령과 오류를 설정의 log_dir 에 날짜별 로그(log.get_logger)로 남긴다."""

    def log_lines(self, folder="logs"):
        path = os.path.join(self.dir, folder, dt.date.today().strftime("%Y-%m-%d") + ".log")
        with open(path, encoding="utf-8") as f:
            return f.read().splitlines()

    def test_command_is_logged(self):
        self.main("budget", "pay", "이서연", "20000", "--date", "2026-11-02")
        (line,) = self.log_lines()
        self.assertRegex(line, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} INFO 명령: ")
        self.assertTrue(line.endswith(f"명령: --config {self.config} budget pay 이서연 20000 --date 2026-11-02"))

    def test_error_is_logged(self):
        code, _, err = self.main("budget", "pay", "홍길동", "20000")
        self.assertEqual((code, err), (1, ["오류: 명부에 없는 사람입니다: '홍길동'"]))
        lines = self.log_lines()
        self.assertEqual(len(lines), 2)
        self.assertIn(" INFO 명령: ", lines[0])
        self.assertTrue(lines[1].endswith(" ERROR 오류: 명부에 없는 사람입니다: '홍길동'"))   # 화면과 같은 이유

    def test_log_dir_from_config(self):
        with open(self.config, "w", encoding="utf-8") as f:
            json.dump({"log_dir": "my_logs"}, f)
        self.main("budget", "balance")
        self.assertEqual(len(self.log_lines("my_logs")), 1)   # 설정 파일 폴더 기준 my_logs
        self.assertFalse(os.path.exists(os.path.join(self.dir, "logs")))

    def test_not_logged_before_config(self):
        with open(self.config, "w", encoding="utf-8") as f:
            f.write("[1, 2]")   # 설정 파일 오류: 로그 폴더를 모름
        code, _, err = self.main("budget", "balance")
        self.assertEqual(code, 1)
        self.assertTrue(err[0].startswith("오류: 설정 파일은"))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "logs")))


class RecoverTest(CliCase):
    """자료 파일이 깨졌으면 설정의 backup_dir 에서 마지막 정상 백업으로 복구(Store.recover)하고 안내한다."""

    def pay_twice(self):
        for date in ("2026-11-02", "2026-11-03"):   # 두 번째 저장 때 백업 = 입금 1건(20,000원)인 자료
            self.main("budget", "pay", "이서연", "20000", "--date", date)

    def corrupt(self):
        with open(self.data, "w", encoding="utf-8") as f:
            f.write('{"members": [')

    def test_recovers_and_continues(self):
        self.pay_twice()
        self.corrupt()
        code, out, err = self.main("budget", "balance")
        self.assertEqual((code, out), (0, ["모임 통장 잔고: 20,000원"]))   # 복구한 자료로 명령을 이어 감
        self.assertTrue(err[0].startswith("자료 파일이 깨져서 마지막 정상 백업으로 복구했습니다: "))
        self.assertIn(os.path.join(self.dir, "backup"), err[0])
        broken = [n for n in os.listdir(self.dir) if n.startswith("data.json.broken.")]
        self.assertEqual(err[1], f"깨진 파일은 옆에 남겼습니다: {os.path.join(self.dir, broken[0])}")
        self.assertEqual(len(self.saved()["payments"]), 1)                 # 주 자료 파일도 복구됨
        with open(os.path.join(self.dir, "logs", dt.date.today().strftime("%Y-%m-%d") + ".log"),
                  encoding="utf-8") as f:
            self.assertIn(" WARNING 자료 파일 복구: ", f.read())

    def test_no_good_backup(self):
        self.corrupt()
        code, out, err = self.main("budget", "balance")
        self.assertEqual((code, out, len(err)), (1, [], 1))
        self.assertTrue(err[0].startswith(f"오류: 자료 파일이 깨졌고 복구할 정상 백업이 없습니다: {self.data} ("))
        with open(self.data, encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"members": [')                    # 원본 그대로

    def test_backup_dir_from_config(self):
        with open(self.config, "w", encoding="utf-8") as f:
            json.dump({"backup_dir": "my_backup"}, f)
        self.pay_twice()
        self.assertEqual(len(os.listdir(os.path.join(self.dir, "my_backup"))), 2)   # 설정의 백업 폴더에 저장
        self.assertFalse(os.path.exists(os.path.join(self.dir, "backup")))
        self.corrupt()
        _, out, err = self.main("budget", "balance")
        self.assertEqual(out, ["모임 통장 잔고: 20,000원"])
        self.assertIn(os.path.join(self.dir, "my_backup"), err[0])


class InitTest(unittest.TestCase):
    """python -m moim --config 경로 init: 기본 설정 파일(config.DEFAULT)을 만든다."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.config = os.path.join(self.dir, "sample", "config.json")   # 아직 없는 폴더

    def tearDown(self):
        log.get_logger(None)
        shutil.rmtree(self.dir, ignore_errors=True)

    def main(self, *argv):
        out, err = [], []
        return cli.main(["--config", self.config, *argv], out=out.append, err=err.append), out, err

    def test_creates_default_config(self):
        code, out, err = self.main("init")
        self.assertEqual((code, err), (0, []))
        self.assertEqual(out[0], f"설정 파일을 만들었습니다: {self.config}")
        self.assertIn("월 예산(budget.monthly)", out[1])
        with open(self.config, encoding="utf-8") as f:
            self.assertEqual(json.load(f), cli.cfgmod.DEFAULT)
        self.assertEqual(os.listdir(os.path.dirname(self.config)), ["config.json"])   # 자료 파일·로그는 안 만듦

    def test_existing_file_is_not_overwritten(self):
        os.makedirs(os.path.dirname(self.config))
        with open(self.config, "w", encoding="utf-8") as f:
            f.write('{"group": "AI 동아리"}')
        code, out, err = self.main("init")
        self.assertEqual((code, out), (1, []))
        self.assertEqual(err, [f"오류: 이미 있습니다: {self.config} (덮어쓰지 않습니다)"])
        with open(self.config, encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"group": "AI 동아리"}')

    def test_commands_after_init(self):
        self.main("init")
        code, out, err = self.main("budget", "balance")     # 기본 설정으로 바로 쓸 수 있는 명령
        self.assertEqual((code, out), (0, ["모임 통장 잔고: 0원"]))
        code, _, err = self.main("budget", "status", "--month", "2026-11")   # 정하지 않은 값은 한 줄 안내
        self.assertEqual(code, 1)
        self.assertEqual(err, ['오류: 설정 파일에 월 예산이 없습니다("budget": {"monthly": 원})'])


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
