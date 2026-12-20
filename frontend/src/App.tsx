import React, { useCallback, useEffect, useState } from "react";
import {
  Bell,
  Bot,
  Calendar,
  CheckCircle2,
  Clock,
  CloudRain,
  Eye,
  History as HistoryIcon,
  Loader2,
  Lock,
  MapPin,
  Newspaper,
  Plus,
  Save,
  Search,
  Send,
  Settings as SettingsIcon,
  Sparkles,
  Sun,
  Trash2,
  X,
} from "lucide-react";
import {
  BriefingSettings,
  CityCandidate,
  DetectedChat,
  detectChatId,
  getAuthMe,
  getHistory,
  getSettings,
  getStatus,
  HistoryItem,
  login,
  previewBriefing,
  saveSettings,
  searchCity,
  sendBriefingNow,
  StatusResponse,
  testNaverCalendar,
  testUmbrellaNow,
} from "./api";

type ActiveTab = "dashboard" | "settings" | "history";

const DAY_OPTIONS = [
  { key: "mon", label: "월" },
  { key: "tue", label: "화" },
  { key: "wed", label: "수" },
  { key: "thu", label: "목" },
  { key: "fri", label: "금" },
  { key: "sat", label: "토" },
  { key: "sun", label: "일" },
];

function formatDateTime(iso: string | null): string {
  if (!iso) return "예약 꺼짐";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("ko-KR", {
    month: "2-digit",
    day: "2-digit",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function triggerLabel(src: string): string {
  if (src === "schedule") return "정기 예약";
  if (src === "telegram_cmd") return "텔레그램 명령";
  return "수동 발송";
}

export default function App() {
  // Auth
  const [authChecked, setAuthChecked] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [passwordInput, setPasswordInput] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  // Navigation & feedback
  const [activeTab, setActiveTab] = useState<ActiveTab>("dashboard");
  const [toast, setToast] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Data
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [form, setForm] = useState<BriefingSettings | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);

  // Dashboard preview & action states
  const [previewHtml, setPreviewHtml] = useState<string | null>(null);
  const [previewUsedAi, setPreviewUsedAi] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  // Settings helper states
  const [cityQuery, setCityQuery] = useState("");
  const [cityCandidates, setCityCandidates] = useState<CityCandidate[]>([]);
  const [newKeyword, setNewKeyword] = useState("");
  const [newCalName, setNewCalName] = useState("");
  const [newCalUrl, setNewCalUrl] = useState("");
  const [detectedChats, setDetectedChats] = useState<DetectedChat[]>([]);
  const [naverTestMsg, setNaverTestMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const showToast = (kind: "ok" | "err", text: string) => {
    setToast({ kind, text });
    window.setTimeout(() => {
      setToast((prev) => (prev?.text === text ? null : prev));
    }, 5000);
  };

  useEffect(() => {
    getAuthMe()
      .then((res) => {
        setAuthenticated(res.authenticated);
        setAuthChecked(true);
      })
      .catch(() => {
        setAuthenticated(true);
        setAuthChecked(true);
      });
  }, []);

  const loadAll = useCallback(async () => {
    try {
      const [s, cfg, hist] = await Promise.all([getStatus(), getSettings(), getHistory(30)]);
      setStatus(s);
      setForm(cfg);
      setHistory(hist.items);
      if (s.latest_briefing && !previewHtml) {
        setPreviewHtml(s.latest_briefing.content_html);
        setPreviewUsedAi(s.latest_briefing.used_ai);
      }
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "데이터를 불러오지 못했습니다.");
    }
  }, [previewHtml]);

  useEffect(() => {
    if (!authChecked || !authenticated) return;
    loadAll();
  }, [authChecked, authenticated]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    try {
      await login(passwordInput);
      setAuthenticated(true);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "로그인 실패");
    }
  };

  const handlePreview = async () => {
    setBusyAction("preview");
    try {
      const res = await previewBriefing();
      setPreviewHtml(res.content_html);
      setPreviewUsedAi(res.used_ai);
      showToast("ok", res.used_ai ? "Gemini AI 요약 미리보기 생성 완료!" : "기본 브리핑 미리보기 생성 완료!");
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "미리보기 실패");
    } finally {
      setBusyAction(null);
    }
  };

  const handleSendNow = async () => {
    setBusyAction("send");
    try {
      const res = await sendBriefingNow();
      setPreviewHtml(res.content_html);
      setPreviewUsedAi(res.used_ai);
      showToast("ok", "텔레그램으로 모닝 브리핑을 발송했습니다!");
      await loadAll();
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "발송 실패");
    } finally {
      setBusyAction(null);
    }
  };

  const handleUmbrellaTest = async () => {
    setBusyAction("umbrella");
    try {
      const res = await testUmbrellaNow(true);
      if (res.content_html) {
        setPreviewHtml(res.content_html);
        setPreviewUsedAi(false);
      }
      showToast("ok", res.sent ? "내일 우산 알림 테스트를 발송했습니다!" : res.reason || "완료");
      await loadAll();
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "우산 알림 테스트 실패");
    } finally {
      setBusyAction(null);
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form) return;
    setBusyAction("save");
    try {
      await saveSettings(form);
      await loadAll();
      showToast("ok", "설정이 저장되어 스케줄러에 즉시 반영되었습니다!");
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "설정 저장 실패");
    } finally {
      setBusyAction(null);
    }
  };

  const handleSearchCity = async () => {
    if (!cityQuery.trim()) return;
    setBusyAction("city");
    try {
      const res = await searchCity(cityQuery.trim());
      setCityCandidates(res.items);
      if (res.items.length === 0) {
        showToast("err", "검색된 지역이 없습니다. 시/구 단위(예: 서울, 분당, 부산)로 검색해 보세요.");
      }
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "지역 검색 실패");
    } finally {
      setBusyAction(null);
    }
  };

  const handleDetectChatId = async () => {
    if (!form?.telegram_bot_token.trim()) {
      showToast("err", "먼저 텔레그램 Bot Token을 입력해 주세요.");
      return;
    }
    setBusyAction("chatid");
    try {
      const res = await detectChatId(form.telegram_bot_token.trim());
      setDetectedChats(res.items);
      if (res.items.length === 0) {
        showToast(
          "err",
          "최근 대화가 없습니다. 텔레그램에서 내 봇을 열어 '안녕'이라고 한 번 보낸 뒤 다시 눌러주세요!"
        );
      } else if (res.items.length === 1) {
        setForm({ ...form, telegram_chat_id: res.items[0].chat_id });
        showToast("ok", `Chat ID(${res.items[0].chat_id})를 자동으로 채웠습니다! 저장을 눌러주세요.`);
      }
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Chat ID 감지 실패");
    } finally {
      setBusyAction(null);
    }
  };

  const toggleDay = (dayKey: string) => {
    if (!form) return;
    const exists = form.schedule_days.includes(dayKey);
    const next = exists
      ? form.schedule_days.filter((d) => d !== dayKey)
      : [...form.schedule_days, dayKey];
    setForm({ ...form, schedule_days: next });
  };

  const addKeyword = () => {
    if (!form) return;
    const kw = newKeyword.trim();
    if (!kw) return;
    if (!form.news_keywords.includes(kw)) {
      setForm({ ...form, news_keywords: [...form.news_keywords, kw] });
    }
    setNewKeyword("");
  };

  const removeKeyword = (kw: string) => {
    if (!form) return;
    setForm({ ...form, news_keywords: form.news_keywords.filter((k) => k !== kw) });
  };

  const addCalendar = () => {
    if (!form) return;
    const url = newCalUrl.trim();
    if (!url) return;
    const name = newCalName.trim() || `캘린더 ${form.calendars.length + 1}`;
    setForm({ ...form, calendars: [...form.calendars, { name, url }] });
    setNewCalName("");
    setNewCalUrl("");
  };

  const removeCalendar = (idx: number) => {
    if (!form) return;
    setForm({ ...form, calendars: form.calendars.filter((_, i) => i !== idx) });
  };

  const handleTestNaverCalendar = async () => {
    if (!form) return;
    setBusyAction("naver");
    setNaverTestMsg(null);
    try {
      const res = await testNaverCalendar({
        url: form.naver_caldav_url || "https://caldav.calendar.naver.com",
        username: form.naver_caldav_username,
        password: form.naver_caldav_password,
      });
      const listStr = res.calendars.length > 0 ? res.calendars.join(", ") : "기본 캘린더";
      const msg = `연결 성공! 발견된 네이버 캘린더: ${listStr}`;
      setNaverTestMsg({ ok: true, text: msg });
      showToast("ok", msg);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "네이버 캘린더 연결 실패";
      setNaverTestMsg({ ok: false, text: msg });
      showToast("err", msg);
    } finally {
      setBusyAction(null);
    }
  };

  if (!authChecked) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950 text-slate-400">
        <Loader2 className="w-6 h-6 animate-spin" />
      </div>
    );
  }

  if (!authenticated) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950 px-4">
        <form
          onSubmit={handleLogin}
          className="w-full max-w-sm rounded-2xl border border-slate-800 bg-slate-900 p-6 space-y-4 shadow-2xl"
        >
          <div className="flex items-center gap-2 text-amber-400">
            <Lock className="w-5 h-5" />
            <h1 className="text-lg font-semibold text-white">나만의 모닝 브리핑 봇</h1>
          </div>
          <p className="text-sm text-slate-400">웹 대시보드 비밀번호를 입력해 주세요.</p>
          <input
            type="password"
            value={passwordInput}
            onChange={(e) => setPasswordInput(e.target.value)}
            placeholder="비밀번호"
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white focus:border-amber-500 focus:outline-none"
            autoFocus
          />
          {authError && <p className="text-xs text-rose-400">{authError}</p>}
          <button
            type="submit"
            className="w-full rounded-xl bg-amber-500 hover:bg-amber-400 py-2.5 text-sm font-semibold text-slate-950 transition"
          >
            로그인
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      {/* Header */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-950/95 backdrop-blur-md">
        <div className="max-w-5xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-400">
              <Sun className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-sm sm:text-base font-semibold text-white">
                나만의 모닝 브리핑 봇
              </h1>
              <p className="text-[11px] text-slate-400">
                {status?.location_name || "서울"} ·{" "}
                {status?.telegram_configured ? "텔레그램 연결됨" : "텔레그램 설정 필요"}
              </p>
            </div>
          </div>

          <nav className="inline-flex rounded-xl border border-slate-800 bg-slate-900 p-1 text-xs">
            <button
              type="button"
              onClick={() => setActiveTab("dashboard")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                activeTab === "dashboard"
                  ? "bg-amber-500 text-slate-950"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <Bell className="w-3.5 h-3.5" />
              대시보드
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("settings")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                activeTab === "settings"
                  ? "bg-amber-500 text-slate-950"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <SettingsIcon className="w-3.5 h-3.5" />
              설정
            </button>
            <button
              type="button"
              onClick={() => {
                setActiveTab("history");
                loadAll();
              }}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                activeTab === "history"
                  ? "bg-amber-500 text-slate-950"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <HistoryIcon className="w-3.5 h-3.5" />
              히스토리
            </button>
          </nav>
        </div>
      </header>

      {/* Floating Toast (always visible regardless of scroll position) */}
      {toast && (
        <div className="fixed top-16 left-1/2 -translate-x-1/2 z-50 w-[92%] max-w-xl">
          <div
            className={`rounded-xl border px-4 py-3 text-sm shadow-2xl backdrop-blur-md flex items-center justify-between gap-2 ${
              toast.kind === "ok"
                ? "border-emerald-500/50 bg-emerald-950/95 text-emerald-100"
                : "border-rose-500/50 bg-rose-950/95 text-rose-100"
            }`}
          >
            <span>{toast.text}</span>
            <button type="button" onClick={() => setToast(null)} className="shrink-0">
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {/* Main Container */}
      <main className="flex-1 max-w-5xl w-full mx-auto px-4 py-5 space-y-5">

        {/* ==================== TAB 1: DASHBOARD ==================== */}
        {activeTab === "dashboard" && (
          <div className="space-y-5">
            {/* Status Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-1">
                <p className="text-xs text-slate-400 inline-flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5 text-amber-400" /> 다음 모닝 브리핑
                </p>
                <p className="text-sm font-semibold text-white">
                  {formatDateTime(status?.next_morning_run ?? null)}
                </p>
              </div>
              <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-1">
                <p className="text-xs text-slate-400 inline-flex items-center gap-1.5">
                  <CloudRain className="w-3.5 h-3.5 text-sky-400" /> 다음 우산 알림 체크
                </p>
                <p className="text-sm font-semibold text-white">
                  {formatDateTime(status?.next_umbrella_run ?? null)}
                </p>
              </div>
              <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-1">
                <p className="text-xs text-slate-400 inline-flex items-center gap-1.5">
                  <Bot className="w-3.5 h-3.5 text-emerald-400" /> 텔레그램 양방향 봇
                </p>
                <p className="text-sm font-semibold text-white">
                  {status?.telegram_configured
                    ? status.telegram_polling_active
                      ? "수신 대기 중 (/brief)"
                      : "연결 준비 중"
                    : "설정 탭에서 토큰 입력"}
                </p>
              </div>
              <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-1">
                <p className="text-xs text-slate-400 inline-flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-violet-400" /> 요약 모드
                </p>
                <p className="text-sm font-semibold text-white">
                  {status?.ai_configured ? "Gemini AI 핵심 요약" : "기본 구조화 카드 (무료)"}
                </p>
              </div>
            </div>

            {/* Action Buttons */}
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={handlePreview}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 hover:bg-slate-800 disabled:opacity-60 px-4 py-2.5 text-sm font-medium text-white transition"
              >
                {busyAction === "preview" ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Eye className="w-4 h-4 text-amber-400" />
                )}
                브리핑 미리보기 생성
              </button>

              <button
                type="button"
                disabled={busyAction !== null}
                onClick={handleSendNow}
                className="inline-flex items-center gap-2 rounded-xl bg-amber-500 hover:bg-amber-400 disabled:opacity-60 px-4 py-2.5 text-sm font-semibold text-slate-950 transition"
              >
                {busyAction === "send" ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Send className="w-4 h-4" />
                )}
                지금 텔레그램으로 발송
              </button>

              <button
                type="button"
                disabled={busyAction !== null}
                onClick={handleUmbrellaTest}
                className="inline-flex items-center gap-2 rounded-xl border border-sky-500/40 bg-sky-950/40 hover:bg-sky-900/50 disabled:opacity-60 px-4 py-2.5 text-sm font-medium text-sky-200 transition"
              >
                {busyAction === "umbrella" ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <CloudRain className="w-4 h-4" />
                )}
                내일 우산 알림 테스트
              </button>
            </div>

            {/* Preview Card */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/60 overflow-hidden">
              <div className="border-b border-slate-800 px-4 py-3 flex items-center justify-between text-xs">
                <span className="font-medium text-slate-200">브리핑 미리보기 (텔레그램 형식)</span>
                {previewHtml && (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] ${
                      previewUsedAi
                        ? "bg-violet-500/20 text-violet-300"
                        : "bg-slate-800 text-slate-300"
                    }`}
                  >
                    {previewUsedAi ? "Gemini AI 요약 포함" : "기본 포맷"}
                  </span>
                )}
              </div>
              <div className="p-5">
                {previewHtml ? (
                  <div
                    className="text-sm leading-relaxed text-slate-200 whitespace-pre-wrap break-words [&_a]:text-sky-400 [&_a]:underline [&_b]:text-white [&_i]:text-slate-400"
                    dangerouslySetInnerHTML={{ __html: previewHtml }}
                  />
                ) : (
                  <p className="text-sm text-slate-400 py-8 text-center">
                    위 <b>&quot;브리핑 미리보기 생성&quot;</b> 버튼을 누르면 오늘 날씨·일정·뉴스 브리핑을 여기서 바로 확인할 수 있습니다.
                  </p>
                )}
              </div>
            </section>
          </div>
        )}

        {/* ==================== TAB 2: SETTINGS ==================== */}
        {activeTab === "settings" && form && (
          <form onSubmit={handleSaveSettings} className="space-y-5">
            {/* 1. Telegram Settings */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
              <div className="flex items-center gap-2 text-emerald-400">
                <Bot className="w-5 h-5" />
                <h2 className="text-base font-semibold text-white">1. 텔레그램 봇 연결</h2>
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">
                ① 텔레그램에서 <b>@BotFather</b> 검색 → <code>/newbot</code>으로 봇 생성 후 발급된 <b>Bot Token</b>을 아래에 입력하세요.
                <br />② 내가 만든 봇 채팅방에 들어가 <b>&quot;안녕&quot;</b>이라고 한 번 보낸 뒤 <b>Chat ID 자동 찾기</b>를 누르면 자동으로 채워집니다.
              </p>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs text-slate-400 mb-1">Telegram Bot Token</label>
                  <input
                    type="password"
                    value={form.telegram_bot_token}
                    onChange={(e) => setForm({ ...form, telegram_bot_token: e.target.value })}
                    placeholder="123456789:AAH..."
                    className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1">
                    Telegram Chat ID (여러 명은 쉼표로 구분)
                  </label>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={form.telegram_chat_id}
                      onChange={(e) => setForm({ ...form, telegram_chat_id: e.target.value })}
                      placeholder="예: 123456789"
                      className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                    />
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={handleDetectChatId}
                      className="rounded-xl border border-emerald-500/40 bg-emerald-950/40 hover:bg-emerald-900/50 px-3 py-2 text-xs font-medium text-emerald-200 shrink-0"
                    >
                      {busyAction === "chatid" ? "찾는 중..." : "Chat ID 자동 찾기"}
                    </button>
                  </div>
                </div>
              </div>

              {detectedChats.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {detectedChats.map((c) => (
                    <button
                      key={c.chat_id}
                      type="button"
                      onClick={() => setForm({ ...form, telegram_chat_id: c.chat_id })}
                      className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-1 text-xs text-emerald-200 hover:bg-emerald-500/20"
                    >
                      {c.label} ({c.chat_id}) 선택
                    </button>
                  ))}
                </div>
              )}
            </section>

            {/* 2. Location & Schedule */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
              <div className="flex items-center gap-2 text-amber-400">
                <MapPin className="w-5 h-5" />
                <h2 className="text-base font-semibold text-white">2. 지역 · 발송 스케줄 · 우산 알림</h2>
              </div>

              {/* City search */}
              <div className="space-y-2">
                <label className="block text-xs text-slate-400">
                  현재 날씨 지역: <b className="text-white">{form.location_name}</b> (
                  {form.latitude.toFixed(4)}, {form.longitude.toFixed(4)})
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={cityQuery}
                    onChange={(e) => setCityQuery(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        handleSearchCity();
                      }
                    }}
                    placeholder="도시 검색 (예: 서울, 분당, 수원, 부산, 제주)"
                    className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={handleSearchCity}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800 hover:bg-slate-700 px-3.5 py-2 text-xs text-white"
                  >
                    <Search className="w-3.5 h-3.5" /> 검색
                  </button>
                </div>
                {cityCandidates.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {cityCandidates.map((c, i) => (
                      <button
                        key={`${c.latitude}-${c.longitude}-${i}`}
                        type="button"
                        onClick={() => {
                          setForm({
                            ...form,
                            location_name: c.name,
                            latitude: c.latitude,
                            longitude: c.longitude,
                          });
                          setCityCandidates([]);
                          setCityQuery("");
                        }}
                        className="rounded-lg border border-amber-500/40 bg-amber-500/10 hover:bg-amber-500/20 px-3 py-1.5 text-xs text-amber-200"
                      >
                        {c.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Morning schedule */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 border-t border-slate-800 pt-4">
                <div className="space-y-3">
                  <label className="inline-flex items-center gap-2 text-sm font-medium text-white">
                    <input
                      type="checkbox"
                      checked={form.schedule_enabled}
                      onChange={(e) => setForm({ ...form, schedule_enabled: e.target.checked })}
                      className="rounded accent-amber-500 w-4 h-4"
                    />
                    정기 모닝 브리핑 사용
                  </label>
                  <div className="flex items-center gap-3">
                    <span className="text-xs text-slate-400">발송 시각</span>
                    <input
                      type="time"
                      value={form.schedule_time}
                      onChange={(e) => setForm({ ...form, schedule_time: e.target.value })}
                      className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
                    />
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {DAY_OPTIONS.map((d) => {
                      const active = form.schedule_days.includes(d.key);
                      return (
                        <button
                          key={d.key}
                          type="button"
                          onClick={() => toggleDay(d.key)}
                          className={`w-9 h-9 rounded-lg text-xs font-medium transition ${
                            active
                              ? "bg-amber-500 text-slate-950"
                              : "border border-slate-700 bg-slate-950 text-slate-400"
                          }`}
                        >
                          {d.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Umbrella schedule */}
                <div className="space-y-3">
                  <label className="inline-flex items-center gap-2 text-sm font-medium text-white">
                    <input
                      type="checkbox"
                      checked={form.umbrella_enabled}
                      onChange={(e) => setForm({ ...form, umbrella_enabled: e.target.checked })}
                      className="rounded accent-sky-500 w-4 h-4"
                    />
                    전날 밤 우산 알림 사용 (비·눈 예보 시에만 발송)
                  </label>
                  <div className="flex flex-wrap items-center gap-3">
                    <div className="flex items-center gap-2">
                      <span className="text-xs text-slate-400">체크 시각</span>
                      <input
                        type="time"
                        value={form.umbrella_time}
                        onChange={(e) => setForm({ ...form, umbrella_time: e.target.value })}
                        className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white"
                      />
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs text-slate-400">강수확률 기준</span>
                      <input
                        type="number"
                        min={10}
                        max={100}
                        step={5}
                        value={form.umbrella_threshold}
                        onChange={(e) =>
                          setForm({ ...form, umbrella_threshold: Number(e.target.value) || 50 })
                        }
                        className="w-20 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-white"
                      />
                      <span className="text-xs text-slate-400">% 이상</span>
                    </div>
                  </div>
                </div>
              </div>
            </section>

            {/* 3. News Keywords */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-sky-400">
                  <Newspaper className="w-5 h-5" />
                  <h2 className="text-base font-semibold text-white">3. 관심 키워드 뉴스</h2>
                </div>
                <div className="flex items-center gap-2 text-xs text-slate-400">
                  <span>키워드당 기사 수</span>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    value={form.news_per_keyword}
                    onChange={(e) =>
                      setForm({ ...form, news_per_keyword: Number(e.target.value) || 3 })
                    }
                    className="w-16 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-white"
                  />
                </div>
              </div>

              <div className="flex flex-wrap gap-2">
                {form.news_keywords.map((kw) => (
                  <span
                    key={kw}
                    className="inline-flex items-center gap-1.5 rounded-full border border-sky-500/40 bg-sky-500/15 px-3 py-1 text-xs text-sky-200"
                  >
                    #{kw}
                    <button type="button" onClick={() => removeKeyword(kw)}>
                      <X className="w-3.5 h-3.5 hover:text-white" />
                    </button>
                  </span>
                ))}
              </div>

              <div className="flex gap-2">
                <input
                  type="text"
                  value={newKeyword}
                  onChange={(e) => setNewKeyword(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      addKeyword();
                    }
                  }}
                  placeholder="키워드 추가 (예: 반도체, 부동산, 삼성전자, 캠핑)"
                  className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
                <button
                  type="button"
                  onClick={addKeyword}
                  className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-800 hover:bg-slate-700 px-3.5 py-2 text-xs text-white"
                >
                  <Plus className="w-3.5 h-3.5" /> 추가
                </button>
              </div>
            </section>

            {/* 4. Google + Naver Calendar */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-5">
              <div className="flex items-center gap-2 text-rose-400">
                <Calendar className="w-5 h-5" />
                <h2 className="text-base font-semibold text-white">4. 구글 · 네이버 캘린더 통합 연동</h2>
              </div>

              {/* Google Calendar (.ics) */}
              <div className="space-y-3">
                <h3 className="text-sm font-semibold text-slate-200">구글 캘린더 (.ics 비공개 주소)</h3>
                <p className="text-xs text-slate-400 leading-relaxed">
                  PC 웹 <b>calendar.google.com</b> → 왼쪽 내 캘린더 옆 <code>⋮</code> → <b>설정 및 공유</b> → 아래쪽 <b>캘린더 통합</b> → <b>&quot;iCal 형식의 비공개 주소&quot;</b>를 복사해 붙여넣으세요. (여러 개 등록 가능)
                </p>

                {form.calendars.length > 0 && (
                  <div className="space-y-2">
                    {form.calendars.map((cal, idx) => (
                      <div
                        key={`${cal.name}-${idx}`}
                        className="flex items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs"
                      >
                        <div className="min-w-0">
                          <p className="font-medium text-white">{cal.name}</p>
                          <p className="text-slate-400 truncate">{cal.url}</p>
                        </div>
                        <button
                          type="button"
                          onClick={() => removeCalendar(idx)}
                          className="p-1.5 text-slate-400 hover:text-rose-400 shrink-0"
                          title="삭제"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                  <input
                    type="text"
                    value={newCalName}
                    onChange={(e) => setNewCalName(e.target.value)}
                    placeholder="캘린더 이름 (예: 구글 개인)"
                    className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                  <input
                    type="url"
                    value={newCalUrl}
                    onChange={(e) => setNewCalUrl(e.target.value)}
                    placeholder="https://calendar.google.com/calendar/ical/.../basic.ics"
                    className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white md:col-span-2"
                  />
                </div>
                <button
                  type="button"
                  onClick={addCalendar}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800 hover:bg-slate-700 px-3.5 py-2 text-xs text-white"
                >
                  <Plus className="w-3.5 h-3.5" /> 구글 캘린더 추가
                </button>
              </div>

              {/* Naver Calendar (CalDAV) */}
              <div className="space-y-3 border-t border-slate-800 pt-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="inline-flex items-center gap-2 text-sm font-semibold text-emerald-300">
                    <input
                      type="checkbox"
                      checked={form.naver_caldav_enabled}
                      onChange={(e) =>
                        setForm({ ...form, naver_caldav_enabled: e.target.checked })
                      }
                      className="rounded accent-emerald-500 w-4 h-4"
                    />
                    네이버 캘린더 (CalDAV) 함께 연동
                  </label>
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={handleTestNaverCalendar}
                    className="rounded-xl border border-emerald-500/40 bg-emerald-950/40 hover:bg-emerald-900/50 px-3 py-1.5 text-xs font-medium text-emerald-200"
                  >
                    {busyAction === "naver" ? "연결 확인 중..." : "네이버 연결 테스트"}
                  </button>
                </div>
                <p className="text-xs text-slate-400 leading-relaxed">
                  네이버 2단계 인증 사용 시 일반 비밀번호 대신 <b>네이버 보안 설정 → 2단계 인증 → 애플리케이션 비밀번호 관리</b>에서 새로 발급한 전용 비밀번호를 입력하세요. 구글·네이버 양쪽 일정을 중복 제거 후 시간순으로 합쳐서 브리핑합니다.
                </p>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">네이버 아이디 (@naver.com 제외)</label>
                    <input
                      type="text"
                      value={form.naver_caldav_username}
                      onChange={(e) =>
                        setForm({ ...form, naver_caldav_username: e.target.value })
                      }
                      placeholder="예: mynaverid"
                      className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">네이버 애플리케이션 비밀번호</label>
                    <input
                      type="password"
                      value={form.naver_caldav_password}
                      onChange={(e) =>
                        setForm({ ...form, naver_caldav_password: e.target.value })
                      }
                      placeholder="발급받은 앱 비밀번호 입력"
                      className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                    />
                  </div>
                </div>
                {naverTestMsg && (
                  <div
                    className={`rounded-xl border px-3 py-2 text-xs ${
                      naverTestMsg.ok
                        ? "border-emerald-500/40 bg-emerald-950/40 text-emerald-200"
                        : "border-rose-500/40 bg-rose-950/40 text-rose-200"
                    }`}
                  >
                    {naverTestMsg.text}
                  </div>
                )}
              </div>
            </section>

            {/* 5. Gemini AI Summary (Optional) */}
            <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
              <div className="flex items-center gap-2 text-violet-400">
                <Sparkles className="w-5 h-5" />
                <h2 className="text-base font-semibold text-white">5. Gemini AI 핵심 요약 (선택)</h2>
              </div>
              <label className="inline-flex items-center gap-2 text-sm text-slate-200">
                <input
                  type="checkbox"
                  checked={form.use_ai_summary}
                  onChange={(e) => setForm({ ...form, use_ai_summary: e.target.checked })}
                  className="rounded accent-violet-500 w-4 h-4"
                />
                Gemini API 키가 있으면 상단에 AI 3줄 비서 요약 추가 (키가 비어 있으면 자동으로 기본 포맷 사용)
              </label>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="md:col-span-2">
                  <label className="block text-xs text-slate-400 mb-1">
                    Gemini API Key (Google AI Studio 무료 키 가능)
                  </label>
                  <input
                    type="password"
                    value={form.gemini_api_key}
                    onChange={(e) => setForm({ ...form, gemini_api_key: e.target.value })}
                    placeholder="AIza..."
                    className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-400 mb-1">모델명</label>
                  <input
                    type="text"
                    value={form.gemini_model}
                    onChange={(e) => setForm({ ...form, gemini_model: e.target.value })}
                    placeholder="gemini-2.5-flash"
                    className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>
              </div>
            </section>

            <div className="sticky bottom-4 flex justify-end">
              <button
                type="submit"
                disabled={busyAction !== null}
                className="inline-flex items-center gap-2 rounded-xl bg-amber-500 hover:bg-amber-400 disabled:opacity-60 px-6 py-3 text-sm font-semibold text-slate-950 shadow-xl transition"
              >
                {busyAction === "save" ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Save className="w-4 h-4" />
                )}
                설정 저장 및 즉시 적용
              </button>
            </div>
          </form>
        )}

        {/* ==================== TAB 3: HISTORY ==================== */}
        {activeTab === "history" && (
          <div className="space-y-3">
            <h2 className="text-base font-semibold text-white">최근 발송 히스토리 ({history.length}건)</h2>
            {history.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 py-16 text-center text-sm text-slate-400">
                아직 발송 기록이 없습니다.
              </div>
            ) : (
              history.map((item) => (
                <article
                  key={item.id}
                  className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded-full px-2.5 py-0.5 font-medium ${
                          item.kind === "umbrella"
                            ? "bg-sky-500/20 text-sky-300"
                            : "bg-amber-500/20 text-amber-300"
                        }`}
                      >
                        {item.kind === "umbrella" ? "☔ 우산 알림" : "☀️ 모닝 브리핑"}
                      </span>
                      <span className="text-slate-400">{triggerLabel(item.trigger_source)}</span>
                      {item.used_ai && (
                        <span className="rounded-full bg-violet-500/20 px-2 py-0.5 text-violet-300">
                          AI 요약
                        </span>
                      )}
                      {item.status === "sent" ? (
                        <span className="inline-flex items-center gap-1 text-emerald-400">
                          <CheckCircle2 className="w-3.5 h-3.5" /> 발송 성공
                        </span>
                      ) : (
                        <span className="text-rose-400">발송 실패: {item.error_message}</span>
                      )}
                    </div>
                    <span className="text-slate-500 font-mono">{formatDateTime(item.created_at)}</span>
                  </div>
                  <div
                    className="text-xs leading-relaxed text-slate-300 whitespace-pre-wrap break-words rounded-xl bg-slate-950/70 p-3 border border-slate-800/80 [&_a]:text-sky-400 [&_a]:underline [&_b]:text-white"
                    dangerouslySetInnerHTML={{ __html: item.content_html }}
                  />
                </article>
              ))
            )}
          </div>
        )}
      </main>
    </div>
  );
}
