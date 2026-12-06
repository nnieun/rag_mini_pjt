import type { ArticleNode, ReferenceEdge } from "../api";

export const NODE_WIDTH = 132;
export const NODE_HEIGHT = 40;
const COLUMN_GAP = 64;
const ROW_GAP = 16;
const PAD = 24;
const HEADER = 36;

export type PlacedNode = ArticleNode & { x: number; y: number; column: number };
export type Column = { label: string; x: number };
export type Layout = { nodes: PlacedNode[]; columns: Column[]; width: number; height: number };

/** "제4장 인공지능윤리 및 신뢰성 확보" -> "제4장" */
export function chapterShort(chapter: string) {
  return chapter.match(/^제\d+장/)?.[0] ?? (chapter || "기타");
}

/** 장(chapter)별로 열을 나누고, 열 안에서는 조문 순서대로 쌓는다. */
export function layoutGraph(nodes: ArticleNode[]): Layout {
  const order: string[] = [];
  const byChapter = new Map<string, ArticleNode[]>();
  for (const node of nodes) {
    const key = node.chapter || "기타";
    if (!byChapter.has(key)) {
      byChapter.set(key, []);
      order.push(key);
    }
    byChapter.get(key)!.push(node);
  }
  // 장 정보가 없는 조문(인용만 되는 조문)은 맨 오른쪽 열
  order.sort((a, b) => (a === "기타" ? 1 : b === "기타" ? -1 : 0));
  const placed: PlacedNode[] = [];
  const columns: Column[] = [];
  let tallest = 0;
  order.forEach((key, column) => {
    const x = PAD + column * (NODE_WIDTH + COLUMN_GAP);
    columns.push({ label: key === "기타" ? "기타" : chapterShort(key), x });
    const members = byChapter.get(key)!;
    tallest = Math.max(tallest, members.length);
    members.forEach((node, row) => placed.push({ ...node, x, y: PAD + HEADER + row * (NODE_HEIGHT + ROW_GAP), column }));
  });
  return {
    nodes: placed,
    columns,
    width: PAD * 2 + order.length * NODE_WIDTH + Math.max(0, order.length - 1) * COLUMN_GAP,
    height: PAD * 2 + HEADER + tallest * (NODE_HEIGHT + ROW_GAP) - ROW_GAP,
  };
}

/** 인용하는 조문 -> 인용되는 조문 곡선. 같은 열이면 오른쪽으로 휘는 호. */
export function edgePath(source: PlacedNode, target: PlacedNode) {
  const sy = source.y + NODE_HEIGHT / 2;
  const ty = target.y + NODE_HEIGHT / 2;
  if (source.column === target.column) {
    const x = source.x + NODE_WIDTH;
    const bulge = 26 + Math.min(60, Math.abs(ty - sy) * 0.25);
    return `M${x},${sy} C${x + bulge},${sy} ${x + bulge},${ty} ${x + 4},${ty}`;
  }
  const leftToRight = source.x < target.x;
  const sx = leftToRight ? source.x + NODE_WIDTH : source.x;
  const tx = leftToRight ? target.x - 4 : target.x + NODE_WIDTH + 4;
  const mid = (sx + tx) / 2;
  return `M${sx},${sy} C${mid},${sy} ${mid},${ty} ${tx},${ty}`;
}

export function neighbours(edges: ReferenceEdge[], id: string) {
  return {
    cites: edges.filter((edge) => edge.source === id).map((edge) => edge.target),
    citedBy: edges.filter((edge) => edge.target === id).map((edge) => edge.source),
  };
}
