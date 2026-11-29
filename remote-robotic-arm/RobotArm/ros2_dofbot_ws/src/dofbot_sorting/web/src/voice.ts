import { COLORS, validColors, type Color } from "./domain";

export type VoiceIntent =
  | { type: "colors"; colors: Color[] }
  | { type: "start" | "stop" | "invalid-colors" | "ignore" };

const colorByCharacter = new Map(
  COLORS.map(({ id, name }) => [name[0], id]),
);

export function parseVoiceIntent(transcript: string): VoiceIntent {
  const text = transcript.normalize("NFKC").trim().replace(/[。.!！?？]+$/u, "").trim();
  if (text === "开始分拣") return { type: "start" };
  if (text === "停止分拣") return { type: "stop" };

  const colorCharacters = text.match(/[红绿蓝黄]/gu);
  if (!colorCharacters) return { type: "ignore" };
  const colors = colorCharacters.map((character) => colorByCharacter.get(character)!);
  if (!/^[红绿蓝黄]色?(?:[、，,\s]*[红绿蓝黄]色?)*$/u.test(text) || !validColors(colors))
    return { type: "invalid-colors" };
  return { type: "colors", colors };
}
