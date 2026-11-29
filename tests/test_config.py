"""팀 공동 작업: 설정 파일(moim/common/config.py)."""

import json
import os
import shutil
import tempfile
import unittest

from moim.common import config
from moim.features import budget

EXAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.example.json")


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "config.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, data, encoding="utf-8"):
        with open(self.path, "w", encoding=encoding) as f:
            json.dump(data, f, ensure_ascii=False)

    def test_default_has_all_items(self):
        # 공고문: 모임 이름, 명부 파일 위치, 자료 파일 위치, 총무, 월 예산과 분류별 예산, 1인당 월 회비, 경보 비율
        with open(EXAMPLE, encoding="utf-8") as f:
            example = json.load(f)
        self.assertEqual(set(config.DEFAULT), set(example))           # 예시 설정 파일과 같은 키 이름
        self.assertEqual(set(config.DEFAULT["budget"]), set(example["budget"]))
        self.assertEqual(set(config.DEFAULT["dues"]), set(example["dues"]))
        self.assertEqual(config.DEFAULT["warn_ratio"], 0.8)

    def test_no_file_keeps_feature_behavior(self):
        # 정하지 않은 값(None)은 키가 없을 때와 똑같이 처리된다
        cfg = config.load(self.path)
        with self.assertRaisesRegex(ValueError, "월 예산이 없습니다"):
            budget.monthly_budget(cfg)
        with self.assertRaisesRegex(ValueError, "1인당 월 회비가 없습니다"):
            budget.monthly_dues(cfg)
        self.assertEqual(budget.category_budgets(cfg), {})
        self.assertEqual(str(budget.warn_ratio(cfg)), "0.8")
        self.assertIsNone(cfg["treasurer"])

    def test_example_file_values(self):
        cfg = config.load(EXAMPLE)
        self.assertEqual((cfg["treasurer"], budget.monthly_budget(cfg), budget.monthly_dues(cfg)),
                         ("김민수", 1500000, 20000))
        self.assertEqual(budget.category_budgets(cfg)["식비"], 800000)

    def test_paths_are_relative_to_config_folder(self):
        self.write({"rules": "my_rules.json", "log_dir": os.path.join(self.dir, "abs_logs")})
        other = tempfile.mkdtemp()
        old = os.getcwd()
        try:
            os.chdir(other)                                            # 다른 폴더에서 실행해도
            cfg = config.load(self.path)
        finally:
            os.chdir(old)
            shutil.rmtree(other, ignore_errors=True)
        for key, name in (("data", "data.json"), ("members_file", "members.txt"), ("rules", "my_rules.json"),
                          ("backup_dir", "backup")):
            self.assertEqual(cfg[key], os.path.join(self.dir, name))  # 설정 파일 옆
        self.assertEqual(cfg["log_dir"], os.path.join(self.dir, "abs_logs"))   # 절대 경로는 그대로

    def test_nested_items_merge(self):
        self.write({"budget": {"monthly": 300000}, "group": "AI 동아리", "extra": 1})
        cfg = config.load(self.path)
        self.assertEqual(cfg["budget"], {"monthly": 300000, "by_category": {}})   # 적은 키만 바뀜
        self.assertEqual((cfg["group"], cfg["extra"]), ("AI 동아리", 1))           # 모르는 키도 그대로
        self.assertEqual(config.DEFAULT["budget"]["monthly"], None)              # 기본값은 안 바뀜

    def test_bom_and_bad_files(self):
        self.write({"treasurer": "김민수"}, encoding="utf-8-sig")
        self.assertEqual(config.load(self.path)["treasurer"], "김민수")
        for bad in ([1, 2], {"rules": None}, {"members_file": ""}):
            self.write(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                config.load(self.path)

    def test_save_default_writes_every_item(self):
        config.save_default(self.path)
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), config.DEFAULT)
        with self.assertRaises(FileExistsError):
            config.save_default(self.path)


if __name__ == "__main__":
    unittest.main()
