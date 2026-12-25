import React, { useState } from "react";
import { Bell, StickyNote, PhoneOutgoing, Trash2 } from "lucide-react";
import { api } from "../api";
import type { Caller, Note, Reminder } from "../types";

interface Props {
  callers: Caller[];
  reminders: Reminder[];
  notes: Note[];
  onRefresh: () => void;
}

export function TasksView({ callers, reminders, notes, onRefresh }: Props) {
  const [phone, setPhone] = useState(callers[0]?.phone || "+919000000001");
  const [remText, setRemText] = useState("");
  const [mins, setMins] = useState(2);
  const [noteText, setNoteText] = useState("");
  const [feedback, setFeedback] = useState("");

  async function addReminder(e: React.FormEvent) {
    e.preventDefault();
    if (!remText.trim()) return;
    const due = new Date(Date.now() + mins * 60_000).toISOString();
    await api.addReminder(phone, remText.trim(), due);
    setRemText("");
    onRefresh();
  }

  async function addNote(e: React.FormEvent) {
    e.preventDefault();
    if (!noteText.trim()) return;
    await api.addNote(phone, noteText.trim(), "todo");
    setNoteText("");
    onRefresh();
  }

  async function triggerNow(id: number) {
    const res = await api.triggerReminder(id);
    setFeedback(`Triggered outbound call via ${String(res.dispatch.transport || "active transport")}`);
    onRefresh();
  }

  return (
    <div className="space-y-5">
      {feedback && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800">
          {feedback}
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Reminders */}
        <div className="card p-5">
          <div className="flex items-center gap-2">
            <Bell className="h-4 w-4 text-[#3B5BDB]" />
            <h3 className="text-sm font-semibold text-slate-900">Call-Back Reminders</h3>
          </div>

          <form onSubmit={addReminder} className="mt-3 space-y-2.5">
            <select className="input" value={phone} onChange={(e) => setPhone(e.target.value)}>
              {callers.map((c) => (
                <option key={c.phone} value={c.phone}>
                  {c.name || c.phone}
                </option>
              ))}
            </select>
            <div className="flex gap-2">
              <input
                className="input"
                placeholder="e.g. Evening BP tablet check-in"
                value={remText}
                onChange={(e) => setRemText(e.target.value)}
              />
              <input
                type="number"
                min={1}
                className="input w-20"
                value={mins}
                onChange={(e) => setMins(Number(e.target.value) || 1)}
                title="Minutes from now"
              />
              <button type="submit" className="btn-primary shrink-0">
                Add
              </button>
            </div>
          </form>

          <div className="mt-4 divide-y divide-slate-100">
            {reminders.length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-400">No reminders scheduled.</p>
            ) : (
              reminders.map((r) => (
                <div key={r.id} className="flex items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-slate-900">{r.message}</p>
                    <p className="font-mono text-[11px] text-slate-500">
                      {r.caller_name || r.caller_phone} · {r.status}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {r.status === "scheduled" && (
                      <button
                        type="button"
                        onClick={() => void triggerNow(r.id)}
                        className="btn-secondary !px-2.5 !py-1 text-xs"
                      >
                        <PhoneOutgoing className="h-3.5 w-3.5" />
                        Call Now
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void api.deleteReminder(r.id).then(onRefresh)}
                      className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-rose-600"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Notes */}
        <div className="card p-5">
          <div className="flex items-center gap-2">
            <StickyNote className="h-4 w-4 text-[#3B5BDB]" />
            <h3 className="text-sm font-semibold text-slate-900">Saved Notes & Lists</h3>
          </div>

          <form onSubmit={addNote} className="mt-3 flex gap-2">
            <input
              className="input"
              placeholder="Add note or to-do item..."
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
            />
            <button type="submit" className="btn-primary shrink-0">
              Save
            </button>
          </form>

          <div className="mt-4 divide-y divide-slate-100">
            {notes.length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-400">No notes saved yet.</p>
            ) : (
              notes.map((n) => (
                <div key={n.id} className="flex items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <p className="text-sm text-slate-800">{n.content}</p>
                    <p className="font-mono text-[11px] text-slate-500">
                      {n.caller_name || n.caller_phone} · {n.category}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => void api.deleteNote(n.id).then(onRefresh)}
                    className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-rose-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
