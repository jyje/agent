"use client";

import { cloneElement, isValidElement, memo, type ComponentProps, type ElementType } from "react";
import { youtubeEmbed, videoPermissions } from "@workbench/api-client/embeds";
import { Streamdown, useIsCodeFenceIncomplete, type ExtraProps } from "streamdown";
import {
  CodeBlock, CodeBlockActions, CodeBlockContent, CodeBlockCopyButton, CodeBlockHeader, CodeBlockLine, CodeBlockTitle,
} from "@/components/ui/code-block";
import { useHighlightedCode } from "@/hooks/use-highlighted-code";

function MarkdownCodeBlock({ code, language }: { code: string; language: string }) {
  const incomplete = useIsCodeFenceIncomplete();
  const lines = useHighlightedCode(code, language);
  return (
    <CodeBlock>
      <CodeBlockHeader>
        <CodeBlockTitle>{language || "text"}</CodeBlockTitle>
        <CodeBlockActions><CodeBlockCopyButton value={code} disabled={incomplete} /></CodeBlockActions>
      </CodeBlockHeader>
      <CodeBlockContent>
        {lines.map((line, index) => <CodeBlockLine key={index}>{line}</CodeBlockLine>)}
      </CodeBlockContent>
    </CodeBlock>
  );
}

function MarkdownCode({ node: _node, className, children, ...props }: ComponentProps<"code"> & ExtraProps) {
  // Streamdown marks fenced code with data-block. Everything else is inline.
  if (!("data-block" in props)) return <code {...props}>{children}</code>;
  return <MarkdownCodeBlock code={typeof children === "string" ? children : ""}
    language={/language-(\S+)/.exec(className ?? "")?.[1] ?? ""} />;
}

// The default pre wraps the block in a div, which hides it from typeset's spacing.
function MarkdownPre({ children }: ComponentProps<"pre"> & ExtraProps) {
  return isValidElement<Record<string, unknown>>(children) ? cloneElement(children, { "data-block": "true" }) : children;
}

function MarkdownTable({ node: _node, className: _className, ...props }: ComponentProps<"table"> & ExtraProps) {
  return <div className="typeset-scroll"><table {...props} /></div>;
}

// Streamdown's own elements carry utility classes that override typeset, so these render bare.
function plain(Tag: ElementType) {
  return function PlainElement({ node: _node, ...props }: ExtraProps & Record<string, unknown>) {
    return <Tag {...props} />;
  };
}

function MarkdownLink({ node: _node, href, ...props }: ComponentProps<"a"> & ExtraProps) {
  // Streamdown gives a link this address until the rest of it has arrived.
  return <a {...props} href={href === "streamdown:incomplete-link" ? undefined : href} target="_blank" rel="noopener noreferrer" />;
}

// ![title](YouTube address) and a pasted YouTube iframe both become the player.
function MarkdownImage({ node: _node, src, alt, ...props }: ComponentProps<"img"> & ExtraProps) {
  const video = youtubeEmbed(src);
  return video ? <iframe {...videoPermissions} src={video} title={alt || "YouTube video"} /> : <img {...props} src={src} alt={alt ?? ""} />;
}

function MarkdownFrame({ src, title }: ComponentProps<"iframe"> & ExtraProps) {
  const video = youtubeEmbed(src);
  return video ? <iframe {...videoPermissions} src={video} title={title || "YouTube video"} /> : null;
}

const plainTags = [
  "h1", "h2", "h3", "h4", "h5", "h6", "strong", "sub", "sup", "blockquote", "hr", "ul", "ol", "li",
  "thead", "tbody", "tr", "th", "td",
] as const;
const components = {
  ...Object.fromEntries(plainTags.map((tag) => [tag, plain(tag)])),
  a: MarkdownLink, img: MarkdownImage, iframe: MarkdownFrame, code: MarkdownCode, pre: MarkdownPre, table: MarkdownTable,
};
// The sanitizer lets frames through to MarkdownFrame, which draws only YouTube.
const allowedTags = { iframe: ["src", "title"] };
const linkSafety = { enabled: false };

// The shadcn/ui Message pattern: Streamdown renders the Markdown and Code Block renders fenced code.
export const MessageResponse = memo(function MessageResponse({ text, streaming = false }: {
  text: string;
  streaming?: boolean;
}) {
  return (
    <Streamdown className="typeset typeset-chat" mode={streaming ? "streaming" : "static"} isAnimating={streaming}
      controls={false} linkSafety={linkSafety} components={components} allowedTags={allowedTags}>
      {text}
    </Streamdown>
  );
});
