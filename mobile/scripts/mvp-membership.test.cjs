const { test } = require('node:test');
const assert = require('node:assert/strict');
const ts = require('typescript');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const moduleObject={exports:{}};
vm.runInNewContext(ts.transpileModule(fs.readFileSync(path.join(__dirname,'../src/lib/mvp-membership.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,{module:moduleObject,exports:moduleObject.exports,Date,Error});
const {localProgress,identityDeadline,externalMapUrls}=moduleObject.exports;
test('LL-17 level thresholds are inclusive, without spending points',()=>{
  for(const [p,t,r] of [[0,'Miembro',100],[99,'Miembro',1],[100,'Frecuente',150],[249,'Frecuente',1],[250,'Distinguido',250],[499,'Distinguido',1],[500,'VIP',null]]){
    const result=localProgress(p);assert.equal(result.tier,t);assert.equal(result.remaining,r);
  }
});
test('LL-21 QR expiry never grants more than server-declared lifetime',()=>{
  assert.equal(identityDeadline(1000,90),91000);assert.throws(()=>identityDeadline(1000,91));assert.throws(()=>identityDeadline(1000,0));assert.throws(()=>identityDeadline(NaN,90));
});
test('LL-122 only safe maps providers, validates coordinate pair, supports address fallback',()=>{
  const exact=externalMapUrls({latitude:3.4,longitude:-76.5,address:'Cali',mapsUrl:'javascript:alert(1)'},'ios');
  assert.equal(exact[0],'https://maps.apple.com/?q=3.4%2C-76.5');
  assert.equal(exact[1],'https://www.google.com/maps/search/?api=1&query=3.4%2C-76.5');
  assert.equal(externalMapUrls({latitude:200,longitude:0,address:'Calle 5 # 10'},'android')[0],'https://www.google.com/maps/search/?api=1&query=Calle%205%20%23%2010');
  assert.equal(externalMapUrls({address:' '},'android').length,0);
});
