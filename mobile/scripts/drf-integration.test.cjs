/** LL-248 contract regression: no remote Supabase calls; all transports are fake. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

function load(relativePath, dependencies = {}, extraGlobals = {}) {
  const module = {exports: {}};
  const compiled = ts.transpileModule(fs.readFileSync(path.join(__dirname, '..', relativePath), 'utf8'),
    {compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022}}).outputText;
  vm.runInNewContext(compiled, {
    module, exports: module.exports, URL, AbortController, setTimeout, clearTimeout,
    Math, Date, Uint8Array, Error, TypeError, fetch: () => { throw new Error('Unexpected network'); },
    require: id => {
      if (!(id in dependencies)) throw new Error(`Unexpected dependency: ${id}`);
      return dependencies[id];
    }, ...extraGlobals,
  });
  return module.exports;
}

const {createBusinessApi} = load('src/lib/business-api-client.ts');

test('v1 claims carry JWT and stable idempotency key; no legacy or direct table request', async () => {
  const calls = [];
  const api = createBusinessApi('https://django.example.test', async () => 'test-jwt',
    async (url, init) => {
      calls.push({url, init});
      return {ok:true,status:201,json:async()=>({code:'QR123',manualCode:'1234567890123456',expiresAt:'2027-01-01T00:00:00Z'})};
    });
  const {createClaimRequest} = load('src/lib/claims.ts', {'./business-api': {businessApi: api}});
  const reference = 'claim-unique-test-12345';
  const inputs = {actionType:'stamp_redeem',businessSlug:'cafe-central',payload:{}};
  const first = await createClaimRequest(inputs,reference);
  const retry = await createClaimRequest(inputs,reference);
  assert.equal(first.manualCode,'1234567890123456');
  assert.equal(retry.code,first.code);
  assert.equal(calls.length,2);
  for(const {url,init} of calls){
    assert.equal(url,'https://django.example.test/api/v1/claims/');
    assert.equal(init.headers.Authorization,'Bearer test-jwt');
    assert.equal(init.headers['Idempotency-Key'], reference);
    assert.equal(JSON.parse(init.body).businessSlug,'cafe-central');
  }
});

test('status polling uses the versioned user-scoped endpoint',async()=>{
  let route;
  const {readClaimStatus} = load('src/lib/claim-status.ts',{'./business-api': {businessApi:async(path)=>{
    route=path;return {status:'pending',expiresAt:'2027-01-01T00:00:00Z'};
  }}});
  assert.equal((await readClaimStatus('QR123')).status,'pending');
  assert.equal(route,'/v1/claims/QR123/');
});

test('unauthenticated discovery is public only for GET; v1 writes and other reads fail closed',async()=>{
  let count=0;
  const api = createBusinessApi('https://django.example.test',async()=>null,async()=>{
    count++;return {ok:true,status:200,json:async()=>({catalog:[]})};
  },true);
  await api('/v1/discovery/');
  await api('/v1/discovery/cafe-central/');
  await assert.rejects(api('/v1/me/profile/'));
  await assert.rejects(api('/v1/discovery/','POST',{}));
  assert.equal(count,2);
});

test('no idempotency header on GET and invalid keys cannot reach the server',async()=>{
  let count=0;
  const api = createBusinessApi('https://django.example.test',async()=> 'valid-jwt',async()=>{
    count++;return {ok:true,status:204};
  });
  await assert.rejects(api('/v1/claims/','POST',{}, {idempotencyKey:'bad key'}));
  await assert.rejects(api('/v1/me/profile/','GET',undefined, {idempotencyKey:'claim-test-1234'}));
  assert.equal(count,0);
});

test('401, 403 and service downtime return safe localized errors without diagnostics',async()=>{
  for(const status of [401,403,429,503]) {
    const api=createBusinessApi('https://django.example.test',async()=> 'valid-jwt',async()=>({
      ok:false,status,json:async()=>({detail:'SECRET DB or JWT'}),
    }));
    await assert.rejects(api('/v1/me/profile/'),e=>e.message.length>10 && !e.message.includes('SECRET'));
  }
});

test('profile name and phone are updated only through Django, never Auth user_metadata',async()=>{
  const operations=[],authUpdates=[];
  const {updateProfile} = load('src/lib/profile.ts', {
    './business-api': {businessApi:async(...args)=>{operations.push(args); return {ok:true};}},
    '@react-native-async-storage/async-storage': {default:{}},
    '@/lib/supabase': {supabase:{auth:{updateUser:async(data)=>{authUpdates.push(data);return {error:null};}}}},
    '@/lib/loyloop-data': {isDemo:false},
  });
  await updateProfile('name','Ana Test');
  await updateProfile('phone','3001234567');
  assert.equal(operations.length,2);
  assert.equal(operations[0][0],'/v1/me/profile/');
  assert.equal(operations[0][1],'PATCH');
  assert.equal(JSON.stringify(operations[0][2]),JSON.stringify({fullName:'Ana Test'}));
  assert.equal(JSON.stringify(operations[1][2]),JSON.stringify({phone:'3001234567'}));
  assert.equal(authUpdates.length,0);
});

test('profile reads name and phone from DRF rather than Supabase user metadata',async()=>{
  const routes=[];
  const {getUserProfile}=load('src/lib/loyloop-data.ts',{
    './business-api':{
      businessApi:async(path)=>{routes.push(path);return {id:'own',fullName:'Nombre canónico',email:'verified@example.test',phone:'3001111111'};},
      discoveryApi:async()=>{throw new Error('Unexpected discovery');},
    },
    '@react-native-async-storage/async-storage': {default:{getItem:async()=>null}},
    '@/lib/supabase': {supabase:{auth:{getSession:async()=>({data:{session:{user:{
      email:'verified@example.test', created_at:'2026-01-01',
      user_metadata:{full_name:'Nombre obsoleto',phone:'000'},app_metadata:{},
    }}},error:null})}}},
    '@/lib/loyalty-rules':{canClaimOffer:()=>false},
    '@/lib/customer-identity':{currentCustomerId:async()=>null},
  },{process:{env:{EXPO_PUBLIC_DEMO_MODE:'false'}}});
  const profile=await getUserProfile();
  assert.equal(profile.name,'Nombre canónico');
  assert.equal(profile.phone,'3001111111');
  assert.equal(profile.authenticated,true);
  assert.equal(routes.join(','),'/v1/me/profile/');
});

test('real commerce discovery never injects the fixed demo ratings or distances',async()=>{
  const {getBusinesses}=load('src/lib/loyloop-data.ts',{
    './business-api':{
      businessApi:async()=>{throw new Error('Unexpected business request');},
      discoveryApi:async(path)=>{
        assert.equal(path,'/v1/discovery/');
        return {catalog:[{id:'own',slug:'cafe-central',name:'Café',category:'Cafés',address:'',description:'',vip_purchase_threshold:30,at_risk_days:90,inactive_days:180}],
          memberships:[],activity:[],rewards:[],campaigns:[]};
      },
    },
    '@react-native-async-storage/async-storage':{default:{getItem:async()=>null}},
    '@/lib/supabase':{supabase:{auth:{getSession:async()=>({data:{session:null},error:null})}}},
    '@/lib/loyalty-rules':{canClaimOffer:()=>false},
    '@/lib/customer-identity':{currentCustomerId:async()=>null},
  },{process:{env:{EXPO_PUBLIC_DEMO_MODE:'false'}}});
  const rows=await getBusinesses();
  assert.equal(rows.length,1);
  assert.equal(rows[0].rating,undefined);
  assert.equal(rows[0].distance,undefined);
});
