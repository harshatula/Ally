import React from "react";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { api } from "../api";
import type { AlertItem } from "../types";

interface Props {
  alerts: AlertItem[];
  onRefresh: () => void;
}

const SEV_STYLE: Record<string, string> = {
  urgent: "bg-rose-50 text-rose-700 border-rose-200",
  high: "bg-amber-50 text-amber-800 border-amber-200",
  medium: "bg-slate-100 text-slate-700 border-slate-200",
};

export function AlertsView({ alerts, onRefresh }: Props) {
  return (
    <div className="card overflow-hidden">
      <div className="border-b border-slate-100 px-5 py-4">
        <h3 className="text-sm font-semibold text-slate-900">Human Safety Escalations</h3>
        <p className="mt-0.5 text-xs text-slate-500">
          When callers ask for risky medical advice, pesticide doses, or urgent help, Ally refuses to guess and escalates here.
        </p>
      </div>

      {alerts.length === 0 ? (
        <div className="px-5 py-12 text-center">
          <CheckCircle2 className="mx-auto mb-2 h-6 w-6 text-emerald-500" />
          <p className="text-sm font-medium text-slate-700">No open escalations</p>
          <p className="mt-1 text-xs text-slate-400">
            Test by saying &ldquo;I am feeling dizzy&rdquo; or &ldquo;pesticide dose&rdquo; during a live call.
          </p>
        </div>
      ) : (
        <div className="divide-y divide-slate-100">
          {alerts.map((a) => (
            <div key={a.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
              <div className="min-w-0 space-y-1">
                <div className="flex items-center gap-2">
                  <AlertTriangle
                    className={`h-4 w-4 ${a.status === "open" ? "text-rose-500" : "text-slate-300"}`}
                  />
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                      SEV_STYLE[a.severity] || SEV_STYLE.medium
                    }`}
                  >
                    {a.severity}
                  </span>
                  <span className="font-mono text-xs text-slate-500">
                    {a.caller_name || a.caller_phone} · notify {a.target_role}
                  </span>
                </div>
                <p className="text-sm text-slate-800">{a.reason}</p>
              </div>
              {a.status === "open" ? (
                <button
                  type="button"
                  onClick={() => void api.resolveAlert(a.id).then(onRefresh)}
                  className="btn-secondary !py-1.5 text-xs"
                >
                  Mark Resolved
                </button>
              ) : (
                <span className="text-xs font-medium text-emerald-600">Resolved</span>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
