"""팀 공동 작업 "자료 파일 손상 대응": Store.recover(14) 마지막 정상 백업으로 복구."""

import json
import os
import re
import unittest
from unittest import mock

from helpers import NAMES, StoreCase

from moim.common.store import Store

BROKEN = re.compile(r"^data\.json\.broken\.\d{8}_\d{6}(_\d+)?$")


class StoreRecoverTest(StoreCase):
    def write(self, name, text, mtime=None, folder="backup"):
        os.makedirs(self.path(folder), exist_ok=True)
        full = os.path.join(self.path(folder), name)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)
        if mtime:
            os.utime(full, (mtime, mtime))
        return os.path.abspath(full)

    def bak(self, n, text, mtime):
        return self.write(f"data.json.20261130_09000{n}_000000.0000000{n}.bak", text, mtime)

    def good(self, next_id, **extra):
        return json.dumps(dict({"members": [], "expenses": [], "next_id": next_id}, **extra), ensure_ascii=False)

    def corrupt_main(self, text="{깨진 파일"):
        with open(self.store.path, "w", encoding="utf-8") as f:
            f.write(text)

    def read_main(self):
        with open(self.store.path, encoding="utf-8") as f:
            return f.read()

    def files(self):
        return sorted(os.listdir(self.dir))

    def test_skips_broken_newest_and_keeps_broken_main(self):
        old = self.bak(1, self.good(3), 1000)
        self.bak(2, "{깨진 백업", 2000)                                  # 최신이지만 깨짐
        self.corrupt_main()
        result = self.store.recover()
        self.assertIs(result, self.store)
        self.assertEqual(self.store.recovered_from, old)
        self.assertEqual(self.store.data["next_id"], 3)
        self.assertEqual(json.loads(self.read_main())["next_id"], 3)   # 주 파일도 백업 내용
        (broken,) = [n for n in self.files() if ".broken." in n]
        self.assertRegex(broken, BROKEN)
        with open(os.path.join(self.dir, broken), encoding="utf-8") as f:
            self.assertEqual(f.read(), "{깨진 파일")                   # 깨진 원본을 옆에 남김
        self.assertEqual(len(self.store.backups()), 2)                 # 백업은 그대로

    def test_picks_newest_good_backup(self):
        self.bak(1, self.good(2), 1000)
        newest = self.bak(2, self.good(5), 2000)
        self.corrupt_main()
        self.assertEqual(self.store.recover().recovered_from, newest)
        self.assertEqual(self.store.data["next_id"], 5)

    def test_old_backup_gets_defaults_and_keeps_unknown_keys(self):
        self.bak(1, self.good(4, unknown={"메모": "그대로"}), 1000)
        self.corrupt_main()
        self.store.recover()
        self.assertEqual(self.store.data["locks"], [])                 # 옛 백업에 없던 항목은 기본값
        self.assertEqual(self.store.data["unknown"], {"메모": "그대로"})
        reloaded = Store(self.store.path, self.path("backup")).load()
        self.assertEqual(reloaded.data, self.store.data)

    def test_no_good_backup_changes_nothing(self):
        self.corrupt_main()
        before_data = self.store.data
        for case in ([], ["{깨짐", "[]", '{"members": []}', '{"members": {}, "expenses": []}']):
            for i, text in enumerate(case, 1):
                self.bak(i, text, 1000 + i)
            with self.subTest(backups=case), self.assertRaisesRegex(ValueError, "복구할 정상 백업이 없습니다"):
                self.store.recover()
            self.assertEqual(self.read_main(), "{깨진 파일")
            self.assertIs(self.store.data, before_data)
            self.assertIsNone(self.store.recovered_from)
            self.assertEqual([n for n in self.files() if ".broken." in n or n.endswith(".tmp")], [])

    def test_non_utf8_backup_is_skipped(self):
        good = self.bak(1, self.good(7), 1000)
        bad = os.path.join(self.path("backup"), "data.json.20261130_090009_000000.00000009.bak")
        with open(bad, "wb") as f:
            f.write("{\"members\": [\"김\"]}".encode("cp949"))
        os.utime(bad, (2000, 2000))
        self.corrupt_main()
        self.assertEqual(self.store.recover().recovered_from, good)

    def test_write_failure_keeps_everything(self):
        self.bak(1, self.good(3), 1000)
        self.corrupt_main()
        with mock.patch("moim.common.store.json.dump", side_effect=OSError("디스크 오류")):
            with self.assertRaises(OSError):
                self.store.recover()
        self.assertEqual(self.read_main(), "{깨진 파일")                # 원본 그대로
        self.assertIsNone(self.store.recovered_from)
        self.assertEqual(self.store.data["members"][0]["name"], NAMES[0])  # 메모리도 그대로
        self.assertEqual([n for n in self.files() if ".broken." in n or n.endswith(".tmp")], [])

    def test_missing_main_file_is_written(self):
        self.bak(1, self.good(3), 1000)
        self.assertFalse(os.path.exists(self.store.path))
        self.store.recover()
        self.assertEqual(json.loads(self.read_main())["next_id"], 3)
        self.assertEqual([n for n in self.files() if ".broken." in n], [])

    def test_save_then_corrupt_then_recover(self):
        # 저장할 때마다 남긴 자동 백업(A4)으로, 깨진 자료 파일을 직전 저장 상태로 되돌린다
        self.store.save()
        self.store.data["next_id"] = 2
        self.store.save()                                  # 백업 = next_id 1 인 자료
        self.store.data["next_id"] = 3
        self.store.save()                                  # 백업 = next_id 2 인 자료, 주 파일 = 3
        self.corrupt_main('{"members": [')
        with self.assertRaises(ValueError):                # 깨진 파일은 load 가 실패
            Store(self.store.path, self.path("backup")).load()
        fresh = Store(self.store.path, self.path("backup")).recover()
        self.assertEqual(fresh.data["next_id"], 2)
        self.assertEqual(Store(self.store.path, self.path("backup")).load().data["next_id"], 2)


if __name__ == "__main__":
    unittest.main()
