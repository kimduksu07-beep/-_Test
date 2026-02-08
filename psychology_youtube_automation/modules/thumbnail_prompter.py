"""
모듈 4: 썸네일 프롬프트 생성 엔진 (thumbnail_prompter.py)
=========================================================
선택된 주제와 스크립트를 입력받아
나노바나나프로용 썸네일 이미지 프롬프트 3가지 안을 생성하는 모듈입니다.

파이프라인 위치: Step 4 (이미지 프롬프트 생성 직후)
역할:
  - prompts/thumbnail_prompt.txt 템플릿 로드 및 플레이스홀더 치환
  - Claude API로 썸네일 프롬프트 3안 생성
  - 결과를 터미널에 출력하고 텍스트로 반환

사용법:
    from modules.thumbnail_prompter import run
    result = run(selected_topic, script_text)
    # result = "썸네일 안 1 (호기심 유발형):\n  ..."
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Optional

# ── 프로젝트 루트를 sys.path에 추가 ──
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from config import cfg


# ============================================
# 상수
# ============================================
MAX_RETRIES = 3           # API 호출 실패 시 최대 재시도 횟수
RETRY_DELAY = 5           # 재시도 간 대기 시간 (초)
API_MAX_TOKENS = 4096     # 썸네일 응답용 max_tokens
SCRIPT_SUMMARY_MAX = 800  # 스크립트 요약 최대 글자 수


# ============================================
# 유틸리티: Anthropic 클라이언트 생성
# ============================================
def _create_client():
    """Anthropic SDK 클라이언트 생성. 키 미설정/SDK 미설치 시 안내 후 종료."""
    api_key = cfg.ai.api_key

    if not api_key or api_key == "your-api-key-here":
        print()
        print("=" * 50)
        print("[오류] AI API 키가 설정되지 않았습니다.")
        print()
        print("설정 방법 (둘 중 하나):")
        print("  1. 환경변수:  export AI_API_KEY='sk-ant-...'")
        print("  2. config.py: AIConfig.api_key 값을 직접 수정")
        print("=" * 50)
        sys.exit(1)

    try:
        from anthropic import Anthropic
    except ImportError:
        print()
        print("=" * 50)
        print("[오류] anthropic 패키지가 설치되지 않았습니다.")
        print("  pip install anthropic")
        print("=" * 50)
        sys.exit(1)

    return Anthropic(api_key=api_key)


# ============================================
# 유틸리티: 스크립트 요약 생성
# ============================================
def _make_script_summary(script: str) -> str:
    """
    썸네일 프롬프트에 삽입할 스크립트 요약을 생성합니다.
    전체 스크립트에서 앞부분(후킹+맥락)을 중심으로 발췌합니다.

    Args:
        script: 전체 스크립트 텍스트

    Returns:
        str: 요약 텍스트 (최대 SCRIPT_SUMMARY_MAX자)
    """
    # [참고문헌] 이후 제거
    ref_idx = script.find("[참고문헌]")
    body = script[:ref_idx].strip() if ref_idx > 0 else script.strip()

    if len(body) <= SCRIPT_SUMMARY_MAX:
        return body

    # 앞부분 발췌 + 말줄임
    truncated = body[:SCRIPT_SUMMARY_MAX].rsplit("\n", 1)[0]
    return truncated + "\n\n... (이하 생략)"


# ============================================
# 1. 프롬프트 로드 및 플레이스홀더 치환
# ============================================
def _load_prompt(selected_topic: str, script: str) -> str:
    """
    prompts/thumbnail_prompt.txt를 읽어와 플레이스홀더를 치환합니다.

    치환 대상:
      - {selected_topic}  : 영상 주제
      - {style_anchor}    : 스타일 앵커
      - {accent_color}    : 악센트 컬러
      - {script_summary}  : 스크립트 요약

    Args:
        selected_topic: 선택된 주제
        script: 전체 스크립트 텍스트

    Returns:
        str: 완성된 프롬프트
    """
    template_path = cfg.paths.thumbnail_prompt

    if not template_path.exists():
        print(f"[오류] 썸네일 프롬프트 템플릿을 찾을 수 없습니다: {template_path}")
        sys.exit(1)

    template = template_path.read_text(encoding="utf-8")

    prompt = template.format(
        selected_topic=selected_topic,
        style_anchor=cfg.style.style_anchor,
        accent_color=cfg.style.accent_color,
        script_summary=_make_script_summary(script),
    )

    return prompt


# ============================================
# 2. Claude API로 썸네일 프롬프트 생성
# ============================================
def generate_thumbnail_prompts(selected_topic: str, script: str) -> str:
    """
    Claude API를 호출하여 썸네일 프롬프트 3가지 안을 생성합니다.
    실패 시 최대 MAX_RETRIES회 재시도합니다.

    Args:
        selected_topic: 선택된 주제 문자열
        script: 전체 스크립트 텍스트

    Returns:
        str: 썸네일 프롬프트 3안 텍스트

    Raises:
        SystemExit: 모든 재시도 실패 시
    """
    prompt = _load_prompt(selected_topic, script)
    client = _create_client()

    print()
    print(f"[썸네일] Claude ({cfg.ai.model})에 썸네일 프롬프트 생성 요청 중...")
    print(f"[썸네일] 주제: {selected_topic}")
    print()

    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            message = client.messages.create(
                model=cfg.ai.model,
                max_tokens=API_MAX_TOKENS,
                messages=[{"role": "user", "content": prompt}],
            )

            response_text = message.content[0].text

            print(
                f"[썸네일] API 응답 완료 "
                f"(토큰: 입력 {message.usage.input_tokens:,}, "
                f"출력 {message.usage.output_tokens:,})"
            )

            return response_text

        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES:
                print(f"[썸네일] API 호출 실패 (시도 {attempt}/{MAX_RETRIES}): {e}")
                print(f"[썸네일] {RETRY_DELAY}초 후 재시도합니다...")
                time.sleep(RETRY_DELAY)
            else:
                print(f"[썸네일] API 호출 실패 (시도 {attempt}/{MAX_RETRIES}): {e}")

    # 모든 재시도 실패
    print()
    print("=" * 50)
    print("[오류] 썸네일 프롬프트 생성에 실패했습니다.")
    print(f"  마지막 에러: {last_error}")
    print()
    print("확인 사항:")
    print("  1. API 키가 올바른지 확인하세요")
    print("  2. 네트워크 연결을 확인하세요")
    print(f"  3. 모델명이 올바른지 확인하세요: {cfg.ai.model}")
    print("=" * 50)
    sys.exit(1)


# ============================================
# 3. 결과 터미널 출력
# ============================================
def _display_result(selected_topic: str, result: str) -> None:
    """
    생성된 썸네일 프롬프트를 터미널에 출력합니다.

    Args:
        selected_topic: 주제명
        result: 썸네일 프롬프트 3안 텍스트
    """
    sep = "=" * 60
    thin_sep = "-" * 60

    print()
    print(sep)
    print("  썸네일 프롬프트 생성 결과")
    print(sep)
    print()
    print(f"  주제: {selected_topic}")
    print()
    print(thin_sep)

    for line in result.splitlines():
        print(f"  {line}")

    print()
    print(sep)


# ============================================
# 4. 전체 썸네일 프롬프트 생성 프로세스
# ============================================
def run(selected_topic: str, script: str) -> str:
    """
    썸네일 프롬프트 생성 모듈의 전체 프로세스를 실행합니다.

    실행 흐름:
      1. 프롬프트 템플릿 로드 및 플레이스홀더 치환
      2. Claude API로 썸네일 프롬프트 3안 생성
      3. 결과를 터미널에 출력
      4. 결과 텍스트 반환

    Args:
        selected_topic: planner에서 선택된 주제 문자열
        script: script_generator에서 생성된 스크립트 전문

    Returns:
        str: 썸네일 프롬프트 3안 텍스트
    """
    print()
    print("=" * 60)
    print("  Step 4: 썸네일 프롬프트 생성")
    print("=" * 60)

    # 1. 썸네일 프롬프트 생성
    result = generate_thumbnail_prompts(selected_topic, script)

    # 2. 결과 출력
    _display_result(selected_topic, result)

    print("[썸네일] 썸네일 프롬프트 생성 단계가 완료되었습니다.")
    print()

    return result


# ============================================
# 직접 실행 시 테스트
# ============================================
if __name__ == "__main__":
    test_topic = "밀그램의 복종 실험 -- 평범한 사람이 악을 행하는 순간"
    test_script = """=== 섹션 1: 후킹 ===
당신은 지금 이 순간에도 누군가의 명령에 복종하고 있습니다.

=== 섹션 2: 맥락 진입 ===
1961년, 예일대학교의 한 지하 실험실.

=== 섹션 3: 핵심 전개 ===
실험 결과는 놀라웠습니다. 65%의 참가자가 최고 전압까지 올렸습니다.

=== 섹션 4: 반전/심화 ===
그런데 여기서 끝이 아닙니다.

=== 섹션 5: 일상 연결 + 마무리 ===
지금 이 순간에도 당신의 뇌는 판단을 내리고 있습니다.

[참고문헌]
- Milgram, S. (1963). Behavioral study of obedience.
"""

    result = run(test_topic, test_script)
    print()
    print("=" * 60)
    print("  반환된 결과 길이:", len(result), "자")
    print("=" * 60)
