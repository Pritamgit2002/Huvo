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
  return PREFERRED_MIME_TYPES.find((type) => MediaRecorder.isTypeSupported(type));
}

interface Options {
  /** Called with the transcribed text once a recording has been processed. */
  onTranscript: (text: string) => void;
}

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

  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const objectUrlRef = useRef<string | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const meterTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const peakRef = useRef(0);

  useEffect(() => {
    setSupported(
      typeof window !== "undefined" &&
        typeof MediaRecorder !== "undefined" &&
        !!navigator.mediaDevices?.getUserMedia,
    );
  }, []);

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
  const startMetering = useCallback((stream: MediaStream) => {
    try {
      const context = new AudioContext();
      audioCtxRef.current = context;
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      context.createMediaStreamSource(stream).connect(analyser);

      const samples = new Uint8Array(analyser.fftSize);
      peakRef.current = 0;

      meterTimerRef.current = setInterval(() => {
        analyser.getByteTimeDomainData(samples);
        let sum = 0;
        for (const sample of samples) {
          const centred = (sample - 128) / 128;
          sum += centred * centred;
        }
        const rms = Math.sqrt(sum / samples.length);
        peakRef.current = Math.max(peakRef.current, rms);
        setLevel(Math.min(1, rms * 6));
      }, 100);
    } catch {
      // Metering is a diagnostic aid; recording still works without it.
      peakRef.current = 1;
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
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
      streamRef.current = stream;
      startMetering(stream);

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
        if (peakRef.current < 0.005) {
          setError(
            "The microphone was open but captured no sound. On macOS check " +
              "System Settings, Privacy & Security, Microphone, and make sure " +
              "your browser is enabled — then fully quit and reopen it.",
          );
          return;
        }

        setTranscribing(true);
        try {
          const form = new FormData();
          form.append("audio", blob, `speech.${type.includes("mp4") ? "mp4" : "webm"}`);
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

      recorder.start();
      recorderRef.current = recorder;
      setRecording(true);
    } catch {
      releaseMicrophone();
      setError("Microphone access was blocked. Allow it in your browser settings.");
    }
  }, [onTranscript, releaseMicrophone, startMetering, stopSpeaking]);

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
    startRecording,
    stopRecording,
    speak,
    stopSpeaking,
  };
}
