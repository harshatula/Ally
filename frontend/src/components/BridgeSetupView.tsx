import React from "react";
import { Cable, CheckCircle2, CircleDashed, Server } from "lucide-react";
import type { HealthStatus } from "../types";

interface Props {
  health: HealthStatus | null;
}

export function BridgeSetupView({ health }: Props) {
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
        <div className="card p-4">
          <p className="text-xs text-slate-500">Backend API</p>
          <p className="mt-1 flex items-center gap-1.5 text-sm font-semibold text-slate-900">
            {health?.status === "ok" ? (
              <CheckCircle2 className="h-4 w-4 text-emerald-500" />
            ) : (
              <CircleDashed className="h-4 w-4 text-amber-500" />
            )}
            {health?.status === "ok" ? "Online" : "Offline"}
          </p>
        </div>
        <div className="card p-4">
          <p className="text-xs text-slate-500">LLM Engine</p>
          <p className="mt-1 font-mono text-sm font-semibold text-slate-900">
            {health?.llm_provider || "—"}
          </p>
        </div>
        <div className="card p-4">
          <p className="text-xs text-slate-500">Sarvam Speech (te/en)</p>
          <p className="mt-1 text-sm font-semibold text-slate-900">
            {health?.sarvam_configured ? "Configured" : "Browser fallback"}
          </p>
        </div>
        <div className="card p-4">
          <p className="text-xs text-slate-500">AGMARKNET Mandi</p>
          <p className="mt-1 text-sm font-semibold text-slate-900">
            {health?.agmarknet_live ? "Live API" : "Sample ref"}
          </p>
        </div>
      </div>

      <div className="card p-5">
        <div className="flex items-center gap-2">
          <Cable className="h-4 w-4 text-[#3B5BDB]" />
          <h3 className="text-sm font-semibold text-slate-900">
            Windows Phone Link + 2 Virtual Cables (No Physical Wires)
          </h3>
        </div>
        <p className="mt-1 text-xs text-slate-500">
          Your Android phone pairs over Bluetooth to Windows Phone Link. Two free software drivers carry audio without echo loops.
        </p>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th className="py-2 pr-4 font-medium">Where</th>
                <th className="py-2 pr-4 font-medium">Setting</th>
                <th className="py-2 pr-4 font-medium">Choose</th>
                <th className="py-2 font-medium">Direction</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              <tr>
                <td className="py-2.5 pr-4 font-mono">mmsys.cpl → Playback</td>
                <td className="py-2.5 pr-4">Default Communication Device</td>
                <td className="py-2.5 pr-4 font-medium">Cable A Input (VB-CABLE)</td>
                <td className="py-2.5">Caller → Cable A</td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-mono">run_bridge.py</td>
                <td className="py-2.5 pr-4">PHONE_LINK_INPUT_DEVICE</td>
                <td className="py-2.5 pr-4 font-medium">Cable A Output</td>
                <td className="py-2.5">AI listens to caller</td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-mono">run_bridge.py</td>
                <td className="py-2.5 pr-4">PHONE_LINK_OUTPUT_DEVICE</td>
                <td className="py-2.5 pr-4 font-medium">Cable B Input (Virtual Audio Driver)</td>
                <td className="py-2.5">AI speaks into Cable B</td>
              </tr>
              <tr>
                <td className="py-2.5 pr-4 font-mono">mmsys.cpl → Recording</td>
                <td className="py-2.5 pr-4">Default Communication Device</td>
                <td className="py-2.5 pr-4 font-medium">Cable B Output</td>
                <td className="py-2.5">Caller hears AI</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div className="mt-4 space-y-2 rounded-lg bg-slate-900 p-4 font-mono text-xs text-slate-100">
          <p className="text-slate-400"># 1. List audio device IDs</p>
          <p>python backend/run_bridge.py --list</p>
          <p className="pt-2 text-slate-400"># 2. Answer call in Phone Link, then start bridge</p>
          <p>python backend/run_bridge.py --phone +919XXXXXXXXX</p>
        </div>
      </div>

      <div className="card p-5">
        <div className="flex items-center gap-2">
          <Server className="h-4 w-4 text-[#3B5BDB]" />
          <h3 className="text-sm font-semibold text-slate-900">Production Scaling Path</h3>
        </div>
        <p className="mt-1 text-xs leading-relaxed text-slate-600">
          Active transport: <span className="font-mono font-medium">{health?.transport.transport || "phone_link"}</span> —{" "}
          {health?.transport.label || "Windows Phone Link"}. Switching <span className="font-mono">TRANSPORT=cloud_sip</span>{" "}
          plugs the exact same voice core, memory database, and tool engine into Exotel/Twilio SIP Media Streams for concurrent callers.
        </p>
      </div>
    </div>
  );
}
