# 시놀로지 NAS 나만의 모닝 브리핑 봇

시놀로지 NAS(Docker / Container Manager)에서 초경량 단일 컨테이너(`RAM ~100MB`, 포트 `8766`)로 실행되며, 매일 아침 **날씨·미세먼지·구글 캘린더 일정·관심 키워드 뉴스**를 텔레그램으로 자동 브리핑해 주는 개인 비서 봇입니다.

---

## 주요 기능
- **날씨 · 미세먼지 · 생활 팁**: Open-Meteo 무료 API 기반 현재/최저·최고 기온, 강수확률, `PM10`/`PM2.5` 등급, 옷차림·우산·마스크 추천
- **구글 캘린더 연동**: 비공개 iCal(`.ics`) 주소 복사만으로 반복 일정 포함 오늘·내일 일정 자동 표시
- **관심 키워드 뉴스**: Google News Korea RSS로 지정한 키워드별 최신 기사 자동 수집
- **하이브리드 AI 요약**: Gemini API 키를 넣으면 AI 3줄 비서 요약 추가, 키가 없거나 오류 시 기본 포맷으로 자동 폴백
- **전날 밤 21시 우산 알림**: 내일 비·눈 예보가 있을 때만 조용히 알림 발송
- **텔레그램 양방향 명령어**: `/brief`(브리핑), `/weather`(날씨), `/schedule`(일정), `/news`(뉴스)
- **모바일·PC 웹 대시보드 (`:8766`)**: 재시작 없이 시간·요일·지역·키워드·캘린더·토큰 실시간 수정 및 테스트 발송, 히스토리 열람

---

## 시놀로지 NAS 설치 방법 (Container Manager)

1. GitHub 저장소 푸시 후 Actions 초록색 빌드 완료 → GitHub Packages에서 `nas-morning-briefing` 공개(`Public`) 설정
2. 시놀로지 **File Station**에서 `/docker/morning-briefing` 폴더와 그 안에 빈 **`data`** 폴더를 미리 생성합니다.
3. `/docker/morning-briefing` 안에 아래 파일 2개를 업로드합니다:
   - `docker-compose.yml`
   - `.env` (`.env.example` 복사 — 웹 비밀번호가 필요 없으면 그대로 써도 됩니다)
4. **Container Manager → 프로젝트 → 생성**:
   - 경로: `/docker/morning-briefing` → 기존 `docker-compose.yml` 사용 → 빌드!
5. 브라우저에서 **`http://<시놀로지_IP>:8766`** (또는 Tailscale `http://100.x.x.x:8766`) 접속!
6. 상단 **`설정`** 탭에서 텔레그램 Bot Token, Chat ID(자동 찾기 지원), 지역, 뉴스 키워드, 구글 캘린더 `.ics` 주소를 입력하고 저장하면 끝!
