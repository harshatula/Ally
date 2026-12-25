import React, { useEffect, useRef, useState } from "react";
import {
  Mic,
  MicOff,
  Phone,
  PhoneOff,
  Send,
  Volume2,
  VolumeX,
  Wrench,
  Clock,
  Sparkles,
} from "lucide-react";
import { api, playTTS } from "../api";
import type { Caller, CallSession, Message, ModePack } from "../types";

interface Props {
  callers: Caller[];
  modes: ModePack[];
  activeCall: CallSession | null;
  activeCaller: Caller | null;
  messages: Message[];
  onCallStarted: (call: CallSession, caller: Caller, greeting: Message) => void;
  onTurnComplete: (userMsg: Message, aiMsg: Message, caller: Caller) => void;
  onCallEnded: () => void;
  onRefreshAll: () => void;
}

const MODE_LABELS: Record<string, string> = {
  daily: "Daily Home",
  elder: "Elder Care",
  agri: "Agri & Rural",
  shop: "Small Shop",
};

interface SpeechRecEvent {
  results: ArrayLike<{ 0: { transcript: string } }>;
}

interface SpeechRecLike {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  onresult: ((ev: SpeechRecEvent) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
}

export function LiveCallConsole({
  callers,
  modes,
  activeCall,
  activeCaller,
  messages,
  onCallStarted,
  onTurnComplete,
  onCallEnded,
  onRefreshAll,
}: Props) {
  const [selectedPhone, setSelectedPhone] = useState<string>(callers[0]?.phone || "+919000000001");
  const [customPhone, setCustomPhone] = useState("");
  const [inputText, setInputText] = useState("");
  const [busy, setBusy] = useState(false);
  const [speakReplies, setSpeakReplies] = useState(true);
  const [listening, setListening] = useState(false);
  const [lastLatency, setLastLatency] = useState<number | null>(null);
  const [lastProvider, setLastProvider] = useState<string>("");
  const [error, setError] = useState<string>("");
  const bottomRef = useRef<HTMLDivElement>(null);
  const recRef = useRef<SpeechRecLike | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const effectivePhone = customPhone.trim() || selectedPhone;
  const previewCaller = activeCaller || callers.find((c) => c.phone === effectivePhone) || null;
  const currentMode = modes.find((m) => m.id === (previewCaller?.mode || "daily"));

  async function handleStartCall() {
    setError("");
    setBusy(true);
    try {
      const res = await api.startCall(effectivePhone, "inbound", "simulator");
      onCallStarted(res.call, res.caller, res.message);
      if (speakReplies) {
        playTTS(res.tts, res.message.text, res.caller.language || "te-IN");
      }
      onRefreshAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start call");
    } finally {
      setBusy(false);
    }
  }

  async function handleEndCall() {
    if (!activeCall) return;
    setBusy(true);
    setError("");
    try {
      await api.endCall(activeCall.id);
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
      onCallEnded();
      onRefreshAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not end call");
    } finally {
      setBusy(false);
    }
  }

  async function handleSend(textOverride?: string) {
    const text = (textOverride ?? inputText).trim();
    if (!text || !activeCall || busy) return;
    setInputText("");
    setError("");
    setBusy(true);
    try {
      const res = await api.sendTurn(activeCall.id, text, speakReplies);
      setLastLatency(res.latency_ms);
      setLastProvider(res.provider);
      onTurnComplete(res.user_message, res.assistant_message, res.caller);
      if (speakReplies) {
        playTTS(res.tts, res.assistant_message.text, res.caller.language || "te-IN");
      }
      onRefreshAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Turn failed");
    } finally {
      setBusy(false);
    }
  }

  function toggleMic() {
    if (listening && recRef.current) {
      recRef.current.stop();
      setListening(false);
      return;
    }
    const w = window as unknown as {
      SpeechRecognition?: new () => SpeechRecLike;
      webkitSpeechRecognition?: new () => SpeechRecLike;
    };
    const SR = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!SR) {
      setError("Browser speech recognition is not supported here. Use Chrome/Edge or type below.");
      return;
    }
    const rec = new SR();
    rec.lang = activeCaller?.language || "en-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript || "";
      if (transcript.trim()) {
        void handleSend(transcript.trim());
      }
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recRef.current = rec;
    setListening(true);
    rec.start();
  }

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
      {/* Main Call Conversation */}
      <div className="card flex min-h-[580px] flex-col overflow-hidden lg:col-span-8">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-3.5">
          <div className="flex items-center gap-3">
            <span
              className={`h-2.5 w-2.5 rounded-full ${
                activeCall ? "bg-emerald-500 ring-4 ring-emerald-500/15" : "bg-slate-300"
              }`}
            />
            <div>
              <p className="text-sm font-semibold text-slate-900">
                {activeCall
                  ? `${activeCaller?.name || "Unknown caller"} · Call #${activeCall.id}`
                  : "No active call"}
              </p>
              <p className="font-mono text-xs text-slate-500">
                {activeCall ? activeCall.caller_phone : "Select a caller or enter a new phone number"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {lastLatency !== null && (
              <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 font-mono text-xs text-slate-600">
                <Clock className="h-3 w-3" />
                {lastLatency}ms
              </span>
            )}
            <button
              type="button"
              onClick={() => setSpeakReplies((v) => !v)}
              className="btn-secondary !px-2.5 !py-1.5"
              title={speakReplies ? "Mute AI voice" : "Unmute AI voice"}
            >
              {speakReplies ? <Volume2 className="h-4 w-4 text-slate-700" /> : <VolumeX className="h-4 w-4 text-slate-400" />}
            </button>
            {activeCall ? (
              <button type="button" onClick={handleEndCall} disabled={busy} className="btn-danger !py-1.5">
                <PhoneOff className="h-4 w-4" />
                End Call
              </button>
            ) : (
              <button type="button" onClick={handleStartCall} disabled={busy} className="btn-primary !py-1.5">
                <Phone className="h-4 w-4" />
                Start Call
              </button>
            )}
          </div>
        </div>

        {/* Transcript */}
        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {messages.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center py-12 text-center">
              <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-slate-500">
                <Phone className="h-5 w-5" />
              </div>
              <p className="text-sm font-medium text-slate-800">Ready for live call</p>
              <p className="mt-1 max-w-sm text-xs text-slate-500">
                Start a call to test Telugu/English speech, call-to-call memory, live Open-Meteo weather, reminders, and safety escalations.
              </p>
            </div>
          ) : (
            messages.map((m) => (
              <div
                key={m.id}
                className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                    m.role === "user"
                      ? "bg-[#3B5BDB] text-white"
                      : "border border-slate-200/80 bg-slate-50 text-slate-900"
                  }`}
                >
                  <p>{m.text}</p>
                  {m.role === "assistant" && m.translation_en && m.translation_en !== m.text && (
                    <p className="mt-1.5 border-t border-slate-200/70 pt-1.5 text-xs text-slate-500">
                      EN: {m.translation_en}
                    </p>
                  )}
                </div>

                {m.tool_trace && m.tool_trace.length > 0 && (
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {m.tool_trace.map((t, i) => (
                      <span
                        key={i}
                        className="inline-flex items-center gap-1 rounded-md border border-indigo-200/80 bg-indigo-50 px-2 py-0.5 font-mono text-[11px] text-indigo-700"
                      >
                        <Wrench className="h-2.5 w-2.5" />
                        {t.tool}
                      </span>
                    ))}
                  </div>
                )}

                <span className="mt-1 font-mono text-[10px] text-slate-400">
                  {m.role === "user" ? "Caller" : "Ally"}
                  {m.latency_ms ? ` · ${m.latency_ms}ms` : ""}
                </span>
              </div>
            ))
          )}
          <div ref={bottomRef} />
        </div>

        {/* Input / Mic bar */}
        <div className="border-t border-slate-100 bg-white px-4 py-3">
          {error && (
            <p className="mb-2 rounded-lg bg-rose-50 px-3 py-1.5 text-xs text-rose-700">{error}</p>
          )}
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleMic}
              disabled={!activeCall || busy}
              className={`inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border transition-colors disabled:opacity-40 ${
                listening
                  ? "border-rose-500 bg-rose-500 text-white"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }`}
              title="Speak using browser mic (backup mode)"
            >
              {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            </button>
            <input
              className="input h-10"
              placeholder={
                activeCall
                  ? listening
                    ? "Listening... speak now"
                    : "Type what the caller says (or press the mic button)..."
                  : "Start a call first..."
              }
              value={inputText}
              disabled={!activeCall || busy}
              onChange={(e) => setInputText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void handleSend();
              }}
            />
            <button
              type="button"
              onClick={() => void handleSend()}
              disabled={!activeCall || busy || !inputText.trim()}
              className="btn-primary h-10 shrink-0"
            >
              <Send className="h-4 w-4" />
              Send
            </button>
          </div>
          {lastProvider && (
            <p className="mt-1.5 font-mono text-[10px] text-slate-400">
              Engine: {lastProvider}
            </p>
          )}
        </div>
      </div>

      {/* Right Inspector */}
      <div className="space-y-4 lg:col-span-4">
        {/* Caller Switcher */}
        <div className="card p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Caller Setup
          </p>
          <label className="mt-3 block text-xs font-medium text-slate-600">
            Saved caller profile
          </label>
          <select
            className="input mt-1"
            value={selectedPhone}
            disabled={!!activeCall}
            onChange={(e) => {
              setSelectedPhone(e.target.value);
              setCustomPhone("");
            }}
          >
            {callers.map((c) => (
              <option key={c.phone} value={c.phone}>
                {c.name || "Unknown"} · {MODE_LABELS[c.mode] || c.mode} ({c.language})
              </option>
            ))}
          </select>

          <label className="mt-3 block text-xs font-medium text-slate-600">
            Or dial as a new unknown number
          </label>
          <input
            className="input mt-1 font-mono text-xs"
            placeholder="+919999999999"
            value={customPhone}
            disabled={!!activeCall}
            onChange={(e) => setCustomPhone(e.target.value)}
          />
          <p className="mt-1 text-[11px] text-slate-400">
            Unknown numbers automatically run voice onboarding inside the call.
          </p>
        </div>

        {/* Memory Card */}
        {previewCaller && (
          <div className="card p-4">
            <div className="flex items-center justify-between">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Caller Memory
              </p>
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                {MODE_LABELS[previewCaller.mode] || previewCaller.mode}
              </span>
            </div>
            <p className="mt-2 text-sm font-semibold text-slate-900">
              {previewCaller.name || "Not onboarded yet"}
            </p>
            <p className="text-xs text-slate-500">
              {previewCaller.location} · {previewCaller.language}
              {previewCaller.age ? ` · ${previewCaller.age} yrs` : ""}
              {previewCaller.gender ? ` · ${previewCaller.gender}` : ""}
            </p>
            <p className="mt-2.5 rounded-lg bg-slate-50 p-2.5 text-xs leading-relaxed text-slate-600">
              {previewCaller.memory_summary || "No call memory saved yet. Finish a call to store context."}
            </p>
          </div>
        )}

        {/* Quick Prompts */}
        {currentMode && (
          <div className="card p-4">
            <div className="flex items-center gap-1.5">
              <Sparkles className="h-3.5 w-3.5 text-[#3B5BDB]" />
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Try saying ({currentMode.label})
              </p>
            </div>
            <div className="mt-2.5 space-y-1.5">
              {currentMode.sample_prompts.map((p) => (
                <button
                  key={p}
                  type="button"
                  disabled={!activeCall || busy}
                  onClick={() => void handleSend(p)}
                  className="block w-full rounded-lg border border-slate-200/80 bg-slate-50/60 px-3 py-2 text-left text-xs text-slate-700 transition-colors hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
