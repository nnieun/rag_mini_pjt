import { describe, expect, it } from "vitest";
import { isValidElement } from "react";
import { renderInline, stripHeading } from "./markdown";

describe("renderInline", () => {
  it("**굵게**를 strong으로 바꾼다", () => {
    const parts = renderInline("제31조는 **투명성 확보 의무**로서");
    expect(parts[0]).toBe("제31조는 ");
    expect(isValidElement(parts[1])).toBe(true);
    expect((parts[1] as { props: { children: string } }).props.children).toBe("투명성 확보 의무");
    expect(parts[2]).toBe("로서");
  });

  it("짝이 안 맞는 **는 지운다", () => {
    expect(renderInline("**미완성 강조")).toEqual(["미완성 강조"]);
  });

  it("강조가 없으면 그대로 둔다", () => {
    expect(renderInline("그냥 문장")).toEqual(["그냥 문장"]);
  });
});

describe("stripHeading", () => {
  it("마크다운 제목 기호를 뗀다", () => {
    expect(stripHeading("### 요약")).toBe("요약");
    expect(stripHeading("제#1 아님")).toBe("제#1 아님");
  });
});
