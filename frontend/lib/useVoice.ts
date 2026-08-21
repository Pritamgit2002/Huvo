"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE } from "./types";

/** Formats browsers actually produce, in the order we prefer them. */
const PREFERRED_MIME_TYPES = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/mp4",
  "audio/ogg;codecs=opus",
];

function pickMimeType(): string | undefined {
  if (typeof MediaRecorder === "undefined") return undefined;
  // Safari has shipped versions where isTypeSupported is missing entirely, and
  // versions where it under-reports. If we cannot probe, pass nothing and let
  // the browser choose its native container (mp4 on Safari, webm on Chromium).
  if (typeof MediaRecorder.isTypeSupported !== "function") return undefined;
  return PREFERRED_MIME_TYPES.find((type) => MediaRecorder.isTypeSupported(type));
}

function extensionFor(mimeType: string): string {
  if (mimeType.includes("mp4") || mimeType.includes("m4a")) return "mp4";
  if (mimeType.includes("ogg")) return "ogg";
  if (mimeType.includes("wav")) return "wav";
  if (mimeType.includes("mpeg")) return "mp3";
  return "webm";
}


/**
 * Re-encode a recording as 16 kHz mono WAV.
 *
 * MediaRecorder output is a live stream, not a finished file: Chromium's webm
 * carries no duration in its header and Safari emits fragmented mp4. Speech
 * models reject those often enough to be a real problem, and the browser is the
 * one piece of software guaranteed to be able to decode its own recording. So
 * we decode locally and hand the API a plain, seekable WAV instead.
 *
 * A happy side effect: 16 kHz mono is what speech models want anyway, and it is
 * far smaller than the original on the wire.
 */
async function toWav(blob: Blob): Promise<Blob> {
  const Ctor =
    window.AudioContext ??
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) throw new Error("no AudioContext");

  const context = new Ctor();
  let decoded: AudioBuffer;
  try {
    decoded = await context.decodeAudioData(await blob.arrayBuffer());
  } finally {
    void context.close().catch(() => {});
  }

  const targetRate = 16000;
  let rendered = decoded;
  try {
    const offline = new OfflineAudioContext(
      1,
      Math.max(1, Math.ceil((decoded.duration || 0) * targetRate)),
      targetRate,
    );
    const source = offline.createBufferSource();
    source.buffer = decoded;
    source.connect(offline.destination);
    source.start();
    rendered = await offline.startRendering();
  } catch {
    // Some browsers refuse an arbitrary offline sample rate. The original rate
    // is perfectly acceptable; only the container mattered.
    rendered = decoded;
  }

  return encodeWav(rendered);
}

function encodeWav(buffer: AudioBuffer): Blob {
  // Mix to mono - speech models gain nothing from stereo.
  const channels = Array.from({ length: buffer.numberOfChannels }, (_, i) =>
    buffer.getChannelData(i),
  );
  const frames = buffer.length;
  const mono = new Float32Array(frames);
  for (let i = 0; i < frames; i++) {
    let sum = 0;
    for (const channel of channels) sum += channel[i];
    mono[i] = sum / channels.length;
  }

  const bytes = new ArrayBuffer(44 + frames * 2);
  const view = new DataView(bytes);
  const rate = buffer.sampleRate;

  const writeText = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i));
  };

  writeText(0, "RIFF");
  view.setUint32(4, 36 + frames * 2, true);
  writeText(8, "WAVE");
  writeText(12, "fmt ");
  view.setUint32(16, 16, true);       // PCM chunk size
  view.setUint16(20, 1, true);        // format: PCM
  view.setUint16(22, 1, true);        // channels: mono
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true); // byte rate
  view.setUint16(32, 2, true);        // block align
  view.setUint16(34, 16, true);       // bits per sample
  writeText(36, "data");
  view.setUint32(40, frames * 2, true);

  let offset = 44;
  for (let i = 0; i < frames; i++) {
    const clamped = Math.max(-1, Math.min(1, mono[i]));
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
    offset += 2;
  }

  return new Blob([bytes], { type: "audio/wav" });
}

interface Options {
  /** Called with the transcribed text once a recording has been processed. */
  onTranscript: (text: string) => void;
}

const DEVICE_STORAGE_KEY = "voice.inputDeviceId";

/**
 * Microphone capture and speech playback.
 *
 * Speech-to-text and text-to-speech both run on the FastAPI backend, so the
 * provider is swappable in the same way the chat model is. The browser's own
 * speechSynthesis is used only as a fallback, when the server cannot produce
 * audio (no key, no credits, or a bad model name) — voice degrades rather than
 * breaking outright.
 */
export function useVoice({ onTranscript }: Options) {
  const [supported, setSupported] = useState(false);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Live input level, 0-1. Shown while recording so a dead microphone is
  // visible immediately rather than being discovered after transcription.
  const [level, setLevel] = useState(0);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  // Which input to request. null means "let the browser/OS pick" — the
  // behaviour that silently grabs a monitor's built-in mic on some Macs.
  const [deviceId, setDeviceIdState] = useState<string | null>(null);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const objectUrlRef = useRef<string | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const meterTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const peakRef = useRef(0);
  const meterSamplesRef = useRef(0);

  useEffect(() => {
    setSupported(
      typeof window !== "undefined" &&
        typeof MediaRecorder !== "undefined" &&
        !!navigator.mediaDevices?.getUserMedia,
    );
    try {
      const saved = window.localStorage.getItem(DEVICE_STORAGE_KEY);
      if (saved) setDeviceIdState(saved);
    } catch {
      // Storage can be unavailable (private mode, disabled) - default is fine.
    }
  }, []);

  const setDeviceId = useCallback((id: string | null) => {
    setDeviceIdState(id);
    try {
      if (id) window.localStorage.setItem(DEVICE_STORAGE_KEY, id);
      else window.localStorage.removeItem(DEVICE_STORAGE_KEY);
    } catch {
      // Non-fatal - the choice just will not survive a reload.
    }
  }, []);

  // Device labels are blank until permission has been granted at least once,
  // so this is called both on mount and right after a stream is obtained.
  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      setDevices(all.filter((d) => d.kind === "audioinput"));
    } catch {
      // Diagnostic only - recording still works with the default device.
    }
  }, []);

  useEffect(() => {
    void refreshDevices();
    navigator.mediaDevices?.addEventListener?.("devicechange", refreshDevices);
    return () => {
      navigator.mediaDevices?.removeEventListener?.("devicechange", refreshDevices);
    };
  }, [refreshDevices]);

  const stopMetering = useCallback(() => {
    if (meterTimerRef.current) {
      clearInterval(meterTimerRef.current);
      meterTimerRef.current = null;
    }
    void audioCtxRef.current?.close().catch(() => {});
    audioCtxRef.current = null;
    setLevel(0);
  }, []);

  /** Watch the incoming signal so silence can be reported as silence. */
  const startMetering = useCallback(async (stream: MediaStream) => {
    try {
      const Ctor = window.AudioContext ?? (window as unknown as {
        webkitAudioContext?: typeof AudioContext;
      }).webkitAudioContext;
      if (!Ctor) return;
      const context = new Ctor();
      audioCtxRef.current = context;
      // Safari starts an AudioContext suspended; without this the analyser
      // reports pure silence even while the microphone is working fine.
      if (context.state === "suspended") await context.resume();
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      context.createMediaStreamSource(stream).connect(analyser);

      const samples = new Uint8Array(analyser.fftSize);
      peakRef.current = 0;
      meterSamplesRef.current = 0;

      meterTimerRef.current = setInterval(() => {
        analyser.getByteTimeDomainData(samples);
        let sum = 0;
        for (const sample of samples) {
          const centred = (sample - 128) / 128;
          sum += centred * centred;
        }
        const rms = Math.sqrt(sum / samples.length);
        peakRef.current = Math.max(peakRef.current, rms);
        meterSamplesRef.current += 1;
        setLevel(Math.min(1, rms * 6));
      }, 100);
    } catch {
      // Metering is a diagnostic aid; recording still works without it.
      meterSamplesRef.current = 0;
    }
  }, []);

  const releaseMicrophone = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    stopMetering();
  }, [stopMetering]);

  const stopSpeaking = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current);
      objectUrlRef.current = null;
    }
    if (typeof window !== "undefined" && window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  }, []);

  /** Last-resort playback using the browser's own voices. */
  const speakLocally = useCallback((text: string) => {
    if (typeof window === "undefined" || !window.speechSynthesis) return false;
    const utterance = new SpeechSynthesisUtterance(text);
    // Devanagari present means Hindi; otherwise Indian English is the closer fit.
    utterance.lang = /[ऀ-ॿ]/.test(text) ? "hi-IN" : "en-IN";
    utterance.onend = () => setSpeaking(false);
    utterance.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(utterance);
    return true;
  }, []);

  const speak = useCallback(
    async (text: string) => {
      const spoken = text.trim();
      if (!spoken) return;

      stopSpeaking();
      setSpeaking(true);
      setError(null);

      try {
        const response = await fetch(`${API_BASE}/api/voice/speak`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: spoken }),
        });
        if (!response.ok) throw new Error(`speech unavailable (${response.status})`);

        const url = URL.createObjectURL(await response.blob());
        objectUrlRef.current = url;
        const audio = new Audio(url);
        audioRef.current = audio;
        audio.onended = () => {
          setSpeaking(false);
          URL.revokeObjectURL(url);
          objectUrlRef.current = null;
        };
        await audio.play();
      } catch {
        if (!speakLocally(spoken)) {
          setSpeaking(false);
          setError("Could not play audio. Check the speech model and API key.");
        }
      }
    },
    [speakLocally, stopSpeaking],
  );

  const startRecording = useCallback(async () => {
    setError(null);
    // The customer talking over the agent should cut the agent off, as on a call.
    stopSpeaking();

    // A blocked microphone and a missing one fail the same way otherwise, and
    // the fix is completely different, so check before asking.
    try {
      const status = await navigator.permissions.query({
        name: "microphone" as PermissionName,
      });
      if (status.state === "denied") {
        setError(
          "Microphone is blocked for this site. Click the icon at the left of the " +
            "address bar, set Microphone to Allow, then reload. Embedded preview " +
            "panes often block it — open http://localhost:3000 in Chrome directly.",
        );
        return;
      }
    } catch {
      // Permissions API is not available everywhere; fall through and just ask.
    }

    try {
      const constraints: MediaTrackConstraints = {
        echoCancellation: true,
        noiseSuppression: true,
      };
      if (deviceId) constraints.deviceId = { exact: deviceId };

      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: constraints });
      } catch (err) {
        // The saved device unplugged or vanished since it was picked - fall
        // back to the default rather than failing outright.
        if (deviceId && err instanceof Error && err.name === "OverconstrainedError") {
          stream = await navigator.mediaDevices.getUserMedia({
            audio: { echoCancellation: true, noiseSuppression: true },
          });
        } else {
          throw err;
        }
      }
      streamRef.current = stream;
      void refreshDevices();

      // An OS-level block shows up here: permission granted, track delivered,
      // but muted at source.
      const track = stream.getAudioTracks()[0];
      if (track && track.muted) {
        releaseMicrophone();
        setError(
          "The system is muting the microphone for this browser. On macOS open " +
            "System Settings, Privacy & Security, Microphone, enable this browser, " +
            "then quit and reopen it completely.",
        );
        return;
      }

      void startMetering(stream);

      const mimeType = pickMimeType();
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      chunksRef.current = [];

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };

      recorder.onstop = async () => {
        releaseMicrophone();
        const type = recorder.mimeType || mimeType || "audio/webm";
        const blob = new Blob(chunksRef.current, { type });
        chunksRef.current = [];

        if (blob.size === 0) {
          setError("Nothing was recorded. Check the microphone permission.");
          return;
        }

        // A microphone that is permitted but not actually capturing returns a
        // valid, correctly sized recording of pure silence. On macOS this
        // happens when the browser has permission but the OS has not granted
        // the browser microphone access. Transcribing it produces confident
        // nonsense, so stop here instead.
        if (meterSamplesRef.current > 3 && peakRef.current < 0.005) {
          setError(
            "The microphone was open but captured no sound. On macOS check " +
              "System Settings, Privacy & Security, Microphone, and make sure " +
              "your browser is enabled — then fully quit and reopen it.",
          );
          return;
        }

        setTranscribing(true);
        try {
          let upload = blob;
          let filename = `speech.${extensionFor(type)}`;
          try {
            upload = await toWav(blob);
            filename = "speech.wav";
          } catch {
            // Could not decode locally; send the original and let the API try.
          }

          const form = new FormData();
          form.append("audio", upload, filename);
          const response = await fetch(`${API_BASE}/api/voice/transcribe`, {
            method: "POST",
            body: form,
          });
          if (!response.ok) {
            const detail = await response.json().catch(() => null);
            throw new Error(detail?.detail ?? `transcription failed (${response.status})`);
          }
          const { text } = (await response.json()) as { text: string };
          if (text.trim()) onTranscript(text.trim());
          else setError("Didn't catch that — try speaking a little closer to the mic.");
        } catch (err) {
          setError(err instanceof Error ? err.message : "Transcription failed");
        } finally {
          setTranscribing(false);
        }
      };

      // A timeslice makes Safari deliver chunks as it goes. Without one it can
      // finish with no data at all.
      recorder.start(1000);
      recorderRef.current = recorder;
      setRecording(true);
    } catch {
      releaseMicrophone();
      setError("Microphone access was blocked. Allow it in your browser settings.");
    }
  }, [deviceId, onTranscript, refreshDevices, releaseMicrophone, startMetering, stopSpeaking]);

  const stopRecording = useCallback(() => {
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
    recorderRef.current = null;
    setRecording(false);
  }, []);

  // Never leave the microphone open or audio playing behind an unmounted view.
  useEffect(() => {
    return () => {
      if (recorderRef.current?.state === "recording") recorderRef.current.stop();
      streamRef.current?.getTracks().forEach((track) => track.stop());
      if (meterTimerRef.current) clearInterval(meterTimerRef.current);
      void audioCtxRef.current?.close().catch(() => {});
      if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
      if (typeof window !== "undefined" && window.speechSynthesis) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  return {
    supported,
    level,
    recording,
    transcribing,
    speaking,
    error,
    devices,
    deviceId,
    setDeviceId,
    startRecording,
    stopRecording,
    speak,
    stopSpeaking,
  };
}
