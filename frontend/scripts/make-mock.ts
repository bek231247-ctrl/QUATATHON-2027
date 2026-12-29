// Rebuilds the mock reply from the real engine: npm run make-mock (the backend must be running).
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { toContract } from "../src/api/adapter.ts";

const url = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
const officialCsv = new URL("../../transactions.csv", import.meta.url);
const sampleCsv = new URL("../../contracts/sample_transactions.csv", import.meta.url);
const csvPath = existsSync(officialCsv) ? officialCsv : sampleCsv;
const csv = readFileSync(csvPath);
const form = new FormData();
form.append("file", new Blob([csv], { type: "text/csv" }), "transactions.csv");
const response = await fetch(`${url}/api/analyze`, { method: "POST", body: form });
if (!response.ok) throw new Error(`Backend replied ${response.status}: ${await response.text()}`);
const reply = toContract(await response.json());
mkdirSync(new URL("../src/api/mock/", import.meta.url), { recursive: true });
writeFileSync(new URL("../src/api/mock/analyze.json", import.meta.url), JSON.stringify(reply));
console.log(`Saved ${reply.transactions.length} transactions, ${reply.chains.length} chains`);
