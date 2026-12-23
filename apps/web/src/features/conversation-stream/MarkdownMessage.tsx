"use client";

import { isValidElement, type ReactNode } from "react";
import Markdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";
import "highlight.js/styles/github-dark.css";
import { MessageCopyButton } from "./MessageCopyButton";

function extractCodeText(children: ReactNode): { lang: string; code: string } {
  if (isValidElement<{ className?: string; children?: ReactNode }>(children)) {
    const cls = children.props.className ?? "";
    const lang = cls.replace(/^language-/, "") || "text";
    const raw = String(children.props.children ?? "").replace(/\n$/, "");
    return { lang, code: raw };
  }
  return { lang: "text", code: String(children ?? "") };
}

export function MarkdownMessage({ content }: { content: string }) {
  return (
    <div className="space-y-2 text-[13px] leading-relaxed text-zinc-200 break-words">
      <Markdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeHighlight]}
        components={{
          h1: ({ children }) => <h1 className="text-base font-bold text-white mt-3 mb-1">{children}</h1>,
          h2: ({ children }) => <h2 className="text-sm font-bold text-white mt-2.5 mb-1">{children}</h2>,
          h3: ({ children }) => <h3 className="text-xs font-semibold text-zinc-100 mt-2 mb-1">{children}</h3>,
          p: ({ children }) => <p className="leading-relaxed">{children}</p>,
          ul: ({ children }) => <ul className="list-disc pl-5 space-y-1">{children}</ul>,
          ol: ({ children }) => <ol className="list-decimal pl-5 space-y-1">{children}</ol>,
          li: ({ children }) => <li className="text-zinc-200">{children}</li>,
          a: ({ href, children }) => (
            <a
              href={href}
              target="_blank"
              rel="noreferrer"
              className="text-sky-400 underline underline-offset-2 hover:text-sky-300"
            >
              {children}
            </a>
          ),
          blockquote: ({ children }) => (
            <blockquote className="border-l-2 border-zinc-700 pl-3 text-zinc-400 italic">{children}</blockquote>
          ),
          table: ({ children }) => (
            <div className="overflow-x-auto my-2 border border-zinc-800 rounded-md">
              <table className="w-full text-xs text-left">{children}</table>
            </div>
          ),
          thead: ({ children }) => <thead className="bg-zinc-900/90 text-zinc-300">{children}</thead>,
          th: ({ children }) => <th className="px-2.5 py-1.5 border-b border-zinc-800 font-semibold">{children}</th>,
          td: ({ children }) => <td className="px-2.5 py-1.5 border-b border-zinc-900 text-zinc-300">{children}</td>,
          code: ({ className, children }) => {
            const isBlock = Boolean(className?.includes("language-"));
            if (!isBlock) {
              return (
                <code className="px-1.5 py-0.5 rounded bg-zinc-900 border border-zinc-800 font-mono text-[11px] text-zinc-100">
                  {children}
                </code>
              );
            }
            return <code className={className}>{children}</code>;
          },
          pre: ({ children }) => {
            const { lang, code } = extractCodeText(children);
            return (
              <div className="my-2 rounded-lg border border-zinc-800 bg-[#050507] overflow-hidden">
                <div className="px-3 py-1 bg-zinc-900/80 border-b border-zinc-800 flex items-center justify-between">
                  <span className="text-[10px] font-mono uppercase text-zinc-400">{lang}</span>
                  <MessageCopyButton text={code} label="Code" />
                </div>
                <pre className="p-3 overflow-x-auto text-[11px] font-mono text-zinc-100 leading-normal">
                  {children}
                </pre>
              </div>
            );
          },
        }}
      >
        {content}
      </Markdown>
    </div>
  );
}
