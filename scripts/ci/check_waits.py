#!/usr/bin/env python3
"""브라우저 시험의 고정 대기를 막는다(파이썬의 sleep·시각은 ruff TID251 이 본다)."""

import re
import sys
from pathlib import Path

FIXED_WAIT = re.compile(r"\bwait_?[fF]or_?[tT]imeout\b")


def main() -> int:
    found = [
        f"{path}:{number}: 고정 대기 대신 expect 로 사건을 기다린다"
        for folder in ("tests", "vault")
        for path in sorted(Path(folder).rglob("*"))
        if path.suffix in {".py", ".js", ".html"}
        for number, line in enumerate(path.read_text().splitlines(), 1)
        if FIXED_WAIT.search(line)
    ]
    print("\n".join(found) or "고정 대기 없음")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
