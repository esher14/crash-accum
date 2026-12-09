"""무매 엔진 복사본이 원본(공개 저장소 esher14/mumae-v4-backtester의 main)과 같은지 확인한다.

    python scripts/check_engine_copy.py

이 저장소의 engine_copy/(rules.py·engine.py·data.py)와 viz/(rules.js·engine.js)는 무매 엔진을 손으로 복사한 것이다.
계산 규칙은 rules.py/rules.js에만 있다(무매 저장소 RULES_SHA256 지문). engine 쪽은 백테스트 반복·표시 코드.
원본이 바뀌었는데 복사를 잊으면 오류 없이 옛 규칙으로 계산하므로, 내용 지문(SHA-256)을 비교해 알린다.
- 비교 대상은 깃허브에 push된 원본이다. 순서: 무매 push → 이 저장소 사본 복사·시험·push.
- 줄바꿈(CRLF/LF) 차이는 무시한다(윈도 체크아웃 설정에 따라 달라지므로).
- 다르면 종료 코드 1. 원본을 받지 못하면(인터넷 문제) 확인을 건너뛰고 종료 코드 0.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = "https://raw.githubusercontent.com/esher14/mumae-v4-backtester/main"
PAIRS = {  # 이 저장소 사본 → 무매 저장소 원본
    "engine_copy/rules.py": "mubae/rules.py",
    "engine_copy/engine.py": "mubae/engine.py",
    "engine_copy/data.py": "mubae/data.py",
    "viz/rules.js": "app/rules.js",
    "viz/engine.js": "app/engine.js",
}


def digest(b: bytes) -> str:
    return hashlib.sha256(b.replace(b"\r\n", b"\n")).hexdigest()


def main():
    bad = 0
    for copy, orig in PAIRS.items():
        try:
            req = urllib.request.Request(f"{RAW}/{orig}", headers={"User-Agent": "engine-copy-check"})
            with urllib.request.urlopen(req, timeout=30) as r:
                want = digest(r.read())
        except Exception as e:
            print(f"건너뜀 {copy}: 원본을 받지 못함 ({e})")
            continue
        got = digest((ROOT / copy).read_bytes())
        if got == want:
            print(f"같음   {copy} = 무매 {orig}")
        else:
            bad += 1
            print(f"다름   {copy} ≠ 무매 {orig}  → 원본을 복사하고 test_live_js.py·test_accum_js.py를 돌릴 것")
    if bad:
        print(f"::error::무매 엔진 복사본 {bad}개가 원본과 다릅니다")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
