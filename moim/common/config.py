"""설정 파일. 팀 공동 작업 "설정 파일" 담당이 항목을 채운다.

지금은 모임 이름과 자료 파일 위치만 있다. 공고문의 설정 파일 항목(명부 파일 위치, 총무, 예산, 분류별 예산,
1인당 월 회비, 경보 비율, 분류 규칙 파일, 백업·로그 폴더)을 DEFAULT 에 더한다.

설정 파일에 적은 값이 DEFAULT 를 덮는다. budget·dues 처럼 묶인 항목은 적은 키만 바꾸고 나머지는 기본값을 둔다.
PATH_KEYS 의 경로는 실행한 폴더가 아니라 설정 파일이 있는 폴더 기준이다.
"""

import copy
import json
import os

DEFAULT = {
    "group": "우리 모임",
    "data": "data.json",
    # 아래 키 이름은 config.example.json·각 기능이 읽는 이름과 같다.
    # None 은 "아직 정하지 않음": 쓰는 기능이 키가 없을 때와 똑같이 처리한다(예: 월 예산 없음 ValueError).
    "members_file": "members.txt",          # 명부 파일(member load)
    "rules": "rules.json",                  # 분류 규칙 파일(기능 2)
    "backup_dir": "backup",                 # 자동 백업 폴더(자료 파일 손상 대응)
    "log_dir": "logs",                      # 날짜별 로그 폴더(로그)
    "treasurer": None,                      # 총무(기능 5 은행 거래내역 출금의 낸 사람)
    "budget": {"monthly": None,             # 월 예산(원)
               "by_category": {}},          # 분류별 예산 {분류: 원}
    "dues": {"monthly": None},              # 1인당 월 회비(원)
    "warn_ratio": 0.8,                      # 예산 미리 경보 비율(공고문 "80% 초과")
}
# 설정 파일이 있는 폴더 기준으로 바꿀 경로 항목
PATH_KEYS = ("data", "members_file", "rules", "backup_dir", "log_dir")


def load(path="config.json"):
    cfg = copy.deepcopy(DEFAULT)
    base = os.path.dirname(os.path.abspath(path))
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:   # 메모장이 붙이는 BOM 이 있어도 읽는다
            user = json.load(f)
        if not isinstance(user, dict):
            raise ValueError(f"설정 파일은 {{키: 값}} 형식이어야 합니다: {path}")
        for key, value in user.items():
            if isinstance(value, dict) and isinstance(cfg.get(key), dict):
                cfg[key] = {**cfg[key], **value}   # budget 처럼 묶인 항목은 적은 키만 바꾼다
            else:
                cfg[key] = value
    for key in PATH_KEYS:
        if not isinstance(cfg[key], str) or not cfg[key].strip():
            raise ValueError(f"설정 파일의 {key} 는 경로 문자열이어야 합니다: {cfg[key]!r}")
        if not os.path.isabs(cfg[key]):
            cfg[key] = os.path.join(base, cfg[key])
    return cfg


def save_default(path="config.json"):
    if os.path.exists(path):
        raise FileExistsError(f"이미 있습니다: {path}")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(DEFAULT, f, ensure_ascii=False, indent=2)
