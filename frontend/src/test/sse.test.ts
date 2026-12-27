import { describe, expect, it, vi } from 'vitest';
import { createSseParser, streamSseRequest } from '../lib/sse';

describe('createSseParser', () => {
  it('parses events split across partial chunks and CRLF endings', () => {
    const events: { event: string; data: string }[] = [];
    const parser = createSseParser((e) => events.push(e));

    parser.push('event: assistant_del');
    parser.push('ta\r\ndata: {"text":"hel');
    parser.push('lo"}\r\n\r\nevent: tool_call_completed\n');
    parser.push('data: {"tool_name":"search_restaurants"}\n\n');
    parser.flush();

    expect(events).toEqual([
      { event: 'assistant_delta', data: '{"text":"hello"}' },
      { event: 'tool_call_completed', data: '{"tool_name":"search_restaurants"}' },
    ]);
  });

  it('joins multiline data fields and ignores comment heartbeats', () => {
    const events: { event: string; data: string }[] = [];
    const parser = createSseParser((e) => events.push(e));

    parser.push(': heartbeat\n\nevent: note\ndata: line1\ndata: line2\n\n');
    parser.flush();

    expect(events).toEqual([{ event: 'note', data: 'line1\nline2' }]);
  });
});

describe('streamSseRequest', () => {
  it('forwards Bearer Authorization header and triggers onUnauthorized on 401', async () => {
    const onUnauthorized = vi.fn();
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ error: { message: 'Unauthorized' } }), { status: 401 }),
    );

    await expect(
      streamSseRequest('/api/genie/conversations/1/stream', {
        token: 'my.jwt.token',
        body: { message: 'hi' },
        onEvent: vi.fn(),
        onUnauthorized,
      }),
    ).rejects.toThrow(/expired/i);

    const [, init] = fetchSpy.mock.calls[0];
    expect((init?.headers as Record<string, string>).Authorization).toBe('Bearer my.jwt.token');
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    fetchSpy.mockRestore();
  });
});
