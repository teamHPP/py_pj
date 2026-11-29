"""팀 공동 작업 설정 파일: 명부 파일 읽기(load_members_file)와 member load 명령."""

from helpers import NAMES, StoreCase

from moim import cli
from moim.features import expenses

KIM, LEE, PARK = NAMES


class LoadMembersFileTest(StoreCase):
    def write(self, text, name="members.txt", encoding="utf-8"):
        with open(self.path(name), "w", encoding=encoding) as f:
            f.write(text)
        return self.path(name)

    def test_adds_new_members_and_skips_comments(self):
        p = self.write("# 이름,가입일[,탈퇴일]\n\n최유진,2026-11-01\n 한도윤 , 2026-11-03 \n")
        self.assertEqual(expenses.load_members_file(self.store, p), (["최유진", "한도윤"], [], []))
        self.assertEqual(self.store.member("한도윤"), {"name": "한도윤", "joined": "2026-11-03", "left": None})

    def test_gen_data_format(self):
        # tools/gen_data.py 의 members.txt 모양(이름,가입일)
        p = self.write("".join(f"{n},2026-11-01\n" for n in ("정하늘", "최유진", "한도윤")))
        added, left, errors = expenses.load_members_file(self.store, p)
        self.assertEqual((len(added), len(left), errors), (3, 0, []))

    def test_existing_member_only_left_date(self):
        p = self.write(f"{KIM},2020-01-01\n{LEE},2026-09-01,2026-11-30\n")
        self.assertEqual(expenses.load_members_file(self.store, p), ([], [LEE], []))
        self.assertEqual(self.store.member(KIM)["joined"], "2026-09-01")   # 가입일은 그대로
        self.assertEqual(self.store.member(LEE)["left"], "2026-11-30")
        self.assertEqual(expenses.load_members_file(self.store, p), ([], [], []))   # 같은 파일 다시: 바뀐 것 없음

    def test_new_member_with_left_date(self):
        p = self.write("최유진,2026-09-01,2026-10-31\n")
        self.assertEqual(expenses.load_members_file(self.store, p), (["최유진"], ["최유진"], []))
        self.assertEqual(self.store.member("최유진")["left"], "2026-10-31")

    def test_bad_lines_reported_and_skipped(self):
        p = self.write("최유진\n,2026-11-01\n한도윤,2026-02-30\n정하늘,2026-11-01,2026-10-01\n"
                       "오서준,2026-11-01,x,y\n강민지,2026-11-01\n")
        added, left, errors = expenses.load_members_file(self.store, p)
        self.assertEqual((added, left), (["강민지"], []))                    # 잘못된 줄만 건너뜀
        self.assertEqual([no for no, _ in errors], [1, 2, 3, 4, 5])
        self.assertIsNone(self.store.member("정하늘"))                       # 탈퇴일 오류 줄은 추가도 안 함
        self.assertTrue(all(isinstance(why, str) and why for _, why in errors))

    def test_leave_conflict_with_expense(self):
        # 탈퇴일 뒤 지출에 남아 있으면 leave_member 가 거부(규약 4) → 그 줄만 오류
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-20", "payer": KIM, "amount": 3000,
                                            "members": [KIM, PARK], "category": None, "memo": "",
                                            "deleted": False})
        p = self.write(f"{PARK},2026-09-01,2026-11-10\n")
        added, left, errors = expenses.load_members_file(self.store, p)
        self.assertEqual((added, left, [no for no, _ in errors]), ([], [], [1]))
        self.assertIsNone(self.store.member(PARK)["left"])

    def test_cp949_file_and_missing_file(self):
        p = self.write("최유진,2026-11-01\n", encoding="cp949")           # 엑셀 기본 저장
        self.assertEqual(expenses.load_members_file(self.store, p)[0], ["최유진"])
        with self.assertRaises(OSError):
            expenses.load_members_file(self.store, self.path("없음.txt"))

    def run_cmd(self, argv):
        out = []
        return cli.run(cli.build_parser().parse_args(argv), self.cfg, self.store, out.append), out

    def test_member_load_command(self):
        self.cfg["members_file"] = self.write("최유진,2026-11-01\n한도윤,2026-13-01\n")
        changed, out = self.run_cmd(["member", "load"])                    # 경로 없으면 설정의 members_file
        self.assertTrue(changed)
        self.assertEqual(out[0], "명부 파일 반영: 추가 1명, 탈퇴 반영 0명, 오류 1줄")
        self.assertTrue(out[1].startswith("오류 2번 줄: "))
        for line in out:
            line.encode("cp949")                                            # Windows 콘솔에서 깨지지 않음
        changed, out = self.run_cmd(["member", "load", self.cfg["members_file"]])
        self.assertFalse(changed)                                          # 바뀐 것 없으면 저장 안 함
        self.assertEqual(out[0], "명부 파일 반영: 추가 0명, 탈퇴 반영 0명, 오류 1줄")
