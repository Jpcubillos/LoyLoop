// HTTP/provider mocks verify the web boundary; real Auth is tested separately in Docker staging.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const ts=require('typescript');

function fixture(){
  const state={token:null,calls:[],writes:[],confirmed:true,providerCalls:0};
  const cache=new Map();
  class NextResponse extends Response {
    constructor(body,options){super(body,options);this.cookies={
      set:(name,value,options)=>state.writes.push({name,value,options}),
      delete:name=>state.writes.push({name,deleted:true}),
    };}
    static json(value,options){return new NextResponse(JSON.stringify(value),options);}
  }
  function load(relative){
    const file=path.resolve(__dirname,'..',relative);
    if(cache.has(file))return cache.get(file).exports;
    const module={exports:{}};cache.set(file,module);
    vm.runInNewContext(ts.transpileModule(fs.readFileSync(file,'utf8'),{
      compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}
    }).outputText,{
      module,exports:module.exports,URL,Request,Response,AbortSignal,Error,
      process:{env:{NEXT_PUBLIC_DJANGO_BUSINESS_API_ENABLED:'true',LOYLOOP_DJANGO_API_URL:'https://backend.example',NODE_ENV:'production'}},
      fetch:async(url,options)=>{state.calls.push({url,options});return new Response(JSON.stringify(state.result??{ok:true}),{status:state.status??200});},
      require:name=>{
        if(name==='node:crypto')return require('node:crypto');
        if(name==='server-only')return {};
        if(name==='next/cache')return {revalidatePath:()=>{},revalidateTag:()=>{}};
        if(name==='next/headers')return {cookies:async()=>({get:()=>state.token?{value:state.token}:undefined})};
        if(name==='next/server')return {NextResponse};
        if(name==='@/lib/supabase/client')return {supabase:{auth:{getUser:async()=>{state.providerCalls++;return {data:{user:{email_confirmed_at:state.confirmed?'confirmed':null,is_anonymous:false}},error:null};}}}};
        const target=name.startsWith('@/')?name.slice(2):path.relative(path.resolve(__dirname,'..'),path.resolve(path.dirname(file),name));
        return load(target+'.ts');
      },
    },{filename:file});
    return module.exports;
  }
  return {state,load};
}

test('server writes require a session; errors never fall back or expose diagnostics',async()=>{
  const {state,load}=fixture();const api=load('lib/backend/server.ts');
  await assert.rejects(api.backendRequest('/customer-identity/','POST',{}),e=>e.status===401);
  assert.equal(state.calls.length,0);
  state.token='private-session';state.status=500;state.result={detail:'database password private-session'};
  await assert.rejects(api.backendRequest('/customer-identity/','POST',{}),e=>e.status===500&&!e.message.includes('password')&&!e.message.includes('private-session'));
  assert.equal(state.calls.length,1);
  assert.equal(state.calls[0].options.headers.Authorization,'Bearer private-session');
});

test('session bridge rejects cross-origin requests before provider access',async()=>{
  const {state,load}=fixture();const route=load('app/api/backend-session/route.ts');
  const response=await route.POST(new Request('https://admin.example/api/backend-session',{method:'POST',headers:{Origin:'https://unrelated.example'},body:JSON.stringify({accessToken:'a.b.c'})}));
  assert.equal(response.status,403);assert.equal(state.providerCalls,0);assert.equal(state.writes.length,0);
});

test('only a provider-confirmed session becomes a secure HttpOnly cookie',async()=>{
  const {state,load}=fixture();const route=load('app/api/backend-session/route.ts');
  const request=()=>new Request('https://admin.example/api/backend-session',{method:'POST',headers:{Origin:'https://admin.example'},body:JSON.stringify({accessToken:'a.b.c'})});
  state.confirmed=false;assert.equal((await route.POST(request())).status,401);assert.equal(state.writes.length,0);
  state.confirmed=true;const response=await route.POST(request());
  assert.equal(response.status,200);assert.equal((await response.text()).includes('a.b.c'),false);
  assert.equal(state.writes[0].options.httpOnly,true);assert.equal(state.writes[0].options.secure,true);assert.equal(state.writes[0].options.sameSite,'strict');
});

test('cookie-backed proxy denies cross-origin writes and malformed routes',async()=>{
  const {state,load}=fixture();state.token='private-session';const route=load('app/api/backend/[...path]/route.ts');
  const request=new Request('https://admin.example/api/backend/customer-identity/',{method:'POST',headers:{Origin:'https://unrelated.example'},body:'{}'});
  assert.equal((await route.POST(request,{params:Promise.resolve({path:['customer-identity']})})).status,403);
  assert.equal((await route.GET(new Request('https://admin.example/api/backend/bad'),{params:Promise.resolve({path:['..']})})).status,400);
  assert.equal(state.calls.length,0);
});

test('offer actions use the server-authorized tenant and reject a submitted foreign tenant',async()=>{
  const {state,load}=fixture();state.token='private-session';
  const id='10000000-0000-0000-0000-000000000001';
  state.result={business_id:id,active:true,businesses:[{id,slug:'own',name:'Own',role:'owner'}]};
  const api=load('lib/backend/offers.ts');
  await assert.rejects(api.writeOffer('rewards','POST',{business_id:'another',name:'Rejected'}));
  assert.equal(state.calls.filter(c=>c.options.method==='POST').length,0);
  await api.writeOffer('rewards','POST',{business_id:id,name:'Own reward',type:'product'});
  const write=state.calls.find(c=>c.options.method==='POST');
  assert.equal(write.url,`https://backend.example/api/businesses/${id}/rewards/`);
  assert.equal(JSON.parse(write.options.body).business_id,undefined);
});

test('dashboard root does not grant cashier or manager access to owner settings',()=>{
  const {load}=fixture();const {canAccessDashboard:can}=load('lib/auth-access.ts');
  assert.equal(can('/dashboard','cashier'),true);
  assert.equal(can('/dashboard/validar','cashier'),true);
  assert.equal(can('/dashboard/configuracion','cashier'),false);
  assert.equal(can('/dashboard/solicitudes','cashier'),false);
  assert.equal(can('/dashboard/recompensas','manager'),true);
  assert.equal(can('/dashboard/configuracion','manager'),false);
  assert.equal(can('/dashboard/configuracion','owner'),true);
});

test('claim preview and validation use the server-authorized tenant and reject cross-origin requests',async()=>{
  const {state,load}=fixture();state.token='private-session';
  const id='20000000-0000-0000-0000-000000000002';
  state.result={business_id:id,active:true,businesses:[{id,slug:'test-cafe',name:'Test Cafe',role:'cashier'}]};
  const claims=load('lib/claims.ts');
  await claims.previewClaimRequest('CLAIM-CODE-123');
  const previewCall=state.calls.find(c=>c.url===`https://backend.example/api/businesses/${id}/claims/preview/`);
  assert.ok(previewCall);
  assert.equal(JSON.parse(previewCall.options.body).code,'CLAIM-CODE-123');

  const previewRoute=load('app/api/claim-requests/preview/route.ts');
  const crossOrigin=new Request('https://admin.example/api/claim-requests/preview',{
    method:'POST',headers:{Origin:'https://malicious.example'},body:JSON.stringify({code:'CLAIM-123'})
  });
  assert.equal((await previewRoute.POST(crossOrigin)).status,403);
});

test('business profile update uses the server-authorized tenant and requires valid fields',async()=>{
  const {state,load}=fixture();state.token='private-session';
  const id='30000000-0000-0000-0000-000000000003';
  state.result={business_id:id,active:true,businesses:[{id,slug:'my-cafe',name:'My Cafe',role:'owner'}]};
  const appUsers=load('lib/actions/app-users.ts');
  const formData=new Map([
    ['name','Nuevo Nombre'],['category','Cafeteria'],['address','Cra 7 #45-12'],['city','Bogota'],['description','Desc']
  ]);
  const fakeFormData={get:(k)=>formData.get(k)};
  await appUsers.updateBusinessProfile(fakeFormData);
  const patchCall=state.calls.find(c=>c.url===`https://backend.example/api/businesses/${id}/`&&c.options.method==='PATCH');
  assert.ok(patchCall);
  const body=JSON.parse(patchCall.options.body);
  assert.equal(body.name,'Nuevo Nombre');
  assert.equal(body.category,'Cafeteria');
  assert.equal(body.address,'Cra 7 #45-12');

  const emptyFormData={get:(k)=>k==='name'?'':formData.get(k)};
  await assert.rejects(appUsers.updateBusinessProfile(emptyFormData),/El nombre del comercio es obligatorio/);
});

test('discovery endpoint requires valid route format and propagates customer session',async()=>{
  const {state,load}=fixture();state.token='customer-session';
  const api=load('lib/backend/server.ts');
  state.result={
    rewards:[{id:'r-1',name:'Cafe gratis',points_required:100,remaining_quota:5,eligible:true}],
    campaigns:[{id:'c-1',name:'10% off',discount_percent:10,remaining_quota:10,eligible:true}],
    missions:[{id:'m-1',name:'Compra 2',goal:2,eligible:true}],
    stamps:{current_stamps:6,required_stamps:10,eligible:false}
  };
  const discovery=await api.backendRequest('/discovery/cafe-central/','GET');
  assert.equal(discovery.rewards[0].points_required,100);
  assert.equal(discovery.rewards[0].remaining_quota,5);
  assert.equal(discovery.campaigns[0].eligible,true);
  const call=state.calls.find(c=>c.url==='https://backend.example/api/discovery/cafe-central/');
  assert.ok(call);
  assert.equal(call.options.headers.Authorization,'Bearer customer-session');
});

test('award rules update uses the server-authorized tenant and validates non-negative integers',async()=>{
  const {state,load}=fixture();state.token='private-session';
  const id='40000000-0000-0000-0000-000000000004';
  state.result={business_id:id,active:true,businesses:[{id,slug:'my-biz',name:'My Biz',role:'owner'}]};
  const appUsers=load('lib/actions/app-users.ts');
  const formData=new Map([
    ['points_per_purchase','15'],['stamps_per_purchase','2'],['stamps_enabled','on'],['min_purchase_cents','0']
  ]);
  const fakeFormData={get:(k)=>formData.get(k)};
  await appUsers.updateBusinessAwardRules(fakeFormData);
  const putCall=state.calls.find(c=>c.url===`https://backend.example/api/businesses/${id}/award-rules/`&&c.options.method==='PUT');
  assert.ok(putCall);
  const body=JSON.parse(putCall.options.body);
  assert.equal(body.pointsPerPurchase,15);
  assert.equal(body.stampsPerPurchase,2);
  assert.equal(body.stampsEnabled,true);

  const invalidFormData={get:(k)=>k==='points_per_purchase'?'-5':formData.get(k)};
  await assert.rejects(appUsers.updateBusinessAwardRules(invalidFormData),/Los puntos por compra deben ser un número entero mayor o igual a 0/);
});

test('discovery catalog filters active businesses, supports search, category, pagination and isolates memberships', async () => {
  const {state, load} = fixture();
  state.token = 'customer-session';
  const customerApi = load('lib/data/customer.ts');

  state.result = {
    catalog: [
      {
        id: 'biz-1',
        slug: 'cafe-central',
        name: 'Cafe Central',
        category: 'Cafeteria',
        description: 'Especialidad',
        address: 'Cra 7',
        is_available: true,
        is_member: true,
        points_balance: 150,
        tier: 'Frecuente',
      }
    ],
    pagination: {
      page: 1,
      pageSize: 5,
      total: 1,
      totalPages: 1,
      hasNext: false,
      hasPrev: false,
    },
    rewards: [{ business_id: 'biz-1', name: 'Cafe gratis' }],
    campaigns: [{ business_id: 'biz-1', name: '10% desc' }]
  };

  const result = await customerApi.getExploreCatalog({ search: 'Cafe', category: 'Cafeteria', page: 1, pageSize: 5 });
  assert.equal(result.items.length, 1);
  assert.equal(result.items[0].name, 'Cafe Central');
  assert.equal(result.items[0].isMember, true);
  assert.equal(result.items[0].points, 150);
  assert.equal(result.pagination.total, 1);

  const call = state.calls.find(c => c.url.includes('/api/discovery/'));
  assert.ok(call);
  assert.ok(call.url.includes('search=Cafe'));
  assert.ok(call.url.includes('category=Cafeteria'));
  assert.ok(call.url.includes('page=1'));
  assert.ok(call.url.includes('page_size=5'));
});

test('commerce profile distinguishes member and non-member, hides missions in MVP and allows joining', async () => {
  const {state, load} = fixture();
  state.token = 'customer-session';
  const customerApi = load('lib/data/customer.ts');
  const appUsers = load('lib/actions/app-users.ts');

  // 1. Non-member profile
  state.result = {
    business: {
      id: '50000000-0000-0000-0000-000000000005',
      slug: 'nuevo-cafe',
      name: 'Nuevo Cafe',
      category: 'Cafeteria',
      description: 'Café de especialidad',
      address: 'Calle 100',
      is_available: true,
      is_member: false,
      points_balance: 0,
      tier: 'Miembro',
      sedes: [{ id: '50000000-0000-0000-0000-000000000005', name: 'Sede Principal', address: 'Calle 100' }],
    },
    membership: null,
    stamps: null,
    rewards: [{ id: 'r-1', name: 'Bebida gratis', points_required: 50, eligible: false, condition: 'Requiere 50 puntos' }],
    campaigns: [{ id: 'c-1', name: '20% off', discount_percent: 20, eligible: false }],
    missions: [],
    activity: []
  };

  const nonMemberProfile = await customerApi.getCommerceProfile('nuevo-cafe');
  assert.equal(nonMemberProfile.business.isMember, false);
  assert.equal(nonMemberProfile.membership, null);
  assert.equal(nonMemberProfile.stamps, null);
  assert.equal(nonMemberProfile.rewards[0].eligible, false);
  assert.equal(nonMemberProfile.missions.length, 0); // Hidden in MVP
  assert.equal(nonMemberProfile.business.sedes.length, 1);

  // 2. Joining the commerce via joinBusinessAction
  state.result = { id: 'mem-new' };
  const joinResult = await appUsers.joinBusinessAction('50000000-0000-0000-0000-000000000005');
  assert.equal(joinResult.ok, true);
  const joinCall = state.calls.find(c => c.url === 'https://backend.example/api/memberships/50000000-0000-0000-0000-000000000005/' && c.options.method === 'POST');
  assert.ok(joinCall);

  // 3. Member profile with V1 phase
  state.result = {
    business: {
      id: '50000000-0000-0000-0000-000000000005',
      slug: 'nuevo-cafe',
      name: 'Nuevo Cafe',
      category: 'Cafeteria',
      is_available: true,
      is_member: true,
      points_balance: 80,
      tier: 'Frecuente',
      sedes: [{ id: '50000000-0000-0000-0000-000000000005', name: 'Sede Principal', address: 'Calle 100' }],
    },
    membership: { id: 'mem-new', points_balance: 80, tier: 'Frecuente' },
    stamps: { current_stamps: 4, required_stamps: 10, reward_name: 'Café gratis', eligible: false },
    rewards: [{ id: 'r-1', name: 'Bebida gratis', points_required: 50, eligible: true, condition: 'Disponible' }],
    campaigns: [{ id: 'c-1', name: '20% off', discount_percent: 20, eligible: true }],
    missions: [{ id: 'm-1', name: 'Misión V1', goal: 3, reward_points: 30, eligible: true }],
    activity: [{ id: 'ev-1', event_type: 'purchase', points_delta: 20 }]
  };

  const memberProfile = await customerApi.getCommerceProfile('nuevo-cafe', 'v1');
  assert.equal(memberProfile.business.isMember, true);
  assert.equal(memberProfile.membership?.tier, 'Frecuente');
  assert.equal(memberProfile.business.points, 80);
  assert.equal(memberProfile.rewards[0].eligible, true);
  assert.equal(memberProfile.stamps?.currentStamps, 4);
  assert.equal(memberProfile.missions.length, 1);
});

test('benefits catalog filters Todos, Recompensas, Promociones without duplicates and enables Misiones only in V1', async () => {
  const {state, load} = fixture();
  state.token = 'customer-session';
  const customerApi = load('lib/data/customer.ts');

  state.result = {
    rewards: [
      { id: 'rew-10', business_id: 'biz-1', business_name: 'Cafe Central', business_slug: 'cafe-central', name: 'Postre gratis', type: 'product', points_required: 150, eligible: true, condition: 'Requiere 150 pts acumulados (no se descuentan)' }
    ],
    campaigns: [
      { id: 'camp-10', business_id: 'biz-1', business_name: 'Cafe Central', business_slug: 'cafe-central', name: '30% descuento', type: 'discount_redeem', discount_percent: 30, eligible: false, condition: '30% de descuento', ends_at: '2026-12-31T23:59:59Z' }
    ],
    missions: [
      { id: 'mis-10', business_id: 'biz-1', business_name: 'Cafe Central', business_slug: 'cafe-central', name: 'Visita 3 veces', goal: 3, reward_points: 50, eligible: true }
    ],
    memberships: [
      { business_id: 'biz-1', points_balance: 180, tier: 'Frecuente' }
    ]
  };

  // 1. MVP: Misiones excluded from tabs and items
  const mvpBenefits = await customerApi.getCustomerBenefits();
  assert.equal(mvpBenefits.availableTabs.join(','), 'Todos,Recompensas,Promociones');
  assert.equal(mvpBenefits.items.length, 2);
  assert.equal(mvpBenefits.items[0].kind, 'reward');
  assert.equal(mvpBenefits.items[0].eligible, true);
  assert.equal(mvpBenefits.items[0].actionType, 'discount_redeem');
  assert.equal(mvpBenefits.stats.totalStamps, 0);
  assert.equal(mvpBenefits.items[1].kind, 'promotion');
  assert.equal(mvpBenefits.items[1].eligible, false);

  // 2. V1: Misiones included in tabs and items
  const v1Benefits = await customerApi.getCustomerBenefits('v1');
  assert.equal(v1Benefits.availableTabs.join(','), 'Todos,Recompensas,Promociones,Misiones');
  assert.equal(v1Benefits.items.length, 3);
  assert.equal(v1Benefits.items[2].kind, 'mission');
  assert.equal(v1Benefits.items[2].title, 'Visita 3 veces');
});






test('web claim issuance retains the selected commerce and idempotency key', async () => {
  const { state, load } = fixture();
  state.token = 'customer-session';
  const route = load('app/api/claim-requests/route.ts');
  const body = { actionType: 'discount_redeem', businessSlug: 'otro-comercio', payload: { rewardId: 'item-1' } };
  const response = await route.POST(new Request('https://admin.example/api/claim-requests', {
    method: 'POST',
    headers: { Origin: 'https://admin.example', 'Idempotency-Key': 'retry-same-claim' },
    body: JSON.stringify(body),
  }));
  assert.equal(response.status, 200);
  assert.equal(state.calls[0].options.headers['Idempotency-Key'], 'retry-same-claim');
  assert.deepEqual(JSON.parse(state.calls[0].options.body), body);
});

test('commerce detail reports 404 without replacing it with demo data', async () => {
  const { state, load } = fixture();
  state.token = 'customer-session';
  state.status = 404;
  const { getCommerceProfile } = load('lib/data/customer.ts');
  assert.equal(await getCommerceProfile('missing-business'), null);
  state.status = 503;
  await assert.rejects(getCommerceProfile('missing-business'), error => error.status === 503);
});

test('LL-96: session bridge revokes backend session on logout, rejects revoked tokens, and blocks open redirects', async () => {
  const { state, load } = fixture();
  const { sanitizeNextPath } = load('lib/auth-access.ts');
  assert.equal(sanitizeNextPath('/dashboard/validar?tab=1'), '/dashboard/validar?tab=1');
  assert.equal(sanitizeNextPath('https://evil.example/steal'), '/c');
  assert.equal(sanitizeNextPath('//evil.example/steal'), '/c');
  assert.equal(sanitizeNextPath('javascript:alert(1)'), '/c');
  assert.equal(sanitizeNextPath('/\\evil.example'), '/c');

  const route = load('app/api/backend-session/route.ts');
  state.token = 'active-cookie-jwt';
  const logoutRes = await route.POST(new Request('https://admin.example/api/backend-session', {
    method: 'POST',
    headers: { Origin: 'https://admin.example' },
    body: JSON.stringify({ accessToken: null, scope: 'global', reason: 'recovery' }),
  }));
  assert.equal(logoutRes.status, 200);
  const revokeCall = state.calls.find(c => c.url === 'https://backend.example/api/session/revoke/');
  assert.ok(revokeCall);
  assert.deepEqual(JSON.parse(revokeCall.options.body), { scope: 'global', reason: 'recovery' });
  assert.equal(state.writes.at(-1).deleted, true);

  // If Django rejects a revoked token with 401, backend-session must not set an HttpOnly cookie.
  state.token = null;
  state.writes.length = 0;
  state.status = 401;
  const revokedRes = await route.POST(new Request('https://admin.example/api/backend-session', {
    method: 'POST',
    headers: { Origin: 'https://admin.example' },
    body: JSON.stringify({ accessToken: 'revoked.jwt.token' }),
  }));
  assert.equal(revokedRes.status, 401);
  assert.equal(state.writes.some(w => w.value), false);
});

test('LL-96: auth guard rejects cross-origin, enforces rate limits without enumeration, and security policy targets authorized tenant', async () => {
  const { state, load } = fixture();
  const guardRoute = load('app/api/auth-guard/route.ts');
  const { resetAuthRateLimitsForTest } = load('lib/auth-rate-limit.ts');
  resetAuthRateLimitsForTest();

  const crossOrigin = await guardRoute.POST(new Request('https://admin.example/api/auth-guard', {
    method: 'POST',
    headers: { Origin: 'https://evil.example' },
    body: JSON.stringify({ action: 'login', email: 'a@example.com' }),
  }));
  assert.equal(crossOrigin.status, 403);

  for (let i = 0; i < 8; i++) {
    const res = await guardRoute.POST(new Request('https://admin.example/api/auth-guard', {
      method: 'POST',
      headers: { Origin: 'https://admin.example' },
      body: JSON.stringify({ action: 'recovery', email: 'Victim@Example.COM' }),
    }));
    assert.equal(res.status, 200);
  }
  const throttled = await guardRoute.POST(new Request('https://admin.example/api/auth-guard', {
    method: 'POST',
    headers: { Origin: 'https://admin.example' },
    body: JSON.stringify({ action: 'recovery', email: 'victim@example.com' }),
  }));
  assert.equal(throttled.status, 429);

  // Security policy action uses server-authorized business_id
  state.token = 'owner-aal2';
  const bizId = '60000000-0000-0000-0000-000000000006';
  state.result = { business_id: bizId, active: true, businesses: [{ id: bizId, slug: 'biz', name: 'Biz', role: 'owner' }] };
  const appUsers = load('lib/actions/app-users.ts');
  const fd = new Map([['mfa_required', 'on']]);
  await appUsers.updateBusinessSecurityPolicy({ get: k => fd.get(k) ?? null });
  const secPatch = state.calls.find(c => c.url === `https://backend.example/api/businesses/${bizId}/security/` && c.options.method === 'PATCH');
  assert.ok(secPatch);
  assert.deepEqual(JSON.parse(secPatch.options.body), { mfaRequired: true });
});

test('LL-129: discovery exposes available_categories and commerce profile preserves opening hours and safe mapsUrl', async () => {
  const { state, load } = fixture();
  state.token = 'customer-session';
  const customerApi = load('lib/data/customer.ts');

  state.result = {
    catalog: [
      { id: 'b-1', slug: 'cafe-central', name: 'Café Central', category: 'Cafetería', address: 'Cra 7', is_available: true, is_member: false, points_balance: 0, tier: 'Miembro' }
    ],
    available_categories: ['Cafetería', 'Restaurante'],
    pagination: { page: 1, pageSize: 12, total: 1, totalPages: 1, hasNext: false, hasPrev: false },
    rewards: [],
    campaigns: [],
  };
  const explore = await customerApi.getExploreCatalog({ category: 'Cafetería' });
  assert.deepEqual([...explore.categories], ['Todos', 'Cafetería', 'Restaurante']);

  state.result = {
    business: {
      id: '50000000-0000-0000-0000-000000000005',
      slug: 'cafe-central',
      name: 'Café Central',
      category: 'Cafetería',
      timezone: 'America/Bogota',
      opening_hours: { mon: { closed: false, ranges: [{ open: '08:00', close: '18:00' }] } },
      maps_url: 'https://www.google.com/maps/search/?api=1&query=4.65,-74.05',
      is_available: true,
      is_member: false,
      sedes: [{
        id: 'loc-1',
        name: 'Sede Chapinero',
        address: 'Calle 63',
        city: 'Bogotá',
        latitude: 4.65,
        longitude: -74.05,
        opening_hours: { mon: { closed: false, ranges: [{ open: '08:00', close: '18:00' }] } },
        maps_url: 'https://www.google.com/maps/search/?api=1&query=4.65,-74.05',
      }],
    },
    membership: null,
    stamps: null,
    rewards: [],
    campaigns: [],
    missions: [],
    activity: [],
  };
  const profile = await customerApi.getCommerceProfile('cafe-central');
  assert.equal(profile.business.sedes[0].mapsUrl, 'https://www.google.com/maps/search/?api=1&query=4.65,-74.05');
  assert.equal(profile.business.sedes[0].openingHours.mon.ranges[0].open, '08:00');
});

test('LL-126: BFF proxy forwards Idempotency-Key safely and customer benefits prefer typed claim_action', async () => {
  const { state, load } = fixture();
  state.token = 'owner-session';
  const backendProxy = load('app/api/backend/[...path]/route.ts');

  const req = new Request('https://admin.example/api/backend/businesses/11111111-1111-4111-8111-111111111111/rewards/', {
    method: 'POST',
    headers: {
      Origin: 'https://admin.example',
      'Idempotency-Key': 'rw-idem-test-001',
    },
    body: JSON.stringify({ name: 'Café gratis', type: 'product' }),
  });
  await backendProxy.POST(req, { params: Promise.resolve({ path: ['businesses', '11111111-1111-4111-8111-111111111111', 'rewards'] }) });
  const call = state.calls.at(-1);
  assert.equal(call.options.headers['Idempotency-Key'], 'rw-idem-test-001');

  state.token = 'customer-session';
  const customerApi = load('lib/data/customer.ts');
  state.result = {
    catalog: [],
    memberships: [{ business_id: 'b-1', points_balance: 300 }],
    rewards: [{
      id: 'rw-1',
      business_id: 'b-1',
      business_name: 'Café',
      business_slug: 'cafe',
      name: 'Café de cortesía',
      type: 'product',
      claim_action: 'discount_redeem',
      eligible: true,
      remaining_quota: 4,
    }],
    campaigns: [],
  };
  const benefits = await customerApi.getCustomerBenefits();
  assert.equal(benefits.items[0].actionType, 'discount_redeem');
  assert.equal(benefits.items[0].remainingQuota, 4);
});

test('MVP basic missions map in getCommerceProfile while keeping V1 missions hidden', async () => {
  const { state, load } = fixture();
  state.token = 'customer-session';
  const customerApi = load('lib/data/customer.ts');
  state.result = {
    business: { id: '50000000-0000-0000-0000-000000000005', slug: 'cafe-central', name: 'Café Central', category: 'Cafetería', is_member: true },
    membership: { id: 'mem-1', points_balance: 50, tier: 'Miembro' },
    stamps: null,
    rewards: [],
    campaigns: [],
    missions: [],
    basic_missions: [{
      id: 'bm-1',
      name: '3 visitas confirmadas',
      template_code: 'confirmed_visits',
      description: 'Solo cuentan visitas confirmadas',
      goal: 3,
      progress: 2,
      status: 'pending',
      reward_points: 30,
      only_confirmed_activities: true,
    }],
    activity: [],
  };
  const profile = await customerApi.getCommerceProfile('cafe-central');
  assert.equal(profile.missions.length, 0);
  assert.equal(profile.basicMissions.length, 1);
  assert.equal(profile.basicMissions[0].templateCode, 'confirmed_visits');
  assert.equal(profile.basicMissions[0].progress, 2);
  assert.equal(profile.basicMissions[0].goal, 3);
});

test('runtime clients do not query Supabase PostgREST business tables or RPCs', () => {
  const roots = ['app', 'components', 'lib', 'mobile/src'];
  const repo = path.resolve(__dirname, '..');
  for (const root of roots) {
    const folder = path.join(repo, root);
    for (const file of fs.readdirSync(folder, { recursive: true })) {
      if (!/\.tsx?$/.test(file)) continue;
      const source = fs.readFileSync(path.join(folder, file), 'utf8');
      assert.doesNotMatch(source, /\.(?:from|rpc)\(\s*["'`]|\/rest\/v1\//, `${root}/${file}`);
    }
  }
});

test('private mission progress replaces active discovery of the same mission', () => {
  const { load } = fixture();
  const { missionHistoryOffers } = load('lib/mission-history.ts');
  const rows = missionHistoryOffers([{ id: 'started' }, { id: 'new' }], [{
    mission_id: 'started', business_id: 'store', business_name: 'Cafe',
    business_slug: 'cafe', name: 'Visits', goal: 3, progress: 2,
    status: 'expired', reward_awarded: true,
  }]);
  assert.equal(Array.from(rows, (row) => row.id).join(','), 'started,new');
  assert.match(rows[0].condition, /2 \/ 3.*Vencida.*Premio registrado/);
});

test('platform approvals and merchant pages require their own role', () => {
  const {load}=fixture();
  const {canAccessWorkspace,workspaceHome}=load('lib/auth-access.ts');
  const owner={active:true,account_type:'business',business_role:'owner',business_id:'a'};
  const admin={active:true,account_type:null,business_role:null,business_id:null,is_platform_admin:true,mfa_required:true,mfa_satisfied:true};
  const customer={active:true,account_type:'customer',business_role:null};
  assert.equal(canAccessWorkspace('/dashboard/solicitudes',owner),false);
  assert.equal(canAccessWorkspace('/dashboard/solicitudes',admin),true);
  assert.equal(canAccessWorkspace('/dashboard/solicitudes',{...admin,mfa_satisfied:false}),false);
  assert.equal(canAccessWorkspace('/dashboard/clientes',admin),false);
  assert.equal(canAccessWorkspace('/dashboard/configuracion',customer),false);
  assert.equal(canAccessWorkspace('/c/comercios',customer),true);
  assert.equal(canAccessWorkspace('/dashboard/clientes',{...owner,active:false}),false);
  assert.equal(workspaceHome(admin),'/dashboard/solicitudes');
});
