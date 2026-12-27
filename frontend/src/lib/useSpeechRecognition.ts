import { useCallback, useEffect, useRef, useState } from 'react';

export type SpeechLanguage = 'en-IN' | 'hi-IN';

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionResultListLike {
  length: number;
  [index: number]: SpeechRecognitionResultLike;
}

interface SpeechRecognitionEventLike {
  results: SpeechRecognitionResultListLike;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

export interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

declare global {
  interface Window {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  }
}

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') return null;
  return window.SpeechRecognition ?? window.webkitSpeechRecognition ?? null;
}

function mapSpeechError(code: string): string | null {
  switch (code) {
    case 'aborted':
      return null;
    case 'not-allowed':
    case 'service-not-allowed':
      return 'Microphone permission was denied. Allow mic access in browser settings or type your message.';
    case 'no-speech':
      return 'No speech detected. Try speaking again or type your message.';
    case 'audio-capture':
      return 'No microphone was found. Check your audio device or type your message.';
    case 'network':
      return 'Voice recognition requires a network connection. Please try again or type your message.';
    default:
      return 'Voice input encountered an error. You can continue typing your message.';
  }
}

export interface UseSpeechRecognitionOptions {
  onTranscript: (transcript: string, isFinal: boolean) => void;
  defaultLanguage?: SpeechLanguage;
}

export interface UseSpeechRecognitionResult {
  supported: boolean;
  listening: boolean;
  language: SpeechLanguage;
  error: string | null;
  setLanguage: (lang: SpeechLanguage) => void;
  clearError: () => void;
  start: () => void;
  stop: () => void;
  toggle: () => void;
}

export function useSpeechRecognition({
  onTranscript,
  defaultLanguage = 'en-IN',
}: UseSpeechRecognitionOptions): UseSpeechRecognitionResult {
  const [supported] = useState<boolean>(() => Boolean(getSpeechRecognitionCtor()));
  const [listening, setListening] = useState(false);
  const [language, setLanguageState] = useState<SpeechLanguage>(defaultLanguage);
  const [error, setError] = useState<string | null>(null);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const onTranscriptRef = useRef(onTranscript);
  const mountedRef = useRef(true);

  useEffect(() => {
    onTranscriptRef.current = onTranscript;
  }, [onTranscript]);

  const cleanupInstance = useCallback((abort: boolean) => {
    const rec = recognitionRef.current;
    if (!rec) return;
    rec.onresult = null;
    rec.onerror = null;
    rec.onend = null;
    recognitionRef.current = null;
    try {
      if (abort) rec.abort();
      else rec.stop();
    } catch {
      // Ignore invalid-state errors during teardown.
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      cleanupInstance(true);
    };
  }, [cleanupInstance]);

  const stop = useCallback(() => {
    cleanupInstance(false);
    if (mountedRef.current) setListening(false);
  }, [cleanupInstance]);

  const setLanguage = useCallback(
    (lang: SpeechLanguage) => {
      setLanguageState(lang);
      setError(null);
      if (recognitionRef.current) {
        cleanupInstance(true);
        if (mountedRef.current) setListening(false);
      }
    },
    [cleanupInstance],
  );

  const start = useCallback(() => {
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setError(
        'Voice input is not supported in this browser. Try Chrome or Edge, or type your message.',
      );
      return;
    }

    cleanupInstance(true);
    setError(null);

    try {
      const rec = new Ctor();
      rec.lang = language;
      rec.interimResults = true;
      rec.continuous = false;
      rec.maxAlternatives = 1;

      rec.onresult = (event) => {
        if (!mountedRef.current) return;
        let finalText = '';
        let interimText = '';
        for (let i = 0; i < event.results.length; i += 1) {
          const result = event.results[i];
          const text = result[0]?.transcript ?? '';
          if (result.isFinal) finalText += text;
          else interimText += text;
        }
        const combined = `${finalText}${interimText}`.trim();
        if (combined) {
          onTranscriptRef.current(combined, interimText.length === 0 && finalText.length > 0);
        }
      };

      rec.onerror = (event) => {
        if (!mountedRef.current) return;
        const message = mapSpeechError(event.error);
        if (message) setError(message);
        setListening(false);
        recognitionRef.current = null;
      };

      rec.onend = () => {
        if (!mountedRef.current) return;
        setListening(false);
        recognitionRef.current = null;
      };

      recognitionRef.current = rec;
      rec.start();
      setListening(true);
    } catch {
      recognitionRef.current = null;
      setListening(false);
      setError('Could not start voice input. You can continue typing your message.');
    }
  }, [cleanupInstance, language]);

  const toggle = useCallback(() => {
    if (listening) stop();
    else start();
  }, [listening, start, stop]);

  const clearError = useCallback(() => setError(null), []);

  return {
    supported,
    listening,
    language,
    error,
    setLanguage,
    clearError,
    start,
    stop,
    toggle,
  };
}
