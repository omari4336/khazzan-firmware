// Run from software/frontend with node tests/next-reading.mjs. No HTTP requests.
import assert from "node:assert/strict";
import { createServer } from "vite";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

globalThis.document = { documentElement: {} };
const server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: "custom" });
try {
  const { nextEstimate, startWatch, observe } = await server.ssrLoadModule("/src/nextReading.ts");
  const now = Date.parse("2026-12-18T07:00:00Z");
  const sample = (offset) => ({ ts: new Date(now + offset).toISOString(), level_mm: 0, volume_l: 0, fill_pct: 0 });
  const reading = sample(0);
  assert.equal(nextEstimate(reading, now, 1), "10:00");
  assert.equal(nextEstimate(reading, now+599999, 1), "00:01");
  assert.equal(nextEstimate(reading, now+600000, 1), "due");
  assert.equal(nextEstimate(null, now, 1), null);
  assert.equal(nextEstimate(sample(5000), now, 1), null);
  assert.equal(nextEstimate(reading, now, 2), null);
  assert.equal(nextEstimate({ ...reading, ts: "invalid" }, now, 1), null);
  const waiting = startWatch(reading, now+5000);
  const later = now+12000;
  for (const item of [null, reading, sample(4000), sample(5000), sample(13000),
      { ...sample(7000), fill_pct: 101 }, { ...sample(7000), level_mm: -1 }]) {
    assert.equal(observe(waiting, item, later), waiting);
  }
  assert.equal(observe(waiting, sample(6000), now+1e6), waiting);
  const received = observe(waiting, sample(6000), later);
  assert.equal(received.phase, "received"); // same level, new timestamp
  assert.equal(observe(received, sample(8000), later), received);
  assert.equal(observe({phase:"idle"}, sample(8000), later).phase, "idle");
  assert.equal(observe(startWatch(null, now), sample(1000), later).phase, "received");
  const {default:i18n} = await server.ssrLoadModule("/src/i18n.ts");
  const {default:Widget} = await server.ssrLoadModule("/src/components/NextReading.tsx");
  const render = (status,failed=false) => renderToStaticMarkup(createElement(Widget,{
    status:{devices:[{status}],latest:{...reading,ts:new Date(Date.now()-60000).toISOString()}},
    failed,onFollowing:()=>{}
  }));
  await i18n.changeLanguage("ar");
  assert.match(render("sleeping"), /متابعة القياس القادم/);
  assert.match(render("sleeping"), /role="timer"/);
  assert.doesNotMatch(render("offline"), /role="timer"/);
  await i18n.changeLanguage("en");
  assert.match(render("online"), /Watch next reading/);
  assert.match(render("online", true), /Could not refresh data/);
  console.log("24/24 next-reading assertions PASS");
} finally {
  await server.close();
}
