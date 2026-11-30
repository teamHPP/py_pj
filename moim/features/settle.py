"""기능 4. 정산.

이 기능을 구현하려면 아래 공통 함수를 이 기능 담당자가 채운다(공통 모듈 병합 요청으로).
  - common/money.py split 의 비율 분배 부분(공용: 기능 5의 회비 차감)
  - common/queries.py expense_shares, member_shares — 지출별·사람별 부담액(공용: 기능 5)
  - common/queries.py is_locked — 확정 기간인가(공용: 기능 1·6)

이 기능에 필요한 자료 항목은 common/store.py 의 EMPTY 에 이 기능 담당자가 추가한다.
  - 사람별 비율(weights)
  - 송금 기록(transfers 목록)
  - 확정 기간(locks 목록)
  - 반복 지출(recurring 목록)

아래 함수의 이름과 인자는 바꾸지 않는다(인수 테스트와 채점이 이 이름으로 실행된다).
필요하면 함수를 더 만들어도 된다. 다른 기능 파일은 불러 쓰지 않는다.
"""

import copy
from datetime import date as dt_date
from ..common import dates, ledger, money
from ..common.queries import expense_shares, expenses_in, is_locked, member_shares, person_paid


def _transfers_in(store, start, end):
    """기간 안의 송금 기록을 (보낸 사람, 받은 사람, 금액)으로 돌려준다. 기간은 양끝 포함, None 이면 제한 없음."""
    items = store.data.get("transfers", [])
    if not isinstance(items, list):
        raise ValueError("송금 기록(transfers)은 목록이어야 합니다")
    first = None if start is None else dates.parse(start)
    last = None if end is None else dates.parse(end)
    picked = []
    for t in items:
        if not isinstance(t, dict) or any(k not in t for k in ("date", "from", "to", "amount")):
            raise ValueError(f"송금 기록 형식이 잘못되었습니다(date·from·to·amount 필요): {t!r}")
        amount = t["amount"]
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 1:
            raise ValueError(f"송금 금액이 잘못되었습니다(1원 이상의 정수): {amount!r}")
        day = dates.parse(t["date"])
        if dates.in_period(day, day if first is None else first, day if last is None else last):
            picked.append((t["from"], t["to"], amount))
    return picked


def balances(store, start, end):
    """사람마다 낸 돈, 부담할 돈, 이미 보낸·받은 송금, 잔액.
    잔액 = 낸 돈 - 부담할 돈 + 보낸 송금 - 받은 송금. 양수면 받을 돈, 음수면 보낼 돈.

    돌려주는 값: {이름: {"paid", "owed", "sent", "received", "balance"}} (모두 원 단위 int).
    낸 돈은 person_paid, 부담할 돈은 member_shares(나머지 1원은 split 규약)로 계산하고, 둘 다 expenses_in 의
    기간(양끝 포함)·삭제 제외를 따른다. 정산에 나온 사람만 넣는다(순서: 부담할 돈 → 낸 돈 → 송금에 처음 나온 순서).
    """
    paid = person_paid(store, start, end)
    owed = member_shares(store, start, end)
    moves = _transfers_in(store, start, end)
    names = list(dict.fromkeys([*owed, *paid, *(n for f, t, _ in moves for n in (f, t))]))
    rows = {n: {"paid": paid.get(n, 0), "owed": owed.get(n, 0), "sent": 0, "received": 0} for n in names}
    for frm, to, amount in moves:
        rows[frm]["sent"] += amount
        rows[to]["received"] += amount
    for r in rows.values():
        r["balance"] = r["paid"] - r["owed"] + r["sent"] - r["received"]
    return rows


def balance_sum(rows):
    """모든 사람 잔액의 합. 규칙대로라면 항상 0이다."""
    if not isinstance(rows, dict):
        raise ValueError(f"정산 결과는 {{이름: 행}} 형식이어야 합니다: {rows!r}")
    return sum(r["balance"] for r in rows.values())


def minimal_transfers(rows):
    """송금 횟수를 줄인 '누가 누구에게 얼마' 목록. 가장 많이 보낼 사람이 가장 많이 받을 사람에게 보내는 방식.

    rows: balances 의 결과 {이름: {"balance": 원, ...}}. 돌려주는 값: [(보낼 사람, 받을 사람, 금액)] 보내는 순서대로.
    매번 남은 보낼 돈이 가장 큰 사람이 남은 받을 돈이 가장 큰 사람에게 둘 중 작은 금액을 보낸다.
    금액이 같으면 rows 에 먼저 나온 사람이 먼저다. 잔액이 모두 0이면 []. rows 는 바꾸지 않는다.
    잔액 합이 0이 아니면 송금으로 다 맞출 수 없으므로 ValueError.
    """
    if not isinstance(rows, dict):
        raise ValueError(f"정산 결과는 {{이름: 행}} 형식이어야 합니다: {rows!r}")
    owe, get = {}, {}
    for name, r in rows.items():
        b = r.get("balance") if isinstance(r, dict) else None
        if isinstance(b, bool) or not isinstance(b, int):
            raise ValueError(f"{name}의 잔액이 원 단위 정수가 아닙니다: {b!r}")
        if b < 0:
            owe[name] = -b
        elif b > 0:
            get[name] = b
    if sum(owe.values()) != sum(get.values()):
        raise ValueError(f"잔액 합이 0이 아니어서 송금 목록을 만들 수 없습니다: "
                         f"{sum(get.values()) - sum(owe.values()):,}원")
    result = []
    while owe:
        frm = max(owe, key=owe.get)     # 같으면 먼저 나온 사람
        to = max(get, key=get.get)
        amount = min(owe[frm], get[to])
        result.append((frm, to, amount))
        owe[frm] -= amount
        get[to] -= amount
        if owe[frm] == 0:
            del owe[frm]
        if get[to] == 0:
            del get[to]
    return result


def record_transfer(store, date, frm, to, amount):
    """이미 보낸 송금을 기록한다(부분 정산).

    store.data["transfers"] 끝에 {"date": YYYY-MM-DD, "from", "to", "amount": 원}을 더하고 그 복사본을 돌려준다.
    기록한 송금은 balances 의 보낸·받은 송금에 반영되어 잔액이 줄고, minimal_transfers 목록도 그만큼 줄어든다.
    보내는 사람과 받는 사람은 명부에 있는 서로 다른 사람이어야 한다(탈퇴한 사람도 남은 돈은 주고받을 수 있으므로
    그날 회원인지는 보지 않는다). 금액은 1원 이상. 확정된 기간의 날짜는 정산 결과가 바뀌므로 거부한다(규약 6).
    잘못된 입력은 ValueError 이고 자료를 바꾸지 않는다. 디스크 저장은 명령 쪽이 한다.
    """
    day = dates.fmt(date)
    for name in (frm, to):
        if not isinstance(name, str) or store.member(name) is None:
            raise ValueError(f"명부에 없는 사람입니다: {name}")
    if frm == to:
        raise ValueError(f"보내는 사람과 받는 사람이 같습니다: {frm}")
    try:
        amt = money.to_won(amount)
    except (ValueError, ArithmeticError):
        raise ValueError(f"금액 형식이 잘못되었습니다: {amount}") from None
    if amt < 1:
        raise ValueError(f"송금 금액은 1원 이상이어야 합니다: {amt}")
    if is_locked(store, day):
        raise ValueError(f"확정된 기간의 날짜라 송금을 기록할 수 없습니다: {day}")
    items = store.data.get("transfers", [])
    if not isinstance(items, list):
        raise ValueError("송금 기록(transfers)은 목록이어야 합니다")
    item = {"date": day, "from": frm, "to": to, "amount": amt}
    store.data["transfers"] = items
    items.append(item)
    return dict(item)


def lock_period(store, start, end):
    """정산을 확정한다. 이 기간의 지출은 더 이상 추가·수정·삭제할 수 없다.

    기간(시작일·끝일 포함)의 잔액 합이 0일 때만 store.data["locks"] 끝에 {"start", "end"}(YYYY-MM-DD)를
    더하고, 더한 기간을 돌려준다. 시작일이 끝일보다 늦거나, 이미 확정된 한 기간 안에 모두 들어가거나,
    잔액 합이 0이 아니면 ValueError 를 내고 자료를 바꾸지 않는다. 디스크 저장은 명령 쪽이 한다.
    """
    first, last = dates.parse(start), dates.parse(end)
    if first > last:
        raise ValueError(f"시작일이 끝일보다 늦습니다: {dates.fmt(first)} ~ {dates.fmt(last)}")
    locks = store.data.get("locks", [])
    if not isinstance(locks, list):
        raise ValueError("확정 기간(locks)은 목록이어야 합니다")
    for lock in locks:
        if not isinstance(lock, dict) or "start" not in lock or "end" not in lock:
            raise ValueError(f"확정 기간 형식이 잘못되었습니다(start·end 필요): {lock!r}")
        if dates.parse(lock["start"]) <= first and last <= dates.parse(lock["end"]):
            raise ValueError(f"이미 확정된 기간입니다: {lock['start']} ~ {lock['end']}")
    total = balance_sum(balances(store, first, last))
    if total != 0:
        raise ValueError(f"잔액 합이 0이 아니어서 확정할 수 없습니다: {total:,}원")
    new = {"start": dates.fmt(first), "end": dates.fmt(last)}
    store.data["locks"] = locks
    locks.append(new)
    return dict(new)


def statement(store, start, end, person):
    """정산 내역서: 그 사람이 어떤 지출에 얼마를 부담했는지. [(날짜, 번호, 메모, 지출 금액, 내 부담액)]

    지출은 expenses_in(기간 양끝 포함, 삭제 제외, (날짜, 번호) 순)으로 고르고, 그 사람이 참여자인 지출만 넣는다.
    내 부담액은 expense_shares(=money.split, 비율·나머지 1원 규약 그대로)의 그 사람 몫이라, 부담액을 모두 더하면
    balances 의 부담할 돈(owed)과 같다. 메모가 없으면 "". 기간은 None 이면 그쪽 제한 없음. 자료는 바꾸지 않는다.
    명부에 없는 사람이거나 시작일이 끝일보다 늦으면 ValueError.
    """
    if not isinstance(person, str) or store.member(person) is None:
        raise ValueError(f"명부에 없는 사람입니다: {person}")
    if start is not None and end is not None and dates.parse(start) > dates.parse(end):
        raise ValueError(f"시작일이 끝일보다 늦습니다: {dates.fmt(start)} ~ {dates.fmt(end)}")
    rows = []
    for e in expenses_in(store, start, end):
        if person in e["members"]:
            rows.append((e["date"], e["id"], e.get("memo") or "", e["amount"], expense_shares(e)[person]))
    return rows


def exclude_member(store, eid, name):
    """특정 지출에서 특정 사람을 뺀다(그 사람 몫을 남은 사람이 나눈다).

    지출의 members 에서 그 사람을 빼고, 비율(weights)이 있으면 그 사람의 비율도 지운다(남은 비율이 없으면 None).
    금액은 그대로라 부담액은 expense_shares(=money.split, 비율·나머지 1원 규약)로 남은 사람끼리 다시 나뉜다.
    낸 사람은 참여자가 아니어도 되므로 낸 사람도 뺄 수 있다. 바꾸기 전·뒤를 Store.record("edit", …)로 이력에 남긴다(A3).
    없는 번호, 삭제된 지출, 확정된 기간의 지출(규약 6), 참여자가 아닌 사람, 마지막 남은 참여자는 ValueError 이고
    자료를 바꾸지 않는다. 돌려주는 값: 바꾼 지출의 복사본. 디스크 저장은 명령 쪽이 한다.
    """
    if isinstance(eid, bool):
        raise ValueError(f"지출 번호가 잘못되었습니다: {eid!r}")
    e = store.get_expense(eid)
    if e.get("deleted", False):
        raise ValueError(f"삭제된 지출입니다: {e['id']}번")
    if is_locked(store, e["date"]):
        raise ValueError(f"확정된 기간의 지출이라 바꿀 수 없습니다: {e['id']}번 {e['date']}")
    if not isinstance(name, str) or name not in e["members"]:
        raise ValueError(f"{e['id']}번 지출의 참여자가 아닙니다: {name}")
    members = [m for m in e["members"] if m != name]
    if not members:
        raise ValueError(f"{e['id']}번 지출의 마지막 참여자는 뺄 수 없습니다(지출을 삭제하십시오): {name}")
    weights = e.get("weights")
    if weights:
        weights = {m: w for m, w in weights.items() if m != name} or None
    before = copy.deepcopy(e)
    e["members"], e["weights"] = members, copy.deepcopy(weights)
    store.record("edit", e["id"], before, copy.deepcopy(e))
    return copy.deepcopy(e)


def compare(old_rows, new_rows):
    """이전 정산과 비교: {이름: (이전 잔액, 지금 잔액, 차이)}

    old_rows·new_rows: balances 의 결과 {이름: {"balance": 원, ...}}. 차이 = 지금 잔액 - 이전 잔액.
    한쪽에만 있는 사람은 다른 쪽 잔액을 0으로 본다. 순서는 이전 정산에 나온 순서, 그다음 지금 정산에만 나온 순서.
    입력은 바꾸지 않고 새 dict 를 돌려준다. 정산 결과 형식이 아니거나 잔액이 원 단위 int 가 아니면 ValueError.
    """
    old, new = _balance_of(old_rows, "이전"), _balance_of(new_rows, "지금")
    result = {}
    for name in [*old, *(n for n in new if n not in old)]:
        before, after = old.get(name, 0), new.get(name, 0)
        result[name] = (before, after, after - before)
    return result


def _balance_of(rows, label):
    """정산 결과에서 {이름: 잔액}만 뽑는다(compare 전용). 형식이 틀리면 ValueError."""
    if not isinstance(rows, dict):
        raise ValueError(f"{label} 정산 결과는 {{이름: 행}} 형식이어야 합니다: {rows!r}")
    out = {}
    for name, r in rows.items():
        b = r.get("balance") if isinstance(r, dict) else None
        if isinstance(b, bool) or not isinstance(b, int):
            raise ValueError(f"{label} 정산에서 {name}의 잔액이 원 단위 정수가 아닙니다: {b!r}")
        out[name] = b
    return out


def add_recurring(store, day, payer, amount, members, memo, start_month):
    """반복 지출을 등록한다. 지출은 만들지 않고 store.data["recurring"] 끝에 설정만 더한다.

    day: 매월 1~31일(그달에 없는 날은 run_recurring 이 말일로 만든다), start_month: 첫 달 "YYYY-MM".
    낸 사람·참여자는 명부에 있어야 하고(그날 회원인지는 지출을 만들 때 ledger.insert 가 본다), 금액은 1원 이상.
    id 는 기존 반복 id 의 최댓값 + 1, last_month 는 None 으로 시작한다. 돌려주는 값: 더한 설정의 복사본.
    잘못된 입력은 ValueError 이고 자료를 바꾸지 않는다.
    """
    if isinstance(day, bool) or not isinstance(day, int) or not 1 <= day <= 31:
        raise ValueError(f"반복 날짜는 1~31 사이의 정수여야 합니다: {day!r}")
    try:
        amt = money.to_won(amount)
    except (ValueError, ArithmeticError):
        raise ValueError(f"금액 형식이 잘못되었습니다: {amount}") from None
    if amt < 1:
        raise ValueError(f"지출 금액은 1원 이상이어야 합니다: {amt}")
    if not isinstance(members, (list, tuple)) or not members:
        raise ValueError("참여자가 비어 있습니다")
    if len(set(members)) != len(members):
        raise ValueError("참여자가 중복되었습니다")
    for name in [payer, *members]:
        if not isinstance(name, str) or store.member(name) is None:
            raise ValueError(f"명부에 없는 사람입니다: {name}")
    if not isinstance(memo, str):
        raise ValueError("메모는 문자열이어야 합니다")
    year, month = dates.parse_month(start_month)
    items = store.data.get("recurring", [])
    if not isinstance(items, list):
        raise ValueError("반복 지출(recurring)은 목록이어야 합니다")
    item = {"id": max((r["id"] for r in items), default=0) + 1, "day": day, "payer": payer, "amount": amt,
            "members": list(members), "memo": memo, "weights": None,
            "start_month": f"{year:04d}-{month:02d}", "last_month": None}
    store.data["recurring"] = items
    items.append(item)
    return copy.deepcopy(item)


def run_recurring(store, until):
    """until 날짜까지 아직 만들지 않은 반복 지출을 만든다. 달 말일보다 큰 날은 말일로. 돌려주는 값: 만든 지출 목록.

    반복마다 start_month(이미 만든 적이 있으면 last_month 다음 달)부터 until 의 달까지, 그달의 지출 날짜가
    until 이하인 달만 만든다. 지출은 ledger.insert(recurring_id=반복 id, action="recurring")로 넣고
    (명부·그날 회원·확정 기간 검사는 insert 가 한다), 만든 달을 last_month 에 적어 다시 만들지 않는다.
    날짜순(같으면 반복 id 순)으로 만든다. 한 건이라도 실패하면 만들던 것을 모두 되돌리고 ValueError 를 낸다.
    """
    last = dates.parse(until)
    items = store.data.get("recurring", [])
    if not isinstance(items, list):
        raise ValueError("반복 지출(recurring)은 목록이어야 합니다")
    plan = []
    for r in items:
        first = dates.parse_month(r["start_month"])
        if r.get("last_month"):
            first = dates.next_month(*dates.parse_month(r["last_month"]))
        if first > (last.year, last.month):
            continue                     # months_between 의 오류에 기대지 않고 미리 거른다
        for y, m in dates.months_between(first, (last.year, last.month)):
            day = dt_date(y, m, min(r["day"], dates.days_in_month(y, m)))
            if day <= last:
                plan.append((day, r["id"], r))
    plan.sort(key=lambda p: (p[0], p[1]))
    backup = copy.deepcopy(store.data)
    made = []
    try:
        for day, rid, r in plan:
            made.append(ledger.insert(store, dates.fmt(day), r["payer"], r["amount"], r["members"], r["memo"],
                                      r.get("weights"), recurring_id=rid, action="recurring"))
            r["last_month"] = f"{day.year:04d}-{day.month:02d}"
    except ValueError as exc:
        store.data = backup
        raise ValueError(f"{rid}번 반복 지출을 {dates.fmt(day)}에 만들 수 없습니다: {exc}") from None
    return made
