import React, { useState } from "react";
import { UserPlus, MapPin, Globe } from "lucide-react";
import { api } from "../api";
import type { Caller, ModeId, ModePack } from "../types";

interface Props {
  callers: Caller[];
  modes: ModePack[];
  onRefresh: () => void;
}

const MODE_BADGE: Record<string, string> = {
  daily: "bg-indigo-50 text-indigo-700 border-indigo-200/70",
  elder: "bg-emerald-50 text-emerald-700 border-emerald-200/70",
  agri: "bg-amber-50 text-amber-800 border-amber-200/70",
  shop: "bg-slate-100 text-slate-700 border-slate-200",
};

export function CallersView({ callers, modes, onRefresh }: Props) {
  const [phone, setPhone] = useState("");
  const [name, setName] = useState("");
  const [age, setAge] = useState("");
  const [gender, setGender] = useState("");
  const [language, setLanguage] = useState("te-IN");
  const [mode, setMode] = useState<ModeId>("daily");
  const [location, setLocation] = useState("Hyderabad");
  const [busy, setBusy] = useState(false);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!phone.trim()) return;
    setBusy(true);
    try {
      await api.saveCaller({
        phone: phone.trim(),
        name: name.trim() || null,
        age: age ? Number(age) : null,
        gender: gender || null,
        language,
        mode,
        location: location.trim() || "Hyderabad",
        onboarded: name.trim() && age && gender ? 1 : 0,
      });
      setPhone("");
      setName("");
      setAge("");
      setGender("");
      onRefresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
      <div className="space-y-3 lg:col-span-8">
        {callers.map((c) => (
          <div key={c.phone} className="card p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <p className="text-sm font-semibold text-slate-900">
                  {c.name || "Pending voice onboarding"}
                </p>
                <p className="font-mono text-xs text-slate-500">{c.phone}</p>
              </div>
              <span
                className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                  MODE_BADGE[c.mode] || MODE_BADGE.daily
                }`}
              >
                {modes.find((m) => m.id === c.mode)?.label || c.mode}
              </span>
            </div>

            <div className="mt-2.5 flex flex-wrap gap-4 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1">
                <MapPin className="h-3.5 w-3.5" />
                {c.location}
              </span>
              <span className="inline-flex items-center gap-1">
                <Globe className="h-3.5 w-3.5" />
                {c.language}
              </span>
              {(c.age || c.gender) && (
                <span className="capitalize">
                  {[c.age ? `${c.age} yrs` : "", c.gender || ""].filter(Boolean).join(" · ")}
                </span>
              )}
            </div>

            <p className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs leading-relaxed text-slate-600">
              {c.memory_summary || "No call memory recorded yet."}
            </p>
          </div>
        ))}
      </div>

      <form onSubmit={handleSave} className="card h-fit space-y-3 p-5 lg:col-span-4">
        <div className="flex items-center gap-2">
          <UserPlus className="h-4 w-4 text-[#3B5BDB]" />
          <h3 className="text-sm font-semibold text-slate-900">Register caller</h3>
        </div>

        <div>
          <label className="text-xs font-medium text-slate-600">Phone number</label>
          <input
            className="input mt-1 font-mono"
            placeholder="+919876543210"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            required
          />
        </div>
        <div>
          <label className="text-xs font-medium text-slate-600">Name</label>
          <input
            className="input mt-1"
            placeholder="e.g. Kiran"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label className="text-xs font-medium text-slate-600">Age</label>
            <input
              type="number"
              min={1}
              max={120}
              className="input mt-1"
              placeholder="e.g. 24"
              value={age}
              onChange={(e) => setAge(e.target.value)}
            />
          </div>
          <div>
            <label className="text-xs font-medium text-slate-600">Gender</label>
            <select className="input mt-1" value={gender} onChange={(e) => setGender(e.target.value)}>
              <option value="">Ask on call</option>
              <option value="female">Female</option>
              <option value="male">Male</option>
              <option value="other">Other</option>
            </select>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label className="text-xs font-medium text-slate-600">Language</label>
            <select className="input mt-1" value={language} onChange={(e) => setLanguage(e.target.value)}>
              <option value="te-IN">Telugu (te-IN)</option>
              <option value="en-IN">English (en-IN)</option>
              <option value="hi-IN">Hindi (hi-IN)</option>
            </select>
          </div>
          <div>
            <label className="text-xs font-medium text-slate-600">Mode</label>
            <select className="input mt-1" value={mode} onChange={(e) => setMode(e.target.value as ModeId)}>
              {modes.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div>
          <label className="text-xs font-medium text-slate-600">Location</label>
          <input
            className="input mt-1"
            value={location}
            onChange={(e) => setLocation(e.target.value)}
          />
        </div>
        <button type="submit" disabled={busy} className="btn-primary w-full">
          Save Caller
        </button>
      </form>
    </div>
  );
}
