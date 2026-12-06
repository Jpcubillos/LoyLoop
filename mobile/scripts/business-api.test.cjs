const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const ts = require('typescript');
const path = require('node:path');
const moduleObject = { exports: {} };
vm.runInNewContext(ts.transpileModule(fs.readFileSync(path.join(__dirname,'../src/lib/business-api-client.ts'),'utf8'),{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}
}).outputText, {module:moduleObject,exports:moduleObject.exports,URL,AbortController,setTimeout,clearTimeout,Error,TypeError,fetch});
const { createBusinessApi } = moduleObject.exports;

test('Django writes carry the current bearer, never an email identity; each write is sent once', async () => {
  const calls=[];
  const api=createBusinessApi('https://backend.example',async()=> 'verified-session',async(url,options)=>{
    calls.push({url,options});return {ok:true,status:201,json:async()=>({customer_id:'own-profile'})};
  });
  assert.equal((await api('/customer-identity/','POST',{})).customer_id,'own-profile');
  assert.equal(calls.length,1);
  assert.equal(calls[0].url,'https://backend.example/api/customer-identity/');
  assert.equal(calls[0].options.headers.Authorization,'Bearer verified-session');
  assert.equal(calls[0].options.body,'{}');
});

test('Missing sessions and invalid origins fail before any network write', async () => {
  let count=0;const transport=async()=>{count++;throw new Error('Unexpected network');};
  for (const url of ['http://public.example','https://user:pass@backend.example','https://backend.example/path']) {
    await assert.rejects(createBusinessApi(url,async()=> 'session',transport)('/memberships/one/','POST',{}));
  }
  await assert.rejects(createBusinessApi('https://backend.example',async()=>null,transport)('/customer-identity/','POST',{}));
  assert.equal(count,0);
});

test('Expired sessions and server errors never leak diagnostics or fall back to direct writes', async () => {
  for (const status of [400,401,403,409,500,503]) {
    let count=0;
    const api=createBusinessApi('https://backend.example',async()=> 'secret',async()=>{
      count++;return {ok:false,status,json:async()=>({detail:'PASSWORD secret database row'})};
    });
    await assert.rejects(api('/claim-requests/','POST',{}),error=> !error.message.includes('secret') && !error.message.includes('PASSWORD'));
    assert.equal(count,1);
  }
});

test('Successful deletion accepts an empty 204 body', async () => {
  const api=createBusinessApi('https://backend.example',async()=> 'session',async()=>({ok:true,status:204,json:async()=>{throw new Error('Must not parse');}}));
  assert.equal(await api('/account/','DELETE'),undefined);
});

test("Anonymous discovery cannot become an anonymous write or private API read", async () => {
  let calls=0;
  const request=createBusinessApi("https://api.example.test",async()=>null,async(url,options)=>{
    calls++;assert.equal(options.headers.Authorization,undefined);
    return {ok:true,status:200,json:async()=>({catalog:[]})};
  },true);
  await request("/discovery/");assert.equal(calls,1);
  await assert.rejects(request("/discovery/","POST",{}));
  await assert.rejects(request("/customer-identity/"));
  assert.equal(calls,1);
});

test('merchant catalog follows every page and retains the member-only filter', async () => {
  const file = path.join(__dirname, '../src/lib/loyloop-data.ts');
  const module = { exports: {} };
  const calls = [];
  vm.runInNewContext(ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, {
    module, exports: module.exports, URLSearchParams, process: { env: {} },
    require: name => name === './mvp-membership' ? {localProgress: points=>({tier:points>=100?'Frecuente':'Miembro',remaining:100-points})} : name === './business-api' ? {
      discoveryApi: async () => { throw new Error('Member-only discovery must require JWT'); },
      businessApi: async route => {
        const query = new URL(route, 'https://example.test').searchParams;
        calls.push([query.get('page'), query.get('membership')]);
        const page = Number(query.get('page'));
        const ids = page === 1 ? ['first'] : ['first', 'later'];
        return {
          catalog: ids.map(id => ({ id, slug: id, name: id, category: 'Cafe' })),
          memberships: ids.map(id => ({ business_id: id, points_balance: 10, tier: 'Miembro' })),
          pagination: { hasNext: page === 1 },
        };
      },
    } : {},
  });
  const businesses = await module.exports.getBusinesses({ membership: 'member' });
  assert.deepEqual(Array.from(businesses, item => item.slug), ['first', 'later']);
  assert.deepEqual(calls, [['1', 'member'], ['2', 'member']]);
});
