"""기능 5. 예산·회비.

이 기능을 구현하려면 아래 공통 함수를 이 기능 담당자가 채운다(공통 모듈 병합 요청으로).
  - common/queries.py is_member_active — 그날 회원인가(공용: 기능 1의 지출 검사)
  - common/queries.py active_members — 그날 회원 목록
  - common/dates.py months_between — 두 달 사이의 달 목록(공용: 기능 3)
  - 은행 거래내역 가져오기는 기능 6이 채우는 common/csvio.py 의 read_csv_rows 를 쓴다

이 기능에 필요한 자료 항목은 common/store.py 의 EMPTY 에 이 기능 담당자가 추가한다.
  - 회비 입금(payments 목록)

아래 함수의 이름과 인자는 바꾸지 않는다(인수 테스트와 채점이 이 이름으로 실행된다).
필요하면 함수를 더 만들어도 된다. 다른 기능 파일은 불러 쓰지 않는다.
"""

import copy
from decimal import ROUND_HALF_UP, Decimal

from ..common import dates, ledger, money
from ..common.csvio import read_csv_rows
from ..common.queries import active_members, category_totals, period_total


def month_status(store, cfg, month, today=None):
    """이번 달 예산 상태. today 를 주면 그날까지의 지출만 센다.

    - month: "YYYY-MM". 기간은 그달 1일부터 말일까지(규약 3, 양끝 포함)
    - 월 예산은 설정 파일의 cfg["budget"]["monthly"] (0 이상의 원 단위 정수)
    - 지출은 period_total(19) 로만 센다(삭제 제외·기간 경계가 보고서·정산과 같게)
    - today 가 그달 1일보다 앞이면 지출 0. period_total 은 시작일 > 끝일이면 ValueError 라 부르기 전에 막는다
    - 돌려주는 값: {"month", "budget", "spent", "remaining", "over", "warn"}
      remaining = budget - spent (넘으면 음수), over = spent > budget (정확히 예산만큼은 초과 아님)
      warn = spent > budget x 경보 비율(설정 warn_ratio, 없으면 0.8). 80% "초과"일 때만 경보(정확히 80%는 아님)
    """
    start, end = dates.month_range(*dates.parse_month(month))
    limit = monthly_budget(cfg)
    if today is not None:
        end = min(end, dates.parse(today))
    spent = period_total(store, start, end) if start <= end else 0
    return {
        "month": dates.month_key(start),
        "budget": limit,
        "spent": spent,
        "remaining": limit - spent,
        "over": spent > limit,
        "warn": over_warn_ratio(spent, limit, warn_ratio(cfg)),
    }


def monthly_budget(cfg):
    """설정 파일의 월 예산 cfg["budget"]["monthly"]. 없거나 0 이상의 정수가 아니면 ValueError."""
    section = cfg.get("budget") if isinstance(cfg, dict) else None
    value = section.get("monthly") if isinstance(section, dict) else None
    if value is None:
        raise ValueError('설정 파일에 월 예산이 없습니다("budget": {"monthly": 원})')
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"월 예산은 0 이상의 원 단위 정수여야 합니다: {value!r}")
    return value


DEFAULT_WARN_RATIO = "0.8"   # 공고문 기능 5: 예산의 80%를 넘으면 미리 경보


def warn_ratio(cfg):
    """설정 파일의 경보 비율 cfg["warn_ratio"](0 초과 1 이하). 없으면 0.8. 소수 오차를 피하려고 Decimal 로 돌려준다."""
    value = cfg.get("warn_ratio") if isinstance(cfg, dict) else None
    if value is None:
        return Decimal(DEFAULT_WARN_RATIO)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"경보 비율은 0 초과 1 이하의 수여야 합니다: {value!r}")
    ratio = Decimal(str(value))
    if not Decimal(0) < ratio <= Decimal(1):
        raise ValueError(f"경보 비율은 0 초과 1 이하의 수여야 합니다: {value!r}")
    return ratio


def over_warn_ratio(spent, limit, ratio):
    """지출이 예산 x 경보 비율을 넘었는가(같으면 아님). 원 단위 정수와 Decimal 로만 비교한다."""
    return Decimal(spent) > Decimal(limit) * ratio


def category_status(store, cfg, month):
    """분류별 예산 상태. {분류: {"budget", "spent", "remaining", "over", "warn"}}

    - 대상: 설정 파일 cfg["budget"]["by_category"] 에 예산이 있는 분류(설정에 적힌 순서). 없으면 {}
    - spent: 그달 1일~말일(규약 3) 그 분류의 지출 합계. category_totals(04) 로만 센다(삭제 제외, "미분류" 묶음 같게)
      지출이 없는 분류는 category_totals 에 없으므로 0 (규격 04 주의)
    - remaining = budget - spent, over = spent > budget, warn = spent > budget x 경보 비율(month_status 와 같은 기준)
    - 잘못된 달·설정은 이유를 담은 ValueError. Store 는 바꾸지 않는다
    """
    start, end = dates.month_range(*dates.parse_month(month))
    budgets = category_budgets(cfg)
    ratio = warn_ratio(cfg)
    totals = category_totals(store, start, end)
    result = {}
    for name, limit in budgets.items():
        spent = totals.get(name, {"count": 0, "amount": 0})["amount"]
        result[name] = {
            "budget": limit,
            "spent": spent,
            "remaining": limit - spent,
            "over": spent > limit,
            "warn": over_warn_ratio(spent, limit, ratio),
        }
    return result


def category_budgets(cfg):
    """설정 파일의 분류별 예산 cfg["budget"]["by_category"] = {분류: 0 이상의 원 단위 정수}. 없으면 {}.

    분류 이름은 앞뒤 공백을 지워 category_of(03)와 같은 기준으로 맞춘다(" 식비 " → "식비").
    지운 뒤 이름이 겹치면("식비"와 " 식비") 어느 예산인지 정할 수 없으므로 ValueError.
    """
    section = cfg.get("budget") if isinstance(cfg, dict) else None
    value = section.get("by_category") if isinstance(section, dict) else None
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f'분류별 예산은 {{"분류": 원}} 형식이어야 합니다: {value!r}')
    budgets = {}
    for name, limit in value.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"분류 이름이 비어 있습니다: {name!r}")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
            raise ValueError(f"분류별 예산은 0 이상의 원 단위 정수여야 합니다: {name}={limit!r}")
        key = name.strip()
        if key in budgets:
            raise ValueError(f"분류별 예산의 분류 이름이 겹칩니다(앞뒤 공백을 지우면 같음): {key!r}")
        budgets[key] = limit
    return budgets


def forecast(store, month, today):
    """지금 속도로 쓰면 월말 합계가 얼마가 되는지. (오늘까지 지출 / 지난 일수) x 그달 일수.

    - month: "YYYY-MM", today: 날짜(None 이면 오늘). 지난 일수는 1일부터 today 까지(양끝 포함, 규약 3)
    - 오늘까지 지출은 period_total(19) 로만 센다(삭제 제외). 결과는 원 단위로 사사오입(규약 1장 금액)
    - today 가 그달 1일보다 앞이면 아직 쓴 것이 없으므로 0. 말일보다 뒤면 그달 실제 합계
    - 돌려주는 값: 원 단위 int. 잘못된 month·today 는 ValueError. Store 는 바꾸지 않는다
    """
    year, mon = dates.parse_month(month)
    start, end = dates.month_range(year, mon)
    day = dates.today() if today is None else dates.parse(today)
    if day < start:
        return 0
    day = min(day, end)
    spent = period_total(store, start, day)
    elapsed = (day - start).days + 1
    total = Decimal(spent) * dates.days_in_month(year, mon) / elapsed
    return int(total.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def record_payment(store, date, member, amount, memo=""):
    """회비 입금을 기록한다.

    - date: 실제 있는 날짜(YYYY-MM-DD 로 저장), amount: 원 단위로 사사오입한 1원 이상
    - member: 명부에 있는 이름(공통모듈_함수규격 "기능 5가 더하는 자료 항목" payments 표)
    - store.data["payments"] 에 {"id", "date", "member", "amount", "memo", "source": "manual"} 를 더한다.
      id 는 기존 id 의 최댓값 + 1. 디스크 저장은 명령 쪽(통합 실행)이 한다
    - 돌려주는 값: 저장한 입금 기록의 복사본. 잘못된 입력은 이유를 담은 ValueError(그때 자료는 바뀌지 않음)
    """
    day = dates.fmt(date)
    try:
        won = money.to_won(amount)
    except (ValueError, ArithmeticError):
        raise ValueError(f"금액 형식이 잘못되었습니다: {amount!r}") from None
    if won < 1:
        raise ValueError(f"회비 금액은 1원 이상이어야 합니다: {amount!r}")
    if not isinstance(member, str) or store.member(member) is None:
        raise ValueError(f"명부에 없는 사람입니다: {member!r}")
    if not isinstance(memo, str):
        raise ValueError(f"메모는 문자열이어야 합니다: {memo!r}")
    payments = store.data.get("payments")
    if not isinstance(payments, list):
        raise ValueError("회비 입금(payments)은 목록이어야 합니다")
    new_id = max((p["id"] for p in payments), default=0) + 1
    p = {"id": new_id, "date": day, "member": member, "amount": won, "memo": memo, "source": "manual"}
    payments.append(p)
    return copy.deepcopy(p)


def treasury_balance(store, until=None):
    """모임 통장 잔고 = 회비 입금 합계 - 지출 합계(until 날짜까지).

    - until: 그날까지(당일 포함, 규약 3). None 이면 처음부터 끝까지 전부
    - 회비 입금은 store.data["payments"], 지출 합계는 period_total(19) 로만 센다(삭제된 지출 제외)
    - 돌려주는 값: 원 단위 int. 지출이 더 많으면 음수. 자료가 없으면 0
    - 잘못된 until 이나 payments 자료는 이유를 담은 ValueError. Store 는 바꾸지 않는다
    """
    end = None if until is None else dates.parse(until)
    paid_in = sum(p["amount"] for p in _payments_until(store, end))
    return paid_in - period_total(store, None, end)


def _payments_until(store, end):
    """end 날짜까지(포함)의 회비 입금 기록. end 가 None 이면 전부. 자료 모양이 잘못되면 ValueError."""
    items = store.data.get("payments", [])
    if not isinstance(items, list):
        raise ValueError("회비 입금(payments)은 목록이어야 합니다")
    picked = []
    for p in items:
        if not isinstance(p, dict) or not isinstance(p.get("date"), str):
            raise ValueError(f"회비 입금 기록 형식이 잘못되었습니다: {p!r}")
        amount = p.get("amount")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 1:
            raise ValueError(f"회비 입금 금액이 잘못되었습니다(1원 이상의 정수): {amount!r}")
        day = dates.parse(p["date"])
        if end is None or day <= end:
            picked.append(p)
    return picked


def unpaid(store, cfg, month):
    """그달 회비 미납자. 그달 1일 또는 말일에 회원인 사람이 대상. [(이름, 낸 회비, 모자란 금액)]

    - 대상: 그달 1일이나 말일에 회원인 사람(회원 판단은 active_members → is_member_active), 명부 순서
    - 낸 회비: 그달 1일~말일(양끝 포함)에 그 사람 이름으로 들어온 회비 입금 합계
    - 1인당 월 회비는 설정 파일의 cfg["dues"]["monthly"](0 이상의 원 단위 정수). 낸 회비가 그보다 적은 사람만 넣는다
    - 모두 냈으면 []. 잘못된 달·설정·자료는 이유를 담은 ValueError. Store 는 바꾸지 않는다
    """
    first, last = dates.month_range(*dates.parse_month(month))
    dues = monthly_dues(cfg)
    on_first, on_last = active_members(store, first), active_members(store, last)
    targets = on_first + [n for n in on_last if n not in on_first]
    order = [m["name"] for m in store.data["members"]]
    targets.sort(key=order.index)
    paid = {}
    for p in _payments_until(store, last):
        if dates.parse(p["date"]) >= first:
            paid[p["member"]] = paid.get(p["member"], 0) + p["amount"]
    return [(n, paid.get(n, 0), dues - paid.get(n, 0)) for n in targets if paid.get(n, 0) < dues]


def monthly_dues(cfg):
    """설정 파일의 1인당 월 회비 cfg["dues"]["monthly"]. 없거나 0 이상의 정수가 아니면 ValueError."""
    section = cfg.get("dues") if isinstance(cfg, dict) else None
    value = section.get("monthly") if isinstance(section, dict) else None
    if value is None:
        raise ValueError('설정 파일에 1인당 월 회비가 없습니다("dues": {"monthly": 원})')
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"1인당 월 회비는 0 이상의 원 단위 정수여야 합니다: {value!r}")
    return value


def dues_deduction(store, cfg, month):
    """회비를 덜 낸 사람에게 정산에서 차감할 금액. {이름: 모자란 회비}"""
    raise NotImplementedError("이 함수를 구현한다")


def budget_table(store, cfg, month):
    """예산 대비 실제 표 자료. [(분류, 예산, 실제, 차이)] 마지막 줄은 전체.

    - 차이 = 예산 - 실제(남은 금액, 넘으면 음수). 금액은 모두 원 단위 int
    - 분류 줄: 설정의 분류별 예산(category_budgets) 순서대로, 그 뒤에 예산이 없는데 지출이 있는 분류를
      category_totals(04) 순서대로 예산 0 으로 붙인다(분류 줄의 실제 합 = 전체 실제)
    - 마지막 줄: ("전체", 월 예산 cfg["budget"]["monthly"], 그달 period_total(19), 차이)
    - 잘못된 month·설정은 ValueError. Store 는 바꾸지 않는다
    """
    start, end = dates.month_range(*dates.parse_month(month))
    limit = monthly_budget(cfg)
    budgets = category_budgets(cfg)
    totals = category_totals(store, start, end)
    names = list(budgets) + [name for name in totals if name not in budgets]
    rows = []
    for name in names:
        planned = budgets.get(name, 0)
        spent = totals.get(name, {"count": 0, "amount": 0})["amount"]
        rows.append((name, planned, spent, planned - spent))
    spent = period_total(store, start, end)
    rows.append(("전체", limit, spent, limit - spent))
    return rows


def suggest_budget(store, month):
    """다음 달 예산 제안: 그달을 포함한 최근 3개월 지출 평균(천 원 단위 올림)."""
    raise NotImplementedError("이 함수를 구현한다")

BANK_COLUMNS = ["거래일자", "거래시각", "적요", "출금액", "입금액", "잔액"]


def import_bank(store, path, treasurer):
    """가상 은행(Tarnwick 제휴 은행) 거래내역을 가져온다(docs/은행거래내역형식.md).
    출금 → 총무가 낸 지출(참여자: 그날의 회원 전원), 입금 → 적요의 이름으로 회비 입금.
    이미 들어간 거래(같은 날·같은 금액·같은 적요의 출금, 같은 날·같은 사람·같은 금액의 은행 입금)와
    파일 안에서 거래일자·거래시각·적요·금액·잔액이 모두 같은 줄은 중복으로 보고 건너뛴다.
    돌려주는 값: {"expenses": [번호], "payments": 건수, "duplicates": [줄 번호], "errors": [(줄 번호, 오류)]}

    - 열은 이름으로 읽는다(read_csv_rows, CP949·UTF-8). BANK_COLUMNS 중 빠진 열이 있으면 파일 전체 ValueError
    - 금액 칸은 빈칸과 "0"을 모두 '없음'으로 본다. 출금·입금이 둘 다 있거나 둘 다 없으면 그 줄은 오류
    - 거래일자는 YYYY.MM.DD. 출금은 ledger.insert(action "bank_import")로, 참여자는 active_members(그날)
    - 입금은 record_payment 로 넣고 source 를 "bank" 로 바꾼다. 적요(앞뒤 공백 제외)가 명부에 없으면 오류
    - 이미 들어간 거래는 가져오기 전 자료와 비교한다. 그래서 한 파일 안에서 시각·잔액이 다른
      같은 날·같은 금액·같은 적요 거래는 둘 다 들어가고, 같은 파일을 다시 가져오면 둘 다 건너뛴다
    - 오류 줄은 건너뛰고 나머지는 가져온다. 디스크 저장은 명령 쪽(통합 실행)이 한다
    """
    if not isinstance(treasurer, str) or not treasurer.strip():
        raise ValueError("총무 이름이 비어 있습니다(설정 파일의 treasurer 또는 --treasurer)")
    treasurer = treasurer.strip()
    if store.member(treasurer) is None:
        raise ValueError(f"총무가 명부에 없습니다: {treasurer}")
    _, rows = read_csv_rows(path)
    if rows:
        missing = [name for name in BANK_COLUMNS if name not in rows[0][1]]
        if missing:
            raise ValueError(f"은행 거래내역에 없는 열이 있습니다: {', '.join(missing)}")

    old_expenses = {(e["date"], e["amount"], e.get("memo", "")) for e in store.data["expenses"]
                    if not e.get("deleted", False)}
    old_payments = {(p["date"], p["member"], p["amount"]) for p in _payments_until(store, None)
                    if p.get("source") == "bank"}
    result = {"expenses": [], "payments": 0, "duplicates": [], "errors": []}
    seen = set()
    for line, row in rows:
        try:
            day, memo, out_amount, in_amount = _bank_row(row)
        except ValueError as exc:
            result["errors"].append((line, str(exc)))
            continue
        whole = tuple(row[name].strip() for name in BANK_COLUMNS)
        if whole in seen:
            result["duplicates"].append(line)
            continue
        seen.add(whole)
        try:
            if out_amount:
                if (day, out_amount, memo) in old_expenses:
                    result["duplicates"].append(line)
                    continue
                e = ledger.insert(store, day, treasurer, out_amount, active_members(store, day),
                                  memo=memo, action="bank_import")
                result["expenses"].append(e["id"])
            else:
                if (day, memo, in_amount) in old_payments:
                    result["duplicates"].append(line)
                    continue
                p = record_payment(store, day, memo, in_amount)
                for saved in store.data["payments"]:
                    if saved["id"] == p["id"]:
                        saved["source"] = "bank"
                result["payments"] += 1
        except ValueError as exc:
            result["errors"].append((line, str(exc)))
    return result


def _bank_row(row):
    """은행 거래내역 한 줄 → (YYYY-MM-DD, 적요, 출금액, 입금액). 금액은 원 단위 int, 없으면 0."""
    if None in row or any(value is None for value in row.values()):
        raise ValueError("열 수가 머리글과 다릅니다")
    text = row["거래일자"].strip()
    parts = text.split(".")
    if len(parts) != 3 or [len(p) for p in parts] != [4, 2, 2] or not all(p.isdigit() for p in parts):
        raise ValueError(f"거래일자 형식이 잘못되었습니다(YYYY.MM.DD): {text!r}")
    day = dates.fmt("-".join(parts))
    memo = row["적요"].strip()
    if not memo:
        raise ValueError("적요가 비어 있습니다")
    out_amount = _bank_amount(row["출금액"], "출금액")
    in_amount = _bank_amount(row["입금액"], "입금액")
    if out_amount and in_amount:
        raise ValueError("출금과 입금이 한 줄에 함께 있습니다")
    if not out_amount and not in_amount:
        raise ValueError("출금액과 입금액이 모두 비어 있습니다")
    return day, memo, out_amount, in_amount


def _bank_amount(text, label):
    """금액 칸: 빈칸·"0" → 0, 쉼표 허용. 음수나 금액이 아닌 값은 ValueError."""
    text = text.strip()
    if not text:
        return 0
    try:
        won = money.to_won(text)
    except (ValueError, ArithmeticError):
        raise ValueError(f"{label} 형식이 잘못되었습니다: {text!r}") from None
    if won < 0:
        raise ValueError(f"{label}은 0 이상이어야 합니다: {text!r}")
    return won
