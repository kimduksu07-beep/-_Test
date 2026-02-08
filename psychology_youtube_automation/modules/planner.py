"""
모듈 1: 기획 엔진 (planner.py)
===============================
유튜브 심리학 채널의 영상 주제를 기획하는 모듈입니다.

파이프라인 위치: Step 1 (가장 먼저 실행)
역할:
  - 이미 사용한 주제를 제외하고 새로운 주제 5개를 AI로 생성
  - 터미널에 보기 좋게 출력
  - 사용자가 번호를 선택하면 해당 주제를 반환
  - 선택된 주제를 history/used_topics.txt에 기록

사용법:
    from modules.planner import run
    result = run()
    # result = {"topic_number": 1, "topic_title": "...", "full_response": "..."}
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path
from typing import List, Optional

# ── 프로젝트 루트를 sys.path에 추가하여 config import 가능하게 함 ──
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from config import cfg


# ============================================
# 상수
# ============================================
MAX_RETRIES = 3           # API 호출 실패 시 최대 재시도 횟수
RETRY_DELAY = 5           # 재시도 간 대기 시간 (초)
API_MAX_TOKENS = 4096     # 기획 응답용 max_tokens


# ============================================
# 유틸리티: Anthropic 클라이언트 생성
# ============================================
def _create_client():
    """
    Anthropic SDK 클라이언트를 생성합니다.
    API 키가 설정되지 않았으면 안내 메시지를 출력하고 종료합니다.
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
        print()
        sys.exit(1)

    try:
        from anthropic import Anthropic
    except ImportError:
        print()
        print("=" * 50)
        print("[오류] anthropic 패키지가 설치되지 않았습니다.")
        print()
        print("설치 방법:")
        print("  pip install anthropic")
        print("=" * 50)
        print()
        sys.exit(1)

    return Anthropic(api_key=api_key)


# ============================================
# 1. 기존 주제 목록 로드
# ============================================
def load_used_topics() -> List[str]:
    """
    history/used_topics.txt에서 이미 사용한 주제 목록을 로드합니다.
    파일이 없으면 빈 파일을 자동 생성하고 빈 리스트를 반환합니다.

    Returns:
        list: 기존에 사용한 주제명 리스트 (빈 줄 제외)
    """
    topics_file = cfg.paths.used_topics_file

    # 파일이 없으면 자동 생성
    if not topics_file.exists():
        cfg.paths.history_dir.mkdir(parents=True, exist_ok=True)
        topics_file.write_text("", encoding="utf-8")
        print("[기획] used_topics.txt 파일을 새로 생성했습니다.")
        return []

    raw = topics_file.read_text(encoding="utf-8")
    topics = [line.strip() for line in raw.splitlines() if line.strip()]

    if topics:
        print(f"[기획] 기존 사용 주제 {len(topics)}개 로드 완료")
    else:
        print("[기획] 기존 사용 주제가 없습니다. (첫 실행)")

    return topics


# ============================================
# 2. 프롬프트 빌드
# ============================================
def _build_prompt(used_topics: List[str]) -> str:
    """
    planner_prompt.txt 템플릿을 읽고 플레이스홀더를 채워 최종 프롬프트를 생성합니다.

    Args:
        used_topics: 제외할 기존 주제 리스트

    Returns:
        str: 완성된 프롬프트 문자열
    """
    template_path = cfg.paths.planner_prompt

    if not template_path.exists():
        print(f"[오류] 프롬프트 템플릿 파일을 찾을 수 없습니다: {template_path}")
        sys.exit(1)

    template = template_path.read_text(encoding="utf-8")

    # 사용 주제 목록 포맷팅
    if used_topics:
        topics_str = "\n".join(f"- {t}" for t in used_topics)
    else:
        topics_str = "(없음 — 첫 번째 기획입니다)"

    # 플레이스홀더 치환
    prompt = template.format(
        channel_concept=cfg.channel.concept,
        target_audience=cfg.channel.target_audience,
        num_suggestions=cfg.pipeline.num_topic_suggestions,
        video_length_min=cfg.script.video_length_min,
        video_length_max=cfg.script.video_length_max,
        used_topics=topics_str,
    )

    return prompt


# ============================================
# 3. Claude API로 주제 생성
# ============================================
def generate_topics(used_topics: Optional[List[str]] = None) -> str:
    """
    Claude API를 호출하여 주제 5개를 생성합니다.
    실패 시 최대 3회까지 재시도합니다.

    Args:
        used_topics: 제외할 기존 주제 리스트 (None이면 자동 로드)

    Returns:
        str: AI가 생성한 주제 목록 원문 텍스트

    Raises:
        SystemExit: 모든 재시도 실패 시
    """
    if used_topics is None:
        used_topics = load_used_topics()

    prompt = _build_prompt(used_topics)
    client = _create_client()

    print()
    print(f"[기획] Claude ({cfg.ai.model})에 주제 생성 요청 중...")
    print(f"[기획] 제외 주제: {len(used_topics)}개")
    print()

    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            message = client.messages.create(
                model=cfg.ai.model,
                max_tokens=API_MAX_TOKENS,
                messages=[{"role": "user", "content": prompt}],
            )

            # 응답 텍스트 추출
            response_text = message.content[0].text
            print(f"[기획] 주제 생성 완료! (토큰 사용: "
                  f"입력 {message.usage.input_tokens}, "
                  f"출력 {message.usage.output_tokens})")
            return response_text

        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES:
                print(f"[기획] API 호출 실패 (시도 {attempt}/{MAX_RETRIES}): {e}")
                print(f"[기획] {RETRY_DELAY}초 후 재시도합니다...")
                time.sleep(RETRY_DELAY)
            else:
                print(f"[기획] API 호출 실패 (시도 {attempt}/{MAX_RETRIES}): {e}")

    # 모든 재시도 실패
    print()
    print("=" * 50)
    print("[오류] 주제 생성에 실패했습니다.")
    print(f"  마지막 에러: {last_error}")
    print()
    print("확인 사항:")
    print("  1. API 키가 올바른지 확인하세요")
    print("  2. 네트워크 연결을 확인하세요")
    print(f"  3. 모델명이 올바른지 확인하세요: {cfg.ai.model}")
    print("=" * 50)
    sys.exit(1)


# ============================================
# 4. 주제 파싱
# ============================================
def _parse_topics(response: str) -> List[dict]:
    """
    AI 응답에서 개별 주제를 파싱하여 구조화된 리스트로 반환합니다.

    각 주제는 다음 형식으로 되어 있다고 가정합니다:
      주제 N: [주제명]
      후킹: ...
      앵글: ...
      핵심 실험/이론: ...
      바이럴 요소: ...
      예상 댓글 반응: ...

    Args:
        response: AI 원문 응답 텍스트

    Returns:
        list[dict]: 파싱된 주제 리스트. 각 dict에는 number, title, full_text 포함
    """
    topics = []

    # "주제 N:" 패턴으로 분할 (숫자 1~9)
    pattern = r"주제\s*(\d)\s*[:：]\s*(.+)"
    matches = list(re.finditer(pattern, response))

    if not matches:
        # 파싱 실패 시 전체를 하나의 주제로 처리
        print("[기획] 주제 형식 파싱에 실패했습니다. 원문을 그대로 표시합니다.")
        return [{"number": 1, "title": "파싱 실패 — 원문 확인 필요", "full_text": response}]

    for i, match in enumerate(matches):
        number = int(match.group(1))
        title = match.group(2).strip().strip("[]")

        # 해당 주제의 전체 텍스트 범위 결정
        start = match.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(response)
        full_text = response[start:end].strip().strip("-").strip()

        topics.append({
            "number": number,
            "title": title,
            "full_text": full_text,
        })

    return topics


# ============================================
# 5. 터미널 출력
# ============================================
def display_topics(response: str) -> List[dict]:
    """
    AI 응답을 파싱하고 터미널에 보기 좋게 출력합니다.

    Args:
        response: AI 원문 응답 텍스트

    Returns:
        list[dict]: 파싱된 주제 리스트
    """
    topics = _parse_topics(response)

    sep = "=" * 60
    thin_sep = "-" * 60

    print()
    print(sep)
    print("  주제 제안 목록")
    print(sep)

    for topic in topics:
        print()
        print(f"  [{topic['number']}] {topic['title']}")
        print(thin_sep)

        # full_text에서 주제 제목 줄을 제외한 상세 내용 출력
        detail_lines = topic["full_text"].splitlines()
        for line in detail_lines:
            stripped = line.strip()
            # 주제 제목 줄은 스킵 (이미 위에서 출력)
            if re.match(r"주제\s*\d\s*[:：]", stripped):
                continue
            if stripped:
                print(f"    {stripped}")

        print()

    print(sep)
    print()

    return topics


# ============================================
# 6. 사용자 입력으로 주제 선택
# ============================================
def select_topic(topics: List[dict]) -> dict:
    """
    사용자에게 번호를 입력받아 주제를 선택합니다.
    유효하지 않은 입력 시 다시 물어봅니다.

    Args:
        topics: display_topics()에서 반환된 주제 리스트

    Returns:
        dict: 선택된 주제 (number, title, full_text)
    """
    valid_numbers = [t["number"] for t in topics]
    min_n, max_n = min(valid_numbers), max(valid_numbers)

    while True:
        try:
            user_input = input(
                f"  사용할 주제 번호를 입력하세요 ({min_n}~{max_n}): "
            ).strip()

            if not user_input:
                print("  [안내] 번호를 입력해주세요.")
                continue

            choice = int(user_input)

            if choice in valid_numbers:
                selected = next(t for t in topics if t["number"] == choice)
                print()
                print(f"  --> 주제 {selected['number']} 선택: {selected['title']}")
                print()
                return selected
            else:
                print(f"  [안내] {min_n}~{max_n} 사이의 번호를 입력해주세요.")

        except ValueError:
            print("  [안내] 숫자만 입력해주세요.")
        except (EOFError, KeyboardInterrupt):
            print()
            print("  [안내] 입력이 취소되었습니다. 프로그램을 종료합니다.")
            sys.exit(0)


# ============================================
# 7. 선택 주제 저장
# ============================================
def save_selected_topic(topic: str) -> None:
    """
    선택된 주제명을 history/used_topics.txt에 추가합니다.
    파일이 없으면 자동 생성합니다.

    Args:
        topic: 저장할 주제명 문자열
    """
    topics_file = cfg.paths.used_topics_file
    cfg.paths.history_dir.mkdir(parents=True, exist_ok=True)

    # 기존 내용 읽기
    existing = ""
    if topics_file.exists():
        existing = topics_file.read_text(encoding="utf-8")

    # 이미 존재하는지 확인 (중복 방지)
    existing_topics = [line.strip() for line in existing.splitlines() if line.strip()]
    if topic.strip() in existing_topics:
        print(f"[기획] 주제가 이미 기록되어 있습니다: {topic}")
        return

    # 추가 (줄 끝에 개행 보장)
    if existing and not existing.endswith("\n"):
        existing += "\n"

    topics_file.write_text(existing + topic.strip() + "\n", encoding="utf-8")
    print(f"[기획] 주제를 사용 목록에 저장했습니다: {topic}")


# ============================================
# 8. 전체 기획 프로세스 실행
# ============================================
def run() -> dict:
    """
    기획 모듈의 전체 프로세스를 순차적으로 실행합니다.

    실행 흐름:
      1. 기존 사용 주제 로드
      2. Claude API로 주제 5개 생성
      3. 터미널에 출력
      4. 사용자 번호 선택
      5. 선택 주제를 used_topics.txt에 저장
      6. 결과 dict 반환

    Returns:
        dict: {
            "topic_number": int,        # 선택된 번호 (1~5)
            "topic_title": str,         # 주제명
            "topic_detail": str,        # 해당 주제의 전체 텍스트
            "full_response": str,       # AI 원문 응답 전체
        }
    """
    print()
    print("=" * 60)
    print("  Step 1: 기획 -- 영상 주제 생성")
    print("=" * 60)

    # 1. 기존 주제 로드
    used_topics = load_used_topics()

    # 2. AI로 주제 생성
    response = generate_topics(used_topics)

    # 3. 터미널에 출력
    topics = display_topics(response)

    # 4. 사용자 선택
    selected = select_topic(topics)

    # 5. 선택 주제 저장
    save_selected_topic(selected["title"])

    # 6. 결과 반환
    result = {
        "topic_number": selected["number"],
        "topic_title": selected["title"],
        "topic_detail": selected["full_text"],
        "full_response": response,
    }

    print("[기획] 기획 단계가 완료되었습니다.")
    print()

    return result


# ============================================
# 직접 실행 시 테스트
# ============================================
if __name__ == "__main__":
    result = run()
    print()
    print("=" * 60)
    print("  기획 결과 요약")
    print("=" * 60)
    print(f"  선택 번호: {result['topic_number']}")
    print(f"  주제명:    {result['topic_title']}")
    print("=" * 60)
