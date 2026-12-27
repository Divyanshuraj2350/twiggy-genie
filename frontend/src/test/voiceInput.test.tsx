import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  useSpeechRecognition,
  type SpeechRecognitionLike,
} from '../lib/useSpeechRecognition';

class MockSpeechRecognition implements SpeechRecognitionLike {
  static instances: MockSpeechRecognition[] = [];

  lang = '';
  interimResults = false;
  continuous = false;
  maxAlternatives = 1;
  onresult: SpeechRecognitionLike['onresult'] = null;
  onerror: SpeechRecognitionLike['onerror'] = null;
  onend: SpeechRecognitionLike['onend'] = null;

  start = vi.fn();
  stop = vi.fn();
  abort = vi.fn();

  constructor() {
    MockSpeechRecognition.instances.push(this);
  }

  emitResult(transcript: string, isFinal: boolean) {
    this.onresult?.({
      results: {
        length: 1,
        0: {
          isFinal,
          length: 1,
          0: { transcript },
        },
      },
    });
  }

  emitError(code: string) {
    this.onerror?.({ error: code });
  }
}

describe('useSpeechRecognition', () => {
  afterEach(() => {
    MockSpeechRecognition.instances = [];
    delete window.SpeechRecognition;
    delete window.webkitSpeechRecognition;
  });

  it('reports unsupported cleanly when browser lacks SpeechRecognition API', () => {
    const onTranscript = vi.fn();
    const { result } = renderHook(() => useSpeechRecognition({ onTranscript }));

    expect(result.current.supported).toBe(false);
    expect(result.current.listening).toBe(false);

    act(() => {
      result.current.start();
    });

    expect(result.current.error).toMatch(/not supported/i);
    expect(onTranscript).not.toHaveBeenCalled();
  });

  it('supports en-IN and hi-IN, emits transcripts without auto-submit, and stops cleanly', () => {
    window.webkitSpeechRecognition = MockSpeechRecognition;
    const onTranscript = vi.fn();
    const { result } = renderHook(() => useSpeechRecognition({ onTranscript }));

    expect(result.current.supported).toBe(true);
    expect(result.current.language).toBe('en-IN');

    act(() => {
      result.current.start();
    });

    const first = MockSpeechRecognition.instances[0];
    expect(first.lang).toBe('en-IN');
    expect(first.start).toHaveBeenCalledTimes(1);
    expect(result.current.listening).toBe(true);

    act(() => {
      first.emitResult('Paneer tikka under 300', true);
    });
    expect(onTranscript).toHaveBeenCalledWith('Paneer tikka under 300', true);

    act(() => {
      result.current.stop();
    });
    expect(first.stop).toHaveBeenCalledTimes(1);
    expect(result.current.listening).toBe(false);

    act(() => {
      result.current.setLanguage('hi-IN');
    });
    act(() => {
      result.current.start();
    });

    const second = MockSpeechRecognition.instances[1];
    expect(second.lang).toBe('hi-IN');
    expect(second.start).toHaveBeenCalledTimes(1);
  });

  it('handles microphone permission denial and generic errors gracefully', () => {
    window.SpeechRecognition = MockSpeechRecognition;
    const onTranscript = vi.fn();
    const { result } = renderHook(() => useSpeechRecognition({ onTranscript }));

    act(() => {
      result.current.start();
    });
    act(() => {
      MockSpeechRecognition.instances[0].emitError('not-allowed');
    });
    expect(result.current.listening).toBe(false);
    expect(result.current.error).toMatch(/permission was denied/i);

    act(() => {
      result.current.start();
    });
    act(() => {
      MockSpeechRecognition.instances[1].emitError('network');
    });
    expect(result.current.error).toMatch(/network connection/i);
  });

  it('aborts active recognition on component unmount', () => {
    window.SpeechRecognition = MockSpeechRecognition;
    const { result, unmount } = renderHook(() => useSpeechRecognition({ onTranscript: vi.fn() }));

    act(() => {
      result.current.start();
    });
    const instance = MockSpeechRecognition.instances[0];
    unmount();

    expect(instance.abort).toHaveBeenCalledTimes(1);
    expect(instance.onresult).toBeNull();
    expect(instance.onerror).toBeNull();
    expect(instance.onend).toBeNull();
  });
});
