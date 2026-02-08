"""
유튜브 심리학 채널 롱폼 자동화 — 설정 파일 (config.py)
=====================================================
모든 파이프라인 모듈이 참조하는 중앙 설정 파일입니다.
API 키, 스타일 앵커, 컬러 팔레트, 스크립트/이미지 파라미터 등
시스템 전체의 동작을 제어합니다.

사용법:
    from config import cfg
    print(cfg.CHANNEL_NAME)
    print(cfg.COLOR_PALETTE["primary"])
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional


# ============================================
# 프로젝트 루트 경로
# ============================================
BASE_DIR = Path(__file__).resolve().parent


# ============================================
# 1. 채널 기본 정보
# ============================================
@dataclass
class ChannelConfig:
    """채널 기본 정보 및 타겟 시청자 설정"""
    name: str = "채널명"
    concept: str = "흥미롭고 재미있는 심리학"
    target_audience: str = "심리학에 관심 있는 20~40대 한국어 사용자"
    language: str = "ko"
    category: str = "교육/심리학"


# ============================================
# 2. AI API 설정 (스크립트 생성용)
# ============================================
@dataclass
class AIConfig:
    """
    LLM API 설정 — 기획, 스크립트, SEO 등 텍스트 생성에 사용
    지원 프로바이더: claude / openai / gemini
    """
    provider: str = "claude"
    api_key: str = os.getenv("AI_API_KEY", "your-api-key-here")
    model: str = "claude-opus-4-6"

    # 요청 파라미터
    max_tokens: int = 8192
    temperature: float = 0.7


# ============================================
# 3. 이미지 생성 API 설정 (추후 자동화 대비)
# ============================================
@dataclass
class ImageAPIConfig:
    """
    이미지 생성 API 설정 — 나노바나나프로(Nano Banana Pro) 사용 예정
    현재는 수동 붙여넣기 방식이며, enabled=True 시 자동 생성으로 전환
    """
    enabled: bool = False                  # True로 변경 시 자동 생성 활성화
    provider: str = "gemini"               # gemini (나노바나나프로)
    api_key: str = os.getenv("IMAGE_API_KEY", "your-gemini-api-key-here")
    model: str = "gemini-3-pro-image"
    output_resolution: str = "1920x1080"   # 16:9 풀HD


# ============================================
# 4. 음성(TTS) 생성 설정 (수동 생성, 추후 자동화 대비)
# ============================================
@dataclass
class TTSConfig:
    """
    ElevenLabs TTS 설정 — 현재는 수동으로 ElevenLabs에서 직접 생성
    enabled=True 시 파이프라인 내에서 자동 음성 생성
    """
    enabled: bool = False
    provider: str = "elevenlabs"
    api_key: str = os.getenv("TTS_API_KEY", "your-elevenlabs-api-key-here")
    voice_id: str = os.getenv("TTS_VOICE_ID", "your-voice-id")
    model: str = "eleven_multilingual_v2"

    # 음성 파라미터
    stability: float = 0.5
    similarity_boost: float = 0.75
    style: float = 0.3

    @property
    def settings(self) -> Dict[str, float]:
        """ElevenLabs API에 전달할 음성 설정 딕셔너리"""
        return {
            "stability": self.stability,
            "similarity_boost": self.similarity_boost,
            "style": self.style,
        }


# ============================================
# 5. 비주얼 스타일 설정
# ============================================
@dataclass
class StyleConfig:
    """
    이미지 프롬프트에 공통 적용되는 스타일 앵커 및 컬러 팔레트
    모든 이미지 프롬프트는 style_anchor로 시작하며,
    color_palette 내 색상을 일관되게 사용
    """
    style_anchor: str = (
        "2D animation style, consistent flat illustration, "
        "clean bold linework, limited color palette with "
        "warm muted earth tones (dusty rose, terracotta, "
        "warm beige, soft amber) and ONE BRIGHT WARM CORAL "
        "accent color (#FF6B5B), editorial psychology illustration, "
        "soft warm ambient lighting, minimalist background "
        "with subtle paper texture, Korean webtoon-inspired aesthetic"
    )

    accent_color: str = "#FF6B5B"  # 웜 코랄 (트렌디한 따뜻한 계열)

    color_palette: Dict[str, str] = field(default_factory=lambda: {
        "primary":    "#FF6B5B",   # 웜 코랄 (악센트)
        "secondary":  "#E8C4B8",   # 더스티 로즈
        "tertiary":   "#C4956A",   # 테라코타
        "background": "#F5EDE8",   # 웜 베이지
        "dark":       "#4A3728",   # 웜 브라운 (텍스트/라인)
        "soft":       "#F0C987",   # 소프트 앰버
    })

    def palette_description(self) -> str:
        """이미지 프롬프트에 삽입할 컬러 팔레트 설명문 생성"""
        return (
            f"- Primary accent: Warm Coral ({self.accent_color})\n"
            f"- Secondary: Dusty Rose, Terracotta, Warm Beige, Soft Amber\n"
            f"- Dark (linework/text): Warm Brown\n"
            f"- 모든 이미지에서 이 팔레트를 일관되게 유지"
        )


# ============================================
# 6. 스크립트 설정
# ============================================
@dataclass
class ScriptConfig:
    """
    영상 길이 및 스크립트 분량 설정
    한국어 나레이션 기준 분당 약 300자
    """
    video_length_min: int = 10             # 최소 영상 길이 (분)
    video_length_max: int = 20             # 최대 영상 길이 (분)
    chars_per_minute: int = 300            # 한국어 나레이션 기준 분당 글자 수

    @property
    def min_chars(self) -> int:
        """최소 스크립트 글자 수"""
        return self.video_length_min * self.chars_per_minute   # 3,000자

    @property
    def max_chars(self) -> int:
        """최대 스크립트 글자 수"""
        return self.video_length_max * self.chars_per_minute   # 6,000자


# ============================================
# 7. 이미지 프롬프트 / 장면 설정
# ============================================
@dataclass
class SceneConfig:
    """
    이미지 프롬프트 수 자동 판단을 위한 루프 영상 및 장면 설정

    핵심 개념:
      - 루프 영상 1개 = loop_duration 초
      - 전환 오버랩 = transition_overlap 초
      - 유효 장면 표시 시간 = loop_duration - transition_overlap 초
      - 장면 그룹핑: 하나의 스토리 장면을 여러 서브 장면으로 분할
    """
    loop_duration: int = 5                  # 루프 영상 1개의 길이 (초)
    transition_overlap: int = 1             # 루프 간 전환 오버랩 (초)
    avg_scene_duration: float = 17.5        # 스토리 장면 1개의 평균 길이 (초)
    avg_sub_scenes: float = 3.5             # 스토리 장면당 평균 서브 장면 수

    # 수동 이미지 생성 시 권장 범위 (방향 A)
    manual_prompt_min: int = 50
    manual_prompt_max: int = 80

    # API 자동 생성 시 제한 없음 (방향 B)
    auto_mode_unlimited: bool = False

    @property
    def effective_scene_duration(self) -> int:
        """루프 영상의 유효 장면 표시 시간 (초)"""
        return self.loop_duration - self.transition_overlap

    def calculate_image_prompts(
        self,
        script_text: str,
        chars_per_minute: int = 300,
        clamp_to_manual_range: bool = True,
    ) -> Dict:
        """
        스크립트 길이에 따라 필요한 이미지 프롬프트 수를 자동 계산

        Args:
            script_text: 스크립트 전문 텍스트
            chars_per_minute: 분당 글자 수 (기본 300)
            clamp_to_manual_range: True면 수동 권장 범위(50~80)로 클램핑

        Returns:
            dict: 계산 결과 (영상 길이, 스토리 장면 수, 총 프롬프트 수 등)
        """
        # 공백/줄바꿈 제거 후 글자 수 산출
        total_chars = len(script_text.replace(" ", "").replace("\n", ""))
        estimated_minutes = total_chars / chars_per_minute
        estimated_seconds = estimated_minutes * 60

        # 스토리 장면 수
        num_story_scenes = int(estimated_seconds / self.avg_scene_duration)

        # 총 이미지 프롬프트 수
        total_prompts = int(num_story_scenes * self.avg_sub_scenes)

        # 수동 모드: 권장 범위로 클램핑
        if clamp_to_manual_range and not self.auto_mode_unlimited:
            total_prompts = max(self.manual_prompt_min,
                                min(total_prompts, self.manual_prompt_max))

        return {
            "total_chars": total_chars,
            "estimated_video_length": f"{estimated_minutes:.1f}분",
            "estimated_seconds": round(estimated_seconds, 1),
            "story_scenes": num_story_scenes,
            "total_image_prompts": total_prompts,
            "effective_loop_duration": f"{self.effective_scene_duration}초",
            "avg_display_per_prompt": f"{self.effective_scene_duration}초",
            "note": f"루프 간 {self.transition_overlap}초 오버랩 전환 포함",
        }


# ============================================
# 8. 경로 설정
# ============================================
@dataclass
class PathConfig:
    """프로젝트 내 주요 디렉토리 및 파일 경로"""
    base_dir: Path = BASE_DIR

    @property
    def prompts_dir(self) -> Path:
        return self.base_dir / "prompts"

    @property
    def output_dir(self) -> Path:
        return self.base_dir / "output"

    @property
    def history_dir(self) -> Path:
        return self.base_dir / "history"

    @property
    def modules_dir(self) -> Path:
        return self.base_dir / "modules"

    @property
    def used_topics_file(self) -> Path:
        return self.history_dir / "used_topics.txt"

    # 시스템 프롬프트 파일 경로
    @property
    def planner_prompt(self) -> Path:
        return self.prompts_dir / "planner_prompt.txt"

    @property
    def script_prompt(self) -> Path:
        return self.prompts_dir / "script_prompt.txt"

    @property
    def image_prompt(self) -> Path:
        return self.prompts_dir / "image_prompt.txt"

    @property
    def thumbnail_prompt(self) -> Path:
        return self.prompts_dir / "thumbnail_prompt.txt"

    @property
    def seo_prompt(self) -> Path:
        return self.prompts_dir / "seo_prompt.txt"

    def ensure_dirs(self) -> None:
        """필요한 디렉토리가 없으면 자동 생성"""
        for d in [self.prompts_dir, self.output_dir,
                  self.history_dir, self.modules_dir]:
            d.mkdir(parents=True, exist_ok=True)

    def get_output_folder(self, date_str: str, topic_name: str) -> Path:
        """
        결과물 저장 폴더 경로 생성 및 디렉토리 생성

        Args:
            date_str: 날짜 문자열 (예: "2026-02-08")
            topic_name: 주제명 (예: "밀그램_복종_실험")

        Returns:
            Path: output/2026-02-08_밀그램_복종_실험/
        """
        folder = self.output_dir / f"{date_str}_{topic_name}"
        folder.mkdir(parents=True, exist_ok=True)
        return folder


# ============================================
# 9. 파이프라인 설정
# ============================================
@dataclass
class PipelineConfig:
    """
    파이프라인 실행 순서 및 전역 동작 옵션

    파이프라인 순서:
      1. 기획 (planner)
      2. 스크립트 + 이미지 프롬프트 (script → image_prompter)
      3. 썸네일 프롬프트 (thumbnail_prompter)
      4. SEO 메타데이터 (seo_generator)
    """
    # 실행할 스텝 (True=실행, False=건너뜀)
    run_planner: bool = True
    run_script: bool = True
    run_image_prompts: bool = True
    run_thumbnail: bool = True
    run_seo: bool = True

    # 생산 방식
    production_mode: str = "single"         # "single" = 단건 생산, "batch" = 일괄 (추후)

    # 기획 단계에서 제안할 주제 수
    num_topic_suggestions: int = 5

    # 팩트체크: 프롬프트 단에서 출처 명시 강제
    enforce_source_citation: bool = True

    # 결과물 파일명 규칙
    output_filenames: Dict[str, str] = field(default_factory=lambda: {
        "plan":             "01_plan.txt",
        "script":           "02_script.txt",
        "image_prompts":    "03_image_prompts.txt",
        "thumbnail_prompt": "04_thumbnail_prompt.txt",
        "seo":              "05_seo.txt",
    })


# ============================================
# 10. 통합 설정 객체
# ============================================
@dataclass
class AppConfig:
    """
    전체 애플리케이션 설정을 하나로 묶는 최상위 설정 객체

    사용법:
        from config import cfg
        print(cfg.channel.name)           # "채널명"
        print(cfg.style.accent_color)     # "#FF6B5B"
        print(cfg.paths.output_dir)       # .../output
        result = cfg.scene.calculate_image_prompts(script_text)
    """
    channel: ChannelConfig = field(default_factory=ChannelConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    image_api: ImageAPIConfig = field(default_factory=ImageAPIConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    style: StyleConfig = field(default_factory=StyleConfig)
    script: ScriptConfig = field(default_factory=ScriptConfig)
    scene: SceneConfig = field(default_factory=SceneConfig)
    paths: PathConfig = field(default_factory=PathConfig)
    pipeline: PipelineConfig = field(default_factory=PipelineConfig)

    def __post_init__(self):
        """초기화 후 디렉토리 자동 생성"""
        self.paths.ensure_dirs()

    def summary(self) -> str:
        """현재 설정 요약을 사람이 읽을 수 있는 형태로 반환"""
        sep = "=" * 50
        img_status = "ON" if self.image_api.enabled else "OFF (수동 모드)"
        tts_status = "ON" if self.tts.enabled else "OFF (수동 모드)"
        cite_status = "강제" if self.pipeline.enforce_source_citation else "비활성"

        lines = [
            sep,
            "유튜브 심리학 채널 자동화 -- 현재 설정",
            sep,
            "",
            "[채널]",
            f"  채널명:       {self.channel.name}",
            f"  컨셉:         {self.channel.concept}",
            f"  타겟:         {self.channel.target_audience}",
            f"  언어:         {self.channel.language}",
            "",
            "[AI]",
            f"  프로바이더:    {self.ai.provider}",
            f"  모델:         {self.ai.model}",
            f"  Temperature:  {self.ai.temperature}",
            "",
            "[이미지 API]",
            f"  활성화:       {img_status}",
            f"  프로바이더:    {self.image_api.provider}",
            f"  모델:         {self.image_api.model}",
            f"  해상도:       {self.image_api.output_resolution}",
            "",
            "[TTS]",
            f"  활성화:       {tts_status}",
            f"  프로바이더:    {self.tts.provider}",
            f"  모델:         {self.tts.model}",
            "",
            "[스타일]",
            f"  악센트 컬러:   {self.style.accent_color}",
            f"  팔레트 키:     {list(self.style.color_palette.keys())}",
            "",
            "[스크립트]",
            f"  영상 길이:     {self.script.video_length_min}~{self.script.video_length_max}분",
            f"  분당 글자 수:  {self.script.chars_per_minute}자",
            f"  글자 수 범위:  {self.script.min_chars:,}~{self.script.max_chars:,}자",
            "",
            "[장면/프롬프트]",
            f"  루프 길이:     {self.scene.loop_duration}초",
            f"  오버랩:        {self.scene.transition_overlap}초",
            f"  유효 시간:     {self.scene.effective_scene_duration}초",
            f"  수동 권장:     {self.scene.manual_prompt_min}~{self.scene.manual_prompt_max}개",
            "",
            "[파이프라인]",
            f"  생산 방식:     {self.pipeline.production_mode}",
            f"  출처 명시:     {cite_status}",
            f"  주제 제안 수:  {self.pipeline.num_topic_suggestions}개",
            sep,
        ]
        return "\n".join(lines)


# ============================================
# 싱글톤 설정 인스턴스 — 다른 모듈에서 import하여 사용
# ============================================
cfg = AppConfig()


# ============================================
# 하위 호환용 플랫 변수 (기존 설계서 형식과 동일)
# ============================================
# 채널 기본
CHANNEL_NAME = cfg.channel.name
CHANNEL_CONCEPT = cfg.channel.concept
TARGET_AUDIENCE = cfg.channel.target_audience
LANGUAGE = cfg.channel.language

# AI
AI_PROVIDER = cfg.ai.provider
AI_API_KEY = cfg.ai.api_key
AI_MODEL = cfg.ai.model

# 이미지
IMAGE_API_ENABLED = cfg.image_api.enabled
IMAGE_API_PROVIDER = cfg.image_api.provider
IMAGE_API_KEY = cfg.image_api.api_key
IMAGE_API_MODEL = cfg.image_api.model
IMAGE_OUTPUT_RESOLUTION = cfg.image_api.output_resolution

# TTS
TTS_API_ENABLED = cfg.tts.enabled
TTS_PROVIDER = cfg.tts.provider
TTS_API_KEY = cfg.tts.api_key
TTS_VOICE_ID = cfg.tts.voice_id
TTS_MODEL = cfg.tts.model
TTS_SETTINGS = cfg.tts.settings

# 스타일
STYLE_ANCHOR = cfg.style.style_anchor
ACCENT_COLOR = cfg.style.accent_color
COLOR_PALETTE = cfg.style.color_palette

# 스크립트
VIDEO_LENGTH_MIN = cfg.script.video_length_min
VIDEO_LENGTH_MAX = cfg.script.video_length_max
CHARS_PER_MINUTE = cfg.script.chars_per_minute
SCRIPT_MIN_CHARS = cfg.script.min_chars
SCRIPT_MAX_CHARS = cfg.script.max_chars

# 장면
LOOP_VIDEO_DURATION = cfg.scene.loop_duration
TRANSITION_OVERLAP = cfg.scene.transition_overlap
EFFECTIVE_SCENE_DURATION = cfg.scene.effective_scene_duration


# ============================================
# 직접 실행 시 설정 요약 출력
# ============================================
if __name__ == "__main__":
    print(cfg.summary())
    print()

    # 이미지 프롬프트 계산 데모
    demo_script = "가" * 4500  # 15분 분량 시뮬레이션 (4,500자)
    result = cfg.scene.calculate_image_prompts(demo_script)
    print("📊 이미지 프롬프트 계산 데모 (4,500자 스크립트):")
    for k, v in result.items():
        print(f"  {k}: {v}")
