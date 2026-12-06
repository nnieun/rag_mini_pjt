import type { ReactNode } from "react";

const BOLD = /(\*\*[^*\n]+?\*\*)/g;

/** 답변의 **굵게** 표시를 <strong>으로 바꾸고, 짝이 안 맞는 ** 기호는 지운다. */
export function renderInline(text: string): ReactNode[] {
  return text
    .split(BOLD)
    .filter(Boolean)
    .map((piece, index) =>
      /^\*\*[^*\n]+?\*\*$/.test(piece)
        ? <strong key={index}>{piece.slice(2, -2)}</strong>
        : piece.replace(/\*\*/g, ""),
    );
}

/** "### 제목" 같은 마크다운 제목 기호를 떼어 낸다. */
export function stripHeading(line: string): string {
  return line.replace(/^\s*#{1,6}\s+/, "").trim();
}
