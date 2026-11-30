"""명령 묶음 `settle`(정산). 담당: 기능 4.

add_parser 에서 하위 명령과 인자를 만들고, run 에서 하위 명령을 실행한다.
run 은 자료를 바꿨으면 True 를 돌려준다(통합 실행 틀이 그때만 저장한다).
인자 해석은 common/cliutil.py 의 _members(참여자), _weights(비율), _period(기간)를 쓴다.
"""

from ..common import cliutil, dates, textfmt
from ..common.queries import expense_shares
from ..features import settle

GROUP = 'settle'


def add_parser(sub, period_args):
    grp = sub.add_parser(GROUP, help="정산").add_subparsers(dest="cmd")
    s = grp.add_parser("show", help="기간 안 사람마다 낸 돈·부담할 돈·잔액")
    period_args(s)
    t = grp.add_parser("transfers", help="송금 횟수를 줄인 '누가 누구에게 얼마' 목록")
    period_args(t)
    ra = grp.add_parser("recur-add", help="매월 같은 날 생기는 반복 지출 등록")
    ra.add_argument("day", type=int, help="매월 며칠(그달에 없으면 말일)")
    ra.add_argument("payer")
    ra.add_argument("amount")
    ra.add_argument("members", help="참여자, 예: 김민수;이서연")
    ra.add_argument("--start", required=True, help="첫 달 YYYY-MM")
    ra.add_argument("--memo", default="")
    rr = grp.add_parser("recur-run", help="날짜까지 아직 만들지 않은 반복 지출 만들기")
    rr.add_argument("--until", help="YYYY-MM-DD, 없으면 오늘")
    p = grp.add_parser("pay", help="이미 보낸 송금 기록(부분 정산)")
    p.add_argument("date", help="보낸 날 YYYY-MM-DD")
    p.add_argument("frm", metavar="from", help="보낸 사람")
    p.add_argument("to", help="받은 사람")
    p.add_argument("amount")
    st = grp.add_parser("statement", help="정산 내역서: 그 사람이 어떤 지출에 얼마를 부담했는지")
    st.add_argument("person")
    period_args(st)
    cp = grp.add_parser("compare", help="이전 정산과 비교: 사람마다 이전 잔액·지금 잔액·차이")
    period_args(cp)
    cp.add_argument("--prev", help="비교할 이전 달 YYYY-MM(--month 만 주면 그 전달)")
    ex = grp.add_parser("exclude", help="특정 지출에서 특정 사람 빼기(그 사람 몫을 남은 사람이 나눔)")
    ex.add_argument("id", type=int, help="지출 번호")
    ex.add_argument("name", help="뺄 사람")
    lk = grp.add_parser("lock", help="기간의 정산을 확정한다(잔액 합이 0일 때만)")
    period_args(lk)
    return grp


def run(c, args, cfg, store, out):
    if c == "show":
        start, end = cliutil._period(args)
        rows = settle.balances(store, start, end)
        if not rows:
            out(f"{start} ~ {end} 기간에 정산할 지출이 없습니다")
            return False
        keys = ("paid", "owed", "sent", "received", "balance")
        body = [[name, *(r[k] for k in keys)] for name, r in rows.items()]
        total = ["합계", *(sum(r[k] for r in rows.values()) for k in keys)]
        out(f"정산 기간: {start} ~ {end}")
        out(textfmt.table(["이름", "낸 돈", "부담할 돈", "보낸 송금", "받은 송금", "잔액"],
                          body, total=total, numeric={1, 2, 3, 4, 5}))
        s = settle.balance_sum(rows)
        out("잔액 합: 0 (정상) - 잔액이 양수면 받을 돈, 음수면 보낼 돈" if s == 0
            else f"잔액 합이 0이 아닙니다: {s:,}원 - 자료를 확인하십시오")
        return False
    if c == "transfers":
        start, end = cliutil._period(args)
        moves = settle.minimal_transfers(settle.balances(store, start, end))
        if not moves:
            out(f"{start} ~ {end} 기간에 보낼 송금이 없습니다")
        for frm, to, amount in moves:
            out(f"{frm} -> {to} {amount:,}원")
        return False
    if c == "recur-add":
        r = settle.add_recurring(store, args.day, args.payer, args.amount, cliutil._members(args.members),
                                 args.memo, args.start)
        out(f"반복 지출 {r['id']}번을 등록했습니다: 매월 {r['day']}일 {r['payer']} {r['amount']:,}원 "
            f"({r['start_month']}부터)")
        return True
    if c == "recur-run":
        made = settle.run_recurring(store, args.until or dates.today())
        if not made:
            out("새로 만든 반복 지출이 없습니다")
        for e in made:
            out(f"{e['id']}번 {e['date']} {e['payer']} {e['amount']:,}원 {e['memo']}".rstrip())
        return bool(made)
    if c == "pay":
        t = settle.record_transfer(store, args.date, args.frm, args.to, args.amount)
        out(f"송금을 기록했습니다: {t['date']} {t['from']} -> {t['to']} {t['amount']:,}원")
        return True
    if c == "statement":
        start, end = cliutil._period(args)
        rows = settle.statement(store, start, end, args.person)
        if not rows:
            out(f"{start} ~ {end} 기간에 {args.person}님이 부담한 지출이 없습니다")
            return False
        mine = sum(r[4] for r in rows)
        out(f"{args.person} 정산 내역서: {start} ~ {end}")
        out(textfmt.table(["날짜", "번호", "메모", "지출 금액", "내 부담액"],
                          [[d, str(eid), memo, amount, share] for d, eid, memo, amount, share in rows],
                          total=["합계", "", "", "", mine], numeric={3, 4}))
        r = settle.balances(store, start, end)[args.person]
        out(f"낸 돈 {r['paid']:,}원 - 부담할 돈 {r['owed']:,}원 + 보낸 송금 {r['sent']:,}원 "
            f"- 받은 송금 {r['received']:,}원 = 잔액 {r['balance']:,}원")
        return False
    if c == "compare":
        start, end = cliutil._period(args)
        if args.prev:
            p_start, p_end = dates.month_range(*dates.parse_month(args.prev))
        elif args.month:
            p_start, p_end = dates.month_range(*dates.prev_month(*dates.parse_month(args.month)))
        else:
            raise ValueError("비교할 이전 달을 지정하십시오(--prev YYYY-MM)")
        diff = settle.compare(settle.balances(store, p_start, p_end), settle.balances(store, start, end))
        if not diff:
            out(f"{p_start} ~ {p_end}, {start} ~ {end} 두 기간 모두 정산할 지출이 없습니다")
            return False
        out(f"정산 비교: 이전 {p_start} ~ {p_end} / 지금 {start} ~ {end}")
        out(textfmt.table(["이름", "이전 잔액", "지금 잔액", "차이"],
                          [[n, b, a, f"{d:+,}"] for n, (b, a, d) in diff.items()], numeric={1, 2, 3}))
        out("잔액이 양수면 받을 돈, 음수면 보낼 돈. 차이 = 지금 잔액 - 이전 잔액")
        return False
    if c == "exclude":
        e = settle.exclude_member(store, args.id, args.name)
        shares = ", ".join(f"{n} {s:,}원" for n, s in expense_shares(e).items())
        out(f"{e['id']}번 지출에서 {args.name}님을 뺐습니다. 새 부담액: {shares}")
        return True
    if c == "lock":
        start, end = cliutil._period(args)
        lock = settle.lock_period(store, start, end)
        out(f"정산을 확정했습니다: {lock['start']} ~ {lock['end']}")
        out("이 기간의 지출은 이제 추가·수정·삭제·되살리기를 할 수 없습니다")
        return True
    out(f"아직 만들지 않은 명령입니다: {GROUP} {c or ''}".rstrip())
    return False
