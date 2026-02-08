"""
유튜브 심리학 채널 롱폼 자동화 시스템 — 메인 실행 파일 (main.py)
================================================================
모든 파이프라인 모듈을 순차적으로 실행하여
기획 → 스크립트 → 이미지 프롬프트 → 썸네일 → SEO 결과물을 생성합니다.

실행 방법:
    cd psychology_youtube_automation
    python main.py

파이프라인 순서:
    Step 1: 기획 (planner)         — 주제 5개 생성 → 사용자 선택
    Step 2: 스크립트 (script)      — 나레이션 스크립트 생성 + 검증
    Step 3: 이미지 프롬프트 (image) — 나노바나나프로 프롬프트 생성
    Step 4: 썸네일 (thumbnail)     — 썸네일 프롬프트 3안
    Step 5: SEO (seo)              — 제목/설명/태그/해시태그
    Step 6: 저장 및 완료           — output/ 폴더에 결과물 일괄 저장
"""

from __future__ import annotations

import re
import sys
import traceback
from datetime import date
from pathlib import Path

# ── 프로젝트 루트를 sys.path에 추가 ──
_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from config import cfg

from modules import planner
from modules import script_generator
from modules import image_prompter
from modules import thumbnail_prompter
from modules import seo_generator


# ============================================
# 유틸리티: 주제명 → 폴더명 변환
# ============================================
def _sanitize_topic_name(topic: str) -> str:
    """
    주제명에서 공백과 특수문자를 제거하여 폴더명으로 사용 가능한 문자열을 반환합니다.

    예: "밀그램의 복종 실험 — 평범한 사람이 악을 행하는 순간"
        → "밀그램의복종실험_평범한사람이악을행하는순간"

    Args:
        topic: 원래 주제명

    Returns:
        str: 폴더명으로 사용 가능한 문자열
    """
    # 특수문자를 언더스코어로 변환
    sanitized = re.sub(r"[—\-–/\\|:*?\"<>.,!@#$%^&()+=\[\]{}~`';]", "_", topic)
    # 공백 제거
    sanitized = sanitized.replace(" ", "")
    # 연속 언더스코어 정리
    sanitized = re.sub(r"_+", "_", sanitized)
    # 앞뒤 언더스코어 제거
    sanitized = sanitized.strip("_")
    return sanitized


# ============================================
# 유틸리티: 파일 저장
# ============================================
def _save_file(folder: Path, filename: str, content: str) -> Path:
    """
    결과물을 파일로 저장합니다.

    Args:
        folder: 저장 폴더 경로
        filename: 파일명
        content: 저장할 텍스트

    Returns:
        Path: 저장된 파일의 전체 경로
    """
    filepath = folder / filename
    filepath.write_text(content, encoding="utf-8")
    return filepath


# ============================================
# 유틸리티: 중간 결과 비상 저장
# ============================================
def _emergency_save(folder: Path, results: dict) -> None:
    """
    에러 발생 시 그 시점까지의 결과물을 저장합니다.

    Args:
        folder: 저장 폴더 경로
        results: 현재까지 수집된 결과 dict
    """
    print()
    print("[비상 저장] 현재까지의 결과물을 저장합니다...")

    saved_count = 0

    if results.get("plan"):
        _save_file(folder, "01_plan.txt", results["plan"])
        saved_count += 1

    if results.get("script"):
        _save_file(folder, "02_script.txt", results["script"])
        saved_count += 1

    if results.get("image_detailed"):
        _save_file(folder, "03_image_prompts_detailed.txt", results["image_detailed"])
        saved_count += 1

    if results.get("image_clean"):
        _save_file(folder, "03_image_prompts_clean.txt", results["image_clean"])
        saved_count += 1

    if results.get("thumbnail"):
        _save_file(folder, "04_thumbnail_prompt.txt", results["thumbnail"])
        saved_count += 1

    if results.get("seo"):
        _save_file(folder, "05_seo.txt", results["seo"])
        saved_count += 1

    if saved_count > 0:
        print(f"[비상 저장] {saved_count}개 파일 저장 완료: {folder}")
    else:
        print("[비상 저장] 저장할 결과물이 없습니다.")


# ============================================
# 시작 메시지
# ============================================
def _print_start_banner() -> None:
    """프로그램 시작 배너를 출력합니다."""
    sep = "=" * 60

    print()
    print(sep)
    print("  심리학 유튜브 롱폼 자동화 시스템")
    print(sep)
    print()
    print(f"  채널 컨셉:   {cfg.channel.concept}")
    print(f"  타겟 시청자: {cfg.channel.target_audience}")
    print(f"  영상 길이:   {cfg.script.video_length_min}~{cfg.script.video_length_max}분")
    print(f"  AI 모델:     {cfg.ai.model}")
    print()
    print("  파이프라인:")
    print("    Step 1: 기획 (주제 선택)")
    print("    Step 2: 스크립트 생성")
    print("    Step 3: 이미지 프롬프트 생성")
    print("    Step 4: 썸네일 프롬프트 생성")
    print("    Step 5: SEO 메타데이터 생성")
    print("    Step 6: 결과 저장 및 완료")
    print()
    print(sep)
    print()


# ============================================
# 완료 메시지
# ============================================
def _print_completion_banner(
    folder: Path,
    script_chars: int,
    estimated_minutes: float,
    prompt_count: int,
    file_list: list,
) -> None:
    """프로그램 완료 배너를 출력합니다."""
    sep = "=" * 60

    print()
    print(sep)
    print("  모든 작업이 완료되었습니다!")
    print(sep)
    print()
    print(f"  저장 위치:        {folder}")
    print(f"  스크립트:         {script_chars:,}자 (약 {estimated_minutes}분)")
    print(f"  이미지 프롬프트:  {prompt_count}개 (클린 버전 포함)")
    print(f"  썸네일:           3안")
    print(f"  SEO:              제목 3안 + 설명 + 태그 + 해시태그")
    print()

    print("  저장된 파일:")
    for f in file_list:
        print(f"    - {f}")
    print()

    print(sep)
    print("  다음 단계:")
    print("  1. 03_image_prompts_clean.txt의 프롬프트를")
    print("     나노바나나프로에 입력하여 이미지 생성")
    print("  2. 02_script.txt를 ElevenLabs에서 음성으로 변환")
    print("  3. 생성된 이미지로 루프 영상 제작 후 영상 편집")
    print("  4. 04_thumbnail_prompt.txt로 썸네일 이미지 생성")
    print("  5. 05_seo.txt의 제목/설명/태그로 유튜브 업로드")
    print(sep)
    print()


# ============================================
# 메인 실행
# ============================================
def main() -> None:
    """
    전체 파이프라인을 순차적으로 실행합니다.

    실행 흐름:
      Step 1: 기획     → planner.run()
      Step 2: 스크립트  → script_generator.run()
      Step 3: 이미지    → image_prompter.run()
      Step 4: 썸네일    → thumbnail_prompter.run()
      Step 5: SEO      → seo_generator.run()
      Step 6: 저장     → output/ 폴더에 일괄 저장

    에러 발생 시:
      - 어떤 모듈에서 에러가 났는지 표시
      - 그 시점까지의 결과물은 비상 저장
    """
    _print_start_banner()

    # 결과 수집용 dict
    results: dict = {}
    current_step = ""

    # 출력 폴더 준비 (날짜 + 임시명, 주제 선택 후 갱신)
    today = date.today().isoformat()  # "2026-02-08"
    output_folder = cfg.paths.get_output_folder(today, "작업중")

    try:
        # ──────────────────────────────────────
        # Step 1: 기획
        # ──────────────────────────────────────
        current_step = "Step 1: 기획"

        if cfg.pipeline.run_planner:
            planner_result = planner.run()

            selected_topic = planner_result["topic_title"]
            topic_detail = planner_result["topic_detail"]
            full_response = planner_result["full_response"]

            # 주제명으로 출력 폴더 갱신
            sanitized = _sanitize_topic_name(selected_topic)
            output_folder = cfg.paths.get_output_folder(today, sanitized)

            # 기획 결과 저장
            plan_content = (
                f"선택된 주제: {selected_topic}\n"
                f"선택 번호: {planner_result['topic_number']}\n"
                f"\n{'='*50}\n"
                f"선택된 주제 상세:\n"
                f"{'='*50}\n"
                f"{topic_detail}\n"
                f"\n{'='*50}\n"
                f"전체 주제 제안 (AI 원문):\n"
                f"{'='*50}\n"
                f"{full_response}\n"
            )
            results["plan"] = plan_content
        else:
            print("[건너뜀] Step 1: 기획 (config에서 비활성화)")
            selected_topic = input("  주제를 직접 입력하세요: ").strip()
            sanitized = _sanitize_topic_name(selected_topic)
            output_folder = cfg.paths.get_output_folder(today, sanitized)

        # ──────────────────────────────────────
        # Step 2: 스크립트 생성
        # ──────────────────────────────────────
        current_step = "Step 2: 스크립트 생성"

        if cfg.pipeline.run_script:
            script_result = script_generator.run(selected_topic)

            script_text = script_result["script"]
            script_chars = script_result["char_count"]
            estimated_minutes = script_result["estimated_minutes"]

            results["script"] = script_text
        else:
            print("[건너뜀] Step 2: 스크립트 생성 (config에서 비활성화)")
            script_text = ""
            script_chars = 0
            estimated_minutes = 0.0

        # ──────────────────────────────────────
        # Step 3: 이미지 프롬프트 생성
        # ──────────────────────────────────────
        current_step = "Step 3: 이미지 프롬프트 생성"

        if cfg.pipeline.run_image_prompts and script_text:
            image_result = image_prompter.run(script_text)

            results["image_detailed"] = image_result["detailed"]
            results["image_clean"] = image_result["clean"]
            prompt_count = image_result["prompt_count"]["total_prompts"]
        else:
            if not script_text:
                print("[건너뜀] Step 3: 스크립트가 없어 이미지 프롬프트를 생성할 수 없습니다.")
            else:
                print("[건너뜀] Step 3: 이미지 프롬프트 생성 (config에서 비활성화)")
            prompt_count = 0

        # ──────────────────────────────────────
        # Step 4: 썸네일 프롬프트 생성
        # ──────────────────────────────────────
        current_step = "Step 4: 썸네일 프롬프트 생성"

        if cfg.pipeline.run_thumbnail and script_text:
            thumbnail_result = thumbnail_prompter.run(selected_topic, script_text)
            results["thumbnail"] = thumbnail_result
        else:
            if not script_text:
                print("[건너뜀] Step 4: 스크립트가 없어 썸네일을 생성할 수 없습니다.")
            else:
                print("[건너뜀] Step 4: 썸네일 프롬프트 생성 (config에서 비활성화)")

        # ──────────────────────────────────────
        # Step 5: SEO 메타데이터 생성
        # ──────────────────────────────────────
        current_step = "Step 5: SEO 메타데이터 생성"

        if cfg.pipeline.run_seo and script_text:
            seo_result = seo_generator.run(selected_topic, script_text)
            results["seo"] = seo_result
        else:
            if not script_text:
                print("[건너뜀] Step 5: 스크립트가 없어 SEO를 생성할 수 없습니다.")
            else:
                print("[건너뜀] Step 5: SEO 메타데이터 생성 (config에서 비활성화)")

        # ──────────────────────────────────────
        # Step 6: 결과물 저장
        # ──────────────────────────────────────
        current_step = "Step 6: 결과물 저장"

        print()
        print("=" * 60)
        print("  Step 6: 결과물 저장")
        print("=" * 60)
        print()

        saved_files: list = []

        if results.get("plan"):
            path = _save_file(output_folder, "01_plan.txt", results["plan"])
            saved_files.append(path.name)
            print(f"  [저장] {path.name}")

        if results.get("script"):
            path = _save_file(output_folder, "02_script.txt", results["script"])
            saved_files.append(path.name)
            print(f"  [저장] {path.name}")

        if results.get("image_detailed"):
            path = _save_file(
                output_folder, "03_image_prompts_detailed.txt",
                results["image_detailed"],
            )
            saved_files.append(path.name)
            print(f"  [저장] {path.name}")

        if results.get("image_clean"):
            path = _save_file(
                output_folder, "03_image_prompts_clean.txt",
                results["image_clean"],
            )
            saved_files.append(path.name)
            print(f"  [저장] {path.name}")

        if results.get("thumbnail"):
            path = _save_file(
                output_folder, "04_thumbnail_prompt.txt",
                results["thumbnail"],
            )
            saved_files.append(path.name)
            print(f"  [저장] {path.name}")

        if results.get("seo"):
            path = _save_file(output_folder, "05_seo.txt", results["seo"])
            saved_files.append(path.name)
            print(f"  [저장] {path.name}")

        print()
        print(f"  총 {len(saved_files)}개 파일 저장 완료")

        # ──────────────────────────────────────
        # 완료 배너
        # ──────────────────────────────────────
        _print_completion_banner(
            folder=output_folder,
            script_chars=script_chars,
            estimated_minutes=estimated_minutes,
            prompt_count=prompt_count,
            file_list=saved_files,
        )

    except KeyboardInterrupt:
        print()
        print()
        print("=" * 60)
        print(f"  [중단] 사용자가 프로그램을 중단했습니다. ({current_step})")
        print("=" * 60)
        _emergency_save(output_folder, results)

    except SystemExit:
        # sys.exit()은 모듈 내부에서 API 키 미설정 등으로 호출됨
        _emergency_save(output_folder, results)
        raise

    except Exception as e:
        print()
        print("=" * 60)
        print(f"  [오류] {current_step}에서 에러가 발생했습니다.")
        print("=" * 60)
        print()
        print(f"  에러 유형: {type(e).__name__}")
        print(f"  에러 내용: {e}")
        print()
        print("  상세 traceback:")
        traceback.print_exc()
        print()
        print("=" * 60)

        _emergency_save(output_folder, results)

        print()
        print("  프로그램을 종료합니다.")
        print("  중간 결과물이 저장되었으니 확인 후 재시작하세요.")
        print("=" * 60)
        sys.exit(1)


# ============================================
# 엔트리포인트
# ============================================
if __name__ == "__main__":
    main()
