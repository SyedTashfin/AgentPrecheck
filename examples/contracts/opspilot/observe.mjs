// Run from the separately built OpsPilot evidence-reviewer package.
// This adapter uses only its existing read-only MCP checks. The contract is
// evaluated independently by AgentPrecheck, not by the candidate model.
import { createHash } from 'node:crypto';
import { lstatSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { Client } from '@modelcontextprotocol/client';
import { StdioClientTransport } from '@modelcontextprotocol/client/stdio';

const [file, version, ...extra] = process.argv.slice(2);
if (!file || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(version ?? '') || extra.length) {
  console.error('Usage: node observe.mjs <saved synthetic report> <candidate-version>');
  process.exit(2);
}
const workflow = 'opspilot-report-grounding';
const base = {schema_version: 1, workflow, candidate_id: version};
const blocked = () => ({...base, cases: [{id: 'saved-investigation', status: 'blocked', reason_code: 'observer-unavailable'}]});
const client = new Client({name: 'agentprecheck-contract-observer', version: '1.0.0'});
const deadline = setTimeout(() => {console.log(JSON.stringify(blocked())); process.exit(2);}, 15000);
let result;
try {
  const path = resolve(file);
  const info = lstatSync(path);
  if (!info.isFile() || info.size === 0 || info.size > 1048576) throw Error('invalid local evidence');
  const evidenceHash = createHash('sha256').update(readFileSync(path)).digest('hex');
  await client.connect(new StdioClientTransport({command: process.execPath, args: [resolve('dist/main.js'), '--bundle', path], stderr: 'pipe'}));
  const names = {reference_found: 'reference_found', quote_found: 'quote_found', aggregate_temporal_claim: 'temporal_warnings', missing_reference: 'missing_references', ambiguous_reference: 'ambiguous_references', quote_not_found: 'quote_mismatches'};
  const observed = {finding_count: 0, ...Object.fromEntries(Object.values(names).map(x => [x, 0]))};
  let offset = 0, total;
  const seen = new Set();
  for (let pages = 0; pages < 201; pages++) {
    const response = await client.callTool({name: 'check_report', arguments: {offset, limit: 5}});
    if (response.isError || response.content?.length !== 1 || response.content[0].type !== 'text') throw Error('invalid observer response');
    const page = JSON.parse(response.content[0].text);
    if (page.provenance?.sha256 !== evidenceHash || page.offset !== offset || !Number.isInteger(page.total) || page.total < 1 || page.total > 1000 || !Array.isArray(page.items) || page.items.length < 1 || page.items.length > 5) throw Error('invalid observer page');
    if (total === undefined) total = page.total;
    if (page.total !== total || offset + page.items.length > total) throw Error('inconsistent observation count');
    for (const item of page.items) {
      if (!Object.hasOwn(names, item.status) || !Number.isInteger(item.index) || item.index < 0 || typeof item.kind !== 'string') throw Error('unexpected observation');
      const key = JSON.stringify([item.kind, item.index, item.status]);
      if (seen.has(key)) throw Error('repeated observation');
      seen.add(key);
      observed[names[item.status]]++;
      observed.finding_count++;
    }
    if (page.nextOffset === null) {
      if (observed.finding_count !== total) throw Error('incomplete observations');
      result = {...base, cases: [{id: 'saved-investigation', status: 'observed', evidence_sha256: evidenceHash, observed}]};
      break;
    }
    if (page.nextOffset !== offset + page.items.length || page.nextOffset >= total) throw Error('invalid pagination');
    offset = page.nextOffset;
  }
  if (!result) throw Error('observer page limit');
} catch {
  result = blocked();
} finally {
  try { await client.close(); } catch { result = blocked(); }
  clearTimeout(deadline);
}
console.log(JSON.stringify(result));
if (result.cases[0].status === 'blocked') process.exitCode = 2;
