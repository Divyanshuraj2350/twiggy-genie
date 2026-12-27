import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

interface SafeMarkdownProps {
  content: string;
}

function sanitizeUrl(url: string): string {
  const trimmed = url.trim();
  if (!trimmed) return '';
  if (trimmed.startsWith('/') || trimmed.startsWith('#')) return trimmed;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:' || parsed.protocol === 'mailto:') {
      return parsed.toString();
    }
  } catch {
    return '';
  }
  return '';
}

/**
 * Safe Markdown renderer: supports paragraphs, bold, lists, headings, and GFM tables.
 * Raw HTML is disabled by react-markdown defaults, and unsafe URL protocols are stripped.
 */
export const SafeMarkdown: React.FC<SafeMarkdownProps> = ({ content }) => (
  <div className="space-y-2 text-sm leading-relaxed text-neutral-800">
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      skipHtml
      urlTransform={sanitizeUrl}
      components={{
        h1: ({ children }) => <h2 className="text-base font-bold text-neutral-900">{children}</h2>,
        h2: ({ children }) => <h3 className="text-sm font-bold text-neutral-900">{children}</h3>,
        h3: ({ children }) => <h4 className="text-sm font-semibold text-neutral-900">{children}</h4>,
        p: ({ children }) => <p className="leading-relaxed">{children}</p>,
        ul: ({ children }) => <ul className="list-disc space-y-1 pl-5">{children}</ul>,
        ol: ({ children }) => <ol className="list-decimal space-y-1 pl-5">{children}</ol>,
        li: ({ children }) => <li className="pl-0.5">{children}</li>,
        strong: ({ children }) => <strong className="font-semibold text-neutral-900">{children}</strong>,
        code: ({ children }) => (
          <code className="rounded bg-neutral-100 px-1 py-0.5 font-mono text-xs text-neutral-800">
            {children}
          </code>
        ),
        a: ({ href, children }) =>
          href ? (
            <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="font-medium text-[#EA580C] underline hover:text-[#C2410C]"
            >
              {children}
            </a>
          ) : (
            <span>{children}</span>
          ),
        table: ({ children }) => (
          <div className="overflow-x-auto rounded-lg border border-neutral-200">
            <table className="w-full border-collapse text-left text-xs">{children}</table>
          </div>
        ),
        thead: ({ children }) => <thead className="bg-neutral-50 font-semibold text-neutral-700">{children}</thead>,
        th: ({ children }) => <th className="border-b border-neutral-200 px-2.5 py-1.5">{children}</th>,
        td: ({ children }) => <td className="border-b border-neutral-100 px-2.5 py-1.5">{children}</td>,
      }}
    >
      {content}
    </ReactMarkdown>
  </div>
);
