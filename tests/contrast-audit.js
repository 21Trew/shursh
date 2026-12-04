/* Read computed colors. No external runtime, no DOM or application mutation.
 * Gradient bounds are conservative; images, shadows, unknown compositing and
 * marker geometry are explicitly flagged rather than counted as passing. */
(rootSelector = 'body') => {
    const root = document.querySelector(rootSelector);
    if (!root) throw new Error('Missing audit root '+rootSelector);
    const color = v => {
        const m = /^rgba?\(([^)]+)\)$/.exec(v.trim());
        if (!m) return v === 'transparent' ? [0,0,0,0] : null;
        const parts = m[1].trim().split(/\s*[,/]\s*|\s+/).map(Number);
        return (parts.length===3 || parts.length===4) && parts.every(Number.isFinite)
            ? [parts[0],parts[1],parts[2],parts[3]??1] : null;
    };
    const over = (a,b) => {
        const k=a[3]+b[3]*(1-a[3]);
        return k ? [0,1,2].map(i=>(a[i]*a[3]+b[i]*b[3]*(1-a[3]))/k).concat(k) : [0,0,0,0];
    };
    const lum = c => c.slice(0,3).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;}).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
    // Split CSS image layers without splitting functions such as rgba().
    const layers = v => {
        let start=0,depth=0,items=[];
        for(let i=0;i<v.length;i++){
            if(v[i]==='(')depth++;
            if(v[i]===')')depth--;
            if(v[i]===','&&depth===0){items.push(v.slice(start,i).trim());start=i+1;}
        }
        items.push(v.slice(start).trim());return items;
    };
    const unique = items => [...new Map(items.map(c=>[c.map(x=>Math.round(x*100)/100).join(','),c])).values()];
    const paint = (s,under) => {
        if(Number(s.opacity)!==1 || s.mixBlendMode!=='normal' || s.filter!=='none' ||
           (s.backdropFilter && s.backdropFilter!=='none') || (s.webkitBackdropFilter && s.webkitBackdropFilter!=='none'))
            return {reason:'compositing'};
        const base=color(s.backgroundColor);
        if(!base)return {reason:'unparsed-background'};
        let colors=unique(under.map(b=>over(base,b)));
        if(s.backgroundImage==='none')return {colors};
        if(s.backgroundBlendMode.split(',').some(x=>x.trim()!=='normal'))return {reason:'background-blend'};
        for(const layer of layers(s.backgroundImage).reverse()){
            if(layer==='none')continue;
            if(!/^(?:repeating-)?(?:linear|radial|conic)-gradient\(/.test(layer))return {reason:'image',detail:layer.slice(0,200)};
            const stops=(layer.match(/rgba?\([^)]*\)|\btransparent\b/g)||[]).map(color);
            if(stops.length<2||stops.some(c=>!c))return {reason:'unparsed-gradient'};
            // Test endpoints plus intermediate stops; report as a conservative
            // color bound, not a pixel measurement of antialiased glyphs.
            const candidates=stops.slice();
            for(let i=1;i<stops.length;i++)for(const f of [.25,.5,.75])candidates.push(stops[i-1].map((x,k)=>x+(stops[i][k]-x)*f));
            colors=unique(candidates.flatMap(a=>colors.map(b=>over(a,b))));
            if(colors.length>256)return {reason:'gradient-complexity'};
        }
        return {colors};
    };
    const backgrounds = el => {
        // Find the nearest opaque painted surface; an opaque child covers a
        // parent image. For translucent surfaces compose outward then inward.
        const chain=[];
        for(let n=el;n;n=n.parentElement){
            const s=getComputedStyle(n),c=color(s.backgroundColor);
            chain.push(s);
            if(c&&c[3]===1&&Number(s.opacity)===1&&s.mixBlendMode==='normal'&&s.filter==='none')break;
        }
        let colors=[[255,255,255,1]];
        for(const s of chain.reverse()){
            const v=paint(s,colors);
            if(!v.colors)return v;
            colors=v.colors;
        }
        // Existing brush markers are not full button backgrounds. Record
        // their color independently; do not silently substitute the page.
        const ps=getComputedStyle(el,'::before');
        if(ps.content!=='none'&&ps.content!=='normal'&&Number(ps.opacity)>.01){
            const marker=color(ps.backgroundColor);
            if(marker&&marker[3]>0)return {reason:'marker-geometry',marker:ps.backgroundColor,markerUnder:colors};
            if(ps.backgroundImage!=='none')return {reason:'pseudo-image'};
        }
        return {colors,gradient:chain.some(s=>s.backgroundImage!=='none')};
    };
    const contrast = (a,b) => {
        const x=lum(over(a,b)),y=lum(b);
        return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);
    };
    const rectData = r => ({x:r.x,y:r.y,width:r.width,height:r.height});
    const markerEvidence = (el,bg,fg) => {
        const p=getComputedStyle(el,'::before'),r=el.getBoundingClientRect();
        const textRects=[];
        const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
        for(let n=walker.nextNode();n;n=walker.nextNode()){
            if(!n.textContent.trim())continue;
            const range=document.createRange();range.selectNodeContents(n);
            for(const q of range.getClientRects())if(q.width&&q.height)textRects.push(rectData(q));
        }
        const ancestorEffects=[];
        for(let n=el;n;n=n.parentElement){
            const q=getComputedStyle(n);
            if(q.transform!=='none'||Number(q.opacity)!==1||q.filter!=='none'||
                (q.backdropFilter&&q.backdropFilter!=='none')||(q.webkitBackdropFilter&&q.webkitBackdropFilter!=='none')||
                /hidden|clip|auto|scroll/.test(q.overflowX))
                ancestorEffects.push({tag:n.tagName,cls:n.className.toString().slice(0,100),rect:rectData(n.getBoundingClientRect()),
                    transform:q.transform,opacity:q.opacity,overflowX:q.overflowX,filter:q.filter,backdropFilter:q.backdropFilter||q.webkitBackdropFilter||'none'});
        }
        const marker=color(p.backgroundColor),under=bg.markerUnder||[];
        const ratios=fg&&marker?under.map(b=>contrast(fg,over([marker[0],marker[1],marker[2],marker[3]*Number(p.opacity)],b))):[];
        // A pseudo-element has no DOMRect. Record its resolved dimensions,
        // transform, origin and clipping along with actual glyph-range boxes.
        // Do not turn rectangular bounds into a claim of rounded-pixel coverage.
        return {elementRect:rectData(r),textRects,viewport:{width:innerWidth,height:innerHeight},
            ancestorEffects,marker:{color:p.backgroundColor,opacity:Number(p.opacity),position:p.position,
                left:p.left,right:p.right,top:p.top,bottom:p.bottom,width:p.width,height:p.height,
                transform:p.transform,origin:p.transformOrigin,clipPath:p.clipPath,borderRadius:p.borderRadius,zIndex:p.zIndex},
            markerRatioBound:ratios.length?Math.min(...ratios):null};
    };
    const checkboxEvidence = el => {
        if(!el.matches('.shursh-checkbox input[type=checkbox]'))return null;
        const label=el.closest('.shursh-checkbox'),mark=label?.querySelector('.shursh-checkbox-mark');
        if(!mark)return null;
        const r=mark.getBoundingClientRect(),s=getComputedStyle(mark),bg=backgrounds(label);
        const fill=color(s.backgroundColor),border=color(s.borderTopColor);
        const icon=mark.querySelector('svg'),iconStyle=icon?getComputedStyle(icon):null;
        const stroke=iconStyle?color(iconStyle.stroke):null;
        const focus=el.matches(':focus-visible'),outline=color(s.outlineColor);
        const applicable=!!(r.width&&r.height&&s.visibility==='visible'&&s.display!=='none'&&
            fill&&border&&fill[3]===1&&border[3]===1&&bg.colors&&
            Number(s.opacity)===1&&parseFloat(s.borderTopWidth)>0&&s.borderTopStyle!=='none');
        const pairs=applicable?{
            borderOutside:Math.min(...bg.colors.map(b=>contrast(border,b))),
            borderInside:contrast(border,fill),
            ...(el.checked&&stroke&&iconStyle&&Number(iconStyle.opacity)===1?{check:contrast(stroke,fill)}:{}),
            ...(focus&&outline&&s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0?{focus:Math.min(...bg.colors.map(b=>contrast(outline,b)))}:{})
        }:{};
        const complete=applicable&&(!el.checked||Object.hasOwn(pairs,'check'))&&(!focus||Object.hasOwn(pairs,'focus'));
        const ratio=complete?Math.min(...Object.values(pairs)):null;
        return {label:label.innerText.trim().slice(0,100),tag:'INPUT',cls:el.className.toString().slice(0,150),
            color:s.borderTopColor,background:bg.colors?.[0]??null,ratio,minimum:3,method:'non-text-checkbox',
            reason:complete?null:'control-compositing-or-geometry',detail:null,marker:null,
            status:el.disabled?'disabled':ratio===null?'review':ratio>=3?'pass':'fail',
            control:{checked:el.checked,focus,rect:rectData(r),fill:s.backgroundColor,border:s.borderTopColor,
                borderWidth:s.borderTopWidth,stroke:iconStyle?.stroke??null,outline:s.outlineColor,pairs}};
    };
    const result=[];
    const selector='h1,h2,h3,h4,h5,h6,p,label,button,a,input,textarea,select,th,td,small,strong,summary,[role=button],.note,.section-label';
    for(const el of root.querySelectorAll(selector)){
        const rect=el.getBoundingClientRect(),s=getComputedStyle(el);
        if(!rect.width||!rect.height||s.visibility!=='visible'||s.display==='none'||el.closest('[hidden],[aria-hidden=true]'))continue;
        const control=checkboxEvidence(el);
        if(control){result.push(control);continue;}
        // A disabled control is exempt from the numeric WCAG gate, but still
        // receives a report row. Use direct text for nested containers.
        const direct=[...el.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent).join(' ').trim();
        const label=(direct||((el.matches('button,a,label,summary,[role=button],td,th'))?el.innerText:'')||el.value||el.placeholder||el.getAttribute('aria-label')||'').trim().slice(0,100);
        if(!label)continue;
        const fg=color(s.color),bg=backgrounds(el);
        const ratio=fg&&bg.colors?Math.min(...bg.colors.map(b=>{const a=lum(over(fg,b)),z=lum(b);return (Math.max(a,z)+.05)/(Math.min(a,z)+.05);})):null;
        const large=parseFloat(s.fontSize)>=24||(parseFloat(s.fontSize)>=18.667&&parseInt(s.fontWeight)>=700);
        const minimum=large?3:4.5;
        result.push({label,tag:el.tagName,cls:el.className.toString().slice(0,150),color:s.color,background:bg.colors?.[0]??null,
            ratio,minimum,method:bg.gradient?'gradient-bound':'solid',reason:bg.reason??null,detail:bg.detail??null,marker:bg.marker??null,
            status:el.disabled?'disabled':ratio===null?'review':ratio>=minimum?'pass':'fail',
            ...(bg.reason==='marker-geometry'||(bg.reason==='compositing'&&el.matches('a,button'))?{geometry:markerEvidence(el,bg,fg)}:{})});
    }
    return result;
}
