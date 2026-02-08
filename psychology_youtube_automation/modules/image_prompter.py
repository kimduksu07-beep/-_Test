"""
모듈 3: 이미지 프롬프트 생성 엔진 (image_prompter.py)
=====================================================
스크립트를 입력받아 장면별 나노바나나프로(Nano Banana Pro)
이미지 생성 프롬프트를 자동으로 작성하는 모듈입니다.

파이프라인 위치: Step 3 (스크립트 생성 직후)
역할:
  - 스크립트 글자 수 기반 필요 프롬프트 수 자동 계산
  - 스크립트를 섹션별로 분할하여 API를 순차 호출
  - 이전 장면의 마지막 프롬프트를 컨텍스트로 전달 → 시각적 연속성 유지
  - 상세 버전 + 클린 버전(복사-붙여넣기용) 두 가지로 출력

사용법:
    from modules.image_prompter import run
    result = run(script_text)
    # result = {
    #     "detailed": "상세 버전...",
    #     "clean": "클린 버전...",
    #     "prompt_count": {...},
    # }
"""

from __future__ import annotations

import math
import re
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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
API_MAX_TOKENS = 8192     # 섹션당 응답 max_tokens

# 섹션 분할 패턴
SECTION_SPLIT_PATTERN = r"(={2,}\s*섹션\s*\d[^=]*={2,})"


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
# 유틸리티: API 단일 호출 (재시도 포함)
# ============================================
def _call_api(messages: list, label: str = "") -> str:
    """
    Claude API에 메시지를 전송하고 응답 텍스트를 반환합니다.
    네트워크/API 오류 시 최대 MAX_RETRIES회 재시도합니다.

    Args:
        messages: Anthropic messages 형식
        label: 로그 출력용 라벨 (예: "섹션 1")

    Returns:
        str: 응답 텍스트

    Raises:
        SystemExit: 모든 재시도 실패 시
    """
    client = _create_client()
    last_error = None
    prefix = f"[이미지 프롬프트{' | ' + label if label else ''}]"

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            message = client.messages.create(
                model=cfg.ai.model,
                max_tokens=API_MAX_TOKENS,
                messages=messages,
            )
            response_text = message.content[0].text
            print(
                f"{prefix} API 응답 완료 "
                f"(토큰: 입력 {message.usage.input_tokens:,}, "
                f"출력 {message.usage.output_tokens:,})"
            )
            return response_text

        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES:
                print(f"{prefix} API 호출 실패 (시도 {attempt}/{MAX_RETRIES}): {e}")
                print(f"{prefix} {RETRY_DELAY}초 후 재시도합니다...")
                time.sleep(RETRY_DELAY)
            else:
                print(f"{prefix} API 호출 실패 (시도 {attempt}/{MAX_RETRIES}): {e}")

    print()
    print("=" * 50)
    print(f"[오류] 이미지 프롬프트 생성에 실패했습니다. ({label})")
    print(f"  마지막 에러: {last_error}")
    print("=" * 50)
    sys.exit(1)


# ============================================
# 1. 프롬프트 수 자동 계산
# ============================================
def calculate_prompt_count(script: str) -> Dict:
    """
    스크립트 길이를 기반으로 필요한 이미지 프롬프트 수를 자동 계산합니다.

    계산 흐름:
      1. 글자 수 → 예상 분 수 (/ chars_per_minute)
      2. 예상 초 수 (* 60)
      3. 스토리 장면 수 (/ avg_scene_duration)
      4. 총 프롬프트 수 (* avg_sub_scenes)
      5. 권장 범위 (50~80) 클램핑
      6. 프롬프트당 유효 표시 시간 역산

    Args:
        script: 스크립트 전문 텍스트

    Returns:
        dict: {
            "total_chars": int,
            "estimated_minutes": float,
            "estimated_seconds": float,
            "story_scenes": int,
            "raw_prompts": int,          # 클램핑 전 원래 수
            "total_prompts": int,        # 최종 프롬프트 수
            "effective_duration_per_prompt": float,  # 프롬프트당 표시 초
            "was_clamped": bool,         # 범위 조정 여부
        }
    """
    # 공백/줄바꿈 제거 후 글자 수
    total_chars = len(script.replace(" ", "").replace("\n", "").replace("\r", ""))

    # 1. 예상 영상 길이
    estimated_minutes = total_chars / cfg.script.chars_per_minute
    estimated_seconds = estimated_minutes * 60

    # 2. 스토리 장면 수
    story_scenes = max(1, int(estimated_seconds / cfg.scene.avg_scene_duration))

    # 3. 원래 프롬프트 수
    raw_prompts = max(1, int(story_scenes * cfg.scene.avg_sub_scenes))

    # 4. 권장 범위 클램핑
    clamped = max(
        cfg.scene.manual_prompt_min,
        min(raw_prompts, cfg.scene.manual_prompt_max),
    )
    was_clamped = (clamped != raw_prompts)
    total_prompts = clamped

    # 5. 프롬프트당 유효 표시 시간 역산
    if total_prompts > 0:
        effective_duration = round(estimated_seconds / total_prompts, 1)
    else:
        effective_duration = 0.0

    return {
        "total_chars": total_chars,
        "estimated_minutes": round(estimated_minutes, 1),
        "estimated_seconds": round(estimated_seconds, 1),
        "story_scenes": story_scenes,
        "raw_prompts": raw_prompts,
        "total_prompts": total_prompts,
        "effective_duration_per_prompt": effective_duration,
        "was_clamped": was_clamped,
    }


# ============================================
# 2. 스크립트를 섹션별로 분할
# ============================================
def _split_script_into_sections(script: str) -> List[Dict[str, str]]:
    """
    스크립트를 '=== 섹션 N: ... ===' 패턴으로 분할합니다.

    Args:
        script: 전체 스크립트 텍스트

    Returns:
        list[dict]: [{"name": "섹션 1: 후킹", "content": "..."}, ...]
    """
    # 섹션 헤더로 분할
    parts = re.split(SECTION_SPLIT_PATTERN, script)

    sections: List[Dict[str, str]] = []
    i = 0
    while i < len(parts):
        part = parts[i].strip()
        # 섹션 헤더인지 확인
        if re.match(r"={2,}\s*섹션\s*\d", part):
            # 헤더에서 섹션 이름 추출
            name_match = re.search(r"(섹션\s*\d[^=]*)", part)
            name = name_match.group(1).strip() if name_match else part.strip("= ")
            # 다음 파트가 내용
            content = parts[i + 1].strip() if i + 1 < len(parts) else ""
            sections.append({"name": name, "content": content})
            i += 2
        else:
            # 섹션 헤더 이전 텍스트 (있으면 도입부로 처리)
            if part and not sections:
                sections.append({"name": "도입부", "content": part})
            elif part and sections:
                # 마지막 섹션에 추가
                sections[-1]["content"] += "\n" + part
            i += 1

    # 분할 실패 시 전체를 하나의 섹션으로
    if not sections:
        sections.append({"name": "전체", "content": script})

    return sections


# ============================================
# 3. 섹션별 프롬프트 수 배분
# ============================================
def _distribute_prompts(
    sections: List[Dict[str, str]],
    total_prompts: int,
) -> List[Dict]:
    """
    전체 프롬프트 수를 각 섹션의 길이 비율에 따라 배분합니다.

    Args:
        sections: _split_script_into_sections()의 결과
        total_prompts: 총 프롬프트 수

    Returns:
        list[dict]: 각 섹션에 {name, content, prompt_count} 추가
    """
    # 섹션별 글자 수 계산
    char_counts = []
    for sec in sections:
        c = len(sec["content"].replace(" ", "").replace("\n", ""))
        char_counts.append(max(c, 1))  # 최소 1

    total_chars = sum(char_counts)

    # 비율로 배분 (최소 1개 보장)
    distributed = []
    assigned_total = 0

    for i, sec in enumerate(sections):
        ratio = char_counts[i] / total_chars
        count = max(1, round(total_prompts * ratio))
        distributed.append({
            "name": sec["name"],
            "content": sec["content"],
            "prompt_count": count,
        })
        assigned_total += count

    # 총합 조정 (반올림 오차 보정)
    diff = total_prompts - assigned_total
    if diff != 0 and distributed:
        # 가장 긴 섹션에서 조정
        longest_idx = max(range(len(distributed)), key=lambda i: char_counts[i])
        distributed[longest_idx]["prompt_count"] = max(
            1, distributed[longest_idx]["prompt_count"] + diff
        )

    return distributed


# ============================================
# 4. 섹션별 프롬프트 생성용 프롬프트 빌드
# ============================================
def _build_section_prompt(
    section: Dict,
    section_index: int,
    total_sections: int,
    prompt_start_number: int,
    display_seconds: float,
    previous_last_prompt: Optional[str] = None,
) -> str:
    """
    하나의 섹션에 대한 이미지 프롬프트 생성 요청을 빌드합니다.

    Args:
        section: {name, content, prompt_count}
        section_index: 현재 섹션 인덱스 (0-based)
        total_sections: 전체 섹션 수
        prompt_start_number: 이 섹션의 첫 번째 프롬프트 번호
        display_seconds: 프롬프트당 표시 시간
        previous_last_prompt: 이전 섹션의 마지막 프롬프트 (연속성용)

    Returns:
        str: 완성된 프롬프트
    """
    # 기본 시스템 프롬프트 로드
    template_path = cfg.paths.image_prompt
    if not template_path.exists():
        print(f"[오류] 이미지 프롬프트 템플릿을 찾을 수 없습니다: {template_path}")
        sys.exit(1)

    # 연속성 컨텍스트
    continuity_block = ""
    if previous_last_prompt:
        continuity_block = f"""
[시각적 연속성 — 중요!]
바로 이전 장면의 프롬프트는 다음과 같습니다. 색조, 분위기, 구도의
자연스러운 전환을 위해 반드시 참고하세요:

--- 이전 마지막 프롬프트 ---
{previous_last_prompt}
--- 끝 ---
"""

    prompt = f"""당신은 유튜브 심리학 채널의 비주얼 디렉터입니다.
아래 스크립트 섹션을 읽고, 나노바나나프로(Nano Banana Pro) 이미지 생성 프롬프트를 작성합니다.

[스타일 가이드]
{cfg.style.style_anchor}

[컬러 팔레트]
- Primary accent: Warm Coral ({cfg.style.accent_color})
- Secondary: Dusty Rose, Terracotta, Warm Beige, Soft Amber
- Dark (linework/text): Warm Brown
- 모든 이미지에서 이 팔레트를 일관되게 유지

[프롬프트 작성 규칙]
1. 모든 프롬프트는 반드시 스타일 앵커로 시작합니다
2. SUBJECT, COMPOSITION, MOOD, ACTION 키워드를 ALL CAPS로 표기합니다
3. 인물이 등장할 경우:
   - 구체적 얼굴 묘사 대신 "silhouette", "seen from behind", "partial face" 등으로 처리
4. 연속 장면의 프롬프트 간 시각적 연속성을 고려합니다:
   - 이전 장면의 배경 색조를 유지하거나 점진적으로 변화
   - 급격한 색상/구도 변화를 피합니다
5. 각 프롬프트에 "seamless composition, no hard edges on borders" 포함
6. 루프 영상 친화적 구도: 미세한 움직임이 가능한 요소 포함
   (흔들리는 머리카락, 떠다니는 입자, 흔들리는 나뭇잎 등)
{continuity_block}
[현재 작업]
- 섹션: {section['name']} ({section_index + 1}/{total_sections})
- 이 섹션에서 생성할 프롬프트 수: 정확히 {section['prompt_count']}개
- 장면 번호 시작: {prompt_start_number:02d}번부터
- 프롬프트당 표시 시간: 약 {display_seconds}초
- 하나의 스토리 맥락을 2~4개의 서브 장면(A, B, C...)으로 그룹핑하세요

[이 섹션의 스크립트]
{section['content']}

[출력 형식] — 반드시 아래 형식을 따르세요. 프롬프트를 정확히 {section['prompt_count']}개 생성하세요.

=============================================
[장면 {prompt_start_number:02d}-A] | 섹션: {section['name']} | 스토리 장면 {prompt_start_number:02d} | 표시: {display_seconds}초
=============================================

대응 스크립트:
"해당 부분의 스크립트 텍스트"

나노바나나프로 프롬프트:
{cfg.style.style_anchor}
SUBJECT: 구체적 피사체 묘사
COMPOSITION: 구도와 앵글
MOOD: 분위기
ACTION: 움직임 또는 상태
LOOP ELEMENT: 루프 영상에서 미세하게 움직일 요소
seamless composition, no hard edges on borders

이전 장면과의 연결:
배경 색조 유지 / 구도 전환 방향 등 메모

=============================================
"""
    return prompt


# ============================================
# 5. 상세 출력에서 마지막 프롬프트 추출
# ============================================
def _extract_last_prompt(detailed_output: str) -> Optional[str]:
    """
    상세 출력에서 가장 마지막에 등장하는 나노바나나프로 프롬프트 블록을 추출합니다.

    Args:
        detailed_output: 상세 버전 출력 텍스트

    Returns:
        str or None: 마지막 프롬프트 블록 텍스트
    """
    # "나노바나나프로 프롬프트:" 이후 ~ 다음 "====" 또는 "이전 장면과의 연결" 까지
    pattern = r"나노바나나프로\s*프롬프트\s*:\s*\n(.*?)(?=\n\s*(?:이전 장면|={3,}|\Z))"
    matches = re.findall(pattern, detailed_output, re.DOTALL)

    if matches:
        return matches[-1].strip()
    return None


# ============================================
# 6. 이미지 프롬프트 생성 (섹션별 순차 호출)
# ============================================
def generate_image_prompts(script: str, prompt_count: Dict) -> str:
    """
    스크립트를 섹션별로 나눠 Claude API를 순차 호출하고,
    결과를 합쳐 전체 이미지 프롬프트 상세 버전을 생성합니다.

    각 호출 시 이전 섹션의 마지막 프롬프트를 컨텍스트로 전달하여
    시각적 연속성을 유지합니다.

    Args:
        script: 전체 스크립트 텍스트
        prompt_count: calculate_prompt_count()의 결과

    Returns:
        str: 전체 상세 버전 출력 텍스트
    """
    total_prompts = prompt_count["total_prompts"]
    display_seconds = prompt_count["effective_duration_per_prompt"]

    # 1. 스크립트 섹션 분할
    sections = _split_script_into_sections(script)
    print(f"[이미지 프롬프트] 스크립트를 {len(sections)}개 섹션으로 분할했습니다.")

    # 2. 프롬프트 수 배분
    distributed = _distribute_prompts(sections, total_prompts)

    for d in distributed:
        print(f"  - {d['name']}: {d['prompt_count']}개")

    # 3. 섹션별 순차 API 호출
    all_outputs: List[str] = []
    previous_last_prompt: Optional[str] = None
    prompt_number = 1

    for i, section in enumerate(distributed):
        print()
        print(
            f"[이미지 프롬프트] {section['name']} 프롬프트 생성 중... "
            f"({section['prompt_count']}개, "
            f"장면 {prompt_number:02d}번~{prompt_number + section['prompt_count'] - 1:02d}번)"
        )

        # 프롬프트 빌드
        user_prompt = _build_section_prompt(
            section=section,
            section_index=i,
            total_sections=len(distributed),
            prompt_start_number=prompt_number,
            display_seconds=display_seconds,
            previous_last_prompt=previous_last_prompt,
        )

        # API 호출
        response = _call_api(
            messages=[{"role": "user", "content": user_prompt}],
            label=section["name"],
        )

        all_outputs.append(response)

        # 다음 섹션을 위해 마지막 프롬프트 추출
        previous_last_prompt = _extract_last_prompt(response)

        # 번호 갱신
        prompt_number += section["prompt_count"]

    # 4. 전체 합치기
    separator = "\n\n"
    detailed_output = separator.join(all_outputs)

    return detailed_output


# ============================================
# 7. 클린 버전 생성 (복사-붙여넣기용)
# ============================================
def create_clean_version(detailed_output: str) -> str:
    """
    상세 출력에서 나노바나나프로 프롬프트만 추출하여
    복사-붙여넣기에 최적화된 클린 버전을 생성합니다.

    형식:
        [01] 프롬프트 텍스트...

        [02] 프롬프트 텍스트...

    Args:
        detailed_output: generate_image_prompts()의 상세 출력

    Returns:
        str: 클린 버전 텍스트
    """
    # "나노바나나프로 프롬프트:" 이후 블록 추출
    pattern = r"나노바나나프로\s*프롬프트\s*:\s*\n(.*?)(?=\n\s*(?:이전 장면|={3,}|\Z))"
    matches = re.findall(pattern, detailed_output, re.DOTALL)

    if not matches:
        # 대체 패턴: 스타일 앵커로 시작하는 블록
        anchor_start = cfg.style.style_anchor[:30]
        alt_pattern = rf"({re.escape(anchor_start)}.*?)(?=\n\s*(?:이전 장면|={3,}|대응\s*스크립트|\Z))"
        matches = re.findall(alt_pattern, detailed_output, re.DOTALL)

    if not matches:
        print("[이미지 프롬프트] 경고: 프롬프트 추출에 실패했습니다.")
        print("[이미지 프롬프트] 상세 출력 전문을 클린 버전으로 사용합니다.")
        return detailed_output

    # 번호 매겨서 조합
    lines = []
    header = (
        "나노바나나프로 이미지 프롬프트 — 클린 버전 (복사-붙여넣기용)\n"
        f"총 {len(matches)}개\n"
        + "=" * 50
    )
    lines.append(header)

    for idx, prompt_text in enumerate(matches, 1):
        cleaned = prompt_text.strip()
        lines.append(f"\n[{idx:02d}]\n{cleaned}")

    lines.append("\n" + "=" * 50)
    lines.append(f"총 {len(matches)}개 프롬프트 — 끝")

    return "\n".join(lines)


# ============================================
# 8. 결과 터미널 출력
# ============================================
def _display_result(prompt_count: Dict, detailed: str, clean: str) -> None:
    """
    이미지 프롬프트 생성 결과를 터미널에 요약 출력합니다.

    Args:
        prompt_count: calculate_prompt_count() 결과
        detailed: 상세 버전
        clean: 클린 버전
    """
    sep = "=" * 60
    thin_sep = "-" * 60

    # 실제 추출 수 카운트
    actual_count = clean.count("\n[") if "[01]" in clean else 0

    print()
    print(sep)
    print("  이미지 프롬프트 생성 결과")
    print(sep)
    print()
    print(f"  예상 영상 길이:    {prompt_count['estimated_minutes']}분")
    print(f"  총 프롬프트 수:    {prompt_count['total_prompts']}개 (목표)")
    if actual_count > 0:
        print(f"  실제 추출 수:      {actual_count}개")
    print(f"  프롬프트당 표시:   약 {prompt_count['effective_duration_per_prompt']}초")
    if prompt_count["was_clamped"]:
        print(
            f"  범위 조정:         원래 {prompt_count['raw_prompts']}개 "
            f"-> {prompt_count['total_prompts']}개 "
            f"(권장 {cfg.scene.manual_prompt_min}~{cfg.scene.manual_prompt_max})"
        )
    print()
    print(thin_sep)
    print("  상세 버전 미리보기 (처음 800자)")
    print(thin_sep)

    preview = detailed[:800]
    for line in preview.splitlines():
        print(f"  {line}")
    if len(detailed) > 800:
        print(f"  ... (이하 {len(detailed) - 800:,}자 생략)")

    print()
    print(thin_sep)
    print("  클린 버전 미리보기 (처음 500자)")
    print(thin_sep)

    clean_preview = clean[:500]
    for line in clean_preview.splitlines():
        print(f"  {line}")
    if len(clean) > 500:
        print(f"  ... (이하 {len(clean) - 500:,}자 생략)")

    print()
    print(sep)


# ============================================
# 9. 전체 이미지 프롬프트 생성 프로세스
# ============================================
def run(script: str) -> Dict:
    """
    이미지 프롬프트 생성 모듈의 전체 프로세스를 실행합니다.

    실행 흐름:
      1. 스크립트 글자 수 기반 프롬프트 수 자동 계산
      2. 스크립트를 섹션별로 분할
      3. 섹션별로 Claude API 순차 호출 (연속성 유지)
      4. 상세 버전 합치기
      5. 클린 버전 생성 (복사-붙여넣기용)
      6. 결과 출력 및 반환

    Args:
        script: 전체 스크립트 텍스트

    Returns:
        dict: {
            "detailed": str,       # 상세 버전 전문
            "clean": str,          # 클린 버전 전문
            "prompt_count": dict,  # 프롬프트 수 계산 결과
        }
    """
    print()
    print("=" * 60)
    print("  Step 3: 이미지 프롬프트 생성")
    print("=" * 60)

    # 1. 프롬프트 수 계산
    print()
    print("[이미지 프롬프트] 프롬프트 수 계산 중...")
    prompt_count = calculate_prompt_count(script)

    print(
        f"[이미지 프롬프트] 예상 영상 길이: {prompt_count['estimated_minutes']}분 | "
        f"필요 프롬프트: {prompt_count['total_prompts']}개 | "
        f"프롬프트당 표시: 약 {prompt_count['effective_duration_per_prompt']}초"
    )

    if prompt_count["was_clamped"]:
        print(
            f"[이미지 프롬프트] 범위 조정: "
            f"계산값 {prompt_count['raw_prompts']}개 -> "
            f"권장 범위 내 {prompt_count['total_prompts']}개"
        )

    # 2. 이미지 프롬프트 생성
    print()
    print(
        f"[이미지 프롬프트] 나노바나나프로 프롬프트 생성 중... "
        f"({prompt_count['total_prompts']}개)"
    )
    detailed = generate_image_prompts(script, prompt_count)

    print()
    print("[이미지 프롬프트] 이미지 프롬프트 생성 완료!")

    # 3. 클린 버전 생성
    print("[이미지 프롬프트] 클린 버전 생성 중... (복사-붙여넣기용)")
    clean = create_clean_version(detailed)
    print("[이미지 프롬프트] 클린 버전 생성 완료!")

    # 4. 결과 출력
    _display_result(prompt_count, detailed, clean)

    print(
        f"[이미지 프롬프트] 이미지 프롬프트 생성 단계가 완료되었습니다."
    )
    print()

    return {
        "detailed": detailed,
        "clean": clean,
        "prompt_count": prompt_count,
    }


# ============================================
# 직접 실행 시 테스트
# ============================================
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="이미지 프롬프트 생성 모듈 테스트")
    parser.add_argument(
        "--script-file",
        type=str,
        default=None,
        help="스크립트 텍스트 파일 경로 (미지정 시 더미 스크립트 사용)",
    )
    args = parser.parse_args()

    if args.script_file:
        test_script = Path(args.script_file).read_text(encoding="utf-8")
    else:
        # 더미 스크립트
        test_script = """
=== 섹션 1: 후킹 (30초~1분) ===
당신은 지금 이 순간에도 거짓말을 하고 있습니다.

=== 섹션 2: 맥락 진입 (2~3분) ===
1960년대, 심리학의 역사가 시작되었습니다.

=== 섹션 3: 핵심 전개 (3~5분) ===
실험 결과는 놀라웠습니다.

=== 섹션 4: 반전/심화 (3~5분) ===
그런데 여기서 끝이 아닙니다.

=== 섹션 5: 일상 연결 + 마무리 (2~3분) ===
지금 이 순간에도 당신의 뇌는 판단을 내리고 있습니다.

[참고문헌]
- 테스트 출처
"""
        print("[테스트] 더미 스크립트를 사용합니다.")

    result = run(test_script)

    print()
    print("=" * 60)
    print("  이미지 프롬프트 결과 요약")
    print("=" * 60)
    print(f"  총 프롬프트 수:  {result['prompt_count']['total_prompts']}개")
    print(f"  상세 버전 길이:  {len(result['detailed']):,}자")
    print(f"  클린 버전 길이:  {len(result['clean']):,}자")
    print("=" * 60)
