import type { AppLanguage } from "../types/api";

interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechCtor = new () => SpeechRecognitionLike;

function getSpeechCtor(): SpeechCtor | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    SpeechRecognition?: SpeechCtor;
    webkitSpeechRecognition?: SpeechCtor;
  };
  return win.SpeechRecognition || win.webkitSpeechRecognition || null;
}

export function isSpeechRecognitionSupported(): boolean {
  return getSpeechCtor() !== null;
}

export function startSpeechRecognition(
  lang: AppLanguage,
  callbacks: {
    onTranscript: (text: string) => void;
    onError: (reason: string) => void;
    onEnd: () => void;
  }
): () => void {
  const Ctor = getSpeechCtor();
  if (!Ctor) {
    callbacks.onError("unsupported");
    callbacks.onEnd();
    return () => {};
  }

  const recognition = new Ctor();
  recognition.lang = lang === "ta" ? "ta-IN" : "en-IN";
  recognition.continuous = false;
  recognition.interimResults = false;

  recognition.onresult = (event) => {
    const parts: string[] = [];
    for (let i = 0; i < event.results.length; i += 1) {
      const item = event.results[i]?.[0]?.transcript;
      if (item) parts.push(item);
    }
    if (parts.length > 0) {
      callbacks.onTranscript(parts.join(" ").trim());
    }
  };
  recognition.onerror = (event) => {
    callbacks.onError(event.error || "speech_error");
  };
  recognition.onend = () => {
    callbacks.onEnd();
  };

  try {
    recognition.start();
  } catch {
    callbacks.onError("start_failed");
    callbacks.onEnd();
  }

  return () => {
    try {
      recognition.stop();
    } catch {
      // Ignore already-stopped recognition errors
    }
  };
}

export function speakAloud(text: string, lang: AppLanguage): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    return;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = lang === "ta" ? "ta-IN" : "en-IN";
    utterance.rate = 0.95;
    window.speechSynthesis.speak(utterance);
  } catch {
    // Ignore TTS failures on headless browsers
  }
}
