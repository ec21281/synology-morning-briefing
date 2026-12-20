export interface CalendarConfig {
  name: string;
  url: string;
}

export interface BriefingSettings {
  location_name: string;
  latitude: number;
  longitude: number;
  schedule_enabled: boolean;
  schedule_time: string;
  schedule_days: string[];
  umbrella_enabled: boolean;
  umbrella_time: string;
  umbrella_threshold: number;
  news_keywords: string[];
  news_per_keyword: number;
  calendars: CalendarConfig[];
  naver_caldav_enabled: boolean;
  naver_caldav_url: string;
  naver_caldav_username: string;
  naver_caldav_password: string;
  telegram_bot_token: string;
  telegram_chat_id: string;
  use_ai_summary: boolean;
  gemini_api_key: string;
  gemini_model: string;
}

export interface HistoryItem {
  id: number;
  kind: "morning" | "umbrella";
  trigger_source: string;
  status: "sent" | "failed";
  used_ai: boolean;
  content_html: string;
  error_message: string | null;
  created_at: string;
}

export interface StatusResponse {
  next_morning_run: string | null;
  next_umbrella_run: string | null;
  telegram_configured: boolean;
  telegram_polling_active: boolean;
  telegram_last_error: string | null;
  ai_configured: boolean;
  location_name: string;
  latest_briefing: HistoryItem | null;
}

export interface CityCandidate {
  name: string;
  label: string;
  latitude: number;
  longitude: number;
  country_code: string;
}

export interface DetectedChat {
  chat_id: string;
  label: string;
  type: string;
}

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `요청 오류 (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) msg = String(body.detail);
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export async function getAuthMe(): Promise<{ auth_enabled: boolean; authenticated: boolean }> {
  const res = await fetch("/api/auth/me", { credentials: "same-origin" });
  return handleJson(res);
}

export async function login(password: string): Promise<void> {
  const res = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify({ password }),
  });
  await handleJson(res);
}

export async function getStatus(): Promise<StatusResponse> {
  const res = await fetch("/api/status", { credentials: "same-origin" });
  return handleJson(res);
}

export async function getSettings(): Promise<BriefingSettings> {
  const res = await fetch("/api/settings", { credentials: "same-origin" });
  return handleJson(res);
}

export async function saveSettings(
  payload: BriefingSettings
): Promise<{ ok: boolean; settings: BriefingSettings }> {
  const res = await fetch("/api/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify(payload),
  });
  return handleJson(res);
}

export async function searchCity(q: string): Promise<{ items: CityCandidate[] }> {
  const res = await fetch(`/api/geocode?q=${encodeURIComponent(q)}`, {
    credentials: "same-origin",
  });
  return handleJson(res);
}

export async function detectChatId(botToken: string): Promise<{ items: DetectedChat[] }> {
  const res = await fetch("/api/telegram/detect-chat-id", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify({ bot_token: botToken }),
  });
  return handleJson(res);
}

export async function testNaverCalendar(payload: {
  url: string;
  username: string;
  password: string;
}): Promise<{ ok: boolean; calendars: string[] }> {
  const res = await fetch("/api/calendar/test-naver", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify(payload),
  });
  return handleJson(res);
}

export async function previewBriefing(): Promise<{
  ok: boolean;
  used_ai: boolean;
  content_html: string;
}> {
  const res = await fetch("/api/briefing/preview", {
    method: "POST",
    credentials: "same-origin",
  });
  return handleJson(res);
}

export async function sendBriefingNow(): Promise<{
  ok: boolean;
  used_ai: boolean;
  content_html: string;
}> {
  const res = await fetch("/api/briefing/send-now", {
    method: "POST",
    credentials: "same-origin",
  });
  return handleJson(res);
}

export async function testUmbrellaNow(
  force = true
): Promise<{ ok: boolean; sent: boolean; reason?: string; content_html?: string }> {
  const res = await fetch(`/api/umbrella/check-now?force=${force ? "true" : "false"}`, {
    method: "POST",
    credentials: "same-origin",
  });
  return handleJson(res);
}

export async function getHistory(limit = 30): Promise<{ items: HistoryItem[] }> {
  const res = await fetch(`/api/history?limit=${limit}`, { credentials: "same-origin" });
  return handleJson(res);
}
