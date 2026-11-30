"""기능 3. 월별·기간 보고서.

이 기능을 구현하려면 아래 공통 함수를 이 기능 담당자가 채운다(공통 모듈 병합 요청으로).
  - common/queries.py expenses_in — 기간 안의 지출 목록(공용: 전원)
  - common/queries.py person_paid — 사람별 낸 돈(공용: 기능 4)
  - common/textfmt.py table, bar_chart — 글자 표와 막대그래프(공용: 기능 1·4·5의 명령)

아래 함수의 이름과 인자는 바꾸지 않는다(인수 테스트와 채점이 이 이름으로 실행된다).
필요하면 함수를 더 만들어도 된다. 다른 기능 파일은 불러 쓰지 않는다.
"""

import os
import tempfile
from decimal import ROUND_HALF_UP, Decimal

from ..common import dates, money
from ..common.textfmt import bar_chart, pad, table, width  # noqa: F401  (보고서 기능의 표 출력은 공통 함수로 제공)
from ..common.queries import category_of, category_totals, expenses_in, period_total, person_paid

WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]


def monthly_totals(store, start_month, end_month):
    """{'YYYY-MM': 합계}

    - start_month 부터 end_month 까지(둘 다 포함) 모든 달을 달 순서대로 넣는다. 지출이 없는 달은 0
    - 지출은 expenses_in 으로 고른다(삭제 제외, 그달 1일·말일 포함). 합계는 원 단위 int
    - 'YYYY-MM' 이 아닌 달은 ValueError. Store 는 바꾸지 않는다
    - 시작 달 > 끝 달은 months_between 을 부르기 전에 직접 확인해 ValueError(규격 1장 ⚠, 17 주의)
    """
    start_ym, end_ym = dates.parse_month(start_month), dates.parse_month(end_month)
    if start_ym > end_ym:
        raise ValueError(f"시작 달이 끝 달보다 뒤입니다: {start_month} > {end_month}")
    months = dates.months_between(start_ym, end_ym)
    totals = {f"{y:04d}-{m:02d}": 0 for y, m in months}
    first = dates.month_range(*months[0])[0]
    last = dates.month_range(*months[-1])[1]
    for e in expenses_in(store, first, last):
        totals[e["date"][:7]] += e["amount"]
    return totals


def period_summary(store, start, end):
    """기간 합계·분류별 합계·사람별(낸 돈) 합계.

    돌려주는 값: {"total": 원, "count": 건수, "by_category": {분류: 원}, "by_person": {낸 사람: 원}}
    - 기간은 시작일·끝일 포함(규약 3), 삭제된 지출은 뺀다. start·end 가 None 이면 그쪽은 제한이 없다
    - total 은 period_total(19), 분류별은 category_totals(04), 사람별은 person_paid(06) 로 센다
      (세 값 모두 expenses_in 을 거쳐서 보고서·정산·내보내기와 같은 기준)
    - key 순서는 그 기간 지출에서 처음 나온 순서. 지출이 없으면 total·count 는 0, 나머지는 {}
    - 시작일 > 끝일은 부르기 전에 직접 확인해 ValueError(규격 1장 ⚠). 잘못된 날짜·지출 자료는 각 함수의 ValueError
    - Store 는 바꾸지 않는다
    """
    if start is not None and end is not None and dates.parse(start) > dates.parse(end):
        raise ValueError(f"시작일이 끝일보다 늦습니다: {dates.fmt(start)} > {dates.fmt(end)}")
    by_category = category_totals(store, start, end)
    return {
        "total": period_total(store, start, end),
        "count": sum(c["count"] for c in by_category.values()),
        "by_category": {name: c["amount"] for name, c in by_category.items()},
        "by_person": person_paid(store, start, end),
    }


def month_over_month(store, month):
    """전월 대비. 돌려주는 값: (이번 달, 지난달, 증감, 증감률 % 또는 None)

    - 이번 달·지난달 합계는 period_total(19) 로 센다(그달 1일~말일, 삭제 제외). 증감 = 이번 달 - 지난달
    - 증감률 = 증감 / 지난달 × 100 을 소수 첫째 자리까지 사사오입(규약 1장, round() 안 씀)한 float
    - 지난달 지출이 0원이면 증감률은 None(나눌 수 없으므로 보고서는 안내 문구를 찍는다)
    - 'YYYY-MM' 이 아닌 달은 ValueError. Store 는 바꾸지 않는다
    """
    year, mon = dates.parse_month(month)
    this = period_total(store, *dates.month_range(year, mon))
    prev_y, prev_m = dates.prev_month(year, mon)
    last = period_total(store, *dates.month_range(prev_y, prev_m)) if prev_y >= 1 else 0
    diff = this - last
    if last == 0:
        return this, last, diff, None
    rate = (Decimal(diff) * 100 / Decimal(last)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return this, last, diff, float(rate)


def weekday_totals(store, start, end):
    raise NotImplementedError("이 함수를 구현한다")


def week_totals(store, start, end):
    """주(월요일 시작)별 합계. {'YYYY-MM-DD(그 주 월요일)': 합계}"""
    raise NotImplementedError("이 함수를 구현한다")


def top_expenses(store, start, end, n=5):
    """기간 안에서 금액이 가장 큰 지출 n 개(큰 순서). 금액이 같으면 날짜·번호가 앞선 지출이 먼저.

    - 지출은 expenses_in(05) 으로 고른다(양끝 포함, 삭제 제외, 복사본). start·end 가 None 이면 그쪽은 제한 없음
    - 지출이 n 개보다 적으면 있는 만큼, 없으면 []
    - n 은 1 이상의 정수. 잘못된 n·날짜, 시작일 > 끝일(직접 확인)은 ValueError. Store 는 바꾸지 않는다
    """
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"상위 몇 개(n)는 1 이상의 정수여야 합니다: {n!r}")
    _check_period(start, end)
    items = expenses_in(store, start, end)               # 이미 (날짜, 번호) 순서
    return sorted(items, key=lambda e: -e["amount"])[:n]  # 안정 정렬이라 같은 금액은 (날짜, 번호) 순서 유지


def biggest_day(store, start, end):
    """기간 안에서 가장 많이 쓴 날. 돌려주는 값: ("YYYY-MM-DD", 그날 합계) 또는 지출이 없으면 None.

    - 날마다 expenses_in(05) 으로 고른 지출의 금액을 더한다(삭제 제외). 합계가 같은 날이 여럿이면 가장 이른 날
    - 잘못된 날짜·시작일 > 끝일(직접 확인)은 ValueError. Store 는 바꾸지 않는다
    """
    _check_period(start, end)
    by_day = {}
    for e in expenses_in(store, start, end):            # 날짜 순서라 같은 합계면 이른 날이 먼저 남는다
        by_day[e["date"]] = by_day.get(e["date"], 0) + e["amount"]
    if not by_day:
        return None
    day = max(by_day, key=by_day.get)
    return day, by_day[day]


def top_report(store, start, end, n=5):
    """가장 많이 쓴 날 한 줄과 큰 지출 상위 n 개 표 글. 명령 `report top` 이 찍는다. 지출이 없으면 안내 한 줄."""
    items = top_expenses(store, start, end, n)
    if not items:
        return "이 기간에 지출이 없습니다"
    day, amount = biggest_day(store, start, end)
    rows = [[str(rank), str(e["id"]), e["date"], e["payer"], e["amount"], category_of(e), e.get("memo") or ""]
            for rank, e in enumerate(items, 1)]
    body = table(["순위", "번호", "날짜", "낸 사람", "금액", "분류", "메모"], rows, numeric={0, 1, 4})
    return f"가장 많이 쓴 날: {day} ({money.fmt(amount)}원)\n\n큰 지출 상위 {len(items)}개\n{body}"


def _check_period(start, end):
    """시작일 > 끝일을 부르기 전에 직접 확인한다(규격 1장 ⚠). 한쪽이 None 이면 제한 없음."""
    if start is not None and end is not None and dates.parse(start) > dates.parse(end):
        raise ValueError(f"시작일이 끝일보다 늦습니다: {dates.fmt(start)} > {dates.fmt(end)}")


def month_report(store, month):
    """한 달 보고서 글. 제목·합계(건수)와 전월 대비·분류별 표·사람별(낸 돈) 표. 명령 `report month` 가 찍는다.

    - 그달 1일~말일을 period_summary 로, 전월 대비는 month_over_month 로 센다(합계를 따로 세지 않음)
    - 'YYYY-MM' 이 아닌 달은 ValueError
    """
    year, mon = dates.parse_month(month)
    start, end = dates.month_range(year, mon)
    _, last, diff, rate = month_over_month(store, month)
    rate_text = "비교할 지난달 지출 없음" if rate is None else f"{rate:+.1f}%"
    compare = f", 지난달 {money.fmt(last)}원, 증감 {diff:+,}원 ({rate_text})"
    return _report_text(f"{year:04d}-{mon:02d} 지출 보고서", period_summary(store, start, end), compare)


def period_report(store, start, end):
    """기간 보고서 글. month_report 와 같은 모양이고 제목만 'YYYY-MM-DD ~ YYYY-MM-DD'. 명령 `report period` 가 찍는다.

    - start·end 는 둘 다 있어야 한다(None 이면 ValueError). 시작일 > 끝일 등은 period_summary 의 ValueError
    """
    if start is None or end is None:
        raise ValueError("보고서 기간의 시작일과 끝일을 모두 지정하십시오")
    summary = period_summary(store, start, end)
    return _report_text(f"{dates.fmt(start)} ~ {dates.fmt(end)} 지출 보고서", summary)


def monthly_report(store, start_month, end_month):
    """여러 달의 월별 합계 표와 월별 막대그래프 글. 지출이 없는 달도 0원으로 한 줄. 명령 `report months` 가 찍는다.

    - 값은 monthly_totals 로만 센다. 잘못된 달·시작 달 > 끝 달은 monthly_totals 의 ValueError
    - 막대그래프는 표와 같은 달 순서(textfmt.bar_chart, 가장 큰 달이 30칸)
    """
    totals = monthly_totals(store, start_month, end_month)
    months = list(totals)
    rows = [[ym, amount] for ym, amount in totals.items()]
    body = table(["달", "금액"], rows, total=["합계", sum(totals.values())], numeric={1})
    return f"{months[0]} ~ {months[-1]} 월별 지출\n{body}\n\n월별 막대그래프\n{bar_chart(totals)}"


def _by_amount(totals):
    """{이름: 원} 을 금액이 큰 순서의 [이름, 원] 목록으로. 금액이 같으면 원래(처음 나온) 순서."""
    return [[name, amount] for name, amount in sorted(totals.items(), key=lambda item: -item[1])]


def _report_text(title, summary, compare=""):
    """보고서 본문. compare 는 합계 줄 끝에 붙는 글(전월 대비). 지출이 없으면 표·그래프 대신 안내 한 줄.

    표 다음에 분류별 막대그래프(분류별 표와 같은 금액 큰 순서, textfmt.bar_chart)를 붙인다.
    """
    lines = [title, f"합계 {money.fmt(summary['total'])}원 ({summary['count']}건){compare}"]
    if not summary["count"]:
        lines.append("이 기간에 지출이 없습니다")
        return "\n".join(lines)
    for heading, label, totals in (("분류별", "분류", summary["by_category"]),
                                   ("사람별(낸 돈)", "이름", summary["by_person"])):
        lines += ["", heading,
                  table([label, "금액"], _by_amount(totals), total=["합계", summary["total"]], numeric={1})]
    lines += ["", "분류별 막대그래프", bar_chart(dict(_by_amount(summary["by_category"])))]
    return "\n".join(lines)


def save_report(text, path):
    """보고서를 텍스트 파일(.txt)로 저장한다.

    - 화면에 찍은 글 그대로 저장하고 끝에 줄바꿈 하나를 붙인다. 같은 이름의 파일이 있으면 덮어쓴다
    - 인코딩은 UTF-8(BOM 포함)이라 Windows 메모장에서도 한글이 깨지지 않는다(export_csv 와 같은 방식)
    - 임시 파일에 쓴 뒤 바꿔 끼워, 저장 도중 멈춰도 기존 파일이 깨지지 않는다(save_rules 와 같은 방식). 폴더가 없으면 만든다
    - 돌려주는 값: 저장한 파일의 절대 경로
    - text 가 str 이 아니거나 path 가 .txt 로 끝나지 않으면 ValueError. 파일을 쓰다 생긴 오류는 OSError 그대로
    """
    if not isinstance(text, str):
        raise ValueError(f"보고서 내용은 문자열이어야 합니다: {type(text).__name__}")
    if not isinstance(path, (str, os.PathLike)) or not os.fspath(path).lower().endswith(".txt"):
        raise ValueError(f"보고서 파일 이름은 .txt 로 끝나야 합니다: {path!r}")
    target = os.path.abspath(os.fspath(path))
    folder = os.path.dirname(target)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".report-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
            f.write(text if text.endswith("\n") else text + "\n")
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return target


def search(store, start=None, end=None, person=None, min_amount=None, max_amount=None, word=None):
    """지출 검색. 기간, 사람(낸 사람이거나 참여자), 금액 범위, 메모 낱말로 찾는다. 삭제된 지출은 빼고 날짜순.

    - 조건은 모두 만족해야 한다(AND). None 인 조건은 보지 않는다. 조건이 하나도 없으면 삭제되지 않은 지출 전부
    - 기간: expenses_in(05) 으로 고른다(양끝 포함, 삭제 제외, (날짜, 번호) 순서의 복사본). 시작일 > 끝일은 직접 확인
    - 사람: 앞뒤 공백을 지운 이름이 낸 사람(payer)이거나 참여자(members)에 있으면 맞음
    - 금액: min_amount <= 금액 <= max_amount (양끝 포함, 0 이상의 원 단위 int)
    - 메모 낱말: 앞뒤 공백을 지운 낱말이 메모에 들어 있으면 맞음. 영문 대소문자는 가리지 않는다. 메모가 없으면 안 맞음
    - 잘못된 날짜·시작일 > 끝일·빈 이름·빈 낱말·잘못된 금액·최소 > 최대는 ValueError. Store 는 바꾸지 않는다
    """
    if start is not None and end is not None and dates.parse(start) > dates.parse(end):
        raise ValueError(f"시작일이 끝일보다 늦습니다: {dates.fmt(start)} > {dates.fmt(end)}")
    if person is not None:
        if not isinstance(person, str) or not person.strip():
            raise ValueError(f"찾을 사람 이름이 비어 있거나 잘못되었습니다: {person!r}")
        person = person.strip()
    low = _search_amount(min_amount, "최소 금액")
    high = _search_amount(max_amount, "최대 금액")
    if low is not None and high is not None and low > high:
        raise ValueError(f"최소 금액이 최대 금액보다 큽니다: {low:,} > {high:,}")
    if word is not None:
        if not isinstance(word, str) or not word.strip():
            raise ValueError(f"찾을 메모 낱말이 비어 있거나 잘못되었습니다: {word!r}")
        word = word.strip().casefold()

    found = []
    for e in expenses_in(store, start, end):
        if person is not None and e.get("payer") != person and person not in (e.get("members") or []):
            continue
        if (low is not None and e["amount"] < low) or (high is not None and e["amount"] > high):
            continue
        memo = e.get("memo")
        if word is not None and (not isinstance(memo, str) or word not in memo.casefold()):
            continue
        found.append(e)
    return found


def search_report(items):
    """search 결과를 표 글로. 번호·날짜·낸 사람·금액·분류·메모 열과 합계 줄(건수·금액). 결과가 없으면 안내 한 줄."""
    if not items:
        return "조건에 맞는 지출이 없습니다"
    # 번호는 글자로 넘겨 표가 천 단위 쉼표를 붙이지 않게 한다(1000번 → "1000")
    rows = [[str(e["id"]), e["date"], e["payer"], e["amount"], category_of(e), e.get("memo") or ""] for e in items]
    total = sum(e["amount"] for e in items)
    body = table(["번호", "날짜", "낸 사람", "금액", "분류", "메모"], rows,
                 total=["", "합계", f"{len(items)}건", total, "", ""], numeric={0, 3})
    return f"검색 결과 {len(items)}건, 합계 {money.fmt(total)}원\n{body}"


def _search_amount(value, label):
    """검색 금액 조건 하나. None 이면 None, 아니면 0 이상의 원 단위 int 여야 한다."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{label}은 0 이상의 원 단위 정수여야 합니다: {value!r}")
    return value
