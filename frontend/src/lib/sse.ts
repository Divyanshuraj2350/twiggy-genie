export interface ParsedSseEvent {
  event: string;
  data: string;
}

/**
 * Incremental SSE parser that safely handles partial TCP/fetch chunks,
 * CRLF line endings, comments, and multiline `data:` fields.
 */
export function createSseParser(onEvent: (event: ParsedSseEvent) => void) {
  let buffer = '';
  let currentEvent = 'message';
  let dataLines: string[] = [];

  const dispatch = () => {
    if (dataLines.length === 0) {
      currentEvent = 'message';
      return;
    }
    onEvent({ event: currentEvent, data: dataLines.join('\n') });
    currentEvent = 'message';
    dataLines = [];
  };

  return {
    push(chunk: string) {
      buffer += chunk;
      const lines = buffer.split(/\r?\n/);
      // Keep the trailing incomplete line in the buffer until next chunk or flush.
      buffer = lines.pop() ?? '';

      for (const line of lines) {
        if (line === '') {
          dispatch();
          continue;
        }
        if (line.startsWith(':')) {
          continue;
        }
        const colonIdx = line.indexOf(':');
        const field = colonIdx === -1 ? line : line.slice(0, colonIdx);
        let value = colonIdx === -1 ? '' : line.slice(colonIdx + 1);
        if (value.startsWith(' ')) {
          value = value.slice(1);
        }
        if (field === 'event') {
          currentEvent = value || 'message';
        } else if (field === 'data') {
          dataLines.push(value);
        }
      }
    },
    flush() {
      if (buffer.length > 0) {
        const leftover = buffer;
        buffer = '';
        this.push(`${leftover}\n`);
      }
      dispatch();
    },
  };
}

export async function streamSseRequest(
  url: string,
  options: {
    method?: 'GET' | 'POST';
    token: string;
    body?: unknown;
    signal?: AbortSignal;
    onEvent: (event: string, data: unknown) => void;
    onUnauthorized?: () => void;
  },
): Promise<void> {
  const headers: Record<string, string> = {
    Accept: 'text/event-stream',
    Authorization: `Bearer ${options.token}`,
  };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }

  const response = await fetch(url, {
    method: options.method ?? 'POST',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  });

  if (response.status === 401) {
    options.onUnauthorized?.();
    throw new Error('Your session has expired. Please sign in again.');
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const json = (await response.json()) as { error?: { message?: string }; detail?: string };
      message = json.error?.message || json.detail || message;
    } catch {
      // Ignore non-JSON error body
    }
    throw new Error(message);
  }

  if (!response.body) {
    throw new Error('Streaming response body is unavailable.');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = createSseParser((parsed) => {
    try {
      options.onEvent(parsed.event, JSON.parse(parsed.data));
    } catch {
      options.onEvent(parsed.event, parsed.data);
    }
  });

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      if (value) {
        parser.push(decoder.decode(value, { stream: true }));
      }
    }
    parser.push(decoder.decode());
    parser.flush();
  } finally {
    reader.releaseLock();
  }
}
