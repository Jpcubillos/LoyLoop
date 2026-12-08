// Run both node:test suites in-process, including Windows restricted shells.
require("./loyalty.test.cjs");
require("./auth.test.cjs");
require("./customer-identity.test.cjs");

require("./business-api.test.cjs");
const { test } = require("node:test");
const assert = require("node:assert/strict");

test("Expo Router query parsing still decodes Unicode after the dependency update", () => {
  const { parse } = require("query-string");
  assert.equal(parse("query=caf%C3%A9").query, "caf\u00e9");
});

require("./mvp-membership.test.cjs");

require("./mvp-batch2.test.cjs");
require("./home-sections.test.cjs");
