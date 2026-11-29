"""기능 6. 가져오기·내보내기.

이 기능을 구현하려면 아래 공통 함수를 이 기능 담당자가 채운다(공통 모듈 병합 요청으로).
  - common/ledger.py duplicates — 같은 날·같은 사람·같은 금액 지출 찾기(공용: 기능 1)
  - common/dates.py month_key — 날짜의 달 이름(공용: 기능 3)
  - common/queries.py period_total — 기간 합계(공용: 기능 3·5)
  - common/csvio.py detect_encoding, read_csv_rows — 인코딩 판별과 CSV 읽기(공용: 기능 5의 은행 거래내역 가져오기)

아래 함수의 이름과 인자는 바꾸지 않는다(인수 테스트와 채점이 이 이름으로 실행된다).
필요하면 함수를 더 만들어도 된다. 다른 기능 파일은 불러 쓰지 않는다.
"""

import csv
import copy
import json
import os
import tempfile
from ..common import cliutil, dates, ledger, money
from ..common.csvio import detect_encoding, read_csv_rows  # noqa: F401
from ..common.queries import active_members, category_of, expenses_in, is_locked, period_total
from ..common.store import Store

# CSV 열 순서. 열 이름은 지출 필드 이름 그대로 써서 다시 읽을 때(read_csv_rows) 연결 없이 읽히게 한다.
CSV_FIELDS = ["id", "date", "payer", "amount", "members", "weights", "category", "memo"]


def _selected(store, start, end, category):
    """내보낼 지출: expenses_in 으로 기간을 고르고(삭제 제외), category 가 있으면 category_of 로 거른다.

    category 는 category_of 와 같은 방식으로 다듬는다(앞뒤 공백 제거, 빈 문자열은 "미분류").
    """
    if category is not None and not isinstance(category, str):
        raise ValueError(f"분류는 문자열이나 None이어야 합니다: {category!r}")
    items = expenses_in(store, start, end)
    if category is None:
        return items
    want = category_of({"category": category})
    return [e for e in items if category_of(e) == want]


def _summary(items):
    return len(items), sum(e["amount"] for e in items)


def _csv_row(e):
    weights = e.get("weights")
    return {
        "id": e["id"],
        "date": e["date"],
        "payer": e["payer"],
        "amount": e["amount"],
        "members": ";".join(e.get("members", [])),
        "weights": ";".join(f"{name}={w}" for name, w in weights.items()) if weights else "",
        "category": e.get("category") or "",
        "memo": e.get("memo", ""),
    }


def export_csv(store, path, start=None, end=None, category=None):
    """CSV 로 내보낸다(엑셀에서 한글이 깨지지 않게 UTF-8 BOM). 돌려주는 값: (건수, 합계)

    - 열: CSV_FIELDS. 참여자는 "김민수;이서연", 비율은 "김민수=2;이서연=1"(명령행 인자와 같은 형식)
    - 맞는 지출이 없어도 머리글만 있는 파일을 만들고 (0, 0)
    """
    items = _selected(store, start, end, category)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        for e in items:
            w.writerow(_csv_row(e))
    return _summary(items)


def export_json(store, path, start=None, end=None, category=None):
    """JSON 으로 내보낸다(UTF-8, 한글 그대로). 지출 dict 목록을 그대로 쓴다. 돌려주는 값: (건수, 합계)"""
    items = _selected(store, start, end, category)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return _summary(items)


def _amount(value, where):
    """파일에서 읽은 금액 하나. 원 단위 정수가 아니거나 1원 미만이면 ValueError(위치 포함)."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{where}: 금액이 없거나 잘못되었습니다: {value!r}")
    try:
        amount = money.to_won(value)
    except ValueError:
        raise ValueError(f"{where}: 금액 형식이 잘못되었습니다: {value!r}") from None
    if amount < 1:
        raise ValueError(f"{where}: 금액은 1원 이상이어야 합니다: {value!r}")
    return amount


def _csv_amounts(path):
    _, rows = read_csv_rows(path)
    amounts = []
    for line, row in rows:
        if "amount" not in row:
            raise ValueError(f"CSV에 amount 열이 없습니다: {path}")
        if None in row or None in row.values():
            raise ValueError(f"{line}번 줄: 열 수가 머리글과 다릅니다")
        amounts.append(_amount(row["amount"], f"{line}번 줄"))
    return amounts


def _load_json_items(path):
    """export_json 이 쓴 파일 → 지출 dict 목록. 모양이 틀리면 ValueError."""
    with open(path, encoding="utf-8-sig") as f:
        try:
            items = json.load(f)
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON 형식이 잘못되었습니다: {exc}") from None
    if not isinstance(items, list):
        raise ValueError("JSON 파일은 지출 목록([...])이어야 합니다")
    for i, e in enumerate(items, 1):
        if not isinstance(e, dict):
            raise ValueError(f"{i}번째 지출: 지출은 객체({{...}})여야 합니다")
    return items


def _json_amounts(path):
    return [_amount(e.get("amount"), f"{i}번째 지출") for i, e in enumerate(_load_json_items(path), 1)]


def file_total(path):
    """내보낸 파일의 금액 합계와 건수.

    - 돌려주는 값: (합계, 건수)
    - 확장자가 .json 이면 JSON(export_json 형식), 아니면 CSV(export_csv 형식, read_csv_rows 로 읽음)
    - 머리글만 있는 CSV·빈 목록 JSON 은 (0, 0)
    - amount 열이 없음, 열 수가 다른 줄, 1원 미만이나 숫자가 아닌 금액, JSON 모양 오류는 ValueError(줄 번호 포함)
    - 파일이 없거나 읽을 수 없으면 OSError 그대로
    """
    if os.fspath(path).lower().endswith(".json"):
        amounts = _json_amounts(path)
    else:
        amounts = _csv_amounts(path)
    return sum(amounts), len(amounts)


def verify_export(store, path, start=None, end=None, category=None):
    """내보낸 파일 합계가 원래 기록 합계와 같은가. 돌려주는 값: (같은가, 파일 합계, 기록 합계)

    - 기록 합계는 공통 조회 함수로 센다: 분류를 고르지 않으면 period_total(19),
      분류를 고르면 규격 19 주의대로 expenses_in 결과를 category_of 로 걸러 더한다(_selected)
    """
    file_sum, _ = file_total(path)
    if category is None:
        total = period_total(store, start, end)
    else:
        _, total = _summary(_selected(store, start, end, category))
    return file_sum == total, file_sum, total


def export_count(store, start=None, end=None, category=None):
    """내보낼 때와 같은 기준으로 고른 기록의 건수(io verify 명령이 파일 건수와 함께 보여 준다)."""
    return len(_selected(store, start, end, category))


def _file_id(value, where):
    try:
        eid = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{where}: 지출 번호(id)가 잘못되었습니다: {value!r}") from None
    if eid < 1:
        raise ValueError(f"{where}: 지출 번호(id)가 잘못되었습니다: {value!r}")
    return eid


def _file_records(path):
    """내보낸 파일 → [(번호, 비교할 값)]. CSV 는 CSV_FIELDS 열의 글자, JSON 은 지출 dict 그대로."""
    if os.fspath(path).lower().endswith(".json"):
        return [(_file_id(e.get("id"), f"{i}번째 지출"), e) for i, e in enumerate(_load_json_items(path), 1)]
    _, rows = read_csv_rows(path)
    if rows and "id" not in rows[0][1]:
        raise ValueError(f"CSV에 id 열이 없습니다(export_csv 로 내보낸 파일이어야 합니다): {path}")
    records = []
    for line, row in rows:
        if None in row or None in row.values():
            raise ValueError(f"{line}번 줄: 열 수가 머리글과 다릅니다")
        records.append((_file_id(row["id"], f"{line}번 줄"), {k: row.get(k) for k in CSV_FIELDS}))
    return records


def roundtrip_check(store, path, start=None, end=None, category=None):
    """내보낸 파일을 다시 읽어 원래 기록과 똑같은지 대조. 다른 번호 목록을 돌려준다(비어 있으면 같음).

    - 원래 기록은 내보낼 때와 같은 기준(_selected: expenses_in + category_of, 삭제 제외)으로 고른다
    - CSV 는 export_csv 가 쓰는 글자(_csv_row)와 열마다, JSON 은 export_json 이 쓰는 지출 dict 전체와 비교한다
    - 다른 번호: 내용이 다른 지출, 기록에만 있는 지출, 파일에만 있는 번호, 파일 안에서 겹친 번호. 오름차순
    - 확장자가 .json 이면 JSON, 아니면 CSV(read_csv_rows 로 읽어 UTF-8·CP949 모두 읽음)
    - id 열·값이 잘못된 파일, 열 수가 다른 줄, JSON 모양 오류는 ValueError. 파일이 없으면 OSError
    """
    is_json = os.fspath(path).lower().endswith(".json")
    expected = {}
    for e in _selected(store, start, end, category):
        if is_json:
            expected[e["id"]] = json.loads(json.dumps(e, ensure_ascii=False))   # 파일에 쓴 모양 그대로
        else:
            expected[e["id"]] = {k: "" if v is None else str(v) for k, v in _csv_row(e).items()}
    seen, differ = set(), set()
    for eid, record in _file_records(path):
        if eid in seen or expected.get(eid) != record:
            differ.add(eid)
        seen.add(eid)
    differ |= set(expected) - seen
    return sorted(differ)


IMPORT_REQUIRED = ("date", "payer", "amount")


def _import_row(store, row):
    """CSV 한 줄 → (date, payer, 원 금액, members, weights, memo, category). 잘못되면 이유를 담은 ValueError.

    - members 칸이 없거나 비어 있으면 그날의 회원 전원(규약 4, active_members)
    - members 는 "이름;이름2", weights 는 "이름=비율;…"(export_csv·명령행 인자와 같은 형식, cliutil 로 해석)
    - 빈 분류칸은 None(category_of 가 "미분류"로 읽는다)
    """
    if None in row or None in row.values():
        raise ValueError("열 수가 머리글과 다릅니다")
    day = dates.fmt(row["date"])
    payer = row["payer"].strip()
    members = cliutil._members(row.get("members") or "") or active_members(store, day)
    try:
        weights = cliutil._weights((row.get("weights") or "").strip())
    except ValueError:
        raise ValueError(f"비율 형식이 잘못되었습니다(이름=비율;…): {row.get('weights')!r}") from None
    day, amount = ledger.validate(store, day, payer, row["amount"], members, weights)
    category = (row.get("category") or "").strip() or None
    return day, payer, amount, members, weights, row.get("memo") or "", category


def import_csv(store, path, mapping=None, encoding=None, preview=False):
    """CSV 지출을 가져온다. 돌려주는 값: {"encoding", "added": [번호], "duplicates": [줄 번호], "errors": [(줄 번호, 오류)]}
    preview=True 면 실제로 넣지 않고 검사만 한다. 이때 added 에는 들어갈 줄 번호가 담긴다.

    - 읽기는 read_csv_rows(mapping: {파일 열 이름: 필드 이름}, 인코딩 판별 포함), 검사는 ledger.validate,
      넣기는 ledger.insert(action="import"). 지출 번호는 새로 매기고 파일의 id 열은 쓰지 않는다
    - 오류 줄은 건너뛰고 나머지는 넣는다. 파일에 date·payer·amount 열이 없으면 ValueError(아무것도 넣지 않음)
    - 중복 줄은 넣지 않고 줄 번호를 duplicates 에 담는다. 같은 날·같은 낸 사람·같은 금액의 지출이
      이미 있거나(ledger.duplicates, 삭제된 지출 제외) 파일의 앞줄과 같으면 중복이다. 오류 검사가 먼저다
    - 미리 보기(preview=True): 저장 대신 ledger.validate 로 검사만 하고 Store 는 전혀 바꾸지 않는다.
      같은 파일을 실제로 가져올 때와 같은 줄이 added(줄 번호)·duplicates·errors 로 나온다
    """
    if not isinstance(preview, bool):
        raise ValueError(f"preview 는 True 나 False 여야 합니다: {preview!r}")
    used, rows = read_csv_rows(path, mapping, encoding)
    missing = [f for f in IMPORT_REQUIRED if rows and f not in rows[0][1]]
    if missing:
        raise ValueError(f"CSV에 필요한 열이 없습니다: {', '.join(missing)} (mapping 으로 열 이름을 연결하십시오)")
    result = {"encoding": used, "added": [], "duplicates": [], "errors": []}
    seen = set()   # 파일 안에서 이미 나온 (날짜, 낸 사람, 금액)
    for line, row in rows:
        try:
            day, payer, amount, members, weights, memo, category = _import_row(store, row)
        except ValueError as exc:
            result["errors"].append((line, str(exc)))
            continue
        key = (day, payer, amount)
        if key in seen or ledger.duplicates(store, day, payer, amount):
            result["duplicates"].append(line)
            continue
        seen.add(key)
        if preview:                      # 넣지 않고 들어갈 줄 번호만 적는다(_import_row 가 validate 검사까지 함)
            result["added"].append(line)
            continue
        try:
            e = ledger.insert(store, day, payer, amount, members, memo, weights, category, action="import")
        except ValueError as exc:
            result["errors"].append((line, str(exc)))
            continue
        result["added"].append(e["id"])
    return result


def _same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _check_backup_path(store, path):
    """전체 백업 파일 경로 검사. 자동 백업(Store.save·backups·recover, 자료 파일 손상 대응)과 섞이지 않게
    주 자료 파일, 자동 백업 폴더 안, 자동 백업과 같은 이름 모양(<자료파일명>.*.bak)은 거부한다(함수 규격 13절)."""
    if not isinstance(path, (str, os.PathLike)) or not os.fspath(path):
        raise ValueError(f"백업 파일 경로가 잘못되었습니다: {path!r}")
    target = os.path.abspath(path)
    if _same_path(target, store.path):
        raise ValueError(f"자료 파일 자체에는 백업할 수 없습니다: {target}")
    auto_dir = os.path.normcase(os.path.abspath(store.backup_dir))
    folder = os.path.normcase(os.path.dirname(target))
    if folder == auto_dir or folder.startswith(auto_dir + os.sep):
        raise ValueError(f"자동 백업 폴더 안에는 백업할 수 없습니다(자동 백업과 섞지 않음): {target}")
    name = os.path.basename(target)
    if name.startswith(os.path.basename(os.path.abspath(store.path)) + ".") and name.lower().endswith(".bak"):
        raise ValueError(f"자동 백업과 같은 모양의 이름은 쓸 수 없습니다(<자료파일명>.*.bak): {name}")
    return target


def backup_all(store, path):
    """전체 자료 백업. 사용자가 정한 파일에 자료 전체를 쓴다. 돌려주는 값: 백업한 지출 건수(삭제 표시 포함)

    - 자료 파일(data.json)과 같은 JSON 형식으로 store.data 의 모든 항목(모르는 키 포함)을 그대로 쓴다.
      그래서 restore_all 로 되돌리거나 merge 로 다른 모임에 합칠 수 있다
    - 같은 폴더의 임시 파일에 다 쓴 뒤 바꿔 끼운다(쓰다 멈춰도 원래 파일은 그대로). Store.save 는 자동 백업을
      남기므로 쓰지 않는다. 주 자료 파일·자동 백업 폴더 안·<자료파일명>.*.bak 이름은 ValueError(13절 "섞지 않는다")
    - Store 는 바꾸지 않는다. 폴더가 없거나 쓸 수 없으면 OSError
    """
    target = _check_backup_path(store, path)
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(target) + ".", suffix=".tmp",
                               dir=os.path.dirname(target))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(store.data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return len(store.data["expenses"])


_EXPENSE_DEFAULTS = {"deleted": False, "weights": None, "category_fixed": False, "recurring_id": None}


def _same_expense(a, b):
    """함수 규격 1장: 없는 deleted·weights·category_fixed·recurring_id 는 기본값으로 읽고 비교한다."""
    return dict(_EXPENSE_DEFAULTS, **a) == dict(_EXPENSE_DEFAULTS, **b)


def _restore_plan(store, backup):
    """복원으로 바뀌는 지출 [(번호, action, 바꾸기 전, 바꾼 뒤)]. 규약 6·6-1·A3 를 어기면 ValueError(아무것도 안 바꿈)."""
    lock_key = lambda locks: sorted((str(l.get("start")), str(l.get("end"))) for l in locks if isinstance(l, dict))
    if lock_key(store.data.get("locks", [])) != lock_key(backup.get("locks", [])):
        raise ValueError("확정 기간(locks)이 지금 자료와 백업에서 달라 복원할 수 없습니다(규약 6)")
    locked_moves = lambda d: sorted(json.dumps(t, sort_keys=True, ensure_ascii=False) for t in d.get("transfers", [])
                                    if isinstance(t, dict) and is_locked(store, t.get("date")))
    if locked_moves(store.data) != locked_moves(backup):   # 확정한 정산 결과(잔액)가 바뀌지 않게
        raise ValueError("확정 기간의 송금 기록(transfers)이 지금 자료와 백업에서 달라 복원할 수 없습니다")
    now = {e["id"]: e for e in store.data["expenses"]}
    old = {e["id"]: e for e in backup["expenses"] if isinstance(e, dict) and "id" in e}
    extra = sorted(set(old) - set(now))
    if extra:   # 같은 모임이면 지출은 지워지지 않아(규약 6-1) 이런 번호가 없다
        raise ValueError(f"지금 자료에 없는 지출 번호가 백업에 있습니다: {extra} (다른 모임 자료는 io merge 로 합치십시오)")
    plan = []
    for eid, before in now.items():
        after = copy.deepcopy(old[eid]) if eid in old else dict(before, deleted=True)   # 백업 뒤에 생긴 지출은 삭제 표시만
        if _same_expense(before, after):
            continue
        for day in (before.get("date"), after.get("date")):
            if is_locked(store, day):
                raise ValueError(f"{eid}번 지출은 확정된 기간({day})이라 복원으로 바꿀 수 없습니다(규약 6)")
        was, will = before.get("deleted", False), after.get("deleted", False)
        action = "restore" if was and not will else "delete" if will and not was else "edit"
        plan.append((eid, action, copy.deepcopy(before), after))
    return plan


def restore_all(store, path):
    """전체 자료 복원. 백업 파일의 자료로 store.data 전체를 바꾼다. 돌려주는 값: 복원한 지출 건수(삭제 표시 포함)

    - 백업 파일은 공통 모듈 Store 로 읽어 자료 파일 형식을 검사한다(없는 새 항목은 기본값으로 채움, 모르는 키는 그대로)
    - 파일이 없으면 OSError, 자료 파일 형식이 아니면 ValueError. 이때 지금 자료는 하나도 바꾸지 않는다
    - 디스크 저장은 명령 쪽(통합 실행)이 Store.save 로 한다. 그때 복원 직전 자료가 자동 백업으로 남는다
    - 규약 6: 확정 기간이 다르거나 확정 기간의 지출(그 기간으로 옮겨지는 것 포함)·송금 기록이 바뀌면 ValueError
    - 규약 6-1·7: 지출은 지우지 않는다. 백업 뒤에 생긴 지출은 삭제 표시만 하고, 백업에만 있는 번호는 ValueError.
      이력(history)은 덮어쓰지 않고, 바뀐 지출마다 Store.record 로 A3 의 action(edit·delete·restore)을 남긴다
    - 명부·회비 입금·송금·반복 지출 등 다른 항목은 백업대로. next_id 는 지금과 백업 중 큰 값(번호를 다시 쓰지 않게)
    """
    if not isinstance(path, (str, os.PathLike)) or not os.fspath(path):
        raise ValueError(f"백업 파일 경로가 잘못되었습니다: {path!r}")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"복원할 백업 파일이 없습니다: {path}")
    try:
        backup = Store(path).load().data
    except json.JSONDecodeError as exc:
        raise ValueError(f"자료 파일 형식이 아닙니다(JSON 오류): {exc}") from None
    plan = _restore_plan(store, backup)
    changed = {eid: after for eid, _, _, after in plan}
    data = copy.deepcopy(backup)
    data["expenses"] = [changed.get(e["id"], e) for e in store.data["expenses"]]
    data["history"] = store.data["history"]
    data["locks"] = store.data["locks"]
    data["next_id"] = max(store.data["next_id"], backup["next_id"])
    store.data = data
    for eid, action, before, after in plan:
        store.record(action, eid, before, after)
    return len(backup["expenses"])


def _merge_member(m):
    """다른 모임 명부의 회원 한 명 → {"name", "joined", "left"}. 잘못되면 ValueError."""
    if not isinstance(m, dict) or not isinstance(m.get("name"), str) or not m["name"].strip():
        raise ValueError(f"회원 자료가 잘못되었습니다: {m!r}")
    joined = dates.fmt(m.get("joined"))
    left = dates.fmt(m["left"]) if m.get("left") is not None else None
    if left is not None and left < joined:
        raise ValueError(f"탈퇴일이 가입일보다 빠릅니다: {m['name']} {left} < {joined}")
    return {"name": m["name"].strip(), "joined": joined, "left": left}


def merge_detail(store, other_path):
    """다른 모임 자료를 합치고 결과를 자세히 돌려준다. merge 가 이 함수를 쓴다(io merge 명령이 결과를 보여 준다).

    돌려주는 값: {"added": [새 지출 번호], "members": [새로 더한 이름], "duplicates": [다른 모임 지출 번호],
                 "errors": [(다른 모임 지출 번호 또는 회원 이름, 이유)]}
    - other_path 는 자료 파일(data.json)과 같은 형식. 없으면 OSError, 자료 파일 형식이 아니면 ValueError(아무것도 안 바꿈)
    - 회원: 이 모임 명부에 없는 이름만 더한다(이미 있는 사람의 가입일·탈퇴일은 바꾸지 않는다). 잘못된 회원은 errors
    - 지출: 삭제 표시된 지출은 빼고, 날짜·번호 순으로 ledger.validate 검사 뒤 ledger.insert(action="merge")
      같은 날·같은 낸 사람·같은 금액의 지출이 이미 있거나(ledger.duplicates) 앞에서 합친 것과 같으면 duplicates
    - 잘못된 지출(명부·회원 기간·잠긴 기간·금액 등)은 건너뛰고 errors 에 이유를 담는다. 나머지는 합친다
      (기능 1 여러 줄 입력·기능 5 은행 거래내역 가져오기와 같은 방식)
    """
    if not os.path.isfile(other_path):
        raise FileNotFoundError(f"합칠 자료 파일이 없습니다: {other_path}")
    try:
        other = Store(other_path).load().data
    except json.JSONDecodeError as exc:
        raise ValueError(f"자료 파일 형식이 아닙니다(JSON 오류): {exc}") from None
    result = {"added": [], "members": [], "duplicates": [], "errors": []}
    for m in other["members"]:
        try:
            m = _merge_member(m)
        except ValueError as exc:
            name = m.get("name") if isinstance(m, dict) else m
            result["errors"].append((f"회원 {name!r}", str(exc)))
            continue
        if store.member(m["name"]) is None:
            store.data["members"].append(m)
            result["members"].append(m["name"])
    items = [e for e in other["expenses"] if isinstance(e, dict) and not e.get("deleted", False)]
    items.sort(key=lambda e: (str(e.get("date")), str(e.get("id"))))
    for e in items:
        try:
            day, amount = ledger.validate(store, e.get("date"), e.get("payer"), e.get("amount"),
                                          e.get("members"), e.get("weights"))
            if ledger.duplicates(store, day, e["payer"], amount):
                result["duplicates"].append(e.get("id"))
                continue
            new = ledger.insert(store, day, e["payer"], amount, e["members"], e.get("memo") or "",
                                e.get("weights"), e.get("category"), action="merge")
        except (ValueError, KeyError, TypeError) as exc:
            result["errors"].append((e.get("id"), str(exc)))
            continue
        result["added"].append(new["id"])
    return result


def merge(store, other_path):
    """다른 모임 자료(백업 파일)의 회원·지출을 합친다. 지출 번호는 새로 매긴다. 돌려주는 값: 합친 지출 수

    - 규칙과 건너뛰는 경우는 merge_detail 과 같다(중복·삭제된 지출·잘못된 지출은 합치지 않는다)
    """
    return len(merge_detail(store, other_path)["added"])
