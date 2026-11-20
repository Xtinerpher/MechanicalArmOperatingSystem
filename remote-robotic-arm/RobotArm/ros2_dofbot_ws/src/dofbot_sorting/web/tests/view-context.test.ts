import { expect, it } from "vitest";
import { parseViewContext, viewUrl } from "../src/composables/useViewContext";

it("兼容原入口，恢复完整查询并限制枚举与编号", () => {
  expect(parseViewContext(new URL("https://test/records?demo=1")).view).toBe(
    "records",
  );
  expect(parseViewContext(new URL("https://test/monitor")).view).toBe("run");
  const state = parseViewContext(
    new URL(
      "https://test/?view=inspect&inspectTab=vision&record=batch-1&search=abc&from=2026-11-01&to=2026-11-20&state=stopped&anomaly=true&page=3",
    ),
  );
  expect(state.view).toBe("inspect");
  expect(state.record).toBe("batch-1");
  expect(state.query).toEqual({
    search: "abc",
    from: "2026-11-01",
    to: "2026-11-20",
    state: "stopped",
    anomaly: true,
    page: 3,
    page_size: 4,
  });
  const bad = parseViewContext(
    new URL("https://test/?view=bad&record=../x&state=paused&page=-1"),
  );
  expect(bad.view).toBe("run");
  expect(bad.record).toBe("");
  expect(bad.query.state).toBe("");
  expect(bad.query.page).toBe(1);
});
it("URL只序列化查看状态，保留demo，过滤凭据和未知参数", () => {
  const state = parseViewContext(
    new URL(
      "https://test/?demo=1&view=records&session=secret&token=secret&review_note=secret&record=b-1&page=2",
    ),
  );
  const url = viewUrl(state, true);
  expect(url).toContain("demo=1");
  expect(url).toContain("record=b-1");
  expect(url).not.toContain("secret");
  expect(parseViewContext(new URL(url, "https://test"))).toEqual(state);
});
