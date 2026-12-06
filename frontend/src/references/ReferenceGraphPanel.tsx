import { useEffect, useMemo, useState } from "react";
import { getReferenceGraph } from "../api";
import type { ReferenceGraphData } from "../api";
import { chapterShort, edgePath, layoutGraph, neighbours, NODE_HEIGHT, NODE_WIDTH } from "./layout";

export default function ReferenceGraphPanel() {
  const [data, setData] = useState<ReferenceGraphData | null>(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState("제36조");

  useEffect(() => {
    getReferenceGraph().then(setData).catch((reason: Error) => setError(reason.message));
  }, []);

  const layout = useMemo(() => (data ? layoutGraph(data.nodes) : null), [data]);
  const byId = useMemo(() => new Map(layout?.nodes.map((node) => [node.id, node]) ?? []), [layout]);

  if (error) return <div className="usage-error" role="alert">{error}</div>;
  if (!data || !layout) return <p className="usage-lead">조문 관계를 불러오는 중…</p>;

  const current = byId.get(selected) ?? layout.nodes[0];
  const { cites, citedBy } = current ? neighbours(data.edges, current.id) : { cites: [], citedBy: [] };
  const related = new Set([...cites, ...citedBy, current?.id]);
  const edgeKind = (source: string, target: string) => (source === current?.id ? "out" : target === current?.id ? "in" : "");

  return (
    <div className="reference-graph">
      <h1>조문 관계</h1>
      <p className="usage-lead">{data.law_name} 안에서 조문끼리 인용하는 관계예요. 같은 법 안의 참조만 그렸고, 조문을 누르면 연결된 조문과 본문이 보여요. 다른 조문과 연결이 없는 조문은 뺐어요.</p>
      <div className="graph-legend" aria-hidden="true">
        <span><i className="legend-out" />선택한 조문이 인용</span>
        <span><i className="legend-in" />선택한 조문을 인용</span>
        <span className="legend-count">조문 {data.nodes.length}개 · 참조 {data.edges.length}개</span>
      </div>
      <div className="graph-layout">
        <div className="graph-canvas">
          <svg viewBox={`0 0 ${layout.width} ${layout.height}`} width={layout.width} height={layout.height} role="img" aria-label="조문 참조 관계 그래프">
            <defs>
              {["base", "out", "in"].map((kind) => (
                <marker key={kind} id={`arrow-${kind}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                  <path d="M0,0 L8,4 L0,8 Z" className={`arrow-${kind}`} />
                </marker>
              ))}
            </defs>
            {layout.columns.map((column) => <text key={column.label} className="graph-column" x={column.x + NODE_WIDTH / 2} y={36} textAnchor="middle">{column.label}</text>)}
            {data.edges.map((edge) => {
              const source = byId.get(edge.source);
              const target = byId.get(edge.target);
              if (!source || !target) return null;
              const kind = edgeKind(edge.source, edge.target);
              return (
                <path key={`${edge.source}-${edge.target}`} d={edgePath(source, target)} className={`graph-edge ${kind ? `edge-${kind}` : current ? "edge-dim" : ""}`} markerEnd={`url(#arrow-${kind || "base"})`}>
                  <title>{`${edge.source} → ${edge.target}${edge.paragraphs.length ? ` ${edge.paragraphs.join(", ")}` : ""}`}</title>
                </path>
              );
            })}
            {layout.nodes.map((node) => {
              const state = node.id === current?.id ? "node-selected" : related.has(node.id) ? "node-related" : "node-dim";
              return (
                <g key={node.id} className={`graph-node ${state} ${node.known ? "" : "node-unknown"}`} transform={`translate(${node.x},${node.y})`} tabIndex={0} role="button" aria-label={`${node.id} ${node.title}, 인용 ${node.cites}개, 피인용 ${node.cited_by}개`} onClick={() => setSelected(node.id)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setSelected(node.id); } }}>
                  <rect width={NODE_WIDTH} height={NODE_HEIGHT} rx={8} />
                  <text x={10} y={17} className="node-id">{node.id}</text>
                  <text x={10} y={32} className="node-title">{node.title.length > 10 ? `${node.title.slice(0, 10)}…` : node.title || "(본문 없음)"}</text>
                  <title>{`${node.id} ${node.title}`}</title>
                </g>
              );
            })}
          </svg>
        </div>
        {current && (
          <aside className="graph-detail" aria-live="polite">
            <span className="graph-detail-chapter">{current.chapter ? chapterShort(current.chapter) : "장 정보 없음"}</span>
            <h2>{current.id}{current.title ? `(${current.title})` : ""}</h2>
            <div className="graph-links">
              <div><b><i className="legend-out" />인용하는 조문</b>{cites.length ? cites.map((id) => <button key={id} onClick={() => setSelected(id)}>{id}</button>) : <span>없음</span>}</div>
              <div><b><i className="legend-in" />인용되는 조문</b>{citedBy.length ? citedBy.map((id) => <button key={id} onClick={() => setSelected(id)}>{id}</button>) : <span>없음</span>}</div>
            </div>
            <blockquote>{current.text || "이 조문의 본문은 인덱스에 없어요. 다른 조문이 인용만 하고 있어요."}</blockquote>
          </aside>
        )}
      </div>
    </div>
  );
}
