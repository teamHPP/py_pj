"""명령 묶음 `report`(월별·기간 보고서). 담당: 기능 3.

add_parser 에서 하위 명령과 인자를 만들고, run 에서 하위 명령을 실행한다.
run 은 자료를 바꿨으면 True 를 돌려준다(통합 실행 틀이 그때만 저장한다).
인자 해석은 common/cliutil.py 의 _members(참여자), _weights(비율), _period(기간)를 쓴다.
"""

from ..common import cliutil, money
from ..features import report

GROUP = 'report'


def add_parser(sub, period_args):
    grp = sub.add_parser(GROUP, help="보고서").add_subparsers(dest="cmd")

    s = grp.add_parser("month", help="한 달 보고서(합계·분류별·사람별)")
    s.add_argument("month", help="YYYY-MM")

    s = grp.add_parser("period", help="기간 보고서(합계·분류별·사람별)")
    period_args(s)

    s = grp.add_parser("months", help="여러 달의 월별 합계")
    s.add_argument("start_month", help="시작 달 YYYY-MM")
    s.add_argument("end_month", help="끝 달 YYYY-MM")

    s = grp.add_parser("search", help="지출 검색(조건을 모두 만족하는 지출, 삭제 제외, 날짜순)")
    period_args(s)
    s.add_argument("--person", help="낸 사람이거나 참여자인 사람")
    s.add_argument("--min", dest="min_amount", help="최소 금액(포함), 예: 5,000")
    s.add_argument("--max", dest="max_amount", help="최대 금액(포함), 예: 30000")
    s.add_argument("--word", help="메모에 들어 있는 낱말")

    s = grp.add_parser("top", help="가장 많이 쓴 날과 큰 지출 상위 N개(기간을 안 주면 전체)")
    period_args(s)
    s.add_argument("-n", type=int, default=5, help="상위 몇 개(기본 5)")

    for name in ("month", "period", "months", "search", "top"):
        grp.choices[name].add_argument("--save", metavar="파일.txt", help="화면에 찍은 보고서를 텍스트 파일로도 저장")

    return grp


def _show(text, args, out):
    """보고서 글을 찍고, --save 가 있으면 같은 글을 텍스트 파일로 저장한다(자료는 바꾸지 않음)."""
    out(text)
    if args.save:
        out(f"보고서를 저장했습니다: {report.save_report(text, args.save)}")


def _search_range(args):
    """--month 나 --start·--end 가 둘 다 있으면 cliutil._period, 아니면 주어진 쪽만 제한(없으면 전체)."""
    if args.month or (args.start and args.end):
        return cliutil._period(args)
    return args.start, args.end


def run(c, args, cfg, store, out):
    if c == "month":
        _show(report.month_report(store, args.month), args, out)
        return False

    if c == "period":
        start, end = cliutil._period(args)
        _show(report.period_report(store, start, end), args, out)
        return False

    if c == "months":
        _show(report.monthly_report(store, args.start_month, args.end_month), args, out)
        return False

    if c == "search":
        start, end = _search_range(args)
        low = None if args.min_amount is None else money.to_won(args.min_amount)
        high = None if args.max_amount is None else money.to_won(args.max_amount)
        items = report.search(store, start, end, person=args.person, min_amount=low, max_amount=high, word=args.word)
        _show(report.search_report(items), args, out)
        return False

    if c == "top":
        start, end = _search_range(args)
        _show(report.top_report(store, start, end, args.n), args, out)
        return False

    out(f"아직 만들지 않은 명령입니다: {GROUP} {c or ''}".rstrip())
    return False
