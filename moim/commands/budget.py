"""명령 묶음 `budget`(예산·회비). 담당: 기능 5.

add_parser 에서 하위 명령과 인자를 만들고, run 에서 하위 명령을 실행한다.
run 은 자료를 바꿨으면 True 를 돌려준다(통합 실행 틀이 그때만 저장한다).
인자 해석은 common/cliutil.py 의 _members(참여자), _weights(비율), _period(기간)를 쓴다.

하위 명령
  budget status  [--month YYYY-MM]                          그달 예산·지출·남은 금액(없으면 이번 달)
  budget pay     이름 금액 [--date YYYY-MM-DD] [--memo 메모]    회비 입금 기록(날짜가 없으면 오늘)
  budget balance [--until YYYY-MM-DD]                        모임 통장 잔고(없으면 전체)
  budget unpaid  [--month YYYY-MM]                          그달 회비 미납자
  budget import-bank 파일 [--treasurer 이름]                  은행 거래내역 가져오기(총무는 없으면 설정 파일)
  budget forecast [--month YYYY-MM] [--date YYYY-MM-DD]      지금 속도로 쓰면 월말 지출 예상
  budget table   [--month YYYY-MM]                          예산 대비 실제 표
"""

from ..common import dates, money, textfmt
from ..features import budget

GROUP = 'budget'


def add_parser(sub, period_args):
    grp = sub.add_parser(GROUP, help="예산·회비").add_subparsers(dest="cmd")

    s = grp.add_parser("status", help="그달 예산 초과 여부와 남은 금액")
    s.add_argument("--month", help="YYYY-MM (없으면 이번 달)")

    s = grp.add_parser("pay", help="회비 입금 기록")
    s.add_argument("member", help="입금한 사람(명부에 있는 이름)")
    s.add_argument("amount", help="금액(원), 예: 20,000")
    s.add_argument("--date", help="입금한 날짜 YYYY-MM-DD (없으면 오늘)")
    s.add_argument("--memo", default="")

    s = grp.add_parser("balance", help="모임 통장 잔고(회비 입금 합계 - 지출 합계)")
    s.add_argument("--until", help="이날까지 YYYY-MM-DD (없으면 전체)")

    s = grp.add_parser("unpaid", help="그달 회비 미납자")
    s.add_argument("--month", help="YYYY-MM (없으면 이번 달)")

    s = grp.add_parser("import-bank", help="은행 거래내역 가져오기(docs/은행거래내역형식.md)")
    s.add_argument("path", help="은행 거래내역 CSV 파일")
    s.add_argument("--treasurer", help="총무 이름(없으면 설정 파일의 treasurer)")

    s = grp.add_parser("forecast", help="지금 속도로 쓰면 월말 지출 예상")
    s.add_argument("--month", help="YYYY-MM (없으면 이번 달)")
    s.add_argument("--date", help="오늘로 볼 날짜 YYYY-MM-DD (없으면 오늘)")

    s = grp.add_parser("table", help="예산 대비 실제 표")
    s.add_argument("--month", help="YYYY-MM (없으면 이번 달)")
    return grp


def run(c, args, cfg, store, out):
    if c == "status":
        month = args.month or dates.month_key(dates.today())
        s = budget.month_status(store, cfg, month)
        out(f"{s['month']} 예산 {money.fmt(s['budget'])}원 / 지출 {money.fmt(s['spent'])}원")
        if s["over"]:
            out(f"예산을 {money.fmt(-s['remaining'])}원 넘었습니다")
        else:
            out(f"남은 금액: {money.fmt(s['remaining'])}원")
            if s["warn"]:
                out(f"경보: 지출이 예산의 {_percent(budget.warn_ratio(cfg))}를 넘었습니다")
        for name, row in budget.category_status(store, cfg, month).items():
            mark = " (초과)" if row["over"] else " (경보)" if row["warn"] else ""
            out(f"  {name}: 예산 {money.fmt(row['budget'])}원 / 지출 {money.fmt(row['spent'])}원 / "
                f"남은 금액 {money.fmt(row['remaining'])}원{mark}")
        return False

    if c == "pay":
        p = budget.record_payment(store, args.date or dates.today(), args.member, args.amount, args.memo)
        out(f"회비 입금을 기록했습니다: {p['id']}번 {p['date']} {p['member']} {money.fmt(p['amount'])}원")
        return True

    if c == "balance":
        total = budget.treasury_balance(store, args.until)
        label = f"{dates.fmt(args.until)}까지 " if args.until else ""
        out(f"{label}모임 통장 잔고: {money.fmt(total)}원")
        return False

    if c == "unpaid":
        month = args.month or dates.month_key(dates.today())
        rows = budget.unpaid(store, cfg, month)
        if not rows:
            out(f"{month} 회비를 모두 냈습니다")
        for name, paid, short in rows:
            out(f"{name}: 낸 회비 {money.fmt(paid)}원 / 모자란 금액 {money.fmt(short)}원")
        return False

    if c == "import-bank":
        r = budget.import_bank(store, args.path, args.treasurer or cfg.get("treasurer"))
        out(f"지출 {len(r['expenses'])}건, 회비 입금 {r['payments']}건, 중복이라 건너뜀 {len(r['duplicates'])}건")
        if r["duplicates"]:
            out("중복으로 건너뛴 줄: " + ", ".join(str(n) for n in r["duplicates"]))
        for line, reason in r["errors"]:
            out(f"{line}번 줄 오류: {reason}")
        return bool(r["expenses"] or r["payments"])

    if c == "forecast":
        month = args.month or dates.month_key(dates.today())
        total = budget.forecast(store, month, args.date)
        out(f"{month} 지금 속도라면 월말 지출 예상: {money.fmt(total)}원")
        return False

    if c == "table":
        month = args.month or dates.month_key(dates.today())
        rows = [list(r) for r in budget.budget_table(store, cfg, month)]
        out(f"{month} 예산 대비 실제")
        out(textfmt.table(["분류", "예산", "실제", "차이"], rows[:-1], total=rows[-1], numeric={1, 2, 3}))
        return False

    out(f"아직 만들지 않은 명령입니다: {GROUP} {c or ''}".rstrip())
    return False


def _percent(ratio):
    """Decimal 경보 비율 → "80%" (0.85 → "85%")."""
    return f"{(ratio * 100).normalize():f}%"
