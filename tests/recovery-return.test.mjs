import assert from 'node:assert/strict';
import fs from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';
const js=fs.readFileSync(process.env.SHURSH_TEST_APP || new URL('../public/app.js', import.meta.url),'utf8');

async function run(hash,{preview=false,user=null,completeFails=false}={}){
 const ui=[],requests=[],navigation=[],sessions=[];
 const part=(from,to)=>{
  const a=js.indexOf(from),b=js.indexOf(to,a);
  assert.ok(a>=0&&b>a,`missing source snippet: ${from}`);return js.slice(a,b);
 };
 const sandbox={URLSearchParams,isPreview:preview,history:{replaceState(...args){navigation.push(args[2]);}},
  location:{hash,search:'',pathname:'/'},supportManaged:false,currentUser:user,pendingGameClaim:null,
  async api(path){requests.push(path);if(completeFails)throw Error('offline');return {user:{id:'local-confirmed'}};},
  async render(){},modal(x){ui.push(['modal',x]);},
  notice(s){ui.push(['notice',s]);},loginModal(){ui.push(['login']);},
  resetPasswordModal(t){ui.push(['reset',t]);},recoverPasswordModal(){ui.push(['recover']);},
  clearOwnerDataCache(){sessions.push('clear');},syncAccountTheme(){},broadcastSessionChange(){sessions.push('broadcast');}};
 const ctx=vm.createContext(sandbox);
 const state=await vm.runInContext(part('let authReturnNotice','async function render(){')+
  part('async function startApplication(){','\nif(!isPreview){')+'\nstartApplication()',ctx);
 return {ui,requests,navigation,sessions,user:ctx.currentUser};
}
const errors='#error=access_denied&error_code=otp_expired&error_description=expired';
test('unclassified provider error separates password recovery and confirmation', async()=>{
 const x=await run(errors);assert.equal(x.ui[0][1].title,'Не получилось открыть ссылку из письма');
 assert.match(x.ui[0][1].footer,/data-open="recover">Восстановить пароль/);
 assert.match(x.ui[0][1].footer,/data-open="resend">Подтвердить почту/);
 assert.deepEqual(x.requests,[]);assert.deepEqual(x.navigation,['/']);
});
test('unclassified error does not touch an active session',async()=>{
 const user={id:'local-owner'},x=await run(errors,{user});assert.equal(x.user,user);
 assert.deepEqual(x.sessions,[]);assert.deepEqual(x.requests,[]);
});
test('single otp_expired follows the neutral route',async()=>{
 const x=await run('#error_code=otp_expired');assert.equal(x.ui[0][1].title,'Не получилось открыть ссылку из письма');
});
test('incomplete pending recovery proposes a fresh recovery request',async()=>{
 const x=await run('#type=recovery');assert.equal(x.ui[0][0],'recover');assert.deepEqual(x.navigation,['/']);assert.deepEqual(x.requests,[]);
});
test('explicit recovery error proposes a fresh recovery request',async()=>{
 const x=await run(errors+'&type=recovery');assert.equal(x.ui[0][0],'recover');assert.deepEqual(x.requests,[]);
});
test('valid recovery opens reset form without consuming it as login',async()=>{
 const x=await run('#type=recovery&access_token=local-placeholder');assert.deepEqual(x.ui,[['reset','local-placeholder']]);assert.deepEqual(x.requests,[]);
});
test('known signup error retains confirmation path',async()=>{
 const x=await run(errors+'&type=signup');assert.match(x.ui[0][1].title,/подтверждение/);assert.deepEqual(x.requests,[]);
});
test('existing signup confirmation routes to existing API',async()=>{
 const x=await run('#type=signup&access_token=local-placeholder');assert.deepEqual(x.requests,['/api/auth/complete']);assert.equal(x.user.id,'local-confirmed');
});
test('explicit confirmation API failure does not become an unknown link',async()=>{
 const x=await run('#type=signup&access_token=local-placeholder',{completeFails:true});
 assert.match(x.ui[0][1].title,/подтверждение/);assert.deepEqual(x.sessions,[]);
});
test('normal and preview URLs do not open recovery',async()=>{
 for(const x of [await run(''),await run(errors,{preview:true})]){assert.deepEqual(x.ui,[]);assert.deepEqual(x.requests,[]);assert.deepEqual(x.navigation,[]);}
});
