// LL-247: source-level contract checks; no database, browser or external credentials.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const read=f=>fs.readFileSync(path.join(root,f),'utf8');

test('merchant dashboard, customers and offer loaders use DRF without direct business-table reads',()=>{
  const paths=[
    'app/dashboard/page.tsx','app/dashboard/clientes/page.tsx',
    'lib/data/dashboard.ts','lib/data/app-users.ts','lib/data/loyalty.ts',
    'lib/actions/loyalty.ts',
  ];
  for(const name of paths){
    const source=read(name);
    assert.doesNotMatch(source,/\.from\s*\(\s*['"](?:businesses|customer_profiles|business_memberships|loyalty_events|rewards|missions|campaigns|app_users)['"]/,name);
    assert.doesNotMatch(source,/from\s+['"]@\/lib\/supabase\/client['"]/,name);
  }
  assert.match(read('app/dashboard/clientes/page.tsx'),/memberships\//);
  assert.match(read('app/dashboard/page.tsx'),/activities\//);
});

test('backend exposes tenant-authorized segmentation GET and web avoids dummy statistics',()=>{
  const source=read('backend/loyalty/admin_api.py');
  assert.match(source,/class SegmentationView\(AuthenticatedView\):\s+def get\(/);
  assert.match(source,/business_for\(request.user, business_id, \{'owner', 'manager'\}\)/);
  for(const name of ['app/dashboard/page.tsx','app/dashboard/clientes/page.tsx']){
    assert.doesNotMatch(read(name),/lib\/dashboard-data|"Café Central"|86 VIP|312|47/);
  }
});

test('client login never pre-fills a published demonstration password',()=>{
  assert.doesNotMatch(read('components/auth-form.tsx'),/LoyLoopDemo2026!/);
  assert.match(read('components/auth-gate.tsx'),/TOKEN_REFRESHED/);
  assert.match(read('components/auth-form.tsx'),/syncBackendSession\(null\)/);
});
