/* Test-only A/B against the exact preceding seasonal cascade.
 * No application markup, API, preference or event handler is modified. */
async () => {
    const sheet=[...document.styleSheets].find(s=>s.href&&/\/polish\.css(?:\?|$)/.test(s.href));
    if(!sheet)throw new Error('Missing production polish.css');
    let start=[...sheet.cssRules].findIndex(r=>r.style?.getPropertyValue('--ww-scene').includes('desktop-1280w.webp'));
    if(start<0)throw new Error('Wonderland CSS block missing');
    const rules=[...sheet.cssRules].slice(start).map(r=>r.cssText);
    const winter=document.documentElement.hasAttribute('data-christmas');
    const wonderland=document.documentElement.hasAttribute('data-wonderland');
    if(wonderland&&!winter)throw new Error('Missing shared seasonal marker');
    const urls=new Set();
    const nodes=[document.documentElement,...document.documentElement.querySelectorAll('*')];
    for(const n of nodes){
        if(!n.getClientRects().length)continue;
        for(const pseudo of [null,'::before','::after']){
            const s=getComputedStyle(n,pseudo);
            if(pseudo&&['none','normal'].includes(s.content))continue;
            for(const m of s.backgroundImage.matchAll(/url\(["']?([^"')]+)["']?\)/g)){
                if(m[1].includes('/art/wonderland/'))urls.add(m[1]);
            }
        }
    }
    const scenery=[...urls].filter(u=>/\/(?:desktop|mobile)-\d+w\.webp$/.test(u));
    let expected=null;
    if(wonderland){
        expected=innerWidth<=760?(devicePixelRatio>=2?'mobile-941w.webp':innerWidth<=480&&devicePixelRatio<=1.5?'mobile-480w.webp':'mobile-720w.webp'):(innerWidth>=1281?'desktop-1672w.webp':innerWidth<=960&&devicePixelRatio<=1.5?'desktop-960w.webp':'desktop-1280w.webp');
        if(scenery.length!==1||!scenery[0].endsWith('/'+expected))throw new Error('Unexpected responsive scene '+JSON.stringify({scenery,expected}));
    }else if(urls.size)throw new Error('Wonderland asset painted in non-Wonderland theme');
    const decoded=await Promise.race([
        Promise.all([...urls].map(async url=>{
            const u=new URL(url,location.href);
            if(u.origin!==location.origin||!/^\/ui\/[a-f0-9]{20}\/art\/wonderland\/[a-z0-9.-]+\.webp$/.test(u.pathname))throw new Error('Unexpected asset URL '+u.pathname);
            const img=new Image();img.src=u.href;await img.decode();
            return {file:u.pathname.split('/').pop(),width:img.naturalWidth,height:img.naturalHeight};
        })),
        new Promise((_,reject)=>setTimeout(()=>reject(new Error('Wonderland image decode timeout')),8000))
    ]);
    // Compare settled layout rather than arbitrary frames of independent
    // CSS animations. Live animation/interaction assertions run without this
    // test-only CSSOM guard. Keep scroll, focus, node and image checks strict.
    const clockRule=':is(html,#ww-audit-clock#ww-audit-clock#ww-audit-clock), :is(html,#ww-audit-clock#ww-audit-clock#ww-audit-clock) *, :is(html,#ww-audit-clock#ww-audit-clock#ww-audit-clock) *::before, :is(html,#ww-audit-clock#ww-audit-clock#ww-audit-clock) *::after { animation:none!important; animation-play-state:paused!important; transition:none!important; scroll-behavior:auto!important; }';
    const guardIndex=start;
    sheet.insertRule(clockRule,guardIndex);
    start++;
    const paused=[];
    try {
    const root=document.documentElement;
    const all=()=>[root,...root.querySelectorAll('*')];
    const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
    const scrollKey=()=>JSON.stringify([scrollX,scrollY,root.scrollWidth,root.scrollHeight,...all().filter(n=>n.scrollLeft||n.scrollTop).map(n=>[n.scrollLeft,n.scrollTop])]);
    // Changing CSS animation properties does not cancel an in-flight browser
    // smooth scroll. Wait for it to finish naturally, before any A/A sample.
    const started=performance.now();
    let previous='',quiet=0;
    while(quiet<8){
        if(performance.now()-started>5000)throw new Error('Wonderland measurement did not settle: '+JSON.stringify({scroll:scrollKey(),animations:document.getAnimations().map(a=>({type:a.constructor.name,name:a.animationName||null,state:a.playState,pending:a.pending,iterations:a.effect?.getTiming().iterations,target:a.effect?.target?.className}))}));
        await frame();
        // Freeze any residual perpetual animation clock. Finite application
        // animations must finish; A/A and all geometry gates remain strict.
        for(const a of document.getAnimations()){
            if(a.playState==='running'&&a.effect?.getTiming().iterations===Infinity&&!paused.includes(a)){
                a.pause();paused.push(a);
            }
        }
        const key=scrollKey();
        const moving=document.getAnimations().some(a=>a.playState==='running');
        quiet=!moving&&key===previous?quiet+1:0;
        previous=key;
    }
    const active=document.activeElement;
    const layoutProps=['display','position','boxSizing','flexDirection','flexWrap','gridTemplateColumns','gridTemplateRows','gap','fontFamily','fontSize','fontWeight','lineHeight','letterSpacing','borderTopWidth','borderRightWidth','borderBottomWidth','borderLeftWidth','paddingTop','paddingRight','paddingBottom','paddingLeft','overflowX','overflowY','pointerEvents','zIndex','transform','visibility'];
    const paintProps=['color','backgroundColor','backgroundImage','borderTopColor','borderRightColor','borderBottomColor','borderLeftColor','boxShadow','textShadow','borderRadius'];
    const props=wonderland?layoutProps:layoutProps.concat(paintProps);
    const snapshot=els=>els.map(n=>{
        const s=getComputedStyle(n),r=n.getBoundingClientRect();
        return {rect:[r.x+scrollX,r.y+scrollY,r.width,r.height],scroll:[n.scrollWidth,n.scrollHeight,n.scrollLeft,n.scrollTop],style:props.map(k=>s[k]),image:n instanceof HTMLImageElement?[n.getAttribute('src'),n.getAttribute('srcset'),n.getAttribute('sizes'),n.currentSrc]:null};
    });
    const els=all(),a=snapshot(els),scrollBefore=[scrollX,scrollY,root.scrollWidth,root.scrollHeight],t=performance.now();
    const phaseState=()=>{const ns=all();return {nodes:ns.length===els.length&&ns.every((n,i)=>n===els[i]),scroll:JSON.stringify(scrollBefore)===JSON.stringify([scrollX,scrollY,root.scrollWidth,root.scrollHeight]),focus:active===document.activeElement};};
    await frame();await frame();
    const aa=snapshot(els),control=phaseState();
    const stableBefore=control.nodes&&control.scroll&&control.focus;
    let b,baseline;
    try{
        for(let i=sheet.cssRules.length-1;i>=start;i--)sheet.deleteRule(i);
        await frame();await frame();
        b=snapshot(els);baseline=phaseState();
    }finally{
        for(let i=0;i<rules.length;i++)sheet.insertRule(rules[i],start+i);
    }
    await frame();await frame();
    const c=snapshot(els),restored=phaseState();
    const failures=[];
    let maxDelta=0;
    for(let i=0;i<els.length;i++){
        for(const [label,x,y] of [['control-aa',a[i],aa[i]],['baseline',a[i],b[i]],['restored',a[i],c[i]]]){
            const delta=Math.max(...x.rect.map((v,k)=>Math.abs(v-y.rect[k])));
            maxDelta=Math.max(maxDelta,delta);
            if(delta>.25||JSON.stringify(x.scroll)!==JSON.stringify(y.scroll)||JSON.stringify(x.style)!==JSON.stringify(y.style)||JSON.stringify(x.image)!==JSON.stringify(y.image))
                if(failures.length<30)failures.push({phase:label,tag:els[i].tagName,cls:els[i].getAttribute('class')?.slice(0,100),delta,scroll:[x.scroll,y.scroll],changed:props.filter((p,k)=>x.style[k]!==y.style[k])});
        }
    }
    const sameNodes=control.nodes&&baseline.nodes&&restored.nodes;
    const sameScroll=control.scroll&&baseline.scroll&&restored.scroll;
    const sameFocus=control.focus&&baseline.focus&&restored.focus;
    const resources=performance.getEntriesByType('resource').filter(r=>r.name.includes('/art/wonderland/')).map(r=>({file:new URL(r.name).pathname.split('/').pop(),encoded:r.encodedBodySize,transfer:r.transferSize,duration:Math.round(r.duration*100)/100}));
    return {winter,wonderland,viewport:[innerWidth,innerHeight],dpr:devicePixelRatio,expected,decoded,nodes:els.length,sameNodes,sameScroll,sameFocus,stableBefore,maxDelta,failures,resources,abMeasurementMs:performance.now()-t,clockGuard:true,settleMs:Math.round(t-started),phaseState:{control,baseline,restored}};
    } finally {
        sheet.deleteRule(guardIndex);
        for(const a of paused)if(a.playState==='paused')a.play();
    }
}
