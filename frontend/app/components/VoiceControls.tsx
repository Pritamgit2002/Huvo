"use client";

interface Props {
  enabled: boolean;
  onToggleEnabled: () => void;
  supported: boolean;
  level: number;
  recording: boolean;
  transcribing: boolean;
  speaking: boolean;
  busy: boolean;
  error: string | null;
  devices: MediaDeviceInfo[];
  deviceId: string | null;
  onSelectDevice: (id: string | null) => void;
  onStart: () => void;
  onStop: () => void;
  onStopSpeaking: () => void;
}

/**
 * Microphone control plus the voice-mode switch.
 *
 * Voice mode changes two things: replies are spoken aloud, and the backend is
 * told the conversation is a call, which adds call-specific guidance to the
 * same system prompt. The prompt itself is unchanged.
 */
export function VoiceControls({
  enabled,
  onToggleEnabled,
  supported,
  level,
  recording,
  transcribing,
  speaking,
  busy,
  error,
  devices,
  deviceId,
  onSelectDevice,
  onStart,
  onStop,
  onStopSpeaking,
}: Props) {
  if (!supported) {
    return (
      <p className="px-3 pb-2 text-[11px] text-muted">
        Voice needs microphone support — try Chrome, Edge or Safari over https or localhost.
      </p>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-2 px-3 pb-2">
      <button
        type="button"
        onClick={onToggleEnabled}
        aria-pressed={enabled}
        className={`rounded-full border px-3 py-1 text-[11px] transition ${
          enabled
            ? "border-accent/40 bg-accent/10 text-accent"
            : "border-line text-muted hover:bg-brand-soft"
        }`}
      >
        {enabled ? "Voice mode on" : "Voice mode off"}
      </button>

      <button
        type="button"
        onClick={recording ? onStop : onStart}
        disabled={busy || transcribing}
        className={`flex items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-medium transition disabled:opacity-40 ${
          recording
            ? "bg-danger text-white"
            : "border border-line text-foreground hover:bg-brand-soft"
        }`}
      >
        <span
          className={`h-2 w-2 rounded-full ${
            recording ? "animate-pulse bg-white" : "bg-danger"
          }`}
        />
        {recording ? "Stop and send" : "Speak"}
      </button>

      {devices.length > 1 ? (
        <select
          value={deviceId ?? ""}
          onChange={(event) => onSelectDevice(event.target.value || null)}
          disabled={recording || transcribing}
          title="Choose which microphone to use"
          className="rounded-full border border-line bg-background px-2 py-1 text-[11px] text-foreground outline-none disabled:opacity-40"
        >
          <option value="">System default mic</option>
          {devices.map((device, index) => (
            <option key={device.deviceId} value={device.deviceId}>
              {device.label || `Microphone ${index + 1}`}
            </option>
          ))}
        </select>
      ) : null}

      {recording ? (
        <span className="flex items-center gap-1.5 text-[11px] text-muted">
          <span
            className="h-1.5 w-24 overflow-hidden rounded-full bg-line"
            title="Microphone input level"
          >
            <span
              className={`block h-full rounded-full transition-[width] duration-100 ${
                level > 0.03 ? "bg-accent" : "bg-danger"
              }`}
              style={{ width: `${Math.max(2, Math.round(level * 100))}%` }}
            />
          </span>
          {level > 0.03 ? "hearing you" : "no sound yet — speak up"}
        </span>
      ) : null}

      {transcribing ? <span className="text-[11px] text-muted">Transcribing…</span> : null}

      {speaking ? (
        <button
          type="button"
          onClick={onStopSpeaking}
          className="text-[11px] text-muted underline underline-offset-2"
        >
          Riya is speaking — stop
        </button>
      ) : null}

      {error ? (
        <span className="text-[11px] text-danger">
          {error}{" "}
          <a
            href="/mic-test.html"
            target="_blank"
            rel="noreferrer"
            className="underline underline-offset-2"
          >
            Run microphone diagnostics
          </a>
        </span>
      ) : null}
    </div>
  );
}
