import { describe, expect, it } from "vitest";
import type { ArticleNode } from "../api";
import { chapterShort, edgePath, layoutGraph, neighbours } from "./layout";

const node = (id: string, chapter: string): ArticleNode => ({ id, title: "", chapter, cites: 0, cited_by: 0, text: "", known: chapter !== "" });

describe("layoutGraph", () => {
  const nodes = [node("제31조", "제4장 신뢰"), node("제36조", "제4장 신뢰"), node("제38조의2", ""), node("제43조", "제6장 벌칙")];
  const layout = layoutGraph(nodes);

  it("puts each chapter in its own column, unknown chapter last", () => {
    expect(layout.columns.map((column) => column.label)).toEqual(["제4장", "제6장", "기타"]);
    const byId = Object.fromEntries(layout.nodes.map((placed) => [placed.id, placed]));
    expect(byId["제31조"].x).toBe(byId["제36조"].x);
    expect(byId["제36조"].y).toBeGreaterThan(byId["제31조"].y);
    expect(byId["제38조의2"].column).toBe(2);
  });

  it("sizes the canvas to fit every node", () => {
    for (const placed of layout.nodes) {
      expect(placed.x + 132).toBeLessThanOrEqual(layout.width);
      expect(placed.y + 40).toBeLessThanOrEqual(layout.height);
    }
  });

  it("draws same-column edges as arcs on the right side", () => {
    const [a, b] = layout.nodes;
    expect(edgePath(b, a)).toMatch(/^M\d+/);
    expect(edgePath(b, a)).toContain(`M${a.x + 132},`);
  });
});

describe("helpers", () => {
  it("shortens chapter names", () => {
    expect(chapterShort("제4장 인공지능윤리 및 신뢰성 확보")).toBe("제4장");
    expect(chapterShort("")).toBe("기타");
  });

  it("finds both directions", () => {
    const edges = [{ source: "제43조", target: "제36조", paragraphs: [] }, { source: "제36조", target: "제34조", paragraphs: [] }];
    expect(neighbours(edges, "제36조")).toEqual({ cites: ["제34조"], citedBy: ["제43조"] });
  });
});
