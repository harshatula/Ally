export type ModeId = "daily" | "elder" | "agri" | "shop";

export interface HealthStatus {
  app: string;
  status: string;
  llm_provider: string;
  sarvam_configured: boolean;
  agmarknet_live: boolean;
  transport: {
    transport: string;
    ready: boolean;
    label: string;
    input_device?: string;
    output_device?: string;
  };
}

export interface ModePack {
  id: ModeId;
  label: string;
  description: string;
  escalation_role: string;
  sample_prompts: string[];
}

export interface Caller {
  phone: string;
  name: string | null;
  age?: number | null;
  gender?: string | null;
  language: string;
  mode: ModeId;
  location: string;
  lat: number;
  lon: number;
  metadata: Record<string, unknown>;
  onboarded: number;
  memory_summary: string;
  created_at: string;
  updated_at: string;
}

export interface CallSession {
  id: number;
  caller_phone: string;
  direction: "inbound" | "outbound";
  transport: string;
  status: "active" | "ended";
  started_at: string;
  ended_at: string | null;
  summary: string;
  caller_name?: string | null;
  caller_mode?: ModeId;
}

export interface ToolTraceItem {
  tool: string;
  args: Record<string, unknown>;
  result: Record<string, unknown>;
}

export interface Message {
  id: number;
  call_id: number;
  role: "user" | "assistant";
  text: string;
  translation_en: string;
  tool_trace: ToolTraceItem[];
  latency_ms: number | null;
  created_at: string;
}

export interface Note {
  id: number;
  caller_phone: string;
  caller_name?: string | null;
  content: string;
  category: string;
  created_at: string;
}

export interface Reminder {
  id: number;
  caller_phone: string;
  caller_name?: string | null;
  caller_mode?: ModeId;
  message: string;
  due_at: string;
  status: "scheduled" | "triggered";
  created_at: string;
  triggered_at: string | null;
}

export interface AlertItem {
  id: number;
  caller_phone: string;
  caller_name?: string | null;
  caller_mode?: ModeId;
  severity: "medium" | "high" | "urgent";
  reason: string;
  target_role: string;
  status: "open" | "resolved";
  created_at: string;
  resolved_at: string | null;
}

export interface TTSPayload {
  provider: string;
  audio_base64: string | null;
  mime_type: string | null;
  error?: string;
}
