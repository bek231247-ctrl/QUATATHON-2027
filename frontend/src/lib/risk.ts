import type { Reason, RiskLevel } from "../api/types";

/** Suspicious means 70 or higher. Used only to select rows, never to change a score. */
export const ALERT = 70;

export const LEVEL: Record<RiskLevel, { name: string; range: string; color: string }> = {
  high: { name: "Высокий", range: "70–100", color: "#ff5d73" },
  medium: { name: "Средний", range: "40–69", color: "#ffa04a" },
  low: { name: "Низкий", range: "0–39", color: "#8296d8" },
};
export const LEVELS: RiskLevel[] = ["high", "medium", "low"];

const PROFILE_CODES = new Set(["NEW_ACCOUNT_HIGH_VALUE"]);
const PROFILE_WORDS = /город|канал|возраст|нов(ый|ого|ым|ом) сч[её]т|банкомат|\bcity\b|\bchannel\b/i;

/** The reason leans on city, channel or account age rather than on behaviour. */
export const isProfileReason = (r: Reason) => (r.code ? PROFILE_CODES.has(r.code) : PROFILE_WORDS.test(r.text));

/** High risk explained by nothing but city, channel or account age: the analyst must be warned. */
export const needsEthicsWarning = (item: { level: RiskLevel; reasons: Reason[] }) =>
  item.level === "high" && item.reasons.length > 0 && item.reasons.every(isProfileReason);

/** High risk with no explanation at all is just as unusable. */
export const lacksReasons = (item: { level: RiskLevel; reasons: Reason[] }) =>
  item.level === "high" && item.reasons.length === 0;
