export type ChartHint = "table" | "number" | "bar" | "line" | "pie";
export type ChartForm = "table" | "number" | "bar" | "line";

export type ChartPoint = { label: string; value: number };

export type ChartData = {
  form: ChartForm;
  labelColumn: string;
  valueColumn: string;
  points: ChartPoint[];
};

const MAX_BARS = 15;

function isNumeric(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isDateLike(value: unknown) {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}/.test(value);
}

/** 결과 표와 모델의 chart_hint로 그릴 형태와 점을 정한다. 그릴 수 없으면 table. */
export function toChartData(columns: string[], rows: unknown[][], hint: ChartHint): ChartData {
  const empty: ChartData = { form: "table", labelColumn: "", valueColumn: "", points: [] };
  if (!rows.length || !columns.length) return empty;

  const valueIndex = columns.findIndex((_, index) => rows.every((row) => row[index] === null || isNumeric(row[index])) && rows.some((row) => isNumeric(row[index])));
  if (valueIndex < 0) return empty;

  if (rows.length === 1 && (hint === "number" || columns.length === 1)) {
    return { form: "number", labelColumn: "", valueColumn: columns[valueIndex], points: [{ label: columns[valueIndex], value: Number(rows[0][valueIndex]) }] };
  }

  const labelIndex = columns.findIndex((_, index) => index !== valueIndex);
  if (labelIndex < 0) return empty;
  const points = rows
    .filter((row) => isNumeric(row[valueIndex]))
    .map((row) => ({ label: String(row[labelIndex] ?? "(없음)"), value: Number(row[valueIndex]) }));

  const timeSeries = rows.every((row) => isDateLike(row[labelIndex]));
  if ((hint === "line" || timeSeries) && points.length >= 2 && timeSeries) {
    const sorted = [...points].sort((a, b) => a.label.localeCompare(b.label));
    return { form: "line", labelColumn: columns[labelIndex], valueColumn: columns[valueIndex], points: sorted.map((point) => ({ ...point, label: point.label.slice(0, 10) })) };
  }
  // 비율(pie) 힌트도 막대로 그린다. 항목 비교는 막대가 더 정확히 읽힌다.
  if (hint === "table" && points.length > MAX_BARS) return empty;
  return { form: "bar", labelColumn: columns[labelIndex], valueColumn: columns[valueIndex], points: points.slice(0, MAX_BARS) };
}

export function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "–";
  if (isNumeric(value)) return Number.isInteger(value) ? value.toLocaleString("ko-KR") : value.toLocaleString("ko-KR", { maximumFractionDigits: 2 });
  if (typeof value === "boolean") return value ? "예" : "아니요";
  return String(value);
}

/** 0부터 시작하는 축의 깔끔한 최댓값과 눈금. */
export function niceTicks(max: number, count = 4): number[] {
  if (!(max > 0)) return [0, 1];
  const rough = max / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((factor) => factor * power).find((candidate) => candidate >= rough) ?? rough;
  const ticks: number[] = [];
  for (let value = 0; value < max + step * 0.999; value += step) ticks.push(Number(value.toFixed(10)));
  return ticks;
}
