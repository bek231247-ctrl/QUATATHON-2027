import { existsSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { communitiesFromTransactions, ContractError, toContract } from "../api/adapter";
import { httpError } from "../api/client";
import mock from "../api/mock/analyze.json";
import type { Transaction } from "../api/types";
import { chainLayout, openCase } from "./case";
import { checkText, COLUMNS } from "./csv";
import { accountNote, accountReportJson, accountReportMarkdown, cell, localAssistantDraft, reportRows, resultsCsv } from "./export";
import { applyFilters, NO_FILTERS } from "./filters";
import { duration, parseTime, plural } from "./format";
import { around, chainGraph, communityGraph } from "./network";
import { needsEthicsWarning } from "./risk";
import { schemeOf, schemeTotals } from "./schemes";

const reply = toContract(mock);
const c = openCase("demo", reply);
const none = new Set<string>();
const file = new File([], "x.csv");
const head = COLUMNS.join(",");
const row = "T1,2026-11-14 03:12:45,A,B,49900,mobile,Актобе,12";

describe("contract", () => {
  it("passes a contract reply through with every score untouched", () => {
    expect(reply.transactions.map((t) => t.risk_score)).toEqual(mock.transactions.map((t) => t.risk_score));
    expect(reply.summary).toEqual(mock.summary);
    expect(reply.chains).toHaveLength(mock.chains.length);
  });
  it("reads the current backend reply", () => {
    const why = { code: "CYCLE_RETURN", severity: "high", message: "Деньги вернулись по кругу: A → B → A" };
    const leg = (id: string, time: string, from: string, to: string) => ({
      tx_id: id, transaction_id: id, timestamp: `2026-11-05T${time}:00Z`, from_account: from, to_account: to, amount: 100,
      channel: "web", city: "Астана", sender_account_age_days: 5, risk_score: 91, risk_level: "high", reasons: [why],
    });
    const out = toContract({
      summary: { total_transactions: 2, total_accounts: 2, total_amount: 200 },
      transactions: [leg("1", "02:00", "A", "B"), leg("2", "02:20", "B", "A")],
      accounts: [{ account_id: "A", risk_score: 91, risk_level: "high", reasons: [why] }], edges: [],
    });
    expect(out.transactions[0]).toMatchObject({ sender_account: "A", level: "high", risk_score: 91 });
    expect(out.transactions[0].reasons[0].is_custom).toBe(true);
    expect(out.chains).toEqual([{ accounts: ["A", "B", "A"], transaction_ids: ["1", "2"], total_amount: 200 }]);
    expect(out.graph.edges).toHaveLength(2);
  });
  it("draws a sum that was split and gathered again as one route", () => {
    const why = { code: "SPLIT_AND_MERGE", severity: "high", message: "HUB разделил сумму на 2 счёта, и она снова собралась у END" };
    const leg = (id: string, time: string, from: string, to: string, amount: number) => ({
      transaction_id: id, timestamp: `2026-11-05T${time}:00Z`, from_account: from, to_account: to, amount,
      channel: "web", city: "Астана", sender_account_age_days: 5, risk_score: 84, risk_level: "high", reasons: [why],
    });
    const out = toContract({
      transactions: [
        leg("1", "10:00", "S", "HUB", 900), leg("2", "10:10", "HUB", "M1", 400), leg("3", "10:20", "HUB", "M2", 490),
        leg("4", "10:30", "M1", "END", 390), leg("5", "10:40", "M2", "END", 480),
      ],
      accounts: ["S", "HUB", "M1", "M2", "END"].map((id) => ({ account_id: id, risk_score: 84, risk_level: "high", reasons: [why] })),
    });
    expect(out.transactions[0].reasons[0].is_custom).toBe(true);
    const [route, ...rest] = openCase("split", out).chains;
    expect(rest).toHaveLength(0);
    expect(route).toMatchObject({ kind: "split", arrived: 870, stops: ["S", "HUB", "M1", "M2", "END"] });
    expect(chainLayout(route).size).toBe(5);
  });
  it("refuses a reply without a score instead of showing zero", () => {
    const { risk_score: _, ...bad } = mock.transactions[0];
    expect(() => toContract({ ...mock, transactions: [bad] })).toThrow(ContractError);
  });
  it("tells a stopped server from a rejected file", () => {
    expect(httpError(502, null).message).toBe("Сервер анализа не отвечает");
    expect(httpError(400, { detail: { error: "Missing required CSV columns: city.", missing_columns: ["city"] } }).details).toEqual(["Добавьте: city"]);
  });
});

describe("csv check", () => {
  it("accepts a good file and counts it", () => {
    const r = checkText(`\ufeff${head}\n${row}\n`, file);
    expect(r.ok && [r.checked.rows.length, r.checked.accounts, r.checked.total]).toEqual([1, 2, 49900]);
  });
  it("accepts the demo file and agrees with the server summary", () => {
    const demoPath = existsSync("../transactions.csv") ? "../transactions.csv" : "../contracts/sample_transactions.csv";
    const r = checkText(readFileSync(demoPath, "utf8"), file);
    expect(r.ok && { transactions: r.checked.rows.length, accounts: r.checked.accounts, total_amount: r.checked.total }).toEqual(reply.summary);
  });
  it("names missing columns, bad rows and duplicates", () => {
    const missing = checkText("transaction_id,amount\n1,2", file);
    expect(!missing.ok && missing.errors[0]).toContain("timestamp");
    const bad = checkText(`${head}\n${row}\n${row.replace("49900", "abc")}\nT2,нет,A,B,,web,X,-1`, file);
    expect(!bad.ok && bad.errors).toEqual([
      expect.stringMatching(/^Строка 3: номер T1 уже есть в строке 2; amount/),
      expect.stringMatching(/^Строка 4: не заполнено: amount; timestamp.*sender_account_age_days/),
    ]);
    const semi = checkText(head.replaceAll(",", ";"), file);
    expect(!semi.ok && semi.title).toContain("точкой с запятой");
  });
});

describe("screens' data", () => {
  it("filters by every field, including hours over midnight", () => {
    const f = (p: object) => applyFilters(reply.transactions, { ...NO_FILTERS, ...p }, none);
    expect(f({})).toHaveLength(1000);
    expect(f({ level: "high" })).toHaveLength(c.suspicious.length);
    expect(f({ channel: "atm" }).every((t) => t.channel === "atm")).toBe(true);
    expect(f({ min: "100000", max: "200000" }).every((t) => t.amount >= 1e5 && t.amount <= 2e5)).toBe(true);
    expect(f({ from: "2026-11-05", to: "2026-11-05" }).every((t) => t.timestamp.startsWith("2026-11-05"))).toBe(true);
    const hours = new Set(f({ hourFrom: 22, hourTo: 3 }).map((t) => new Date(parseTime(t.timestamp)).getUTCHours()));
    expect([...hours].every((h) => h >= 22 || h <= 3)).toBe(true);
    expect(f({ custom: true }).length).toBeGreaterThan(0);
  });
  it("puts every flagged operation into exactly one scheme and opens that list", () => {
    const totals = schemeTotals(c.suspicious);
    expect(totals.reduce((sum, s) => sum + s.count, 0)).toBe(c.suspicious.length);
    for (const s of totals) {
      const rows = applyFilters(reply.transactions, { ...NO_FILTERS, level: "high", scheme: s.id }, none);
      expect(rows).toHaveLength(s.count);
      expect(rows.every((t) => schemeOf(t) === s.id)).toBe(true);
    }
  });
  it("limits the graph by steps", () => {
    const one = around(c, "ACC0104", 1, false);
    const two = around(c, "ACC0104", 2, false);
    expect(two.nodes.length).toBeGreaterThan(one.nodes.length);
    for (const l of one.links) expect(one.nodes.some((n) => n.id === l.from) && one.nodes.some((n) => n.id === l.to)).toBe(true);
  });
  it("recognises chain kinds and places every account", () => {
    expect(new Set(c.chains.map((x) => x.kind))).toEqual(new Set(["ring", "relay", "collect", "split"]));
    for (const chain of c.chains) {
      expect(chainLayout(chain).size).toBe(chain.stops.length);
      expect(chainGraph(c, chain).links.map((l) => l.step)).toEqual(chain.legs.map((_, i) => i));
    }
  });
});

describe("export", () => {
  it("writes every row with the shown score in valid results.csv format", () => {
    const csv = resultsCsv(reply.transactions);
    expect(csv.startsWith("\ufeff")).toBe(false);
    expect(csv.endsWith("\n")).toBe(true);
    const lines = csv.trimEnd().split("\n");
    expect(lines[0]).toBe("transaction_id,risk_score");
    expect(lines).toHaveLength(reply.transactions.length + 1);
    const parsed = lines.slice(1).map((line) => {
      const parts = line.split(",");
      expect(parts).toHaveLength(2);
      const score = Number(parts[1]);
      expect(Number.isInteger(score) && score >= 0 && score <= 100).toBe(true);
      return [parts[0], score] as const;
    });
    expect(parsed).toEqual(reply.transactions.map((t) => [t.transaction_id, t.risk_score]));
  });
  it("reports suspicious plus marked operations and defuses formulas", () => {
    const calm = reply.transactions.find((t) => t.level === "low")!;
    expect(reportRows(c, new Set([`tx:${calm.transaction_id}`]))).toHaveLength(c.suspicious.length + 1);
    expect(cell("=1+1")).toBe("'=1+1");
    expect(cell(-5)).toBe("-5");
  });
  it("labels the note as a draft", () => expect(accountNote(c, "ACC0104")).toMatch(/^Черновик/));
});

describe("ethics", () => {
  const item = (level: Transaction["level"], ...texts: string[]) => ({ level, reasons: texts.map((text) => ({ text, is_custom: false })) });
  it("warns only when profile facts are the whole explanation", () => {
    expect(needsEthicsWarning(item("high", "Необычный город операции", "Возраст счёта 3 дня"))).toBe(true);
    expect(needsEthicsWarning(item("high", "Необычный город операции", "Сумма в 8 раз выше обычной"))).toBe(false);
    expect(needsEthicsWarning(item("low", "Необычный город операции"))).toBe(false);
    expect(reply.transactions.some(needsEthicsWarning)).toBe(false);
  });
});

it("formats Russian counts and times", () => {
  expect([1, 3, 5, 11, 21].map((n) => plural(n, "счёт", "счёта", "счетов")).join()).toBe("счёт,счёта,счетов,счетов,счёт");
  expect(duration(65 * 60_000)).toBe("1\u00a0ч 5\u00a0мин");
  expect(parseTime("2026-11-14 03:12:45")).toBe(Date.UTC(2026, 10, 14, 3, 12, 45));
});

describe("analyst features", () => {
  it("groups linked high-risk accounts into communities and builds a subgraph", () => {
    const communities = communitiesFromTransactions(reply.transactions, reply.accounts);
    expect(communities.length).toBeGreaterThan(0);
    expect(communities.some((comm) => comm.has_cycle)).toBe(true);
    const sub = communityGraph(c, communities[0]);
    expect(sub.nodes.length).toBe(communities[0].size);
    for (const l of sub.links) {
      expect(communities[0].accounts).toContain(l.from);
      expect(communities[0].accounts).toContain(l.to);
    }
  });

  it("produces an ethical draft explanation and Markdown/JSON account reports", () => {
    const review = { status: "in_review" as const, note: "Проверить назначение платежа" };
    const draft = localAssistantDraft(c, "ACC0104", review);
    expect(draft.is_draft).toBe(true);
    expect(draft.disclaimer).toContain("решение");
    expect(draft.summary).not.toMatch(/заблок|винов|преступник|мошенник/i);
    expect(draft.summary).toContain("Проверить назначение платежа");

    const md = accountReportMarkdown(c, "ACC0104", review, draft.summary);
    expect(md).toContain("# Отчёт по счёту ACC0104 (черновик)");
    expect(md).toContain("На проверке");

    const json = JSON.parse(accountReportJson(c, "ACC0104", review, draft.summary));
    expect(json.is_draft).toBe(true);
    expect(json.review).toEqual(review);
    expect(json.account.id).toBe("ACC0104");
  });
});
