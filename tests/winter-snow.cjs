/* Deterministic isolated tests of the exact app.js particle implementation. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('public/app.js','utf8');
const start=source.indexOf('function avatarHatState('),end=source.indexOf('// Theme permission and selection');
assert(start>=0&&end>start,'Winter component must exist');
const code=source.slice(start,end);
const script=new vm.Script(code+String.raw`
 let seed=123456;const random=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
 assert.deepEqual(JSON.parse(JSON.stringify(avatarHatState({}))),{color:'red',position:'left',enabled:false,transform:null});
 assert.deepEqual(JSON.parse(JSON.stringify(avatarHatState({hat_color:'x',hat_position:'x'}))),{color:'red',position:'left',enabled:false,transform:null});
 assert.equal(avatarHatState({hat_enabled:true}).enabled,true);
 assert.equal(avatarHatState({hat_enabled:'true'}).enabled,false);
 assert.equal(avatarHatState({hat_enabled:true,hat_position:'none'}).enabled,false);
 assert.deepEqual(JSON.parse(JSON.stringify(avatarHatTransform({x:22,y:-12,angle:50}))),{x:22,y:-12,angle:50});
 assert.equal(avatarHatTransform({x:1.5,y:0,angle:0}),null);
 assert.equal(avatarHatTransform({x:22,y:-12,angle:181}),null);
 assert.equal(WINTER_SNOW_LAYERS.length,7);
 const particles=Array.from({length:7},(_,i)=>Array.from({length:20},()=>createWinterFlake(i,320,568,true,random))).flat();
 assert.equal(new Set(particles.map(f=>JSON.stringify(f.lines))).size,140);
 for(let i=0;i<7;i++){
  const group=particles.filter(f=>f.layer===i);
  assert.equal(new Set(group.map(f=>f.speed)).size,20);
  assert.equal(new Set(group.map(f=>f.size)).size,20);
 }
 const old=particles[0];old.y=568+old.size+1;
 advanceWinterFlakes(particles,320,568,.05,random);
 assert(!particles.includes(old));
 assert.equal(particles[0].layer,0);
 for(let i=0;i<10000;i++)advanceWinterFlakes(particles,320,568,.05,random);
 assert.equal(particles.length,140);
 assert(particles.every(p=>p.y<=568+p.size&&p.x>=-p.size&&p.x<=320+p.size));
 syncWinterSnow();
 assert(winterSnow&&winterSnow.particles.length<=73);
 assert.equal(new Set(winterSnow.particles.map(f=>f.layer)).size,7);
 assert(winterSnow.canvas.width*winterSnow.canvas.height<=2400000);
 const toggled=winterSnow;
 setWinterSnowEnabled(false);
 assert.equal(winterSnow,null);assert.equal(toggled.particles.length,0);assert.equal(frames.size,0);
 assert.equal(localStorage.getItem('shursh-winter-snow-v1'),'off');
 syncWinterSnow();assert.equal(winterSnow,null);
 setWinterSnowEnabled(true);assert(winterSnow);assert.equal(localStorage.getItem('shursh-winter-snow-v1'),'on');
 const state=winterSnow;
 syncWinterSnow();assert.equal(winterSnow,state);
 assert.equal(frames.size,1);
 hidden(true);syncWinterSnow();
 assert.equal(winterSnow,null);assert.equal(state.particles.length,0);assert.equal(state.canvas.width,0);assert.equal(frames.size,0);
 hidden(false);syncWinterSnow();assert(winterSnow);
 const next=winterSnow;motion.matches=true;syncWinterSnow();
 assert.equal(winterSnow,null);assert.equal(next.particles.length,0);assert.equal(frames.size,0);
 motion.matches=false;syncWinterSnow();assert(winterSnow);
 callbacks.pagehide();assert.equal(winterSnow,null);assert.equal(frames.size,0);
 callbacks.pageshow();assert(winterSnow);stopWinterSnow();assert.equal(frames.size,0);
 console.log('Winter isolated particle, hat and lifecycle assertions PASS');
`);
const callbacks={},frames=new Map();let sequence=0;
const motion={matches:false,addEventListener(){}};
const storage=new Map();
const context={
 localStorage:{getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value)},
 assert,console,frames,callbacks,motion,innerHeight:900,devicePixelRatio:3,
 matchMedia:()=>motion,window:{addEventListener:(name,fn)=>{callbacks[name]=fn}},
 requestAnimationFrame:fn=>{frames.set(++sequence,fn);return sequence},
 cancelAnimationFrame:id=>frames.delete(id),
 document:{hidden:false,documentElement:{clientWidth:1440,hasAttribute:()=>true},
  body:{append(){}},querySelectorAll:()=>[],addEventListener(){},createElement:()=>({width:0,height:0,setAttribute(){},remove(){},getContext:()=>({setTransform(){}})})},
 hidden:value=>{context.document.hidden=value},
};
script.runInNewContext(context);

 // Exact production theme state functions, isolated from transport/DOM writes.
const themeStart=source.indexOf('function syncAccountTheme(){'),themeEnd=source.indexOf('let themeChoicePending=null;',themeStart);
assert(themeStart>=0&&themeEnd>themeStart);
const attributes=new Set(),button=(key)=>({dataset:{themeChoice:key},hidden:false,attrs:{}});
const buttons=['base','winter','wonderland'].map(button);
const panel={hidden:false,querySelectorAll:()=>buttons},fallback={hidden:false};
const themeContext={assert,console,currentUser:{id:'u',theme:{available:['base'],active:'base',revision:0}},isPreview:false,attributes,buttons,panel,fallback,
 document:{documentElement:{toggleAttribute:(key,on)=>on?attributes.add(key):attributes.delete(key)},querySelectorAll:s=>s==='[data-theme-settings]'?[panel]:[fallback]},
 syncWinterSnow(){},setAttrIfChanged:(el,key,value)=>el.attrs[key]=value};
new vm.Script(source.slice(themeStart,themeEnd)+"\n const respond=(header,viewer='u',identity='u')=>applyAccountThemeHeader({headers:{get:key=>key==='X-Shursh-Viewer'?viewer:header}},identity);\n syncAccountTheme();assert(panel.hidden&&!fallback.hidden&&!attributes.size);\n respond('1:winter:1');assert(attributes.has('data-christmas')&&!attributes.has('data-wonderland'));\n assert(buttons[2].hidden&&!buttons[1].hidden&&buttons[1].attrs['aria-pressed']==='true');\n respond('2:winter:3');assert(!buttons[2].hidden&&buttons[1].attrs['aria-pressed']==='true');\n respond('3:wonderland:3');assert(attributes.has('data-wonderland')&&attributes.has('data-christmas'));\n respond('4:wonderland:2');assert(buttons[1].hidden&&!buttons[2].hidden);\n respond('5:wonderland:1');assert.equal(currentUser.theme.revision,4);\n respond('3:winter:1');respond('4:base:0');respond('99:base:0','other');assert.equal(currentUser.theme.active,'wonderland');\n respond('5:base:2');assert(!attributes.size&&!buttons[2].hidden&&!panel.hidden);\n respond('6:base:0');assert(panel.hidden&&!fallback.hidden&&buttons[2].hidden);\n assert(themeSettingsMarkup().includes('data-theme-choice=\"wonderland\" aria-pressed=\"false\" hidden'));\n console.log('Three independent theme permissions and stale/foreign header assertions PASS');\n").runInNewContext(themeContext);
