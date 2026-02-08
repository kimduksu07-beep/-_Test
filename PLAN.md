# 유튜브 롱폼 자동화 — 종합 구현 계획서

## 현재 상태 분석

### 구현 완료 (텍스트 생성 파이프라인)
```
Step 1: planner.run()           → 주제 기획 (5개 제안 + 중복 필터링)
Step 2: script_generator.run()  → 나레이션 스크립트 (10~20분, 검증+재시도)
Step 3: image_prompter.run()    → 이미지 프롬프트 (50~80개, Nano Banana Pro용)
Step 4: thumbnail_prompter.run()→ 썸네일 프롬프트 (3개 대안)
Step 5: seo_generator.run()     → SEO 메타데이터 (제목/설명/태그/해시태그)
Step 6: 파일 저장               → output/{날짜}_{주제}/ 폴더에 저장
```

### 수동 처리 중인 영역
| 작업 | 현재 방식 | 자동화 목표 |
|------|----------|------------|
| 이미지 생성 | 프롬프트를 Nano Banana Pro에 수동 붙여넣기 | API 자동 호출 |
| 음성 생성 | 스크립트를 ElevenLabs에 수동 입력 | TTS API 자동화 |
| 영상 편집 | 이미지+음성을 수동으로 편집 | FFmpeg 자동 조립 |
| 썸네일 생성 | 프롬프트로 수동 이미지 생성 | API + 텍스트 오버레이 |
| 유튜브 업로드 | SEO 정보를 보고 수동 업로드 | YouTube Data API v3 |

---

## 확장 파이프라인 (총 12단계)

```
Step  1: planner.run()              ─ 주제 선정          [기존]
Step  2: script_generator.run()     ─ 스크립트 생성       [기존]
Step  3: image_prompter.run()       ─ 이미지 프롬프트     [기존]
Step  4: thumbnail_prompter.run()   ─ 썸네일 프롬프트     [기존]
Step  5: seo_generator.run()        ─ SEO 메타데이터      [기존]
Step  6: tts_generator.run()        ─ 음성/오디오 생성    [신규]
Step  7: image_generator.run()      ─ 이미지 자동 생성    [신규]
Step  8: thumbnail_generator.run()  ─ 썸네일 이미지 생성  [신규]
Step  9: subtitle_generator.run()   ─ 자막 파일 생성      [신규]
Step 10: video_assembler.run()      ─ 영상 조립           [신규]
Step 11: youtube_uploader.run()     ─ 유튜브 업로드       [신규]
Step 12: 결과 저장 + 비용 리포트     ─ 최종 저장          [강화]
```

> Step 6(TTS)과 Step 7(이미지 생성)은 서로 독립적이므로 **병렬 실행** 가능

---

## Phase 0: 기반 리팩토링

### 목표
신규 모듈 추가 전, 공통 인프라를 정비하여 코드 중복 제거 및 확장성 확보

### 작업 내역

#### 0A. `modules/api_client.py` — 공유 API 클라이언트
현재 5개 모듈에 중복된 `_create_client()` + `_call_api()` 패턴을 통합

```python
# 통합 인터페이스
def call_claude(messages: list, max_tokens: int = 8192, label: str = "") -> str
```

#### 0B. `modules/logger.py` — 구조적 로깅
- 콘솔 출력 (현재 스타일 유지, 컬러)
- 파일 로그 (`output/{날짜}_{주제}/pipeline.log`)
- 타임스탬프, 단계명, 심각도 레벨

#### 0C. `requirements.txt` 생성
```
anthropic>=0.40.0
```

#### 0D. `.env.example` 생성
```
AI_API_KEY=
IMAGE_API_KEY=
TTS_API_KEY=
YOUTUBE_CLIENT_SECRET_PATH=
```

### 수정 파일
- 기존 5개 모듈: `_create_client()` → `api_client` import로 교체
- `main.py`: 로깅 통합

---

## Phase 1: 이미지 자동 생성

### 목표
수동 Nano Banana Pro 붙여넣기를 API 자동 호출로 전환

### 1A. `modules/image_generator.py`

| 항목 | 상세 |
|------|------|
| 입력 | `image_prompter.run()["clean"]` (정제된 프롬프트 목록) |
| API | Gemini Imagen (`gemini-3-pro-image`) |
| 해상도 | 1920x1080 (16:9 Full HD) |
| 출력 | `output/{날짜}_{주제}/images/scene_01.png` ~ `scene_XX.png` |

**핵심 기능:**
- 프롬프트 목록 파싱 (`[01]`, `[02]` ... 넘버링 추출)
- Gemini Imagen API 순차 호출 (속도 제한 대응)
- **중단 재개**: `images/_progress.json`에 진행상황 저장, 실패 시 이어서 생성
- 품질 검증: 생성된 이미지 해상도 확인

**Config 추가 (`ImageAPIConfig`):**
```python
generation_delay: float = 2.0        # API 호출 간 딜레이 (초)
batch_size: int = 5                   # 병렬 생성 수 (지원 시)
retry_on_failure: int = 2             # 이미지별 재시도 횟수
save_format: str = "png"
```

### 1B. `modules/thumbnail_generator.py`

- 3개 썸네일 프롬프트 → 3개 이미지 생성 (1280x720)
- Pillow(PIL)로 한국어 텍스트 오버레이
- `output/{날짜}_{주제}/thumbnails/thumb_1.png` ~ `thumb_3.png`

### 비용
- 이미지 1장당 ~$0.04 (Gemini Imagen)
- 60장 기준: **~$2.40/영상**

---

## Phase 2: TTS 음성 자동 생성

### 목표
스크립트 → 나레이션 오디오 파일 자동 변환

### `modules/tts_generator.py`

| 항목 | 상세 |
|------|------|
| 입력 | `script_generator.run()["script"]` (나레이션 텍스트) |
| API | ElevenLabs (`eleven_multilingual_v2`) |
| 출력 | `output/{날짜}_{주제}/audio/narration.mp3` |
| 부산물 | `audio/timestamps.json` (단어 단위 타이밍) |

**처리 흐름:**
1. 스크립트 전처리: 섹션 헤더, `[참고문헌]`, 포맷 마커 제거
2. 세그먼트 분할: ElevenLabs 요청당 ~5000자 제한 대응
3. API 호출: voice_id + settings 적용
4. 오디오 연결: `pydub`로 세그먼트 병합
5. 타이밍 데이터 생성: 자막 동기화 및 이미지 타이밍에 활용

**Config 추가 (`TTSConfig`):**
```python
output_format: str = "mp3_44100_128"
chunk_size: int = 4000
enable_timestamps: bool = True
```

**대체 TTS 프로바이더:**
| 프로바이더 | 한국어 품질 | 5000자 비용 | 비고 |
|-----------|-----------|------------|------|
| ElevenLabs | 상 | ~$1.50 | 기본 권장 |
| Google Cloud TTS | 중상 | ~$0.08 | 저비용 옵션 |
| Naver Clova | 최상 | ~$20 | 한국어 최적, 고비용 |

### 비용
- ElevenLabs 기준: **~$1.50/영상**

---

## Phase 3: 영상 자동 조립

### 목표
이미지 + 오디오 + 자막 → 완성된 MP4 영상

### 3A. `modules/subtitle_generator.py`

- TTS 타이밍 데이터 → SRT/ASS 자막 파일 생성
- 한국어 기준: 줄당 최대 15자, 블록당 2줄, 2~5초 표시
- ASS 포맷: 채널 스타일 (웜 코랄 악센트, 웜 브라운 텍스트) 적용
- 타이밍 데이터 없을 시: `chars_per_minute` 기반 추정 폴백

### 3B. `modules/video_assembler.py` (핵심 모듈)

**기술 선택: FFmpeg** (MoviePy 대비 메모리 효율 우수)
- MoviePy: 전체 영상을 RAM에 로드 → 15분 1080p 60장 = 16GB+ 필요
- FFmpeg: 프레임 단위 처리 → 메모리 사용량 최소

**영상 조립 파이프라인:**

```
1. 이미지 타이밍 계산
   ├─ 오디오 길이 ÷ 이미지 수 = 이미지당 표시 시간
   └─ SceneConfig 설정 반영 (loop_duration, transition_overlap)

2. 개별 클립 생성 (Ken Burns 효과)
   └─ ffmpeg -loop 1 -i scene_XX.png
      -vf "zoompan=z='min(zoom+0.001,1.3)':d={fps*duration}:s=1920x1080"
      -t {display_seconds} clip_XX.mp4

3. 크로스페이드 전환
   └─ xfade=transition=fade:duration=1:offset={N}

4. 클립 병합
   └─ FFmpeg concat demuxer로 전체 연결

5. 오디오 트랙 합성
   └─ ffmpeg -i video.mp4 -i narration.mp3 -c:v copy -c:a aac final.mp4

6. 자막 번인 (선택)
   └─ ffmpeg -i final.mp4 -vf "ass=narration.ass" final_with_subs.mp4
```

**Config 신규 — `VideoConfig`:**
```python
@dataclass
class VideoConfig:
    fps: int = 30
    codec: str = "libx264"
    crf: int = 18                      # 품질 (낮을수록 고품질)
    preset: str = "medium"             # 인코딩 속도 vs 압축률
    audio_codec: str = "aac"
    audio_bitrate: str = "192k"
    transition_type: str = "fade"      # fade, dissolve, wipeleft 등
    ken_burns_zoom_rate: float = 0.001 # 프레임당 줌 속도
    subtitle_style: str = "ass"        # srt 또는 ass
    burn_subtitles: bool = True
```

**출력:** `output/{날짜}_{주제}/video/final.mp4`

---

## Phase 4: 유튜브 자동 업로드

### 목표
완성된 영상 + SEO 메타데이터 + 썸네일로 자동 업로드

### `modules/youtube_uploader.py`

**사전 설정 (1회):**
1. Google Cloud 프로젝트 생성
2. YouTube Data API v3 활성화
3. OAuth 2.0 자격 증명 생성 (데스크톱 앱)
4. `client_secret.json` 다운로드
5. 최초 실행 시 브라우저 OAuth 동의 → `token.json` 생성

**업로드 처리:**
```python
# 1. 영상 업로드 (Resumable Upload)
youtube.videos().insert(
    part="snippet,status",
    body={
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "27",          # 교육
            "defaultLanguage": "ko",
        },
        "status": {
            "privacyStatus": "private",  # 비공개로 시작
            "publishAt": scheduled_time, # 예약 공개
        },
    },
    media_body=MediaFileUpload(video_path, resumable=True),
)

# 2. 썸네일 설정
youtube.thumbnails().set(videoId=video_id, media_body=...)
```

**Config 신규 — `YouTubeConfig`:**
```python
@dataclass
class YouTubeConfig:
    enabled: bool = False
    client_secret_path: str = "client_secret.json"
    token_path: str = "token.json"
    default_privacy: str = "private"
    default_category_id: str = "27"     # 교육
    title_preference: int = 1           # 제목 대안 중 선택 (1~3)
    auto_publish: bool = False
    notify_subscribers: bool = True
```

**API 할당량:** 업로드 1회 = 1,600 단위. 일일 기본 10,000 단위 → **하루 최대 6회 업로드 가능**

---

## Phase 5: 스케줄링 및 콘텐츠 캘린더

### 목표
전체 파이프라인의 무인 자동 실행 + 콘텐츠 일정 관리

### 5A. `modules/scheduler.py`

콘텐츠 캘린더: `history/content_calendar.json`
```json
{
  "scheduled": [
    {"date": "2026-02-10", "time": "18:00", "topic": null, "status": "pending"}
  ],
  "completed": [...]
}
```

### 5B. `run_scheduled.py` — Cron 진입점

비대화형 모드 전용 실행 스크립트:
- 주제 자동 선택 (대화형 입력 없이)
- 전체 파이프라인 실행
- 예약 시간에 맞춰 업로드

```bash
# Cron 설정 예시: 매일 03:00 KST 실행
0 3 * * * cd /path/to/project && python run_scheduled.py >> /var/log/youtube.log 2>&1
```

### 5C. `modules/notifier.py` — 알림

- **Telegram 봇** (권장): 파이프라인 시작/완료/실패 알림
- Slack webhook (대안)

**Config 신규 — `ScheduleConfig`:**
```python
@dataclass
class ScheduleConfig:
    enabled: bool = False
    publish_days: list = ["mon", "wed", "fri"]  # 주 3회
    publish_time_kst: str = "18:00"              # KST 프라임타임
    auto_select_topic: bool = True
    lookahead_days: int = 14
```

---

## Phase 6: 프로덕션 안정화

### 6A. `modules/pipeline_state.py` — 상태 관리 + 재개

```json
{
  "started_at": "2026-02-08T03:00:00",
  "current_step": 5,
  "completed_steps": [1, 2, 3, 4],
  "error": null
}
```
- 실패 시 마지막 성공 단계부터 재개: `python main.py --resume output/2026-02-08_밀그램복종실험/`

### 6B. `modules/cost_tracker.py` — API 비용 추적

```json
{
  "claude_api": {"calls": 8, "estimated_cost": 1.20},
  "gemini_imagen": {"calls": 63, "estimated_cost": 2.52},
  "elevenlabs": {"characters": 4800, "estimated_cost": 1.44},
  "total_estimated": 5.16
}
```

### 6C. 품질 게이트
| 시점 | 검증 항목 |
|------|----------|
| 이미지 생성 후 | 전체 이미지 생성 여부, 파일 크기 확인 |
| TTS 생성 후 | 오디오 길이가 예상 범위 내인지 확인 |
| 영상 조립 후 | 해상도, 길이, 파일 크기 검증 |
| 업로드 전 | 사람 승인 옵션 (`require_human_approval`) |

### 6D. `modules/health_check.py` — 사전 점검
- API 키 유효성 검증
- FFmpeg 설치 확인
- 디스크 공간 확인
- YouTube OAuth 토큰 만료 여부

---

## 영상 1건당 예상 비용

| 항목 | 프로바이더 | 비용 |
|------|-----------|------|
| 스크립트 생성 (Claude) | Anthropic | ~$0.50-1.00 |
| 이미지 프롬프트 (Claude) | Anthropic | ~$0.50-0.80 |
| SEO + 썸네일 프롬프트 (Claude) | Anthropic | ~$0.20-0.30 |
| 이미지 생성 (60장) | Gemini Imagen | ~$2.40 |
| 음성 생성 (5000자) | ElevenLabs | ~$1.50 |
| 유튜브 업로드 | Google API | 무료 (할당량) |
| **합계** | | **~$5-6** |

주 3회 업로드 기준: **월 ~$60-75**

### 비용 최적화 옵션
- TTS를 Google Cloud로 변경: $1.50 → $0.08
- SEO/썸네일 프롬프트에 Haiku 사용: $0.30 → $0.05
- 로컬 Stable Diffusion (GPU 필요): 이미지 비용 $0

---

## 신규 파일 목록

```
psychology_youtube_automation/
    config.py                          # 수정 — VideoConfig, YouTubeConfig 등 추가
    main.py                            # 수정 — Step 6~12 추가, 병렬 실행
    run_scheduled.py                   # 신규 — Cron 진입점
    requirements.txt                   # 신규
    .env.example                       # 신규
    modules/
        api_client.py                  # 신규 — 공유 API 클라이언트
        logger.py                      # 신규 — 구조적 로깅
        pipeline_state.py              # 신규 — 상태 관리/재개
        cost_tracker.py                # 신규 — 비용 추적
        health_check.py                # 신규 — 사전 점검
        tts_generator.py               # 신규 — TTS 음성 생성
        image_generator.py             # 신규 — 이미지 자동 생성
        thumbnail_generator.py         # 신규 — 썸네일 이미지 생성
        subtitle_generator.py          # 신규 — SRT/ASS 자막 생성
        video_assembler.py             # 신규 — FFmpeg 영상 조립
        youtube_uploader.py            # 신규 — 유튜브 업로드
        scheduler.py                   # 신규 — 콘텐츠 캘린더
        notifier.py                    # 신규 — 알림 (Telegram)
    history/
        content_calendar.json          # 신규
        cost_history.json              # 신규
```

---

## 의존성 (`requirements.txt`)

```
# AI / LLM
anthropic>=0.40.0

# 이미지 생성
google-generativeai>=0.8.0
Pillow>=10.0.0

# TTS
elevenlabs>=1.0.0
pydub>=0.25.1

# 영상 조립
ffmpeg-python>=0.2.0

# 유튜브 업로드
google-api-python-client>=2.100.0
google-auth-httplib2>=0.2.0
google-auth-oauthlib>=1.2.0

# 알림
python-telegram-bot>=21.0
requests>=2.31.0

# 유틸리티
python-dotenv>=1.0.0
```

**시스템 의존성:** `ffmpeg` (`apt install ffmpeg`)

---

## 권장 구현 순서

```
Phase 0 (기반 정비) → Phase 2 (TTS) → Phase 1 (이미지) → Phase 3 (영상) → Phase 4 (업로드) → Phase 6 (안정화) → Phase 5 (스케줄링)
```

> TTS를 이미지보다 먼저 구현하는 이유: **오디오 길이가 전체 영상의 "시계"** 역할.
> 정확한 오디오 길이를 알아야 이미지별 표시 시간을 계산할 수 있음.

---

## 기술적 리스크 및 대응

| 리스크 | 대응 |
|--------|------|
| 이미지 스타일 불일치 | `image_prompter.py`의 연속성 메커니즘 활용 + Pillow 색보정 후처리 |
| 한국어 TTS 품질 | ElevenLabs 기본, 불만족 시 Naver Clova 대체 테스트 |
| FFmpeg 복잡성 | 2-pass 방식 (개별 클립 → 병합) 으로 단순화 |
| YouTube API 할당량 | 하루 1~2회 업로드 제한, 필요시 Google에 할당량 증가 요청 |
| 장시간 파이프라인 실패 | `pipeline_state.py`로 중단점 재개, 기존 `_emergency_save()` 확장 |

---

## Phase 7: 고급 기능 (향후)

- **분석 피드백 루프**: YouTube Analytics API → 성과 데이터 → 주제 선정에 반영
- **배치 생산**: 일주일치 콘텐츠 일괄 생산
- **보이스 클로닝**: ElevenLabs 음성 복제 (30분 학습 데이터)
- **배경 음악**: 저작권 프리 BGM 자동 믹싱 (나레이션 시 덕킹)
- **A/B 테스트**: 썸네일 2종 → 24시간 CTR 비교 → 자동 교체
