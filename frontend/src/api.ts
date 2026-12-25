import type {
  AlertItem,
  Caller,
  CallSession,
  HealthStatus,
  Message,
  ModePack,
  Note,
  Reminder,
  TTSPayload,
} from "./types";

const jsonHeaders = { "Content-Type": "application/json" };

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => req<HealthStatus>("/api/health"),
  modes: () => req<ModePack[]>("/api/modes"),
  callers: () => req<Caller[]>("/api/callers"),
  saveCaller: (payload: {
    phone: string;
    name?: string | null;
    age?: number | null;
    gender?: string | null;
    language: string;
    mode: string;
    location: string;
    memory_summary?: string;
    onboarded?: number;
  }) => req<Caller>("/api/callers", { method: "POST", headers: jsonHeaders, body: JSON.stringify(payload) }),
  calls: () => req<CallSession[]>("/api/calls"),
  callMessages: (callId: number) => req<Message[]>(`/api/calls/${callId}/messages`),
  startCall: (phone: string, direction = "inbound", transport = "simulator") =>
    req<{ call: CallSession; caller: Caller; message: Message; tts: TTSPayload }>("/api/calls/start", {
      method: "POST",
      headers: jsonHeaders,
      body: JSON.stringify({ phone, direction, transport }),
    }),
  sendTurn: (call_id: number, text: string, with_tts = true) =>
    req<{
      user_message: Message;
      assistant_message: Message;
      caller: Caller;
      provider: string;
      latency_ms: number;
      tts: TTSPayload;
    }>("/api/calls/turn", {
      method: "POST",
      headers: jsonHeaders,
      body: JSON.stringify({ call_id, text, with_tts }),
    }),
  endCall: (call_id: number) =>
    req<{ call: CallSession; summary: string }>("/api/calls/end", {
      method: "POST",
      headers: jsonHeaders,
      body: JSON.stringify({ call_id }),
    }),
  notes: () => req<Note[]>("/api/notes"),
  addNote: (caller_phone: string, content: string, category = "general") =>
    req<Note>("/api/notes", { method: "POST", headers: jsonHeaders, body: JSON.stringify({ caller_phone, content, category }) }),
  deleteNote: (id: number) => req<{ deleted: boolean }>(`/api/notes/${id}`, { method: "DELETE" }),
  reminders: () => req<Reminder[]>("/api/reminders"),
  addReminder: (caller_phone: string, message: string, due_at: string) =>
    req<Reminder>("/api/reminders", { method: "POST", headers: jsonHeaders, body: JSON.stringify({ caller_phone, message, due_at }) }),
  triggerReminder: (id: number) =>
    req<{ reminder: Reminder; call: CallSession; message: Message; dispatch: Record<string, unknown> }>(
      `/api/reminders/${id}/trigger`,
      { method: "POST" }
    ),
  deleteReminder: (id: number) => req<{ deleted: boolean }>(`/api/reminders/${id}`, { method: "DELETE" }),
  alerts: () => req<AlertItem[]>("/api/alerts"),
  resolveAlert: (id: number) => req<AlertItem>(`/api/alerts/${id}/resolve`, { method: "POST" }),
};

export function playTTS(tts: TTSPayload | undefined, fallbackText: string, language = "te-IN"): void {
  if (tts?.audio_base64) {
    try {
      const audio = new Audio(`data:${tts.mime_type || "audio/wav"};base64,${tts.audio_base64}`);
      void audio.play();
      return;
    } catch {
      // fall through to browser speech synthesis
    }
  }
  if (typeof window !== "undefined" && "speechSynthesis" in window && fallbackText.trim()) {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(fallbackText);
    utter.lang = language;
    utter.rate = 0.98;
    window.speechSynthesis.speak(utter);
  }
}
