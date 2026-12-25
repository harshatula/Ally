import React, { useCallback, useEffect, useState } from "react";
import {
  PhoneCall,
  Users,
  CheckSquare,
  AlertTriangle,
  Cable,
  Radio,
} from "lucide-react";
import { api } from "./api";
import type {
  AlertItem,
  Caller,
  CallSession,
  HealthStatus,
  Message,
  ModePack,
  Note,
  Reminder,
} from "./types";
import { LiveCallConsole } from "./components/LiveCallConsole";
import { CallersView } from "./components/CallersView";
import { TasksView } from "./components/TasksView";
import { AlertsView } from "./components/AlertsView";
import { BridgeSetupView } from "./components/BridgeSetupView";

type Tab = "live" | "callers" | "tasks" | "alerts" | "bridge";

export default function App() {
  const [tab, setTab] = useState<Tab>("live");
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [modes, setModes] = useState<ModePack[]>([]);
  const [callers, setCallers] = useState<Caller[]>([]);
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [activeCall, setActiveCall] = useState<CallSession | null>(null);
  const [activeCaller, setActiveCaller] = useState<Caller | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [wsConnected, setWsConnected] = useState(false);

  const refreshAll = useCallback(async () => {
    try {
      const [h, m, c, r, n, a] = await Promise.all([
        api.health(),
        api.modes(),
        api.callers(),
        api.reminders(),
        api.notes(),
        api.alerts(),
      ]);
      setHealth(h);
      setModes(m);
      setCallers(c);
      setReminders(r);
      setNotes(n);
      setAlerts(a);
    } catch {
      setHealth(null);
    }
  }, []);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${window.location.host}/ws/live`);
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onmessage = () => {
      void refreshAll();
    };
    return () => ws.close();
  }, [refreshAll]);

  const openAlertCount = alerts.filter((a) => a.status === "open").length;
  const scheduledCount = reminders.filter((r) => r.status === "scheduled").length;

  const navItems: { id: Tab; label: string; icon: React.ReactNode; badge?: number }[] = [
    { id: "live", label: "Live Call", icon: <PhoneCall className="h-4 w-4" /> },
    { id: "callers", label: "Callers & Memory", icon: <Users className="h-4 w-4" /> },
    { id: "tasks", label: "Reminders & Notes", icon: <CheckSquare className="h-4 w-4" />, badge: scheduledCount },
    { id: "alerts", label: "Escalations", icon: <AlertTriangle className="h-4 w-4" />, badge: openAlertCount },
    { id: "bridge", label: "Phone Link Setup", icon: <Cable className="h-4 w-4" /> },
  ];

  const titles: Record<Tab, { title: string; subtitle: string }> = {
    live: { title: "Live Call Console", subtitle: "Telugu & English voice assistant with tool execution and caller memory" },
    callers: { title: "Callers & Memory", subtitle: "Profiles linked by phone number across Daily, Elder, Agri, and Shop modes" },
    tasks: { title: "Reminders & Notes", subtitle: "Scheduled outbound call-backs and saved caller lists" },
    alerts: { title: "Escalations", subtitle: "Human follow-up queue for risky medical, farm, or urgent requests" },
    bridge: { title: "Phone Link Setup", subtitle: "Zero-KYC Android Bluetooth bridge and production scaling path" },
  };

  return (
    <div className="flex min-h-screen bg-[#F7F8FA]">
      {/* Sidebar */}
      <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-200/80 bg-white md:flex">
        <div className="flex items-center gap-2.5 border-b border-slate-100 px-5 py-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#3B5BDB] text-xs font-bold tracking-tight text-white">
            AL
          </div>
          <div>
            <p className="text-sm font-semibold text-slate-900">Ally</p>
            <p className="text-[11px] text-slate-500">Voice Call Assistant</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {navItems.map((item) => {
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  active
                    ? "bg-[#3B5BDB]/10 text-[#3B5BDB]"
                    : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  {item.icon}
                  {item.label}
                </span>
                {item.badge !== undefined && item.badge > 0 && (
                  <span
                    className={`rounded-full px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                      item.id === "alerts"
                        ? "bg-rose-100 text-rose-700"
                        : "bg-slate-100 text-slate-600"
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-slate-100 p-4">
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <Radio className={`h-3.5 w-3.5 ${wsConnected ? "text-emerald-500" : "text-slate-300"}`} />
            <span>{wsConnected ? "Live sync connected" : "Connecting..."}</span>
          </div>
          <p className="mt-1 font-mono text-[10px] text-slate-400">
            LLM: {health?.llm_provider || "offline"}
          </p>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto">
        <header className="sticky top-0 z-10 border-b border-slate-200/80 bg-white/90 px-6 py-4 backdrop-blur">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-slate-900">
                {titles[tab].title}
              </h1>
              <p className="text-xs text-slate-500">{titles[tab].subtitle}</p>
            </div>
            <div className="flex gap-1.5 md:hidden">
              {navItems.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setTab(item.id)}
                  className={`rounded-lg p-2 ${
                    tab === item.id ? "bg-[#3B5BDB]/10 text-[#3B5BDB]" : "text-slate-500"
                  }`}
                  title={item.label}
                >
                  {item.icon}
                </button>
              ))}
            </div>
          </div>
        </header>

        <div className="mx-auto max-w-6xl p-6">
          {tab === "live" && (
            <LiveCallConsole
              callers={callers}
              modes={modes}
              activeCall={activeCall}
              activeCaller={activeCaller}
              messages={messages}
              onCallStarted={(call, caller, greeting) => {
                setActiveCall(call);
                setActiveCaller(caller);
                setMessages([greeting]);
              }}
              onTurnComplete={(userMsg, aiMsg, caller) => {
                setMessages((prev) => [...prev, userMsg, aiMsg]);
                setActiveCaller(caller);
              }}
              onCallEnded={() => {
                setActiveCall(null);
                setMessages([]);
              }}
              onRefreshAll={() => void refreshAll()}
            />
          )}
          {tab === "callers" && (
            <CallersView callers={callers} modes={modes} onRefresh={() => void refreshAll()} />
          )}
          {tab === "tasks" && (
            <TasksView
              callers={callers}
              reminders={reminders}
              notes={notes}
              onRefresh={() => void refreshAll()}
            />
          )}
          {tab === "alerts" && <AlertsView alerts={alerts} onRefresh={() => void refreshAll()} />}
          {tab === "bridge" && <BridgeSetupView health={health} />}
        </div>
      </main>
    </div>
  );
}
