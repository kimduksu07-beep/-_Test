"""
모듈 2: 스크립트 생성 엔진 (script_generator.py)
=================================================
기획 모듈(planner.py)에서 선택된 주제를 입력받아
유튜브 나레이션 스크립트를 생성하는 모듈입니다.

파이프라인 위치: Step 2 (기획 직후 실행)
역할:
  - 선택된 주제로 Claude API에 스크립트 생성 요청
  - 글자 수, 섹션 구조, 출처 포함 여부 등 품질 검증
  - 검증 실패 시 구체적 피드백과 함께 재생성 요청
  - 최종 스크립트를 텍스트로 반환

사용법:
    from modules.script_generator import run
    result = run("밀그램의 복종 실험")
    # result = {
    #     "script": "스크립트 전문...",
    #     "char_count": 4523,
    #     "estimated_minutes": 15.1,
    #     "validation": {...},
    # }
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

# ── 프로젝트 루트를 sys.path에 추가 ──
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from config import cfg


# ============================================
# 상수
# ============================================
MAX_RETRIES = 3           # API 호출 실패 시 최대 재시도 횟수
MAX_VALIDATION_RETRIES = 3  # 검증 실패 시 재생성 최대 횟수
RETRY_DELAY = 5           # 재시도 간 대기 시간 (초)
API_MAX_TOKENS = 8192     # 스크립트 생성용 max_tokens (긴 텍스트)

# 섹션 검증용 패턴
SECTION_PATTERNS = [
    (1, r"(?:섹션\s*1|섹션1|후킹)"),
    (2, r"(?:섹션\s*2|섹션2|맥락\s*진입)"),
    (3, r"(?:섹션\s*3|섹션3|핵심\s*전개)"),
    (4, r"(?:섹션\s*4|섹션4|반전|심화)"),
    (5, r"(?:섹션\s*5|섹션5|일상\s*연결|마무리)"),
]

# 출처 패턴: "연구자명(영문) + 연도" 또는 "연구자명 + (NNNN)" 형태
CITATION_PATTERN = r"(?:\d{4}년|\(\d{4}\)|\d{4}년대)"


# ============================================
# 유틸리티: Anthropic 클라이언트 생성
# ============================================
def _create_client():
    """
    Anthropic SDK 클라이언트를 생성합니다.
    API 키 미설정 또는 SDK 미설치 시 안내 후 종료합니다.
    """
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
# 유틸리티: 글자 수 계산
# ============================================
def _count_chars(text: str) -> int:
    """
    나레이션 기준 유효 글자 수를 계산합니다.
    공백과 줄바꿈을 제거하고, [참고문헌] 이후 영역은 제외합니다.

    Args:
        text: 스크립트 전문

    Returns:
        int: 유효 글자 수
    """
    # [참고문헌] 이후 텍스트 제외 (나레이션에 포함되지 않으므로)
    ref_match = re.search(r"\[참고문헌\]", text)
    narration_text = text[:ref_match.start()] if ref_match else text

    # 섹션 헤더 제거 (=== 섹션 N: ... === 형태)
    narration_text = re.sub(r"={2,}\s*섹션.*?={2,}", "", narration_text)

    # 공백, 줄바꿈 제거 후 순수 글자 수
    cleaned = narration_text.replace(" ", "").replace("\n", "").replace("\r", "")
    return len(cleaned)


# ============================================
# 1. 프롬프트 로드 및 플레이스홀더 치환
# ============================================
def load_script_prompt(selected_topic: str) -> str:
    """
    prompts/script_prompt.txt를 읽어와 플레이스홀더를 치환합니다.

    치환 대상:
      - {channel_concept}   : 채널 컨셉
      - {target_audience}   : 타겟 시청자
      - {video_length}      : 목표 영상 길이 (분)
      - {chars_per_minute}  : 분당 글자 수
      - {min_chars}         : 최소 글자 수
      - {max_chars}         : 최대 글자 수
      - {selected_topic}    : 선택된 주제

    Args:
        selected_topic: planner에서 선택된 주제 문자열

    Returns:
        str: 완성된 프롬프트
    """
    template_path = cfg.paths.script_prompt

    if not template_path.exists():
        print(f"[오류] 스크립트 프롬프트 파일을 찾을 수 없습니다: {template_path}")
        sys.exit(1)

    template = template_path.read_text(encoding="utf-8")

    # 목표 영상 길이: 최소~최대의 중간값 사용
    target_length = (cfg.script.video_length_min + cfg.script.video_length_max) // 2

    prompt = template.format(
        channel_concept=cfg.channel.concept,
        target_audience=cfg.channel.target_audience,
        video_length=target_length,
        chars_per_minute=cfg.script.chars_per_minute,
        min_chars=f"{cfg.script.min_chars:,}",
        max_chars=f"{cfg.script.max_chars:,}",
        selected_topic=selected_topic,
    )

    return prompt


# ============================================
# 2. 스크립트 검증
# ============================================
def validate_script(script: str) -> Dict:
    """
    생성된 스크립트의 품질을 검증합니다.

    검증 항목:
      1. 글자 수: SCRIPT_MIN_CHARS ~ SCRIPT_MAX_CHARS 범위 내인지
      2. 섹션 구조: 5개 섹션이 모두 포함되어 있는지
      3. 참고문헌: [참고문헌] 섹션이 존재하는지
      4. 출처 인용: 연구자 이름 + 연도 패턴이 최소 2번 이상 등장하는지

    Args:
        script: 검증할 스크립트 텍스트

    Returns:
        dict: {
            "valid": bool,
            "char_count": int,
            "estimated_minutes": float,
            "issues": list[str],       # 문제 항목 리스트
            "details": dict,           # 세부 검증 결과
        }
    """
    issues: List[str] = []
    details: Dict = {}

    # ── 1. 글자 수 검증 ──
    char_count = _count_chars(script)
    estimated_minutes = round(char_count / cfg.script.chars_per_minute, 1)
    details["char_count"] = char_count
    details["estimated_minutes"] = estimated_minutes
    details["char_range"] = f"{cfg.script.min_chars:,}~{cfg.script.max_chars:,}"

    if char_count < cfg.script.min_chars:
        deficit = cfg.script.min_chars - char_count
        issues.append(
            f"글자 수 부족: 현재 {char_count:,}자 "
            f"(최소 {cfg.script.min_chars:,}자 필요, {deficit:,}자 부족)"
        )
    elif char_count > cfg.script.max_chars:
        excess = char_count - cfg.script.max_chars
        issues.append(
            f"글자 수 초과: 현재 {char_count:,}자 "
            f"(최대 {cfg.script.max_chars:,}자, {excess:,}자 초과)"
        )

    # ── 2. 섹션 구조 검증 ──
    missing_sections: List[int] = []
    for section_num, pattern in SECTION_PATTERNS:
        if not re.search(pattern, script, re.IGNORECASE):
            missing_sections.append(section_num)

    details["missing_sections"] = missing_sections
    if missing_sections:
        section_names = {
            1: "후킹", 2: "맥락 진입", 3: "핵심 전개",
            4: "반전/심화", 5: "일상 연결 + 마무리",
        }
        names = [f"섹션 {n}({section_names[n]})" for n in missing_sections]
        issues.append(f"누락된 섹션: {', '.join(names)}")

    # ── 3. [참고문헌] 섹션 검증 ──
    has_references = bool(re.search(r"\[참고문헌\]", script))
    details["has_references"] = has_references
    if not has_references:
        issues.append("[참고문헌] 섹션이 누락되었습니다")

    # ── 4. 출처 인용 검증 (연도 패턴 최소 2회) ──
    citations = re.findall(CITATION_PATTERN, script)
    citation_count = len(citations)
    details["citation_count"] = citation_count
    if citation_count < 2:
        issues.append(
            f"출처 인용 부족: 연구자+연도 패턴이 {citation_count}회 발견됨 "
            f"(최소 2회 필요)"
        )

    # ── 최종 판정 ──
    is_valid = len(issues) == 0

    return {
        "valid": is_valid,
        "char_count": char_count,
        "estimated_minutes": estimated_minutes,
        "issues": issues,
        "details": details,
    }


# ============================================
# 3. 재생성 프롬프트 빌드
# ============================================
def _build_revision_prompt(
    original_script: str,
    validation: Dict,
    selected_topic: str,
) -> str:
    """
    검증 실패 항목을 기반으로 구체적인 재생성 요청 프롬프트를 생성합니다.

    Args:
        original_script: 이전에 생성된 스크립트
        validation: validate_script()의 반환값
        selected_topic: 주제명

    Returns:
        str: 재생성 요청 프롬프트
    """
    issues_text = "\n".join(f"  - {issue}" for issue in validation["issues"])

    prompt = f"""아래는 이전에 생성한 유튜브 나레이션 스크립트입니다.
검증 결과 다음 문제가 발견되었습니다:

[발견된 문제]
{issues_text}

[현재 스크립트 상태]
- 주제: {selected_topic}
- 현재 글자 수: {validation['char_count']:,}자
- 필요 글자 수: {cfg.script.min_chars:,}~{cfg.script.max_chars:,}자
- 예상 영상 길이: {validation['estimated_minutes']}분

[수정 요청]
위의 문제를 모두 수정하여 스크립트를 다시 작성해주세요.
기존 스크립트의 좋은 부분은 유지하되, 지적된 문제만 정확히 수정합니다.

특히:
- 글자 수가 부족하면 각 섹션의 내용을 더 풍부하게 확장하세요
- 글자 수가 초과하면 불필요한 반복이나 군더더기를 제거하세요
- 누락된 섹션이 있다면 반드시 "=== 섹션 N: 제목 ===" 형식으로 추가하세요
- [참고문헌] 섹션이 없으면 스크립트 말미에 추가하세요
- 출처는 "연구자명(영문) + 연도" 형식으로 최소 2번 이상 포함하세요

[이전 스크립트]
{original_script}
"""
    return prompt


# ============================================
# 4. Claude API 호출 (단일 시도)
# ============================================
def _call_api(messages: list) -> str:
    """
    Claude API에 메시지를 전송하고 응답 텍스트를 반환합니다.
    네트워크/API 오류 시 최대 MAX_RETRIES회 재시도합니다.

    Args:
        messages: Anthropic messages 형식의 대화 리스트

    Returns:
        str: 응답 텍스트

    Raises:
        SystemExit: 모든 재시도 실패 시
    """
    client = _create_client()
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            message = client.messages.create(
                model=cfg.ai.model,
                max_tokens=API_MAX_TOKENS,
                messages=messages,
            )
            response_text = message.content[0].text

            print(
                f"[스크립트] API 응답 완료 "
                f"(토큰: 입력 {message.usage.input_tokens:,}, "
                f"출력 {message.usage.output_tokens:,})"
            )
            return response_text

        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES:
                print(
                    f"[스크립트] API 호출 실패 "
                    f"(시도 {attempt}/{MAX_RETRIES}): {e}"
                )
                print(f"[스크립트] {RETRY_DELAY}초 후 재시도합니다...")
                time.sleep(RETRY_DELAY)
            else:
                print(
                    f"[스크립트] API 호출 실패 "
                    f"(시도 {attempt}/{MAX_RETRIES}): {e}"
                )

    print()
    print("=" * 50)
    print("[오류] 스크립트 생성에 실패했습니다.")
    print(f"  마지막 에러: {last_error}")
    print()
    print("확인 사항:")
    print("  1. API 키가 올바른지 확인하세요")
    print("  2. 네트워크 연결을 확인하세요")
    print(f"  3. 모델명이 올바른지 확인하세요: {cfg.ai.model}")
    print("=" * 50)
    sys.exit(1)


# ============================================
# 5. 스크립트 생성 (검증 + 재생성 루프 포함)
# ============================================
def generate_script(selected_topic: str) -> Dict:
    """
    Claude API로 스크립트를 생성하고 검증합니다.
    검증 실패 시 최대 MAX_VALIDATION_RETRIES회까지 재생성합니다.

    Args:
        selected_topic: planner에서 선택된 주제 문자열

    Returns:
        dict: {
            "script": str,             # 최종 스크립트 텍스트
            "char_count": int,         # 글자 수
            "estimated_minutes": float, # 예상 영상 길이 (분)
            "validation": dict,        # 마지막 검증 결과
            "generation_attempts": int, # 총 생성 시도 횟수
        }
    """
    # ── 1차 생성 ──
    prompt = load_script_prompt(selected_topic)

    print()
    print(f"[스크립트] 스크립트 생성 중...")
    print(f"[스크립트] 주제: {selected_topic}")
    print(
        f"[스크립트] 목표: {cfg.script.min_chars:,}~{cfg.script.max_chars:,}자 "
        f"({cfg.script.video_length_min}~{cfg.script.video_length_max}분)"
    )
    print()

    messages = [{"role": "user", "content": prompt}]
    script = _call_api(messages)

    # ── 검증 → 재생성 루프 ──
    for attempt in range(1, MAX_VALIDATION_RETRIES + 1):
        validation = validate_script(script)

        # 검증 통과
        if validation["valid"]:
            print()
            print(
                f"[스크립트] 스크립트 생성 완료! "
                f"(총 {validation['char_count']:,}자, "
                f"약 {validation['estimated_minutes']}분)"
            )
            return {
                "script": script,
                "char_count": validation["char_count"],
                "estimated_minutes": validation["estimated_minutes"],
                "validation": validation,
                "generation_attempts": attempt,
            }

        # 검증 실패 → 재생성
        print()
        print(f"[스크립트] 검증 실패 — 발견된 문제:")
        for issue in validation["issues"]:
            print(f"  - {issue}")

        if attempt < MAX_VALIDATION_RETRIES:
            print()
            print(
                f"[스크립트] 재생성 요청 중... "
                f"({attempt + 1}/{MAX_VALIDATION_RETRIES + 1})"
            )

            # 대화 이력에 이전 응답 + 수정 요청 추가
            revision_prompt = _build_revision_prompt(
                script, validation, selected_topic
            )
            messages = [
                {"role": "user", "content": prompt},
                {"role": "assistant", "content": script},
                {"role": "user", "content": revision_prompt},
            ]

            script = _call_api(messages)
        else:
            # 마지막 시도까지 실패 → 경고 후 현재 스크립트 반환
            print()
            print(
                f"[스크립트] {MAX_VALIDATION_RETRIES + 1}회 시도 후에도 "
                f"일부 검증 항목을 통과하지 못했습니다."
            )
            print(
                f"[스크립트] 현재 상태로 진행합니다. "
                f"({validation['char_count']:,}자, "
                f"약 {validation['estimated_minutes']}분)"
            )
            print("[스크립트] 미해결 문제:")
            for issue in validation["issues"]:
                print(f"  - {issue}")

            return {
                "script": script,
                "char_count": validation["char_count"],
                "estimated_minutes": validation["estimated_minutes"],
                "validation": validation,
                "generation_attempts": attempt + 1,
            }

    # 이론적으로 도달할 수 없지만 안전장치
    validation = validate_script(script)
    return {
        "script": script,
        "char_count": validation["char_count"],
        "estimated_minutes": validation["estimated_minutes"],
        "validation": validation,
        "generation_attempts": MAX_VALIDATION_RETRIES + 1,
    }


# ============================================
# 6. 스크립트 터미널 미리보기
# ============================================
def _display_preview(script: str, validation: Dict) -> None:
    """
    생성된 스크립트의 요약 정보를 터미널에 출력합니다.

    Args:
        script: 스크립트 텍스트
        validation: 검증 결과 dict
    """
    sep = "=" * 60
    thin_sep = "-" * 60

    print()
    print(sep)
    print("  스크립트 생성 결과")
    print(sep)
    print()
    print(f"  글자 수:       {validation['char_count']:,}자")
    print(f"  예상 영상 길이: 약 {validation['estimated_minutes']}분")
    print(f"  글자 수 범위:  {validation['details']['char_range']}")
    print(f"  참고문헌 포함: {'예' if validation['details']['has_references'] else '아니오'}")
    print(f"  출처 인용 수:  {validation['details']['citation_count']}회")

    missing = validation["details"]["missing_sections"]
    if missing:
        print(f"  누락 섹션:     {missing}")
    else:
        print(f"  섹션 구조:     전체 5개 섹션 포함")

    print()
    print(thin_sep)
    print("  스크립트 미리보기 (처음 500자)")
    print(thin_sep)

    preview = script[:500]
    for line in preview.splitlines():
        print(f"  {line}")

    if len(script) > 500:
        print(f"  ... (이하 {len(script) - 500}자 생략)")

    print()
    print(sep)
    print()


# ============================================
# 7. 전체 스크립트 생성 프로세스 실행
# ============================================
def run(selected_topic: str) -> Dict:
    """
    스크립트 생성 모듈의 전체 프로세스를 실행합니다.

    실행 흐름:
      1. 프롬프트 로드 및 플레이스홀더 치환
      2. Claude API로 스크립트 생성
      3. 글자 수, 섹션 구조, 출처 검증
      4. 검증 실패 시 구체적 피드백과 함께 재생성 (최대 3회)
      5. 결과 미리보기 출력
      6. 결과 dict 반환

    Args:
        selected_topic: planner에서 선택된 주제 문자열

    Returns:
        dict: {
            "script": str,             # 최종 스크립트 전문
            "char_count": int,         # 글자 수
            "estimated_minutes": float, # 예상 영상 길이 (분)
            "validation": dict,        # 검증 결과
            "generation_attempts": int, # 총 생성 시도 횟수
        }
    """
    print()
    print("=" * 60)
    print("  Step 2: 스크립트 생성")
    print("=" * 60)

    # 스크립트 생성 (검증 + 재생성 루프 포함)
    result = generate_script(selected_topic)

    # 결과 미리보기
    _display_preview(result["script"], result["validation"])

    print(
        f"[스크립트] 스크립트 생성 단계가 완료되었습니다. "
        f"(시도 횟수: {result['generation_attempts']})"
    )
    print()

    return result


# ============================================
# 직접 실행 시 테스트
# ============================================
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="스크립트 생성 모듈 테스트")
    parser.add_argument(
        "--topic",
        type=str,
        default="밀그램의 복종 실험 — 평범한 사람이 악을 행하는 순간",
        help="스크립트를 생성할 주제 (기본: 밀그램의 복종 실험)",
    )
    args = parser.parse_args()

    result = run(args.topic)

    print()
    print("=" * 60)
    print("  스크립트 생성 결과 요약")
    print("=" * 60)
    print(f"  글자 수:     {result['char_count']:,}자")
    print(f"  영상 길이:   약 {result['estimated_minutes']}분")
    print(f"  검증 통과:   {'예' if result['validation']['valid'] else '아니오'}")
    print(f"  생성 시도:   {result['generation_attempts']}회")
    print("=" * 60)
