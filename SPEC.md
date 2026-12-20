# 시놀로지 NAS 나만의 모닝 브리핑 봇 사양서 (SPEC)

> **문서 버전**: v1.0  
> **작성일**: 2026-12-20  
> **목표**: 시놀로지 NAS(Docker / Container Manager)에서 24시간 초경량(RAM ~100MB)으로 동작하며, 매일 아침 **날씨·미세먼지·구글 캘린더 일정·관심 키워드 뉴스**를 텔레그램으로 브리핑하고 웹 대시보드에서 실시간 설정을 관리하는 개인 비서 봇 구축

---

## 1. 프로젝트 개요 및 핵심 원칙

### 1.1 핵심 가치
- **초경량 단일 컨테이너**: 별도 DB 서버 없이 `SQLite` 내장 단일 Docker 컨테이너로 구동 (기존 AI 사진 검색기 `8765`와 충돌 없이 `8766` 포트 사용).
- **무료 API 중심 + 선택적 AI 강화**:
  - 날씨·미세먼지(Open-Meteo), 뉴스(Google News Korea RSS), 구글 캘린더(비공개 `.ics` URL) 모두 **무료·무인증(OAuth 불필요)**으로 동작.
  - `Gemini API 키`를 입력하면 AI가 친근한 비서 톤으로 핵심 요약을 생성하고, 미입력 또는 오류 시에도 **구조화된 기본 브리핑 카드로 자동 폴백**되어 발송 누락이 없다.
- **웹 UI 실시간 제어**: 컨테이너를 재시작하거나 `.env`를 매번 수정하지 않고도, 웹 대시보드(`http://<NAS_IP>:8766`)에서 발송 시각·요일·지역·키워드·캘린더 URL·API 키를 바로 변경하고 즉시 테스트 발송할 수 있다.
- **포트포워딩 없는 양방향 텔레그램 봇**: Webhook 대신 Long-Polling 방식을 사용해 시놀로지 외부 포트 개방 없이도 `/brief`, `/weather`, `/schedule`, `/news` 명령어에 즉시 응답한다.

---

## 2. 핵심 기능 사양 (Functional Requirements)

### F1. 우리 동네 날씨 + 미세먼지 + 옷차림/우산 팁
- **데이터 소스**: Open-Meteo Weather API + Open-Meteo Air Quality API + Open-Meteo Geocoding API (무료, API 키 불필요)
- **수집 항목**:
  - 현재 기온, 오늘 최저/최고 기온, 체감온도, 날씨 상태(맑음/흐림/비/눈/소나기 등)
  - 시간대별 최대 강수확률(%) 및 예상 강수량(mm)
  - 미세먼지(`PM10`), 초미세먼지(`PM2.5`) — 한국 환경부 기준 등급(`좋음` / `보통` / `나쁨` / `매우나쁨`)
- **자동 생활 팁 생성**:
  - 기온대별 추천 옷차림 (예: 패딩·코트·자켓·긴팔·반팔 + 일교차 주의)
  - 강수확률 40% 이상 또는 비/눈 코드 감지 시 우산 지참 안내
  - PM10/PM2.5 `나쁨` 이상 시 마스크 권장
- **지역 설정**: 기본값 **서울 (`37.5665, 126.9780`)**, 웹 설정에서 한글/영문 도시명 검색으로 원클릭 변경

### F2. 오늘의 일정 (구글 캘린더 `.ics` 연동)
- **연동 방식**: 구글 캘린더 설정의 **"iCal 형식의 비공개 주소 (`.ics`)"** 등록 (복수 캘린더 지원: 개인 + 가족 + 업무)
  - 복잡한 Google Cloud OAuth2 설정이나 7일 토큰 만료 문제가 없음
- **기능**:
  - `icalendar` + `recurring-ical-events`로 반복 일정(매주/매월/매년) 및 `Asia/Seoul` 시간대 정확히 계산
  - 종일 일정과 시간별 일정(시작~종료 시각, 장소 포함)을 시간순 정렬해 표시

### F3. 관심 키워드 뉴스 요약
- **데이터 소스**: Google News Korea RSS (`https://news.google.com/rss/search?q=...&hl=ko&gl=KR&ceid=KR:ko`)
- **기본 키워드**: `AI`, `IT`, `경제` *(웹 UI에서 칩 형태로 자유롭게 추가/삭제)*
- **기능**:
  - 키워드별 최신 기사(기본 3건, 최근 24~48시간 우선) 수집, 제목 유사/URL 중복 제거
  - 텔레그램 메시지에 클릭 가능한 원문 링크 포함

### F4. 하이브리드 요약 엔진 (Gemini AI + 기본 포맷 자동 폴백)
- **AI 모드 (`GEMINI_API_KEY` 설정 + AI 요약 ON)**:
  - 수집된 날씨·미세먼지·오늘 일정·뉴스 제목 목록을 `gemini-2.5-flash` 모델에 전달
  - 오늘 하루 핵심 포인트(날씨/일정 요약) + 뉴스 키워드별 1~2줄 핵심 브리핑 생성
  - 원문 링크 목록은 AI 환각 방지를 위해 코드에서 정확히 보존해 하단에 첨부
- **기본 모드 (API 키 미설정 / AI OFF / API 장애 시 자동 폴백)**:
  - 이모지·섹션 구분선이 정리된 깔끔한 HTML 포맷 텔레그램 메시지 즉시 생성

### F5. 스케줄 발송 & 전날 밤 우산 알림 & 양방향 텔레그램 명령어
1. **정기 모닝 브리핑**:
   - 기본 **매일 오전 07:00 (`Asia/Seoul`)**
   - 웹 설정에서 시각(`HH:MM`)과 요일(월~일 개별 선택) 자유 변경 → 저장 즉시 `APScheduler` 작업 갱신
2. **전날 밤 21:00 우산 알림 (조건부 발송)**:
   - 매일 설정 시각(기본 **21:00**)에 **내일 날씨**만 조용히 조회
   - 내일 최대 강수확률이 기준치(기본 **50%**) 이상이거나 비/눈 예보가 있을 때만 `"☔ 내일 비/눈 예보 알림"` 발송 (맑은 날엔 알림 없음!)
3. **텔레그램 양방향 명령어** *(보안: 등록된 `TELEGRAM_CHAT_ID`만 허용)*:
   - `/brief` 또는 `브리핑`: 즉시 전체 모닝 브리핑 생성 및 전송
   - `/weather` 또는 `날씨`: 오늘/내일 날씨·미세먼지만 빠르게 전송
   - `/schedule` 또는 `일정`: 오늘·내일 구글 캘린더 일정만 빠르게 전송
   - `/news` 또는 `뉴스`: 관심 키워드 최신 뉴스만 빠르게 전송
   - `/help`: 사용 가능한 명령어 목록

### F6. 경량 웹 대시보드 & 설정 UI (포트 `8766`, 모바일 PWA)
- **대시보드 탭**:
  - 최신 브리핑 미리보기 + **지금 브리핑 테스트 발송** 버튼 + **내일 우산 알림 체크/테스트** 버튼
  - 다음 예약 발송 시각 및 텔레그램 봇 연결 상태 표시
- **설정 탭**:
  - 텔레그램 Bot Token & Chat ID (발급 가이드 링크 포함)
  - 지역 검색(Open-Meteo Geocoding) 및 현재 좌표 확인
  - 모닝 브리핑 발송 시각·요일 토글 / 21시 우산 알림 ON·OFF 및 강수확률 임계값(%)
  - 관심 뉴스 키워드 관리 + 키워드당 기사 수
  - 구글 캘린더 `.ics` URL 목록 관리 (이름 + URL)
  - Gemini API 키, 모델명(`gemini-2.5-flash`), AI 요약 사용 토글
- **히스토리 탭**:
  - 과거 발송된 브리핑 및 우산 알림 기록 열람 (발송 시각, 트리거 유형, 성공/실패 상태, 본문 확인)

---

## 3. 시스템 아키텍처

```mermaid
flowchart LR
    subgraph NAS["시놀로지 NAS (단일 Docker 컨테이너 · 포트 8766)"]
        App["morning-briefing 컨테이너\nFastAPI + React PWA + APScheduler\n+ Telegram Polling Bot"]
        SQLite[("SQLite DB\n(/data/briefing.db)\n설정 · 발송 히스토리")]
    end

    subgraph External["무료 외부 데이터 소스 (Outbound Only)"]
        Meteo["Open-Meteo API\n(날씨 · 미세먼지 · 지오코딩)"]
        GCal["Google Calendar\n(비공개 .ics URL)"]
        GNews["Google News Korea RSS\n(관심 키워드 뉴스)"]
        Gemini["Google Gemini API\n(선택: AI 요약)"]
    end

    subgraph User["사용자 (삼성폰 / PC)"]
        TG["텔레그램 앱\n(매일 07:00 브리핑 · 21:00 우산 알림 · /brief)"]
        Web["웹 대시보드 (Tailscale / LAN)\nhttp://NAS_IP:8766"]
    end

    App <--> SQLite
    App --> Meteo
    App --> GCal
    App --> GNews
    App -.->|"API 키 설정 시"| Gemini
    App <-->|"Bot API (Polling)"| TG
    Web <-->|"HTTP"| App
```

---

## 4. 기술 스택 및 리소스

| 항목 | 기술 스택 | 비고 |
|---|---|---|
| **백엔드 / 스케줄러** | Python 3.11 + **FastAPI** + **APScheduler** + `httpx` | 비동기 HTTP, 경량 |
| **데이터 파싱** | `icalendar`, `recurring-ical-events`, `feedparser`, `tzdata` | 반복 일정·KST·RSS 안정 파싱 |
| **저장소** | **SQLite** (`/data/briefing.db`) | 설정·발송 로그 영구 보관, 별도 DB 컨테이너 불필요 |
| **프론트엔드 UI** | **React + Vite + TypeScript + Tailwind CSS** (PWA) | 멀티스테이지 Docker 빌드로 단일 컨테이너 서빙 |
| **배포** | Docker Compose (`version: "2.4"`) + GitHub Actions (`linux/amd64`) | 시놀로지 Container Manager 호환 |
| **예상 리소스** | **RAM 80 ~ 150MB**, 디스크 **< 50MB** | 기존 AI 사진 검색기와 함께 돌려도 부담 없음 |

---

## 5. 시놀로지 NAS 배포 구조

```text
/volume1/docker/morning-briefing/
├── docker-compose.yml
├── .env              # 선택: 초기 웹 비밀번호(APP_PASSWORD) 및 포트 설정
└── data/             # SQLite DB 저장용 빈 폴더 (미리 생성)
```

- **포트**: `8766` (`http://<시놀로지_IP>:8766` 또는 Tailscale `http://100.x.x.x:8766`)
- **보안**: `.env`에 `APP_PASSWORD`를 설정하면 웹 대시보드 로그인 보호 활성화 (텔레그램 봇은 등록된 `TELEGRAM_CHAT_ID` 외 모든 메시지 무시)
