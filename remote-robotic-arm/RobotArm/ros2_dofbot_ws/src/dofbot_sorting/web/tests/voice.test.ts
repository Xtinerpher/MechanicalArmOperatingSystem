import { describe, expect, it } from "vitest";
import { parseVoiceIntent } from "../src/voice";

describe("voice intents", () => {
  it("keeps spoken order and accepts joined or separated color names", () => {
    expect(parseVoiceIntent("红色蓝色绿色")).toEqual({
      type: "colors", colors: ["red", "blue", "green"],
    });
    expect(parseVoiceIntent("黄、绿，蓝。")).toEqual({
      type: "colors", colors: ["yellow", "green", "blue"],
    });
  });

  it("rejects duplicate colors and extra information in a color utterance", () => {
    for (const text of ["红色红色", "红色和紫色", "红色，开始分拣"])
      expect(parseVoiceIntent(text)).toEqual({ type: "invalid-colors" });
  });

  it("accepts only the complete start and stop utterances", () => {
    expect(parseVoiceIntent("开始分拣。")).toEqual({ type: "start" });
    expect(parseVoiceIntent("停止分拣")).toEqual({ type: "stop" });
    for (const text of ["开始", "开始开始分拣", "什么时候开始分拣", "请不要停止分拣", "开始分拣停止分拣"])
      expect(parseVoiceIntent(text)).toEqual({ type: "ignore" });
  });
});
