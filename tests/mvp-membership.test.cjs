const {test}=require('node:test');
const assert=require('node:assert/strict');
const ts=require('typescript');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const moduleObject={exports:{}};
vm.runInNewContext(ts.transpileModule(fs.readFileSync(path.join(__dirname,'../lib/membership-csv.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,{module:moduleObject,exports:moduleObject.exports});
const {csvCell,membershipCsv}=moduleObject.exports;
test('LL-125 CSV escapes formula injection, separators and quotes',()=>{
  assert.equal(csvCell('=SUM(A1:A2)'), `"'=SUM(A1:A2)"`);
  assert.equal(csvCell('  +1'), `"'  +1"`);
  assert.equal(csvCell('Pérez, "Ana"'), '"Pérez, ""Ana"""');
  const csv=membershipCsv([{customerName:'Ana',tier:'VIP',pointsAccumulated:500,stamps:3,email:'private@example.invalid',phone:'private'}]);
  assert.ok(csv.includes('"Ana","VIP","500","3"'));assert.ok(!csv.includes('private'));
});
