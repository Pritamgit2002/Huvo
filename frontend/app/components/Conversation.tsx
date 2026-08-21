"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport } from "ai";
import {
  API_BASE,
  type AnalyticsReport,
  type BookingToolOutput,
  type LeadState,
} from "@/lib/types";
import { useVoice } from "@/lib/useVoice";
import { ToolChip } from "./ToolChip";
import { VoiceControls } from "./VoiceControls";
import { SessionPanel } from "./SessionPanel";
import { AnalyticsPanel } from "./AnalyticsPanel";

const STARTERS = [
  { label: "English", text: "Hi, I saw your ad for Northstar One. Can you tell me about it?" },
  { label: "हिंदी", text: "नमस्ते, मुझे नॉर्थस्टार वन के बारे में जानकारी चाहिए।" },
  { label: "Hinglish", text: "Bhai Northstar One ke 3 BHK ka rate kya hai?" },
];

function textOf(parts: { type: string; text?: string }[]) {
  return parts
    .filter((p) => p.type === "text")
    .map((p) => p.text ?? "")
    .join("");
}

export function Conversation({
  sessionId,
  onReset,
}: {
  sessionId: string;
  onReset: () => void;
}) {
  const [input, setInput] = useState("");
  const [leadState, setLeadState] = useState<LeadState | null>(null);
  const [report, setReport] = useState<AnalyticsReport | null>(null);
  const [analysing, setAnalysing] = useState(false);
  const [analyticsError, setAnalyticsError] = useState<string | null>(null);
  const [voiceMode, setVoiceMode] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  // Read inside the transport closure, which is created once on mount.
  const voiceModeRef = useRef(false);
  voiceModeRef.current = voiceMode;
  // useChat.onFinish needs speak(), and useVoice needs submit(); each is defined
  // after the other, so they are reached through refs.
  const speakRef = useRef<((text: string) => Promise<void>) | null>(null);
  const submitRef = useRef<(text: string) => void>(() => {});

  const { messages, sendMessage, status, error } = useChat({
    // The chat id doubles as the backend session id, so one identifier keeps
    // the client and the server-side transcript in step.
    id: sessionId,
    transport: new DefaultChatTransport({
      api: `${API_BASE}/api/chat`,
      // The server owns the transcript, so only the newest message is sent.
      prepareSendMessagesRequest: ({ id, messages }) => {
        const last = messages[messages.length - 1];
        return {
          body: {
            session_id: id,
            message: last ? textOf(last.parts as { type: string; text?: string }[]) : "",
            // Voice mode adds call-specific guidance to the same system prompt.
            mode: voiceModeRef.current ? "voice" : "chat",
          },
        };
      },
    }),
    onData: (part) => {
      if (part.type === "data-session") setLeadState(part.data as LeadState);
    },
    onFinish: ({ message, isError, isAbort }) => {
      if (isError || isAbort || !voiceModeRef.current) return;
      const spoken = textOf(message.parts as { type: string; text?: string }[]);
      if (spoken.trim()) void speakRef.current?.(spoken);
    },
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, status]);

  const busy = status === "submitted" || status === "streaming";

  function submit(text: string) {
    const trimmed = text.trim();
    if (!trimmed || busy) return;
    setInput("");
    void sendMessage({ text: trimmed });
  }
  submitRef.current = submit;

  const voice = useVoice({
    onTranscript: useCallback((text: string) => submitRef.current(text), []),
  });
  speakRef.current = voice.speak;

  async function generateAnalytics() {
    setAnalysing(true);
    setAnalyticsError(null);
    try {
      const response = await fetch(`${API_BASE}/api/session/${sessionId}/end`, {
        method: "POST",
      });
      if (!response.ok) {
        throw new Error((await response.json())?.detail ?? `HTTP ${response.status}`);
      }
      setReport(await response.json());
    } catch (err) {
      setAnalyticsError(err instanceof Error ? err.message : "Analytics failed");
    } finally {
      setAnalysing(false);
    }
  }

  return (
    <div className="mx-auto grid w-full max-w-6xl flex-1 gap-4 p-4 lg:grid-cols-[1fr_20rem]">
      <div className="flex min-h-0 flex-col rounded-xl border border-line bg-surface">
        <div className="flex-1 space-y-4 overflow-y-auto p-4">
          {messages.length === 0 ? (
            <div className="py-10 text-center">
              <p className="text-sm text-muted">
                Start a conversation. The agent replies in whichever of English, Hindi or
                Hinglish you use.
              </p>
              <div className="mt-4 flex flex-wrap justify-center gap-2">
                {STARTERS.map((s) => (
                  <button
                    key={s.label}
                    type="button"
                    onClick={() => submit(s.text)}
                    className="rounded-full border border-line px-3 py-1.5 text-xs transition hover:bg-brand-soft"
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {messages.map((message) => (
            <div key={message.id} className="space-y-2">
              {message.parts.map((part, index) => {
                if (part.type === "text") {
                  const mine = message.role === "user";
                  return (
                    <div
                      key={index}
                      className={`flex ${mine ? "justify-end" : "justify-start"}`}
                    >
                      <div
                        className={`reply max-w-[80%] rounded-2xl px-3.5 py-2.5 text-sm ${
                          mine
                            ? "bg-brand text-white"
                            : "border border-line bg-background text-foreground"
                        }`}
                      >
                        {part.text}
                      </div>
                    </div>
                  );
                }
                if (part.type.startsWith("tool-")) {
                  const tool = part as unknown as {
                    type: string;
                    state: string;
                    output?: BookingToolOutput;
                  };
                  return (
                    <ToolChip
                      key={index}
                      toolName={tool.type.replace(/^tool-/, "")}
                      state={tool.state}
                      output={tool.output}
                    />
                  );
                }
                return null;
              })}
            </div>
          ))}

          {status === "submitted" ? (
            <div className="text-xs text-muted">Riya is typing…</div>
          ) : null}
          {error ? (
            <div className="rounded-lg bg-danger/5 px-3 py-2 text-xs text-danger">
              {error.message}
            </div>
          ) : null}
          <div ref={bottomRef} />
        </div>

        <div className="border-t border-line pt-2">
          <VoiceControls
            enabled={voiceMode}
            onToggleEnabled={() => {
              if (voiceMode) voice.stopSpeaking();
              setVoiceMode((on) => !on);
            }}
            supported={voice.supported}
            level={voice.level}
            recording={voice.recording}
            transcribing={voice.transcribing}
            speaking={voice.speaking}
            busy={busy}
            error={voice.error}
            devices={voice.devices}
            deviceId={voice.deviceId}
            onSelectDevice={voice.setDeviceId}
            onStart={() => {
              if (!voiceMode) setVoiceMode(true);
              void voice.startRecording();
            }}
            onStop={voice.stopRecording}
            onStopSpeaking={voice.stopSpeaking}
          />
        </div>

        <form
          onSubmit={(event) => {
            event.preventDefault();
            submit(input);
          }}
          className="flex gap-2 px-3 pb-3"
        >
          <input
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              // Explicit rather than relying on implicit form submission.
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                submit(input);
              }
            }}
            placeholder="Type in English, हिंदी or Hinglish…"
            className="flex-1 rounded-lg border border-line bg-background px-3 py-2 text-sm outline-none focus:border-brand"
          />
          <button
            type="submit"
            disabled={busy || !input.trim()}
            className="rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white transition hover:opacity-90 disabled:opacity-40"
          >
            Send
          </button>
        </form>
      </div>

      <aside className="space-y-4">
        <SessionPanel state={leadState} />
        <AnalyticsPanel
          report={report}
          loading={analysing}
          error={analyticsError}
          onGenerate={generateAnalytics}
          disabled={messages.length === 0}
        />
        <button
          type="button"
          onClick={onReset}
          className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-xs text-muted transition hover:bg-brand-soft"
        >
          Start a new conversation
        </button>
      </aside>
    </div>
  );
}
