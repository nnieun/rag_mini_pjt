import { useState } from "react";
import type { FormEvent } from "react";
import { askAnalytics } from "../api";
import type { AnalyticsAnswer } from "../api";
import { formatValue, niceTicks, toChartData } from "./chart";
import type { ChartData, ChartPoint } from "./chart";

const PRESETS = [
  "최근 7일 일별 요청 수",
  "최근 7일 도구별 실패율",
  "채널(api, mcp)별 도구 호출 수",
  "어제 사용한 총 토큰 수",
  "컴플라이언스 점검 상태별 건수",
  "평균 응답 시간이 가장 긴 엔드포인트 5개",
];

function BarChart({ chart }: { chart: ChartData }) {
  const max = Math.max(...chart.points.map((point) => point.value), 0);
  const ticks = niceTicks(max);
  const top = ticks[ticks.length - 1] || 1;
  return (
    <div className="viz-bars" role="img" aria-label={`${chart.labelColumn}별 ${chart.valueColumn} 막대 차트`}>
      {chart.points.map((point) => (
        <div className="viz-bar-row" key={point.label} title={`${point.label}: ${formatValue(point.value)}`} tabIndex={0}>
          <span className="viz-bar-label">{point.label}</span>
          <span className="viz-bar-track">
            <span className="viz-bar" style={{ width: `${Math.max(0, (point.value / top) * 100)}%` }} />
            <span className="viz-bar-value">{formatValue(point.value)}</span>
          </span>
        </div>
      ))}
      <div className="viz-axis-note">{chart.valueColumn} · 축 0 ~ {formatValue(top)}</div>
    </div>
  );
}

const WIDTH = 640;
const HEIGHT = 220;
const PAD = { top: 12, right: 16, bottom: 28, left: 48 };

function LineChart({ chart }: { chart: ChartData }) {
  const [hover, setHover] = useState<number | null>(null);
  const ticks = niceTicks(Math.max(...chart.points.map((point) => point.value), 0));
  const top = ticks[ticks.length - 1] || 1;
  const innerWidth = WIDTH - PAD.left - PAD.right;
  const innerHeight = HEIGHT - PAD.top - PAD.bottom;
  const x = (index: number) => PAD.left + (chart.points.length === 1 ? innerWidth / 2 : (index / (chart.points.length - 1)) * innerWidth);
  const y = (value: number) => PAD.top + innerHeight - (value / top) * innerHeight;
  const path = chart.points.map((point, index) => `${index ? "L" : "M"}${x(index).toFixed(1)},${y(point.value).toFixed(1)}`).join(" ");
  const step = Math.ceil(chart.points.length / 7);
  const active: ChartPoint | null = hover === null ? null : chart.points[hover];
  return (
    <div className="viz-line">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={`${chart.labelColumn}별 ${chart.valueColumn} 추이`} onMouseLeave={() => setHover(null)}>
        {ticks.map((tick) => (
          <g key={tick}>
            <line className="viz-grid" x1={PAD.left} x2={WIDTH - PAD.right} y1={y(tick)} y2={y(tick)} />
            <text className="viz-tick" x={PAD.left - 8} y={y(tick) + 4} textAnchor="end">{formatValue(tick)}</text>
          </g>
        ))}
        {chart.points.map((point, index) => index % step === 0 && (
          <text className="viz-tick" key={point.label} x={x(index)} y={HEIGHT - 8} textAnchor="middle">{point.label.slice(5)}</text>
        ))}
        {hover !== null && <line className="viz-crosshair" x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + innerHeight} />}
        <path className="viz-path" d={path} />
        {chart.points.map((point, index) => (
          <g key={point.label}>
            <circle className={`viz-dot ${hover === index ? "viz-dot-active" : ""}`} cx={x(index)} cy={y(point.value)} r={hover === index ? 5 : 4} />
            <rect className="viz-hit" x={x(index) - innerWidth / chart.points.length / 2} y={PAD.top} width={innerWidth / chart.points.length} height={innerHeight} onMouseEnter={() => setHover(index)} />
          </g>
        ))}
      </svg>
      <div className="viz-tooltip" aria-live="polite">{active ? <><b>{active.label}</b> {chart.valueColumn} {formatValue(active.value)}</> : <span>점에 마우스를 올리면 값이 보여요</span>}</div>
    </div>
  );
}

function ResultChart({ answer }: { answer: AnalyticsAnswer }) {
  const chart = toChartData(answer.columns, answer.rows, answer.chart_hint);
  if (chart.form === "number") {
    return <div className="viz-stat"><span>{chart.valueColumn}</span><strong>{formatValue(chart.points[0].value)}</strong></div>;
  }
  if (chart.form === "line") return <LineChart chart={chart} />;
  if (chart.form === "bar") return <BarChart chart={chart} />;
  return null;
}

export default function UsageDashboard() {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<AnalyticsAnswer | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [showSql, setShowSql] = useState(true);

  const ask = async (text: string) => {
    const trimmed = text.trim();
    if (trimmed.length < 2 || busy) return;
    setQuestion(trimmed);
    setBusy(true);
    setError("");
    try {
      setAnswer(await askAnalytics(trimmed));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void ask(question);
  };

  return (
    <div className="usage-dashboard">
      <h1>사용량 분석</h1>
      <p className="usage-lead">질문을 읽기 전용 SQL로 바꿔 요청·도구 호출·토큰·점검 기록을 조회해요. 허용된 네 테이블만 읽을 수 있어요.</p>
      <form className="usage-form" onSubmit={submit}>
        <input aria-label="사용량 질문" placeholder="예: 최근 7일 도구별 실패율" value={question} maxLength={500} onChange={(event) => setQuestion(event.target.value)} disabled={busy} />
        <button type="submit" disabled={busy || question.trim().length < 2}>{busy ? "조회 중…" : "조회"}</button>
      </form>
      <div className="usage-presets">
        {PRESETS.map((preset) => <button key={preset} type="button" onClick={() => void ask(preset)} disabled={busy}>{preset}</button>)}
      </div>
      {error && <div className="usage-error" role="alert">{error}</div>}
      {answer && (
        <section className="usage-result" aria-label="조회 결과">
          <p className="usage-summary">{answer.summary}</p>
          {answer.ok && <ResultChart answer={answer} />}
          <div className="usage-sql">
            <button type="button" onClick={() => setShowSql(!showSql)}>{showSql ? "SQL 접기" : "SQL 보기"}</button>
            {answer.attempts > 1 && <span>{answer.attempts}번째 시도에서 {answer.ok ? "성공" : "실패"}</span>}
            {showSql && answer.sql && <pre><code>{answer.sql}</code></pre>}
            {answer.explanation && showSql && <p>{answer.explanation}</p>}
            {!answer.ok && answer.errors.length > 0 && <ul>{answer.errors.map((item, index) => <li key={index}>{item}</li>)}</ul>}
          </div>
          {answer.ok && (
            <div className="usage-table-wrap">
              <table className="usage-table">
                <thead><tr>{answer.columns.map((column, index) => <th key={column} scope="col" className={answer.rows.some((row) => typeof row[index] === "number") ? "numeric" : ""}>{column}</th>)}</tr></thead>
                <tbody>{answer.rows.map((row, rowIndex) => <tr key={rowIndex}>{row.map((value, index) => <td key={index} className={typeof value === "number" ? "numeric" : ""}>{formatValue(value)}</td>)}</tr>)}</tbody>
              </table>
              <span className="usage-row-count">{answer.rows.length}행</span>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
