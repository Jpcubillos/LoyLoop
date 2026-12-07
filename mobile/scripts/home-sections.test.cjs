const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const ts = require("typescript");
const path = require("node:path");
const vm = require("node:vm");

const file = path.join(__dirname, "../src/lib/home-sections.ts");
function sections(businesses) {
  const module = { exports: {} };
  const code = ts.transpileModule(fs.readFileSync(file, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText;
  vm.runInNewContext(code, { module, exports: module.exports });
  return JSON.parse(JSON.stringify(module.exports.homeSections(businesses)));
}

test("LL-115: organic ranking excludes sponsorship; memberships use the full member result", () => {
  const catalog = [
    { id: "sponsor", sponsored: true, rating: 5 },
    { id: "member", isMember: true, rating: 5 },
    { id: "far", distance: 5, rating: 5 },
    { id: "near", distance: 1, rating: 4 },
    { id: "paused", isAvailable: false },
  ];
  const result = sections(catalog);
  assert.deepEqual(result.recommended.map(x => x.id), ["near", "far", "member"]);
  assert.deepEqual(result.trending.map(x => x.id), ["member", "far", "near"]);
});
