"""기능 4(정산) 담당의 테스트. 공통 함수 queries.is_locked 의 규격(docs/공통모듈_함수규격.md 12절)을 확인한다."""

import copy
import datetime as dt
import json
import unittest
from unittest import mock

from helpers import NAMES, StoreCase

from moim import cli
from moim.common.money import check_weights, split
from moim.common.ledger import insert
from moim.common.queries import expense_shares, expenses_in, is_locked, member_shares
from moim.common.store import EMPTY, Store
from moim.features.settle import (add_recurring, balance_sum, balances, lock_period, minimal_transfers,
                                  compare, exclude_member, record_transfer, run_recurring, statement)

KIM, LEE, PARK = NAMES

NOV = {"start": "2026-11-01", "end": "2026-11-30"}


class IsLockedTest(StoreCase):
    def lock(self, *periods):
        self.store.data["locks"] = [dict(p) for p in periods]

    def test_no_locks_key_is_false(self):
        self.store.data.pop("locks", None)
        self.assertFalse(is_locked(self.store, "2026-11-17"))

    def test_empty_locks_is_false(self):
        self.lock()
        self.assertFalse(is_locked(self.store, "2026-11-17"))

    def test_inside_period(self):
        self.lock(NOV)
        self.assertTrue(is_locked(self.store, "2026-11-17"))

    def test_start_and_end_are_included(self):
        # 규약 3장: 기간은 시작일과 끝일을 모두 포함한다
        self.lock(NOV)
        self.assertTrue(is_locked(self.store, "2026-11-01"))
        self.assertTrue(is_locked(self.store, "2026-11-30"))

    def test_outside_period(self):
        self.lock(NOV)
        self.assertFalse(is_locked(self.store, "2026-10-31"))
        self.assertFalse(is_locked(self.store, "2026-12-01"))

    def test_one_day_period(self):
        self.lock({"start": "2026-11-17", "end": "2026-11-17"})
        self.assertTrue(is_locked(self.store, "2026-11-17"))
        self.assertFalse(is_locked(self.store, "2026-11-18"))

    def test_any_of_several_periods(self):
        self.lock({"start": "2026-09-01", "end": "2026-09-30"}, NOV)
        self.assertTrue(is_locked(self.store, "2026-09-15"))
        self.assertTrue(is_locked(self.store, "2026-11-15"))
        self.assertFalse(is_locked(self.store, "2026-10-15"))

    def test_date_and_datetime_inputs(self):
        self.lock(NOV)
        self.assertTrue(is_locked(self.store, dt.date(2026, 11, 30)))
        self.assertTrue(is_locked(self.store, dt.datetime(2026, 11, 30, 23, 59)))
        self.assertFalse(is_locked(self.store, dt.datetime(2026, 12, 1, 0, 0)))

    def test_bad_on_raises(self):
        self.lock(NOV)
        for bad in (None, "", "2026-02-30", "2026.11.17", "abc"):
            with self.subTest(on=bad), self.assertRaises(ValueError):
                is_locked(self.store, bad)

    def test_bad_on_raises_even_without_locks(self):
        self.lock()
        with self.assertRaises(ValueError):
            is_locked(self.store, "2026-02-30")

    def test_bad_locks_raise(self):
        bad_cases = [
            "2026-11-01~2026-11-30",                    # 목록이 아님
            ["2026-11-01"],                             # dict 가 아님
            [{"start": "2026-11-01"}],                  # end 없음
            [{"start": "2026-11-01", "end": "2026-13-01"}],  # 없는 날짜
            [{"start": "2026-11-30", "end": "2026-11-01"}],  # 시작일 > 끝일
        ]
        for locks in bad_cases:
            with self.subTest(locks=locks), self.assertRaises(ValueError):
                self.store.data["locks"] = locks
                is_locked(self.store, "2026-11-17")

    def test_does_not_change_store(self):
        self.lock(NOV)
        before = copy.deepcopy(self.store.data)
        is_locked(self.store, "2026-11-17")
        self.assertEqual(self.store.data, before)


class StoreLocksTest(StoreCase):
    """store.py EMPTY 의 locks 항목(기능 4). 함수규격 '기능 4가 더하는 자료 항목' 표."""

    def test_new_store_has_empty_locks(self):
        self.assertEqual(Store(self.path("new.json")).data["locks"], [])

    def test_loaded_empty_store_has_empty_locks(self):
        self.assertEqual(self.store.data["locks"], [])

    def test_old_file_without_locks_gets_default(self):
        old = {"members": [], "expenses": [], "next_id": 1}
        with open(self.path("old.json"), "w", encoding="utf-8") as f:
            json.dump(old, f)
        s = Store(self.path("old.json")).load()
        self.assertEqual(s.data["locks"], [])
        self.assertEqual(s.data["next_id"], 1)

    def test_locks_survive_save_and_load(self):
        self.store.data["locks"].append({"start": "2026-11-01", "end": "2026-11-30"})
        self.store.save()
        s = Store(self.store.path).load()
        self.assertEqual(s.data["locks"], [{"start": "2026-11-01", "end": "2026-11-30"}])
        self.assertTrue(is_locked(s, "2026-11-30"))

    def test_store_does_not_share_empty_locks(self):
        self.store.data["locks"].append({"start": "2026-11-01", "end": "2026-11-30"})
        self.assertEqual(EMPTY["locks"], [])
        self.assertEqual(Store(self.path("other.json")).data["locks"], [])


class CheckWeightsTest(unittest.TestCase):
    """money.check_weights(A1). 함수규격 4장 A1절."""

    P = ["양정현", "신동훈", "이은경"]

    def test_none_means_all_one(self):
        self.assertEqual(check_weights(self.P, None), {"양정현": 1, "신동훈": 1, "이은경": 1})

    def test_empty_dict_means_all_one(self):
        self.assertEqual(check_weights(self.P, {}), {"양정현": 1, "신동훈": 1, "이은경": 1})

    def test_missing_names_are_one(self):
        self.assertEqual(check_weights(self.P, {"양정현": 2}), {"양정현": 2, "신동훈": 1, "이은경": 1})

    def test_result_follows_member_order(self):
        result = check_weights(self.P, {"이은경": 1, "양정현": 3, "신동훈": 2})
        self.assertEqual(list(result), self.P)
        self.assertEqual(result, {"양정현": 3, "신동훈": 2, "이은경": 1})

    def test_bad_weights_raise(self):
        bad_cases = [
            "2:1:1",                 # dict 가 아님
            [("양정현", 2)],          # dict 가 아님
            {"김철수": 1},            # 참여자가 아닌 이름
            {"양정현": 0},            # 0
            {"양정현": -1},           # 음수
            {"양정현": True},         # bool
            {"양정현": 1.5},          # 정수가 아님
            {"양정현": "2"},          # 정수가 아님
        ]
        for weights in bad_cases:
            with self.subTest(weights=weights), self.assertRaises(ValueError):
                check_weights(self.P, weights)

    def test_does_not_change_input(self):
        weights = {"양정현": 2}
        members = list(self.P)
        check_weights(members, weights)
        self.assertEqual(weights, {"양정현": 2})
        self.assertEqual(members, self.P)

    def test_returns_new_dict(self):
        weights = {"양정현": 2, "신동훈": 1, "이은경": 1}
        result = check_weights(self.P, weights)
        result["양정현"] = 99
        self.assertEqual(weights["양정현"], 2)


class SplitTest(unittest.TestCase):
    """money.split 비율 분배(기능 4). 함수규격 09절, 규약 2장."""

    P = ["양정현", "신동훈", "이은경"]

    def test_spec_examples(self):
        self.assertEqual(split(100, self.P, payer="신동훈"), {"양정현": 33, "신동훈": 34, "이은경": 33})
        self.assertEqual(split(10000, self.P, payer="양정현"), {"양정현": 3334, "신동훈": 3333, "이은경": 3333})
        self.assertEqual(split(10001, self.P, "양정현", {"양정현": 2}),
                         {"양정현": 5001, "신동훈": 2500, "이은경": 2500})
        self.assertEqual(split(0, self.P), {"양정현": 0, "신동훈": 0, "이은경": 0})

    def test_remainder_goes_payer_first_then_list_order(self):
        # 규약 2장: 남는 원은 낸 사람이 참여자이면 낸 사람부터, 그다음은 참여자 목록 순서
        self.assertEqual(split(7, self.P, "이은경", {"신동훈": 2}), {"양정현": 2, "신동훈": 3, "이은경": 2})

    def test_payer_not_member_uses_list_order(self):
        self.assertEqual(split(10001, self.P, "김철수", {"양정현": 2}),
                         {"양정현": 5001, "신동훈": 2500, "이은경": 2500})

    def test_sum_is_always_amount(self):
        for amount in (0, 1, 7, 100, 9999, 10001):
            for weights in (None, {}, {"양정현": 2}, {"양정현": 1, "신동훈": 1, "이은경": 3}, {"이은경": 7}):
                for payer in (None, "양정현", "이은경", "김철수"):
                    with self.subTest(amount=amount, weights=weights, payer=payer):
                        result = split(amount, self.P, payer, weights)
                        self.assertEqual(sum(result.values()), amount)
                        self.assertEqual(list(result), self.P)

    def test_empty_weights_same_as_even(self):
        self.assertEqual(split(9000, self.P, weights={}), split(9000, self.P))
        self.assertEqual(split(9000, self.P, weights=None), {"양정현": 3000, "신동훈": 3000, "이은경": 3000})

    def test_bad_inputs_raise(self):
        bad_cases = [
            (True, self.P, None, None),             # bool 금액
            (9000.0, self.P, None, None),           # 정수가 아닌 금액
            ("9000", self.P, None, None),           # 문자열 금액
            (-1, self.P, None, None),               # 음수
            (100, [], None, None),                  # 빈 참여자
            (100, ["양정현", "양정현"], None, None),  # 중복 참여자
            (100, self.P, 3, None),                 # 잘못된 payer 자료형
            (100, self.P, None, {"김철수": 1}),       # check_weights 가 거부
            (100, self.P, None, {"양정현": 0}),       # check_weights 가 거부
        ]
        for args in bad_cases:
            with self.subTest(args=args), self.assertRaises(ValueError):
                split(*args)

    def test_does_not_change_input(self):
        members, weights = list(self.P), {"양정현": 2}
        split(10001, members, "양정현", weights)
        self.assertEqual(members, self.P)
        self.assertEqual(weights, {"양정현": 2})


class ExpenseSharesTest(unittest.TestCase):
    """queries.expense_shares(기능 4). 함수규격 10절."""

    P = ["양정현", "신동훈", "이은경"]

    def expense(self, **kw):
        e = {"id": 1, "date": "2026-11-17", "payer": "양정현", "amount": 9000, "members": list(self.P),
             "category": "식비", "memo": "회의 후 저녁", "deleted": False, "weights": None, "recurring_id": None}
        e.update(kw)
        return e

    def test_spec_example(self):
        self.assertEqual(expense_shares(self.expense()), {"양정현": 3000, "신동훈": 3000, "이은경": 3000})

    def test_same_as_split(self):
        cases = [
            dict(amount=10001, weights={"양정현": 2}),
            dict(amount=100, payer="신동훈"),
            dict(amount=100, payer="김철수"),        # 낸 사람이 참여자가 아니어도 계산
            dict(amount=7, payer="이은경", weights={"신동훈": 2}),
        ]
        for kw in cases:
            with self.subTest(**kw):
                e = self.expense(**kw)
                self.assertEqual(expense_shares(e), split(e["amount"], e["members"], e["payer"], e["weights"]))

    def test_weights_missing_is_even(self):
        e = self.expense()
        del e["weights"]
        self.assertEqual(expense_shares(e), {"양정현": 3000, "신동훈": 3000, "이은경": 3000})

    def test_does_not_check_deleted_or_membership(self):
        # 삭제 제외는 expenses_in(05)이, 명부 검사는 입력할 때 validate 가 맡는다
        self.assertEqual(expense_shares(self.expense(deleted=True)), {"양정현": 3000, "신동훈": 3000, "이은경": 3000})

    def test_bad_expense_raises(self):
        no_amount = self.expense()
        del no_amount["amount"]
        bad_cases = [
            None, [], {},                                     # dict 가 아님 / 빈 지출
            no_amount,                                        # 필수 키 누락
            self.expense(amount=0), self.expense(amount=True), self.expense(amount="9000"),
            self.expense(members=[]), self.expense(members="양정현"), self.expense(members=["양정현", "양정현"]),
            self.expense(members=["  "]), self.expense(members=["양정현", ""]),  # 공백뿐·빈 이름(낸 사람과 같은 기준)
            self.expense(payer=""), self.expense(payer=None),
            self.expense(weights={"김철수": 1}),
        ]
        for e in bad_cases:
            with self.subTest(e=e), self.assertRaises(ValueError):
                expense_shares(e)

    def test_does_not_change_expense(self):
        e = self.expense(amount=10001, weights={"양정현": 2})
        before = copy.deepcopy(e)
        result = expense_shares(e)
        result["양정현"] = 0
        self.assertEqual(e, before)


class MemberSharesTest(StoreCase):
    """queries.member_shares(기능 4). 함수규격 11절. 예시 자료 S 의 명부·지출 e 로 확인한다."""

    P = ["양정현", "신동훈", "이은경"]

    def setUp(self):
        super().setUp()
        self.store.data["members"] = [
            {"name": "양정현", "joined": "2026-09-01", "left": None},
            {"name": "신동훈", "joined": "2026-09-01", "left": "2026-11-30"},
            {"name": "이은경", "joined": "2026-09-01", "left": None},
        ]
        self.put(self.expense(1, "2026-11-17"))   # 함수규격 2장 예시 자료 S 의 e (양정현 9000, 3명)

    def expense(self, eid, date, amount=9000, **kw):
        e = {"id": eid, "date": date, "payer": "양정현", "amount": amount, "members": list(self.P),
             "category": None, "memo": "", "deleted": False, "weights": None, "recurring_id": None}
        e.update(kw)
        return e

    def put(self, *items):
        self.store.data["expenses"].extend(items)

    def test_spec_examples(self):
        self.assertEqual(member_shares(self.store, "2026-11-01", "2026-11-30"),
                         {"양정현": 3000, "신동훈": 3000, "이은경": 3000})
        self.assertEqual(member_shares(self.store, "2026-12-01", "2026-12-31"), {})
        self.assertEqual(member_shares(self.store, None, None), {"양정현": 3000, "신동훈": 3000, "이은경": 3000})

    def test_sums_expense_shares_with_weights(self):
        self.put(self.expense(2, "2026-11-18", 10001, weights={"양정현": 2}))
        self.assertEqual(member_shares(self.store, None, None), {"양정현": 8001, "신동훈": 5500, "이은경": 5500})

    def test_both_ends_included(self):
        # 규약 3장: 기간은 시작일과 끝일을 모두 포함한다
        self.put(self.expense(2, "2026-10-31", 300), self.expense(3, "2026-11-01", 30),
                 self.expense(4, "2026-11-30", 3), self.expense(5, "2026-12-01", 3000))
        self.assertEqual(member_shares(self.store, "2026-11-01", "2026-11-30"),
                         {"양정현": 3011, "신동훈": 3011, "이은경": 3011})

    def test_deleted_is_excluded(self):
        # 규약 6-1장: 삭제된 지출은 정산에서 빠진다
        self.put(self.expense(2, "2026-11-18", 600, deleted=True))
        self.assertEqual(member_shares(self.store, None, None), {"양정현": 3000, "신동훈": 3000, "이은경": 3000})

    def test_zero_share_is_kept_and_non_participant_left_out(self):
        self.store.data["expenses"] = [self.expense(1, "2026-11-17", 1, members=["양정현", "이은경"])]
        self.assertEqual(member_shares(self.store, None, None), {"양정현": 1, "이은경": 0})

    def test_key_order_follows_expenses_in(self):
        # expenses_in 은 (date, id) 오름차순. 더 이른 지출의 참여자 순서가 먼저 온다
        self.put(self.expense(2, "2026-11-05", 2000, payer="이은경", members=["이은경", "신동훈"]))
        self.assertEqual(list(member_shares(self.store, None, None)), ["이은경", "신동훈", "양정현"])

    def test_left_member_past_share_counted(self):
        # 신동훈은 11-30 탈퇴. 그 전 지출의 부담액은 그대로 센다
        self.assertEqual(member_shares(self.store, None, None)["신동훈"], 3000)

    def test_sum_equals_expenses_in_total(self):
        self.put(self.expense(2, "2026-11-18", 10001, weights={"양정현": 2}),
                 self.expense(3, "2026-11-19", 7, payer="이은경", weights={"신동훈": 2}))
        got = member_shares(self.store, "2026-11-01", "2026-11-30")
        self.assertEqual(sum(got.values()),
                         sum(x["amount"] for x in expenses_in(self.store, "2026-11-01", "2026-11-30")))

    def test_errors_come_from_expenses_in_and_expense_shares(self):
        with self.assertRaisesRegex(ValueError, "^시작일이 끝일보다 늦습니다: "):
            member_shares(self.store, "2026-11-30", "2026-11-01")
        self.put(self.expense(2, "2026-11-18", weights={"김철수": 1}))
        with self.assertRaises(ValueError):
            member_shares(self.store, None, None)

    def test_does_not_change_store(self):
        self.put(self.expense(2, "2026-11-18", 10001, weights={"양정현": 2}))
        before = copy.deepcopy(self.store.data)
        result = member_shares(self.store, None, None)
        result["양정현"] = 0
        self.assertEqual(self.store.data, before)


class StoreTransfersTest(StoreCase):
    """store.py EMPTY 의 transfers 항목(기능 4). 함수규격 '기능 4가 더하는 자료 항목' 표."""

    TRANSFER = {"date": "2026-11-20", "from": "신동훈", "to": "양정현", "amount": 3000}

    def test_new_store_has_empty_transfers(self):
        self.assertEqual(Store(self.path("new.json")).data["transfers"], [])

    def test_loaded_empty_store_has_empty_transfers(self):
        self.assertEqual(self.store.data["transfers"], [])

    def test_old_file_without_transfers_gets_default(self):
        old = {"members": [], "expenses": [], "next_id": 1, "locks": [{"start": "2026-11-01", "end": "2026-11-30"}]}
        with open(self.path("old.json"), "w", encoding="utf-8") as f:
            json.dump(old, f)
        s = Store(self.path("old.json")).load()
        self.assertEqual(s.data["transfers"], [])
        self.assertEqual(s.data["locks"], [{"start": "2026-11-01", "end": "2026-11-30"}])

    def test_transfers_survive_save_and_load(self):
        self.store.data["transfers"].append(dict(self.TRANSFER))
        self.store.save()
        s = Store(self.store.path).load()
        self.assertEqual(s.data["transfers"], [self.TRANSFER])

    def test_store_does_not_share_empty_transfers(self):
        self.store.data["transfers"].append(dict(self.TRANSFER))
        self.assertEqual(EMPTY["transfers"], [])
        self.assertEqual(Store(self.path("other.json")).data["transfers"], [])


class StoreRecurringTest(StoreCase):
    """store.py EMPTY 의 recurring 항목(기능 4). 함수규격 '기능 4가 더하는 자료 항목' 표."""

    RULE = {"id": 1, "day": 31, "payer": "양정현", "amount": 50000, "members": ["양정현", "신동훈", "이은경"],
            "memo": "동아리방 대관료", "weights": None, "start_month": "2026-11", "last_month": None}

    def test_new_store_has_empty_recurring(self):
        self.assertEqual(Store(self.path("new.json")).data["recurring"], [])

    def test_loaded_empty_store_has_empty_recurring(self):
        self.assertEqual(self.store.data["recurring"], [])

    def test_old_file_without_recurring_gets_default(self):
        old = {"members": [], "expenses": [], "next_id": 1,
               "transfers": [{"date": "2026-11-20", "from": "신동훈", "to": "양정현", "amount": 3000}]}
        with open(self.path("old.json"), "w", encoding="utf-8") as f:
            json.dump(old, f)
        s = Store(self.path("old.json")).load()
        self.assertEqual(s.data["recurring"], [])
        self.assertEqual(s.data["transfers"], old["transfers"])

    def test_recurring_survives_save_and_load(self):
        rule = dict(self.RULE, weights={"양정현": 2}, last_month="2026-11")
        self.store.data["recurring"].append(rule)
        self.store.save()
        s = Store(self.store.path).load()
        self.assertEqual(s.data["recurring"], [rule])

    def test_store_does_not_share_empty_recurring(self):
        self.store.data["recurring"].append(dict(self.RULE))
        self.assertEqual(EMPTY["recurring"], [])
        self.assertEqual(Store(self.path("other.json")).data["recurring"], [])


class BalancesTest(StoreCase):
    """기능 4 기본 필수: 낸 돈·부담할 돈·잔액, 나머지 1원 규약, 정산 기간, 잔액 합 0 검사.
    기능 1의 add_expense 를 기다리지 않도록 지출을 store.data 에 직접 넣는다(팀원별_구현가이드 '다른 사람을 기다리지 않는 법')."""

    S, E = "2026-11-10", "2026-11-20"

    def put(self, eid, date, payer, amount, members=None, **kw):
        e = {"id": eid, "date": date, "payer": payer, "amount": amount, "members": list(members or NAMES),
             "category": None, "memo": "", "deleted": False, "weights": None, "recurring_id": None}
        e.update(kw)
        self.store.data["expenses"].append(e)

    # 1. 사람마다 낸 돈, 부담할 돈, 잔액
    def test_paid_owed_balance(self):
        # test_basic F4Basic.test_balance 와 같은 값
        self.put(1, "2026-11-12", KIM, 9000)
        rows = balances(self.store, self.S, self.E)
        self.assertEqual(rows[KIM], {"paid": 9000, "owed": 3000, "sent": 0, "received": 0, "balance": 6000})
        self.assertEqual(rows[LEE]["balance"], -3000)   # 음수면 보낼 돈
        self.assertEqual(list(rows), NAMES)

    def test_even_split_owed(self):
        # test_basic F4Basic.test_even_split 과 같은 값
        self.put(1, "2026-11-12", LEE, 6000)
        self.assertEqual({n: r["owed"] for n, r in balances(self.store, self.S, self.E).items()},
                         {KIM: 2000, LEE: 2000, PARK: 2000})

    def test_payer_who_is_not_participant(self):
        self.put(1, "2026-11-12", KIM, 6000, members=[LEE, PARK])
        rows = balances(self.store, self.S, self.E)
        self.assertEqual(rows[KIM], {"paid": 6000, "owed": 0, "sent": 0, "received": 0, "balance": 6000})
        self.assertEqual(list(rows), [LEE, PARK, KIM])

    # 2. 나머지 1원은 규약대로(낸 사람부터, 그다음 참여자 목록 순서)
    def test_remainder_follows_rule(self):
        self.put(1, "2026-11-12", LEE, 10000)
        rows = balances(self.store, self.S, self.E)
        self.assertEqual({n: r["owed"] for n, r in rows.items()}, {KIM: 3333, LEE: 3334, PARK: 3333})
        self.put(2, "2026-11-13", KIM, 10001, weights={KIM: 2})
        rows = balances(self.store, self.S, self.E)
        self.assertEqual({n: r["owed"] for n, r in rows.items()}, {KIM: 3333 + 5001, LEE: 3334 + 2500, PARK: 3333 + 2500})

    # 3. 정산 기간 지정(양끝 포함, 삭제 제외)
    def test_period(self):
        # test_basic F4Basic.test_period 와 같은 값
        self.put(1, "2026-11-05", KIM, 3000)
        self.put(2, "2026-11-12", KIM, 6000)
        self.assertEqual(balances(self.store, self.S, self.E)[KIM]["paid"], 6000)

    def test_period_ends_included_and_deleted_excluded(self):
        self.put(1, "2026-11-10", KIM, 300)
        self.put(2, "2026-11-20", KIM, 600)
        self.put(3, "2026-11-21", KIM, 9000)
        self.put(4, "2026-11-15", KIM, 9000, deleted=True)
        self.assertEqual(balances(self.store, self.S, self.E)[KIM]["paid"], 900)
        self.assertEqual(balances(self.store, None, None)[KIM]["paid"], 9900)

    def test_empty_period_and_bad_period(self):
        self.put(1, "2026-11-12", KIM, 9000)
        self.assertEqual(balances(self.store, "2026-12-01", "2026-12-31"), {})
        with self.assertRaises(ValueError):
            balances(self.store, self.E, self.S)

    def test_transfers_in_period_change_balance(self):
        self.put(1, "2026-11-12", KIM, 9000)
        self.store.data["transfers"] = [
            {"date": "2026-11-15", "from": LEE, "to": KIM, "amount": 3000},
            {"date": "2026-11-25", "from": PARK, "to": KIM, "amount": 3000},   # 기간 밖
        ]
        rows = balances(self.store, self.S, self.E)
        self.assertEqual((rows[LEE]["sent"], rows[LEE]["balance"]), (3000, 0))
        self.assertEqual((rows[KIM]["received"], rows[KIM]["balance"]), (3000, 3000))
        self.assertEqual(rows[PARK]["balance"], -3000)

    def test_bad_transfer_raises(self):
        self.store.data["transfers"] = [{"date": "2026-11-15", "from": LEE, "to": KIM, "amount": 0}]
        with self.assertRaises(ValueError):
            balances(self.store, self.S, self.E)

    # 4. 모든 사람의 잔액 합이 0인지 검사
    def test_balance_sum_is_zero(self):
        # test_basic F4Basic.test_balance_sum 과 같은 값
        self.put(1, "2026-11-12", KIM, 9000)
        self.put(2, "2026-11-13", LEE, 3000)
        self.assertEqual(balance_sum(balances(self.store, self.S, self.E)), 0)

    def test_balance_sum_zero_with_remainders_weights_transfers(self):
        self.put(1, "2026-11-12", KIM, 10001, weights={KIM: 2})
        self.put(2, "2026-11-13", PARK, 7, members=[LEE, PARK])
        self.store.data["transfers"] = [{"date": "2026-11-14", "from": LEE, "to": KIM, "amount": 1234}]
        self.assertEqual(balance_sum(balances(self.store, self.S, self.E)), 0)

    def test_balance_sum_detects_nonzero(self):
        rows = {KIM: {"balance": 10}, LEE: {"balance": -3}}
        self.assertEqual(balance_sum(rows), 7)
        self.assertEqual(balance_sum({}), 0)
        with self.assertRaises(ValueError):
            balance_sum([1, 2])


class SettleCommandTest(StoreCase):
    """명령 `python -m moim settle show` (moim/commands/settle.py)."""

    def run_cmd(self, argv):
        lines = []
        args = cli.build_parser().parse_args(argv)
        changed = cli.run(args, self.cfg, self.store, lines.append)
        return changed, "\n".join(lines)

    def test_show_prints_table_and_zero_sum(self):
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})
        changed, text = self.run_cmd(["settle", "show", "--month", "2026-11"])
        self.assertFalse(changed)   # 조회만 하므로 저장하지 않음
        self.assertIn("정산 기간: 2026-11-01 ~ 2026-11-30", text)
        self.assertIn("9,000", text)
        self.assertIn("-3,000", text)
        self.assertIn("잔액 합: 0 (정상)", text)

    def test_show_with_start_end_and_empty(self):
        changed, text = self.run_cmd(["settle", "show", "--start", "2026-12-01", "--end", "2026-12-31"])
        self.assertFalse(changed)
        self.assertIn("정산할 지출이 없습니다", text)

    def test_show_without_period_is_error(self):
        with self.assertRaises(ValueError):
            self.run_cmd(["settle", "show"])

    def test_show_output_fits_cp949_console(self):
        # 기본 Windows 콘솔(cp949)에서 출력이 깨지거나 멈추지 않아야 한다
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})
        _, text = self.run_cmd(["settle", "show", "--month", "2026-11"])
        text.encode("cp949")    # 바꿀 수 없는 글자가 있으면 UnicodeEncodeError

    def test_nonzero_sum_message_fits_cp949_console(self):
        # 잔액 합이 0이 아닐 때 나오는 문구도 같은 검사를 한다
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})
        with mock.patch("moim.features.settle.balance_sum", return_value=5):
            _, text = self.run_cmd(["settle", "show", "--month", "2026-11"])
        self.assertIn("잔액 합이 0이 아닙니다: 5원", text)
        text.encode("cp949")

    def test_transfers_command(self):
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})
        changed, text = self.run_cmd(["settle", "transfers", "--month", "2026-11"])
        self.assertFalse(changed)   # 조회만 하므로 저장하지 않음
        self.assertEqual(text, f"{LEE} -> {KIM} 3,000원\n{PARK} -> {KIM} 3,000원")
        text.encode("cp949")

    def test_transfers_command_nothing_to_send(self):
        changed, text = self.run_cmd(["settle", "transfers", "--start", "2026-12-01", "--end", "2026-12-31"])
        self.assertFalse(changed)
        self.assertIn("보낼 송금이 없습니다", text)

    def test_recurring_commands(self):
        changed, text = self.run_cmd(["settle", "recur-add", "31", KIM, "60,000", f"{KIM};{LEE}",
                                      "--start", "2026-11", "--memo", "정기 대관료"])
        self.assertTrue(changed)
        self.assertIn("반복 지출 1번을 등록했습니다: 매월 31일", text)
        changed, text = self.run_cmd(["settle", "recur-run", "--until", "2026-12-31"])
        self.assertTrue(changed)
        self.assertEqual(text.splitlines(), [f"1번 2026-11-30 {KIM} 60,000원 정기 대관료",
                                             f"2번 2026-12-31 {KIM} 60,000원 정기 대관료"])
        changed, text = self.run_cmd(["settle", "recur-run", "--until", "2026-12-31"])
        self.assertFalse(changed)    # 이미 만든 달은 다시 만들지 않아 저장할 것 없음
        self.assertIn("새로 만든 반복 지출이 없습니다", text)
        text.encode("cp949")

    def test_pay_command(self):
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})
        changed, text = self.run_cmd(["settle", "pay", "2026-11-20", LEE, KIM, "3,000"])
        self.assertTrue(changed)    # transfers 가 바뀌었으므로 저장
        self.assertEqual(text, f"송금을 기록했습니다: 2026-11-20 {LEE} -> {KIM} 3,000원")
        text.encode("cp949")
        changed, text = self.run_cmd(["settle", "transfers", "--month", "2026-11"])
        self.assertEqual(text, f"{PARK} -> {KIM} 3,000원")   # 남은 송금만

    def test_statement_command(self):
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "memo": "회의 후 저녁", "deleted": False})
        changed, text = self.run_cmd(["settle", "statement", LEE, "--month", "2026-11"])
        self.assertFalse(changed)   # 조회만 하므로 저장하지 않음
        lines = text.splitlines()
        self.assertEqual(lines[0], f"{LEE} 정산 내역서: 2026-11-01 ~ 2026-11-30")
        self.assertIn("2026-11-12  1     회의 후 저녁", text)
        self.assertTrue(lines[-2].startswith("합계") and lines[-2].endswith("3,000"))
        self.assertEqual(lines[-1], "낸 돈 0원 - 부담할 돈 3,000원 + 보낸 송금 0원 - 받은 송금 0원 = 잔액 -3,000원")
        text.encode("cp949")
        changed, text = self.run_cmd(["settle", "statement", LEE, "--month", "2026-12"])
        self.assertIn(f"{LEE}님이 부담한 지출이 없습니다", text)

    def test_compare_command(self):
        for eid, date, payer in ((1, "2026-10-12", KIM), (2, "2026-11-12", LEE)):
            self.store.data["expenses"].append({"id": eid, "date": date, "payer": payer, "amount": 9000,
                                                "members": list(NAMES), "deleted": False})
        changed, text = self.run_cmd(["settle", "compare", "--month", "2026-11"])   # --prev 없으면 전달
        self.assertFalse(changed)   # 조회만 하므로 저장하지 않음
        lines = text.splitlines()
        self.assertEqual(lines[0], "정산 비교: 이전 2026-10-01 ~ 2026-10-31 / 지금 2026-11-01 ~ 2026-11-30")
        self.assertEqual(lines[3].split(), [KIM, "6,000", "-3,000", "-9,000"])
        self.assertEqual(lines[4].split(), [LEE, "-3,000", "6,000", "+9,000"])
        self.assertEqual(lines[5].split(), [PARK, "-3,000", "-3,000", "+0"])
        text.encode("cp949")
        _, text = self.run_cmd(["settle", "compare", "--month", "2026-11", "--prev", "2026-09"])
        self.assertIn("이전 2026-09-01 ~ 2026-09-30", text)
        with self.assertRaises(ValueError):    # --start/--end 만 주면 이전 기간을 알 수 없음
            self.run_cmd(["settle", "compare", "--start", "2026-11-01", "--end", "2026-11-30"])
        _, text = self.run_cmd(["settle", "compare", "--month", "2027-03"])
        self.assertIn("두 기간 모두 정산할 지출이 없습니다", text)

    def test_exclude_command(self):
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})
        changed, text = self.run_cmd(["settle", "exclude", "1", PARK])
        self.assertTrue(changed)    # 지출이 바뀌었으므로 저장
        self.assertEqual(text, f"1번 지출에서 {PARK}님을 뺐습니다. 새 부담액: {KIM} 4,500원, {LEE} 4,500원")
        text.encode("cp949")
        with self.assertRaises(ValueError):
            self.run_cmd(["settle", "exclude", "1", PARK])     # 이미 빠진 사람

    def test_lock_command_saves_period(self):
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})
        changed, text = self.run_cmd(["settle", "lock", "--month", "2026-11"])
        self.assertTrue(changed)    # locks 가 바뀌었으므로 저장해야 함
        self.assertIn("정산을 확정했습니다: 2026-11-01 ~ 2026-11-30", text)
        self.assertEqual(self.store.data["locks"], [{"start": "2026-11-01", "end": "2026-11-30"}])
        text.encode("cp949")

    def test_lock_command_refuses_nonzero_sum(self):
        with mock.patch("moim.features.settle.balance_sum", return_value=5):
            with self.assertRaises(ValueError):
                self.run_cmd(["settle", "lock", "--start", "2026-11-01", "--end", "2026-11-30"])
        self.assertEqual(self.store.data["locks"], [])


class LockPeriodTest(StoreCase):
    """lock_period: 잔액 합이 0일 때만 확정 기간을 locks 에 더한다(규약 6장)."""

    def setUp(self):
        super().setUp()
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})

    def test_adds_period_and_returns_it(self):
        lock = lock_period(self.store, "2026-11-01", "2026-11-30")
        self.assertEqual(lock, {"start": "2026-11-01", "end": "2026-11-30"})
        self.assertEqual(self.store.data["locks"], [lock])

    def test_locked_period_includes_both_ends(self):
        lock_period(self.store, "2026-11-01", "2026-11-30")
        self.assertTrue(is_locked(self.store, "2026-11-01"))
        self.assertTrue(is_locked(self.store, "2026-11-30"))
        self.assertFalse(is_locked(self.store, "2026-10-31"))
        self.assertFalse(is_locked(self.store, "2026-12-01"))

    def test_date_inputs_are_saved_as_text(self):
        lock = lock_period(self.store, dt.date(2026, 11, 1), dt.datetime(2026, 11, 30, 23, 59))
        self.assertEqual(lock, {"start": "2026-11-01", "end": "2026-11-30"})

    def test_insert_is_refused_after_lock(self):
        # 확정한 기간에는 지출을 더할 수 없다(기능 1 ledger.insert 가 is_locked 로 거부)
        lock_period(self.store, "2026-11-01", "2026-11-30")
        with self.assertRaises(ValueError):
            insert(self.store, "2026-11-20", KIM, 3000, list(NAMES))
        self.assertEqual(len(self.store.data["expenses"]), 1)

    def test_refuses_when_balance_sum_is_not_zero(self):
        with mock.patch("moim.features.settle.balance_sum", return_value=5):
            with self.assertRaises(ValueError) as cm:
                lock_period(self.store, "2026-11-01", "2026-11-30")
        self.assertIn("잔액 합이 0이 아니어서", str(cm.exception))
        self.assertEqual(self.store.data["locks"], [])

    def test_refuses_start_after_end(self):
        with self.assertRaises(ValueError):
            lock_period(self.store, "2026-11-30", "2026-11-01")
        self.assertEqual(self.store.data["locks"], [])

    def test_refuses_period_already_locked(self):
        lock_period(self.store, "2026-11-01", "2026-11-30")
        with self.assertRaises(ValueError):
            lock_period(self.store, "2026-11-10", "2026-11-20")
        self.assertEqual(len(self.store.data["locks"]), 1)

    def test_overlapping_new_period_is_added(self):
        lock_period(self.store, "2026-11-01", "2026-11-15")
        lock_period(self.store, "2026-11-10", "2026-11-30")
        self.assertEqual(len(self.store.data["locks"]), 2)

    def test_empty_period_can_be_locked(self):
        lock = lock_period(self.store, "2026-12-01", "2026-12-31")
        self.assertEqual(lock, {"start": "2026-12-01", "end": "2026-12-31"})

    def test_bad_date_raises_without_change(self):
        with self.assertRaises(ValueError):
            lock_period(self.store, "2026-11-01", "2026-11-31")
        self.assertEqual(self.store.data["locks"], [])


class MinimalTransfersTest(StoreCase):
    """minimal_transfers: 가장 많이 보낼 사람 -> 가장 많이 받을 사람 순서의 송금 목록."""

    @staticmethod
    def rows(**balances):
        return {n: {"balance": b} for n, b in balances.items()}

    def test_skeleton_demo_example(self):
        # 스켈레톤 구조와 구현순서 8장 화면의 잔액과 송금 목록
        rows = {"김민수": {"balance": -11975}, "이서연": {"balance": -5563}, "박지훈": {"balance": -44236},
                "최유진": {"balance": -112526}, "정하늘": {"balance": 131552}, "한도윤": {"balance": 42748}}
        self.assertEqual(minimal_transfers(rows), [
            ("최유진", "정하늘", 112526), ("박지훈", "한도윤", 42748), ("김민수", "정하늘", 11975),
            ("이서연", "정하늘", 5563), ("박지훈", "정하늘", 1488)])

    def test_even_split_from_balances(self):
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})
        rows = balances(self.store, "2026-11-01", "2026-11-30")
        self.assertEqual(minimal_transfers(rows), [(LEE, KIM, 3000), (PARK, KIM, 3000)])  # 같으면 먼저 나온 사람

    def test_transfers_settle_everyone(self):
        # 목록대로 보내면(transfers 에 기록) 모두 잔액 0, 송금 횟수는 사람 수 - 1 이하
        spent = [(KIM, 10001, None), (LEE, 7000, {KIM: 2}), (KIM, 2500, None)]
        for i, (payer, amount, weights) in enumerate(spent, 1):
            self.store.data["expenses"].append({"id": i, "date": f"2026-11-1{i}", "payer": payer, "amount": amount,
                                                "members": list(NAMES), "weights": weights, "deleted": False})
        moves = minimal_transfers(balances(self.store, "2026-11-01", "2026-11-30"))
        self.assertLessEqual(len(moves), len(NAMES) - 1)
        for frm, to, amount in moves:
            self.store.data["transfers"].append({"date": "2026-11-30", "from": frm, "to": to, "amount": amount})
        after = balances(self.store, "2026-11-01", "2026-11-30")
        self.assertEqual({n: r["balance"] for n, r in after.items()}, {n: 0 for n in after})
        self.assertEqual(minimal_transfers(after), [])

    def test_all_zero_or_empty(self):
        self.assertEqual(minimal_transfers({}), [])
        self.assertEqual(minimal_transfers(self.rows(A=0, B=0)), [])

    def test_one_debtor_many_creditors(self):
        self.assertEqual(minimal_transfers(self.rows(A=-10, B=3, C=7)), [("A", "C", 7), ("A", "B", 3)])

    def test_does_not_change_rows(self):
        rows = self.rows(A=-5, B=5)
        before = copy.deepcopy(rows)
        minimal_transfers(rows)
        self.assertEqual(rows, before)

    def test_nonzero_sum_raises(self):
        with self.assertRaises(ValueError):
            minimal_transfers(self.rows(A=-5, B=4))

    def test_bad_rows_raise(self):
        for bad in (None, [], {"A": 5}, {"A": {}}, {"A": {"balance": 1.5}}, {"A": {"balance": True}}):
            with self.subTest(rows=bad), self.assertRaises(ValueError):
                minimal_transfers(bad)


class RecurringTest(StoreCase):
    """반복 지출: 매월 같은 날 생성, 그달에 없는 날은 말일, 이미 만든 달은 다시 만들지 않음."""

    def add(self, day=31, start="2026-11", **kw):
        args = {"payer": KIM, "amount": 60000, "members": list(NAMES), "memo": "정기 대관료"}
        args.update(kw)
        return add_recurring(self.store, day, args["payer"], args["amount"], args["members"], args["memo"], start)

    def test_add_saves_setting_only(self):
        r = self.add(amount="60,000", start="2026-1")
        self.assertEqual(r, {"id": 1, "day": 31, "payer": KIM, "amount": 60000, "members": list(NAMES),
                             "memo": "정기 대관료", "weights": None, "start_month": "2026-01", "last_month": None})
        self.assertEqual(self.store.data["recurring"], [r])
        self.assertEqual(self.store.data["expenses"], [])          # 등록만 하고 지출은 만들지 않음
        self.assertEqual(self.add(day=5)["id"], 2)                 # 기존 최댓값 + 1

    def test_add_bad_input_changes_nothing(self):
        bad = [dict(day=0), dict(day=32), dict(day=True), dict(amount=0), dict(amount="abc"),
               dict(members=[]), dict(members=[KIM, KIM]), dict(payer="없는사람"), dict(members=[KIM, "없는사람"]),
               dict(start="2026-13"), dict(memo=None)]
        for kw in bad:
            with self.subTest(**{k: repr(v) for k, v in kw.items()}), self.assertRaises(ValueError):
                self.add(**kw)
        self.assertEqual(self.store.data["recurring"], [])

    def test_last_day_of_month(self):
        self.add(day=31, start="2027-01")
        made = run_recurring(self.store, "2027-04-30")
        self.assertEqual([e["date"] for e in made], ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30"])

    def test_leap_year_february(self):
        self.add(day=30, start="2028-02", members=[KIM])
        self.assertEqual([e["date"] for e in run_recurring(self.store, "2028-02-29")], ["2028-02-29"])

    def test_expense_fields_and_history(self):
        r = self.add(day=15)
        (e,) = run_recurring(self.store, "2026-11-30")
        self.assertEqual((e["date"], e["payer"], e["amount"], e["members"], e["memo"], e["recurring_id"]),
                         ("2026-11-15", KIM, 60000, list(NAMES), "정기 대관료", r["id"]))
        self.assertEqual(self.store.data["history"][-1]["action"], "recurring")
        self.assertEqual(self.store.data["recurring"][0]["last_month"], "2026-11")
        self.assertEqual(balances(self.store, "2026-11-01", "2026-11-30")[KIM]["paid"], 60000)

    def test_never_makes_same_month_twice(self):
        self.add(day=10)
        self.assertEqual(len(run_recurring(self.store, "2026-12-31")), 2)
        self.assertEqual(run_recurring(self.store, "2026-12-31"), [])
        self.assertEqual([e["date"] for e in run_recurring(self.store, "2027-01-31")], ["2027-01-10"])
        self.assertEqual(len(self.store.data["expenses"]), 3)

    def test_day_after_until_waits(self):
        self.add(day=25)
        self.assertEqual(run_recurring(self.store, "2026-11-24"), [])     # 아직 25일이 안 됨
        self.assertEqual([e["date"] for e in run_recurring(self.store, "2026-11-25")], ["2026-11-25"])

    def test_start_month_after_until_makes_nothing(self):
        self.add(start="2027-03")
        self.assertEqual(run_recurring(self.store, "2026-12-31"), [])
        self.assertIsNone(self.store.data["recurring"][0]["last_month"])

    def test_made_in_date_order(self):
        self.add(day=20)
        self.add(day=5, payer=LEE)
        made = run_recurring(self.store, "2026-12-31")
        self.assertEqual([(e["date"], e["recurring_id"]) for e in made],
                         [("2026-11-05", 2), ("2026-11-20", 1), ("2026-12-05", 2), ("2026-12-20", 1)])

    def test_locked_month_rolls_back_everything(self):
        self.add(day=10, start="2026-10")
        self.store.data["locks"] = [{"start": "2026-11-01", "end": "2026-11-30"}]
        before = copy.deepcopy(self.store.data)
        with self.assertRaises(ValueError) as cm:
            run_recurring(self.store, "2026-12-31")
        self.assertIn("2026-11-10", str(cm.exception))
        self.assertEqual(self.store.data, before)                 # 10월에 만든 것까지 되돌림


class RecordTransferTest(StoreCase):
    """record_transfer: 이미 보낸 송금 기록(부분 정산)."""

    def setUp(self):
        super().setUp()
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})

    def test_records_and_returns_copy(self):
        t = record_transfer(self.store, "2026-11-20", LEE, KIM, "3,000")
        self.assertEqual(t, {"date": "2026-11-20", "from": LEE, "to": KIM, "amount": 3000})
        self.assertEqual(self.store.data["transfers"], [t])
        t["amount"] = 1
        self.assertEqual(self.store.data["transfers"][0]["amount"], 3000)

    def test_reflected_in_balances_and_transfers(self):
        record_transfer(self.store, "2026-11-20", LEE, KIM, 3000)
        rows = balances(self.store, "2026-11-01", "2026-11-30")
        self.assertEqual((rows[LEE]["sent"], rows[LEE]["balance"]), (3000, 0))
        self.assertEqual((rows[KIM]["received"], rows[KIM]["balance"]), (3000, 3000))
        self.assertEqual(balance_sum(rows), 0)
        self.assertEqual(minimal_transfers(rows), [(PARK, KIM, 3000)])

    def test_partial_amount_and_date_objects(self):
        t = record_transfer(self.store, dt.datetime(2026, 11, 20, 9, 30), PARK, KIM, 1000.4)   # 사사오입은 to_won
        self.assertEqual((t["date"], t["amount"]), ("2026-11-20", 1000))
        self.assertEqual(minimal_transfers(balances(self.store, "2026-11-01", "2026-11-30")),
                         [(LEE, KIM, 3000), (PARK, KIM, 2000)])

    def test_left_member_can_still_pay(self):
        self.store.member(PARK)["left"] = "2026-11-15"
        t = record_transfer(self.store, "2026-11-30", PARK, KIM, 3000)
        self.assertEqual(t["from"], PARK)

    def test_bad_input_changes_nothing(self):
        cases = [("2026-11-31", LEE, KIM, 3000), ("", LEE, KIM, 3000), ("2026-11-20", "없는사람", KIM, 3000),
                 ("2026-11-20", LEE, None, 3000), ("2026-11-20", KIM, KIM, 3000), ("2026-11-20", LEE, KIM, 0),
                 ("2026-11-20", LEE, KIM, -5), ("2026-11-20", LEE, KIM, "abc"), ("2026-11-20", LEE, KIM, True)]
        for args in cases:
            with self.subTest(args=args), self.assertRaises(ValueError):
                record_transfer(self.store, *args)
        self.assertEqual(self.store.data["transfers"], [])

    def test_locked_date_refused(self):
        lock_period(self.store, "2026-11-01", "2026-11-30")
        with self.assertRaises(ValueError):
            record_transfer(self.store, "2026-11-30", LEE, KIM, 3000)
        self.assertEqual(self.store.data["transfers"], [])
        self.assertEqual(record_transfer(self.store, "2026-12-01", LEE, KIM, 3000)["date"], "2026-12-01")


class StatementTest(StoreCase):
    """statement: 정산 내역서 [(날짜, 번호, 메모, 지출 금액, 내 부담액)]."""

    def put(self, eid, date, amount, members, payer=KIM, memo="", **kw):
        self.store.data["expenses"].append(dict({"id": eid, "date": date, "payer": payer, "amount": amount,
                                                 "members": members, "memo": memo, "deleted": False}, **kw))

    def setUp(self):
        super().setUp()
        self.put(1, "2026-11-12", 9000, list(NAMES), memo="회의 후 저녁")
        self.put(2, "2026-11-20", 10001, list(NAMES), memo="대관", weights={KIM: 2})   # 2:1:1 가중치 분담
        self.put(3, "2026-11-25", 5000, [KIM, PARK], payer=LEE, memo="택시")           # 이서연은 낸 사람만
        self.put(4, "2026-11-30", 100, list(NAMES), payer=LEE)                         # 나머지 1원, 메모 없음
        self.put(5, "2026-11-18", 7000, list(NAMES), deleted=True)                     # 삭제
        self.put(6, "2026-12-01", 3000, list(NAMES))                                   # 기간 밖

    def test_rows_in_date_order(self):
        self.assertEqual(statement(self.store, "2026-11-01", "2026-11-30", LEE), [
            ("2026-11-12", 1, "회의 후 저녁", 9000, 3000),
            ("2026-11-20", 2, "대관", 10001, 2500),
            ("2026-11-30", 4, "", 100, 34)])            # 낸 사람이 참여자이면 나머지 1원을 먼저 받음

    def test_weighted_share(self):
        # 가중치 분담(확장 필수): 비율 2:1:1, 나머지 1원은 낸 사람(김민수) 먼저
        rows = statement(self.store, "2026-11-20", "2026-11-20", KIM)
        self.assertEqual(rows, [("2026-11-20", 2, "대관", 10001, 5001)])
        self.assertEqual([statement(self.store, "2026-11-20", "2026-11-20", n)[0][4] for n in NAMES],
                         [5001, 2500, 2500])

    def test_sum_matches_owed(self):
        rows = balances(self.store, "2026-11-01", "2026-11-30")
        for name in NAMES:
            with self.subTest(name=name):
                self.assertEqual(sum(r[4] for r in statement(self.store, "2026-11-01", "2026-11-30", name)),
                                 rows[name]["owed"])

    def test_no_period_limit_and_empty(self):
        self.assertEqual([r[1] for r in statement(self.store, None, None, PARK)], [1, 2, 3, 4, 6])
        self.assertEqual(statement(self.store, "2026-10-01", "2026-10-31", KIM), [])

    def test_bad_input_raises_and_store_unchanged(self):
        before = copy.deepcopy(self.store.data)
        for person, start, end in (("없는사람", "2026-11-01", "2026-11-30"), (None, "2026-11-01", "2026-11-30"),
                                   (KIM, "2026-11-30", "2026-11-01"), (KIM, "2026-11-31", "2026-11-30")):
            with self.subTest(person=person, start=start), self.assertRaises(ValueError):
                statement(self.store, start, end, person)
        statement(self.store, "2026-11-01", "2026-11-30", KIM)
        self.assertEqual(self.store.data, before)


class CompareTest(StoreCase):
    """compare: 이전 정산과 비교 {이름: (이전 잔액, 지금 잔액, 차이)}."""

    @staticmethod
    def rows(**balances):
        return {n: {"balance": b} for n, b in balances.items()}

    def test_difference_and_order(self):
        result = compare(self.rows(A=-3000, B=6000, C=-3000), self.rows(C=500, A=0, D=-500))
        self.assertEqual(result, {"A": (-3000, 0, 3000), "B": (6000, 0, -6000), "C": (-3000, 500, 3500),
                                  "D": (0, -500, -500)})
        self.assertEqual(list(result), ["A", "B", "C", "D"])   # 이전 순서, 그다음 새로 나온 사람

    def test_before_and_after_partial_settlement(self):
        # 같은 기간을 송금 기록(부분 정산) 전후로 비교하면 보낸 만큼 잔액이 0 쪽으로 움직인다
        self.store.data["expenses"].append({"id": 1, "date": "2026-11-12", "payer": KIM, "amount": 9000,
                                            "members": list(NAMES), "deleted": False})
        before = balances(self.store, "2026-11-01", "2026-11-30")
        record_transfer(self.store, "2026-11-20", LEE, KIM, 3000)
        after = balances(self.store, "2026-11-01", "2026-11-30")
        self.assertEqual(compare(before, after), {KIM: (6000, 3000, -3000), LEE: (-3000, 0, 3000),
                                                  PARK: (-3000, -3000, 0)})

    def test_differences_sum_to_zero_between_settlements(self):
        for eid, date, amount in ((1, "2026-10-05", 9000), (2, "2026-11-05", 10001)):
            self.store.data["expenses"].append({"id": eid, "date": date, "payer": LEE, "amount": amount,
                                                "members": list(NAMES), "weights": {KIM: 2}, "deleted": False})
        result = compare(balances(self.store, "2026-10-01", "2026-10-31"),
                         balances(self.store, "2026-11-01", "2026-11-30"))
        self.assertEqual(sum(d for _, _, d in result.values()), 0)   # 두 정산 모두 잔액 합 0

    def test_empty_and_inputs_unchanged(self):
        self.assertEqual(compare({}, {}), {})
        old, new = self.rows(A=1, B=-1), self.rows(A=2, B=-2)
        snapshot = copy.deepcopy((old, new))
        compare(old, new)
        self.assertEqual((old, new), snapshot)

    def test_bad_rows_raise(self):
        for bad in (None, [], {"A": 5}, {"A": {}}, {"A": {"balance": 1.5}}, {"A": {"balance": True}}):
            with self.subTest(rows=bad):
                with self.assertRaises(ValueError):
                    compare(bad, {})
                with self.assertRaises(ValueError):
                    compare({}, bad)


class ExcludeMemberTest(StoreCase):
    """exclude_member: 특정 지출에서 특정 사람을 빼고 그 몫을 남은 사람이 나눔(수정 이력에 남김)."""

    def put(self, eid, amount=9000, members=None, payer=KIM, date="2026-11-12", **kw):
        self.store.data["expenses"].append(dict({"id": eid, "date": date, "payer": payer, "amount": amount,
                                                 "members": list(members or NAMES), "memo": "",
                                                 "deleted": False}, **kw))
        return self.store.data["expenses"][-1]

    def test_share_moves_to_remaining_members(self):
        self.put(1)
        result = exclude_member(self.store, 1, PARK)
        self.assertEqual(result["members"], [KIM, LEE])
        self.assertEqual(expense_shares(result), {KIM: 4500, LEE: 4500})
        rows = balances(self.store, "2026-11-01", "2026-11-30")
        self.assertNotIn(PARK, rows)                          # 남은 지출이 없으면 정산에도 안 나옴
        self.assertEqual((rows[KIM]["balance"], rows[LEE]["balance"]), (4500, -4500))
        self.assertEqual(balance_sum(rows), 0)

    def test_history_and_copy(self):
        e = self.put(1)
        result = exclude_member(self.store, 1, LEE)
        h = self.store.data["history"][-1]
        self.assertEqual((h["action"], h["id"]), ("edit", 1))
        self.assertEqual(h["before"]["members"], list(NAMES))
        self.assertEqual(h["after"]["members"], [KIM, PARK])
        result["members"].append("바꿈")
        self.assertEqual(e["members"], [KIM, PARK])           # 돌려준 값은 복사본

    def test_weights_and_remainder(self):
        self.put(1, amount=10001, payer=LEE, weights={KIM: 2, PARK: 3})
        e = exclude_member(self.store, 1, PARK)
        self.assertEqual(e["weights"], {KIM: 2})
        self.assertEqual(expense_shares(e), {KIM: 6667, LEE: 3334})   # 2:1, 나머지 1원은 낸 사람(이서연) 먼저
        e = exclude_member(self.store, 1, KIM)
        self.assertIsNone(e["weights"])                       # 남은 비율이 없으면 None

    def test_payer_can_be_excluded(self):
        self.put(1)
        e = exclude_member(self.store, 1, KIM)
        self.assertEqual(expense_shares(e), {LEE: 4500, PARK: 4500})
        rows = balances(self.store, "2026-11-01", "2026-11-30")
        self.assertEqual((rows[KIM]["paid"], rows[KIM]["owed"], rows[KIM]["balance"]), (9000, 0, 9000))

    def test_statement_drops_excluded_person(self):
        self.put(1, memo="회의 후 저녁")
        exclude_member(self.store, 1, PARK)
        self.assertEqual(statement(self.store, "2026-11-01", "2026-11-30", PARK), [])
        self.assertEqual(statement(self.store, "2026-11-01", "2026-11-30", LEE)[0][4], 4500)

    def test_bad_cases_change_nothing(self):
        self.put(1)
        self.put(2, members=[KIM])
        self.put(3, deleted=True)
        self.put(4, date="2026-10-15")
        self.store.data["locks"] = [{"start": "2026-10-01", "end": "2026-10-31"}]
        before = copy.deepcopy(self.store.data)
        for eid, name in ((9, PARK), (True, PARK), (1, "없는사람"), (1, None), (2, KIM), (3, PARK), (4, PARK)):
            with self.subTest(eid=eid, name=name), self.assertRaises(ValueError):
                exclude_member(self.store, eid, name)
        self.assertEqual(self.store.data, before)

if __name__ == "__main__":
    unittest.main()
