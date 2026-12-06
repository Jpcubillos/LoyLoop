const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const ts=require('typescript');

test('LL-251 profile reads global XP from DRF, not client metadata or local points',async()=>{
 const routes=[];const module={exports:{}};
 const dependencies={
  './mvp-membership':{localProgress:()=>({})},
  './business-api':{businessApi:async route=>{routes.push(route);if(route==='/v1/me/profile/')return {fullName:'Canonical',phone:'3000000000'};if(route==='/v1/me/xp/')return {xp:20,level:'Bronce',nextLevel:'Plata',nextXp:1000,atMaxLevel:false};throw Error('Unexpected route');},discoveryApi:()=>{throw Error('Unexpected route');}},
  '@react-native-async-storage/async-storage':{default:{}},
  '@/lib/supabase':{supabase:{auth:{getSession:async()=>({data:{session:{user:{email:'test@example.invalid',user_metadata:{full_name:'Fake',xp:999999},app_metadata:{xp:999999}}}},error:null})}}},
  '@/lib/loyalty-rules':{canClaimOffer:()=>false},'@/lib/customer-identity':{currentCustomerId:async()=>null}
 };
 const code=ts.transpileModule(fs.readFileSync(path.join(__dirname,'../src/lib/loyloop-data.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
 vm.runInNewContext(code,{module,exports:module.exports,process:{env:{EXPO_PUBLIC_DEMO_MODE:'false'}},require:id=>{if(!(id in dependencies))throw Error('Unexpected module '+id);return dependencies[id];}});
 const profile=await module.exports.getUserProfile();
 assert.equal(profile.name,'Canonical');assert.equal(profile.xp,20);assert.equal(profile.level,'Bronce');assert.equal(profile.nextXp,1000);assert.equal(profile.badges.length,0);assert.deepEqual(routes.sort(),['/v1/me/profile/','/v1/me/xp/']);
});
