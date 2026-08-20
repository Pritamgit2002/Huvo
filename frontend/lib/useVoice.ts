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

  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const objectUrlRef = useRef<string | null>(null);

  useEffect(() => {
    setSupported(
      typeof window !== "undefined" &&
        typeof MediaRecorder !== "undefined" &&
        !!navigator.mediaDevices?.getUserMedia,
    );
  }, []);

  const releaseMicrophone = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }, []);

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
  }, [onTranscript, releaseMicrophone, stopSpeaking]);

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
      if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
      if (typeof window !== "undefined" && window.speechSynthesis) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  return {
    supported,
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
