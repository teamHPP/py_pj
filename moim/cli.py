"""통합 실행 틀(최소판). 팀 공동 작업 "통합 실행" 담당이 완성한다.

지금 하는 일: 명령 묶음(moim/commands/*.py)을 붙이고, 설정을 읽고, 자료를 읽어 실행한 뒤 바뀌었으면 저장한다.
오류는 "오류: 이유" 한 줄로 안내하고 종료 코드 1 을 돌려준다. init 은 기본 설정 파일을 만든다.
실행한 명령과 오류는 설정의 log_dir 에 날짜별 로그(log.get_logger)로 남긴다(담당: 김정빈).
더할 일: 자료 파일이 깨졌을 때 복구 안내.
"""

import argparse
import os
import sys

from .commands import budget, categorize, expenses, members, report, settle, transfer_io
from .common import config as cfgmod
from .common import log
from .common.store import Store

COMMANDS = [members, expenses, categorize, report, settle, budget, transfer_io]


def period_args(sp):
    sp.add_argument("--month", help="YYYY-MM")
    sp.add_argument("--start", help="YYYY-MM-DD")
    sp.add_argument("--end", help="YYYY-MM-DD")


def build_parser():
    p = argparse.ArgumentParser(prog="moim", description="모임 회비·지출 정산 도구")
    p.add_argument("--config", default="config.json", help="설정 파일 경로")
    sub = p.add_subparsers(dest="group", required=True)
    sub.add_parser("init", help="기본 설정 파일 만들기(--config 경로, 이미 있으면 덮어쓰지 않음)")
    for mod in COMMANDS:
        mod.add_parser(sub, period_args)
    return p


def run(args, cfg, store, out=print):
    for mod in COMMANDS:
        if mod.GROUP == args.group:
            return mod.run(getattr(args, "cmd", None), args, cfg, store, out)
    raise ValueError(f"모르는 명령입니다: {args.group}")


def main(argv=None, out=None, err=None):
    """명령 하나를 실행하고 종료 코드를 돌려준다. 성공 0, 오류 1.

    - out: 결과 한 줄을 받는 함수(없으면 화면), err: 오류 안내를 받는 함수(없으면 표준 오류)
    - 잘못된 입력·파일 문제(ValueError·OSError)와 아직 만들지 않은 기능(NotImplementedError)은
      Traceback 대신 "오류: 이유" 한 줄로 알리고 1 을 돌려준다. 이때 자료 파일은 저장하지 않는다
    - 설정을 읽은 뒤에는 실행한 명령("명령: …")과 오류("오류: …")를 log_dir 의 날짜별 로그에 남긴다.
      설정을 읽기 전(init, 설정 파일 오류)에는 로그 폴더를 모르므로 남기지 않는다
    """
    out = out or safe_print
    err = err or (lambda text: safe_print(text, sys.stderr))
    argv = sys.argv[1:] if argv is None else list(argv)
    args = build_parser().parse_args(argv)
    logger = None
    try:
        if args.group == "init":
            init(args.config, out)
            return 0
        cfg = cfgmod.load(args.config)
        logger = log.get_logger(cfg.get("log_dir"))
        logger.info("명령: %s", " ".join(argv))
        store = Store(cfg["data"]).load()
        if run(args, cfg, store, out):
            store.save()
    except (ValueError, OSError, NotImplementedError) as exc:
        reason = error_reason(exc)
        if logger is not None:
            logger.error("오류: %s", reason)
        err(f"오류: {reason}")
        return 1
    return 0


def init(path, out):
    """기본 설정 파일(config.DEFAULT)을 path 에 만든다. 폴더가 없으면 만들고, 파일이 이미 있으면 덮어쓰지 않는다.

    자료 파일은 만들지 않는다(첫 명령을 실행할 때 생긴다). 정하지 않은 값(None)을 채우라고 안내한다.
    """
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.exists(path):
        os.makedirs(folder, exist_ok=True)
    cfgmod.save_default(path)   # 이미 있으면 FileExistsError("이미 있습니다: 경로")
    out(f"설정 파일을 만들었습니다: {path}")
    out("월 예산(budget.monthly), 1인당 월 회비(dues.monthly), 총무(treasurer)를 채운 뒤 쓰십시오")


def error_reason(exc):
    """예외를 사용자에게 보여 줄 한 줄 이유로 바꾼다."""
    if isinstance(exc, FileExistsError):
        return f"{exc} (덮어쓰지 않습니다)" if exc.filename is None else f"이미 있습니다: {exc.filename}"
    if isinstance(exc, FileNotFoundError):
        return f"파일이 없습니다: {exc.filename}"
    if isinstance(exc, PermissionError):
        return f"파일에 접근할 수 없습니다: {exc.filename}"
    if isinstance(exc, OSError):
        return f"파일을 읽거나 쓸 수 없습니다: {exc.filename or exc.strerror or exc}"
    if isinstance(exc, NotImplementedError):
        return f"아직 만들지 않은 기능입니다: {exc}"
    return " ".join(str(exc).split()) or type(exc).__name__


def safe_print(text, stream=None):
    """콘솔이 표시하지 못하는 글자(예: CP949 콘솔의 —)는 ? 로 바꿔 출력한다(UnicodeEncodeError 로 멈추지 않게)."""
    stream = stream or sys.stdout
    try:
        print(text, file=stream)
    except UnicodeEncodeError:
        encoding = getattr(stream, "encoding", None) or "utf-8"
        print(str(text).encode(encoding, "replace").decode(encoding), file=stream)
