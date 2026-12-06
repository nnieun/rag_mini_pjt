import { describe, expect, it } from "vitest";
import { formatValue, niceTicks, toChartData } from "./chart";

describe("toChartData", () => {
  it("shows a single value as a number tile", () => {
    const chart = toChartData(["requests"], [[469]], "table");
    expect(chart.form).toBe("number");
    expect(chart.points).toEqual([{ label: "requests", value: 469 }]);
  });

  it("draws dated rows as a sorted line", () => {
    const chart = toChartData(["day", "calls"], [["2026-12-02", 5], ["2026-12-01", 3]], "bar");
    expect(chart.form).toBe("line");
    expect(chart.points.map((point) => point.label)).toEqual(["2026-12-01", "2026-12-02"]);
  });

  it("draws categories as bars and pie hints as bars too", () => {
    const rows = [["SearchLaw", 12.5], ["GetArticle", 4]];
    expect(toChartData(["tool", "fail_pct"], rows, "bar").form).toBe("bar");
    expect(toChartData(["tool", "fail_pct"], rows, "pie").form).toBe("bar");
  });

  it("picks the first fully numeric column as the value", () => {
    const chart = toChartData(["tool", "channel", "calls"], [["SearchLaw", "mcp", 9]], "bar");
    expect(chart.valueColumn).toBe("calls");
    expect(chart.labelColumn).toBe("tool");
  });

  it("falls back to a table when nothing is numeric or rows are empty", () => {
    expect(toChartData(["tool"], [["SearchLaw"]], "bar").form).toBe("table");
    expect(toChartData(["n"], [], "number").form).toBe("table");
  });
});

describe("helpers", () => {
  it("formats values for Korean readers", () => {
    expect(formatValue(1234)).toBe("1,234");
    expect(formatValue(null)).toBe("–");
    expect(formatValue(true)).toBe("예");
  });

  it("makes round axis ticks from zero", () => {
    expect(niceTicks(183)).toEqual([0, 50, 100, 150, 200]);
    expect(niceTicks(0)).toEqual([0, 1]);
  });
});
