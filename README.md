# moim — 모임 회비·지출 정산 도구

동아리·모임의 회비와 지출을 기록하고, 사람마다 낸 돈·부담할 돈을 정산하고, 월별·기간 보고서와 예산을 보는 명령행 도구입니다.

## 1. 설치

Python 3(3.13에서 확인)만 있으면 됩니다(표준 라이브러리만 써서 설치할 패키지 없음). 저장소를 받은 폴더에서 실행합니다.

```
git clone https://github.com/teamHPP/py_pj.git
cd py_pj
python -m moim --help
```

> **PowerShell 주의**: 참여자 `김민수;이서연`처럼 `;`가 들어간 값은 따옴표로 감싸야 합니다(`"김민수;이서연"`). 따옴표가 없으면 PowerShell이 `;`에서 명령을 나눕니다.

## 2. 처음 시작하기

`python -m moim init`으로 기본 설정 파일 `config.json`을 만듭니다(이미 있으면 덮어쓰지 않음). 다른 설정 파일은 `--config 파일`로 고릅니다.
설정 안의 경로는 설정 파일이 있는 폴더 기준입니다. `init` 뒤에 월 예산·회비·총무를 채웁니다.

| 항목 | 뜻 | 예 |
| --- | --- | --- |
| `group` | 모임 이름 | `"AI 동아리"` |
| `data` · `members_file` · `rules` · `backup_dir` · `log_dir` | 자료 · 명부 · 분류 규칙 파일, 자동 백업 · 날짜별 로그 폴더 | `"data.json"` · `"members.txt"` · `"rules.json"` · `"backup"` · `"logs"` |
| `treasurer` | 총무(은행 거래내역의 출금을 낸 사람) | `"김민수"` |
| `budget` | 월 예산과 분류별 예산(원) | `{"monthly": 1500000, "by_category": {"식비": 800000}}` |
| `dues` · `warn_ratio` | 1인당 월 회비 · 예산 경보 비율 | `{"monthly": 20000}` · `0.8` |

### 연습용 자료로 한 달치 돌려 보기

`tools/gen_data.py`가 명부 6명, 지출 40건, 은행 거래내역(출금 5건·회비 입금 6건)을 만듭니다. 아래 3~4장의 출력 예는 이 자료(`sample/`)로 **이 문서에 적힌 순서대로** 실제 실행한 결과입니다.

```
> python tools/gen_data.py sample --month 2026-11
만들었습니다: sample (members.txt, expenses.csv, bank_202611.csv)
> python -m moim --config sample/config.json init          # 만든 뒤 budget·dues·treasurer를 config.example.json처럼 채움
> python -m moim --config sample/config.json member load
명부 파일 반영: 추가 6명, 탈퇴 반영 0명, 오류 0줄
> python -m moim --config sample/config.json exp import-lines sample/expenses.csv
추가했습니다: 40건 - 지출 번호 1, 2, 3, …, 40
> python -m moim --config sample/config.json budget import-bank sample/bank_202611.csv --treasurer 김민수
지출 5건, 회비 입금 6건, 중복이라 건너뜀 0건
```

아래부터는 `python -m moim --config sample/config.json`을 줄여 `moim`으로 씁니다.

## 3. 기록하기

### 명부 `member`

```
> moim member add 오지민 2026-11-10          # 이름 가입일
추가했습니다: 오지민(가입 2026-11-10)
> moim member leave 오지민 2026-11-30        # 탈퇴일 당일까지는 회원
탈퇴일을 적었습니다: 오지민(탈퇴 2026-11-30)
> moim member list
김민수 가입 2026-11-01 탈퇴 -
…
# 명부 파일 반영: moim member load [파일]   (한 줄에 "이름,가입일[,탈퇴일]", 파일을 빼면 설정의 members_file)
```

### 지출 `exp`

```
> moim exp add 2026-11-30 김민수 "36,000" "김민수;이서연;박지훈" --memo "회의 후 저녁"
추가했습니다: 46번 2026-11-30 김민수 36,000원
> moim exp add 2026-11-30 김민수 -5000 김민수
오류: 지출 금액은 1원 이상이어야 합니다: -5000
> moim exp list                              # --order date 로 날짜순, --include-deleted 로 삭제된 지출도
1번 2026-11-05 한도윤 14,500원
…
> moim exp edit 46 --amount 30000             # --date --payer --amount --members --memo --weights --category
고쳤습니다: 46번
> moim exp undo 46                            # 그 지출의 직전 수정 되돌리기
직전 수정을 되돌렸습니다: 46번
> moim exp delete 46                          # 지우지 않고 삭제 표시만(합계·정산·보고서에서 빠짐)
삭제했습니다: 46번
> moim exp restore 46
되살렸습니다: 46번
> moim exp history 46                         # 수정·삭제 이력(번호를 빼면 전체). 앞은 실행한 시각
…
2026-11-30T20:14:24 restore 46번
# 여러 줄 입력: moim exp import-lines 파일.csv   (한 줄에 "날짜,낸 사람,금액,참여자1;참여자2,메모", 2장에서 한 번 실행함)
```

- 비율로 나누려면 `--weights "김민수=2;이서연=1"`(빠진 사람은 1). 나머지 1원은 낸 사람부터 1원씩 배분합니다.
- 금액은 `36,000`·`36000원`처럼 써도 되고, 원 단위로 사사오입합니다.

### 분류 `cat`

```
> moim cat add 식비 --keywords "저녁;김밥;간식;음료"   # --priority --payer --min --max 도 조건으로
규칙을 추가했습니다: 1번 식비 (우선순위 0) 키워드 저녁, 김밥, 간식, 음료
                                              # 같은 방식으로 장소(대관), 교통(택시), 물품("현수막;문구") 추가
> moim cat list
1번 식비 (우선순위 0) 키워드 저녁, 김밥, 간식, 음료
…
> moim cat apply --preview                    # 바꾸지 않고 바뀔 목록만("46번 미분류 → 식비" 같은 줄)
…
46건을 바꿀 예정입니다(미리 보기)
> moim cat apply
…
46건을 다시 분류했습니다
> moim cat summary --month 2026-11
분류별 집계: 2026-11-01 ~ 2026-11-30
분류  건수       금액
----  ----  ---------
식비    28    960,500
…
합계    46  1,548,900
> moim cat uncat                              # 분류 없는 지출(규약의 "미분류")
분류되지 않은 지출이 없습니다
> moim cat check                              # 같은 키워드가 다른 분류에 있는 규칙
겹치는 규칙이 없습니다
> moim cat set 1 물품                          # 직접 정한 분류는 다시 분류해도 그대로
1번 지출의 분류를 물품(으)로 정했습니다(다시 분류해도 바뀌지 않습니다)
> moim cat unfix 1
1번 지출의 분류 고정을 풀었습니다(다음 cat apply부터 규칙으로 다시 분류됩니다)
> moim cat remove 4
규칙을 삭제했습니다: 4번 물품 (우선순위 0) 키워드 현수막, 문구
```

여러 규칙이 맞으면 우선순위가 높은 규칙, 같으면 먼저 등록한 규칙을 씁니다.

## 4. 보고서·정산·예산·내보내기

기간은 `--month YYYY-MM` 또는 `--start YYYY-MM-DD --end YYYY-MM-DD`로 주고, **시작일과 끝일을 모두 포함**합니다.

### 보고서 `report`

```
> moim report month 2026-11                   # 한 달 보고서(전월 대비·분류별·사람별·막대그래프)
2026-11 지출 보고서
합계 1,548,900원 (46건), 지난달 0원, 증감 +1,548,900원 (비교할 지난달 지출 없음)

분류별
분류       금액
----  ---------
식비    946,000
물품    435,500
…
합계  1,548,900

사람별(낸 돈)
이름         금액
------  ---------
정하늘    421,400
…
------  ---------
합계    1,548,900

분류별 막대그래프
식비 | ############################## 946,000
물품 | ############# 435,500
…
```

```
> moim report period --start 2026-11-01 --end 2026-11-07   # 기간 보고서(모양은 같고 전월 대비 없음)
2026-11-01 ~ 2026-11-07 지출 보고서
…
> moim report months 2026-10 2026-11          # 여러 달 월별 합계 표와 월별 막대그래프(지출 없는 달은 0원)
2026-10 ~ 2026-11 월별 지출
달            금액
-------  ---------
2026-10          0
2026-11  1,548,900
…
> moim report search --person 정하늘 --word 대관   # --month/--start/--end, --person(낸 사람·참여자), --min, --max, --word
검색 결과 2건, 합계 94,500원
번호  날짜        낸 사람    금액  분류  메모
----  ----------  -------  ------  ----  -------------
  18  2026-11-03  박지훈   48,100  장소  세미나실 대관
  35  2026-11-28  정하늘   46,400  장소  세미나실 대관
…
> moim report top --month 2026-11 -n 3        # 가장 많이 쓴 날과 큰 지출 상위 N개(기본 5)
가장 많이 쓴 날: 2026-11-05 (148,300원)
…
> moim report month 2026-11 --save 11월.txt   # month·period·months·search·top 모두 --save 로 텍스트 파일 저장
…
보고서를 저장했습니다: C:\…\11월.txt
```

### 정산 `settle`

```
> moim settle show --month 2026-11            # 잔액 = 낸 돈 - 부담할 돈 + 보낸 송금 - 받은 송금
정산 기간: 2026-11-01 ~ 2026-11-30
이름        낸 돈  부담할 돈  보낸 송금  받은 송금      잔액
------  ---------  ---------  ---------  ---------  --------
최유진    164,600    277,126          0          0  -112,526
…
합계    1,548,900  1,548,900          0          0         0
잔액 합: 0 (정상) - 잔액이 양수면 받을 돈, 음수면 보낼 돈
> moim settle transfers --month 2026-11       # 송금 횟수를 줄인 목록
최유진 -> 정하늘 112,526원
…
> moim settle pay 2026-11-30 최유진 정하늘 112526      # 이미 보낸 송금 기록(부분 정산)
송금을 기록했습니다: 2026-11-30 최유진 -> 정하늘 112,526원
> moim settle statement 김민수 --month 2026-11   # 그 사람이 어떤 지출에 얼마를 부담했는지
…
낸 돈 229,000원 - 부담할 돈 216,975원 + 보낸 송금 0원 - 받은 송금 0원 = 잔액 12,025원
> moim settle compare --month 2026-11         # 이전 달(--prev 로 지정 가능) 정산과 사람마다 비교
정산 비교: 이전 2026-10-01 ~ 2026-10-31 / 지금 2026-11-01 ~ 2026-11-30
…
> moim settle exclude 46 박지훈                # 그 지출에서 사람을 빼고, 그 몫을 남은 사람이 나눔
46번 지출에서 박지훈님을 뺐습니다. 새 부담액: 김민수 18,000원, 이서연 18,000원
> moim settle recur-add 5 김민수 50000 "김민수;이서연" --start 2026-12 --memo "세미나실 월세"
반복 지출 1번을 등록했습니다: 매월 5일 김민수 50,000원 (2026-12부터)
> moim settle recur-run --until 2026-12-31    # 아직 만들지 않은 달만 만듦(그달에 없는 날은 말일)
47번 2026-12-05 김민수 50,000원 세미나실 월세
> moim settle lock --month 2026-11            # 잔액 합이 0일 때만 확정
정산을 확정했습니다: 2026-11-01 ~ 2026-11-30
이 기간의 지출은 이제 추가·수정·삭제·되살리기를 할 수 없습니다
> moim exp edit 1 --amount 1
오류: 확정된 기간의 지출은 수정할 수 없습니다: 2026-11-05
```

보고서 합계(1,548,900원)와 정산 표의 낸 돈 합계는 언제나 같습니다(둘 다 같은 기간 조회를 거칩니다).

### 예산·회비 `budget`

```
> moim budget status --month 2026-11
2026-11 예산 1,500,000원 / 지출 1,548,900원
예산을 48,900원 넘었습니다
  식비: 예산 800,000원 / 지출 946,000원 / 남은 금액 -146,000원 (초과)
…
> moim budget table --month 2026-11           # 예산 대비 실제(예산 없는 분류는 예산 0)
2026-11 예산 대비 실제
분류       예산       실제      차이
----  ---------  ---------  --------
식비    800,000    946,000  -146,000
…
전체  1,500,000  1,548,900   -48,900
> moim budget forecast --month 2026-11 --date 2026-11-15   # 오늘까지 지출 ÷ 지난 일수 × 그달 일수
2026-11 지금 속도라면 월말 지출 예상: 1,966,200원
> moim budget pay 최유진 20000 --date 2026-11-20
회비 입금을 기록했습니다: 7번 2026-11-20 최유진 20,000원
> moim budget unpaid --month 2026-11
오지민: 낸 회비 0원 / 모자란 금액 20,000원
> moim budget balance --until 2026-11-30      # 회비 입금 합계 - 지출 합계
2026-11-30까지 모임 통장 잔고: -1,408,900원
> moim budget import-bank sample/bank_202611.csv --treasurer 김민수   # 형식: docs/은행거래내역형식.md, 같은 거래는 두 번 넣지 않음
지출 0건, 회비 입금 0건, 중복이라 건너뜀 11건
…
```

### 가져오기·내보내기·백업 `io`

```
> moim io export-csv sample/nov.csv --month 2026-11      # 엑셀용 UTF-8(BOM). --category 로 분류만
내보냈습니다: sample/nov.csv (46건, 합계 1,548,900원)
> moim io export-json sample/nov.json --month 2026-11
내보냈습니다: sample/nov.json (46건, 합계 1,548,900원)
> moim io verify sample/nov.csv --month 2026-11          # 내보낸 파일 합계 = 기록 합계인지
일치합니다: 파일 합계 1,548,900원 = 기록 합계 1,548,900원
> moim io roundtrip sample/nov.csv --month 2026-11       # 지출마다 원래 기록과 똑같은지
똑같습니다: 지출 46건 모두 원래 기록과 같음
> moim io import in.csv --map "날짜=date;낸 사람=payer;금액=amount;참여자=members;메모=memo" --preview
미리 보기(utf-8-sig): 들어갈 줄 1개 - 2번 줄 (아직 넣지 않았습니다)
> moim io backup sample/all.json
백업했습니다: sample/all.json (지출 47건, 회원 7명)
> moim io restore sample/all.json             # 복원 직전 자료는 자동 백업에 남음
복원했습니다: sample/all.json (지출 47건, 회원 7명)
# 다른 모임 자료 합치기: moim io merge 다른모임.json   (data.json 형식의 회원·지출을 합침)
```

CSV는 UTF-8을 먼저 읽고 안 되면 CP949로 읽습니다(`--encoding`으로 지정 가능). `--preview`를 빼면 실제로 넣습니다.

## 5. 알아 둘 규칙과 문제 해결

- 금액은 원 단위 정수, 소수점은 사사오입. 기간은 시작일·끝일 포함. 삭제는 표시만 하고 합계·정산·보고서·내보내기에서 뺍니다(자세한 값: `docs/규약.md`).
- 잘못 입력하면 `오류: 이유` 한 줄이 나오고 종료 코드 1을 돌려주며, 자료 파일은 저장하지 않습니다.
- 자료 파일이 깨지면 `backup_dir`의 마지막 정상 백업으로 복구하고 안내합니다. 실행한 명령과 오류는 `log_dir`에 날짜별로 남습니다.

## 6. 개발자용

```
python -m compileall -q .                  # 문법 검사
python tools/check_imports.py              # 기능 파일끼리 불러 쓰면 실패
python -m unittest discover -s tests       # 테스트

moim/
  common/     공통 모듈. 규약 함수(rules, dates, money)와 공통 조회·기록 함수(queries, ledger, textfmt 등)
  features/   기능 6개(지출·분류·보고서·정산·예산·가져오기)의 실제 계산
  commands/   기능별 명령 묶음(member, exp, cat, report, settle, budget, io)
  cli.py      통합 실행 틀(설정·자료 읽기, 오류 안내, 로그, 복구)
tests/ · tools/   테스트 · check_imports.py, gen_data.py
docs/         규약.md, 공통모듈_함수규격.md(공통 함수 약속), 은행거래내역형식.md, 협업규칙합의문.md(팀 작업 규칙)
```
