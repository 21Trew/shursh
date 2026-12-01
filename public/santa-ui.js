/* Santa wishlist cards and scoped chats. Uses existing Shursh UI functions. */
'use strict';
function gameWishCard(w,source='own'){
 const mine=source==='own';
 const image=w.image_data?'<img src="'+attr(w.image_data)+'" alt="'+attr(w.title)+'" loading="lazy" decoding="async">': '<div class="game-gift-placeholder">'+artFor(w)+'</div>';
 const actions=mine?'<div class="game-gift-overlay-actions"><button type="button" class="btn btn-soft" data-action="edit-game-gift" data-id="'+w.id+'" aria-label="Изменить подарок" title="Изменить">'+ico('edit')+'</button>'+
  '<button type="button" class="btn btn-soft" data-action="delete-game-gift" data-id="'+w.id+'" aria-label="Удалить подарок" title="Удалить">'+ico('trash')+'</button></div>':'';
 return '<article class="wish-card game-gift-card" data-render-key="game-gift:'+attr(source)+':'+attr(w.id)+'">'+
  '<button type="button" class="card-hitarea game-gift-primary" data-action="show-game-gift" data-id="'+w.id+'" data-source="'+source+'" aria-label="Подробнее о подарке '+attr(w.title)+'">'+
  '<div class="wish-image">'+image+'</div>'+
  '<div class="wish-content"><h3>'+esc(w.title)+'</h3></div></button>'+
  actions+'</article>';
}
function wishesMarkup(wishes,source='own'){
 if(!wishes?.length)return '<span class="muted note">Пока нет подарков. Добавь конкретные идеи и пожелания</span>';
 return '<div class="game-gifts-carousel"><div class="game-gifts-toolbar"><span class="note">'+
  ruCount(wishes.length,'подарок','подарка','подарков')+'</span>'+
  (wishes.length>1?'<div class="game-gifts-arrows" hidden><button class="btn btn-soft btn-small" type="button" data-action="scroll-game-gifts" data-direction="prev" aria-label="Предыдущие подарки">'+ico('back')+'</button><button class="btn btn-soft btn-small" type="button" data-action="scroll-game-gifts" data-direction="next" aria-label="Следующие подарки">'+ico('arrow')+'</button></div>':'')+
  '</div><div class="game-gifts-track" tabindex="0" role="region" aria-label="Подарки — горизонтальная лента">'+
  wishes.map(w=>gameWishCard(w,source)).join('')+'</div></div>';
}
const gameGiftDisposers=new Map();
function disposeGameGiftOverflow(){for(const entry of gameGiftDisposers.values())entry.dispose();gameGiftDisposers.clear();}
function setupGameGiftOverflow(root=document){
 for(const [track,entry] of gameGiftDisposers)if(!track.isConnected||!track.closest('.game-gifts-carousel')?.querySelector('.game-gifts-arrows')){entry.dispose();gameGiftDisposers.delete(track);}
 root.querySelectorAll('.game-gifts-carousel').forEach(carousel=>{
  const track=carousel.querySelector('.game-gifts-track'),arrows=carousel.querySelector('.game-gifts-arrows');
  if(!track||!arrows)return;
  const previous=gameGiftDisposers.get(track);
  if(previous){previous.refresh();return;}
  let frame=0,disposed=false;
  const observed=new Set();
  const update=()=>{
   frame=0;if(disposed||!track.isConnected)return;
   const controls=carousel.querySelector('.game-gifts-arrows');if(!controls)return;
   const max=Math.max(0,track.scrollWidth-track.clientWidth);
   if(controls.hidden!==(max<=3))controls.hidden=max<=3;
   const back=controls.querySelector('[data-direction="prev"]'),next=controls.querySelector('[data-direction="next"]');
   const atStart=max<=3||track.scrollLeft<=2,atEnd=max<=3||track.scrollLeft>=max-2;
   if(back&&back.disabled!==atStart)back.disabled=atStart;
   if(next&&next.disabled!==atEnd)next.disabled=atEnd;
  };
  const queue=()=>{if(!disposed&&!frame)frame=requestAnimationFrame(update);};
  const observer=typeof ResizeObserver==='function'?new ResizeObserver(queue):null;
  observer?.observe(track);
  const refresh=()=>{
   const children=new Set(track.children);
   for(const node of observed)if(!children.has(node)){observer?.unobserve(node);observed.delete(node);}
   for(const node of children)if(!observed.has(node)){observer?.observe(node);observed.add(node);}
   queue();
  };
  track.addEventListener('scroll',queue,{passive:true});
  gameGiftDisposers.set(track,{refresh,dispose:()=>{disposed=true;observer?.disconnect();observed.clear();track.removeEventListener('scroll',queue);if(frame)cancelAnimationFrame(frame);}});
  refresh();
  if(document.fonts?.ready)void document.fonts.ready.then(queue);
 });
}
async function refreshGameOwnWishes(state){
 if(!state||activeGameContext!==state)return;
 const root=document.querySelector('.my-wishes-list');
 if(!root)return;
 const result=await api(state.base+(state.base.startsWith('/api/santas/')?'/my-wishes':'/wishes'));
 if(!root.isConnected||activeGameContext!==state)return;
 const wishes=result.wishes||[];
 const scrollY=window.scrollY,trackX=root.querySelector('.game-gifts-track')?.scrollLeft||0;
 state.own=wishes;
 if(!state.memberView&&loadedSanta?.event.id===state.event.id)loadedSanta.my_wishes=wishes;
 // Arrow visibility and disabled state are derived from live geometry.
 patchRenderedMarkup(root,wishesMarkup(wishes),next=>{
  const oldArrows=root.querySelector('.game-gifts-arrows'),newArrows=next.querySelector('.game-gifts-arrows');
  if(oldArrows&&newArrows){
   newArrows.hidden=oldArrows.hidden;
   for(const button of newArrows.querySelectorAll('[data-direction]')){
    const prior=oldArrows.querySelector('[data-direction="'+button.dataset.direction+'"]');
    if(prior)button.disabled=prior.disabled;
   }
  }
 });
 setupGameGiftOverflow(root);
 const track=root.querySelector('.game-gifts-track');if(track&&Math.abs(track.scrollLeft-trackX)>1)track.scrollLeft=trackX;
 if(Math.abs(window.scrollY-scrollY)>1)window.scrollTo({top:scrollY,behavior:'instant'});
}
function gameGiftDetailImage(gift){
 return gift.image_data?'<img class="gift-dialog-image" src="'+attr(gift.image_data)+'" alt="'+attr(gift.title)+'" draggable="false">':
  '<div class="gift-dialog-fallback" role="img" aria-label="Фото подарка не добавлено">'+artFor(gift)+'</div>';
}
function patchGiftGallery(layout,markup){
 const next=layout.cloneNode(false);next.innerHTML=markup;
 const selector='.gift-gallery-preview-art,.gift-dialog-media';
 const slots=[...layout.querySelectorAll(selector)],targets=[...next.querySelectorAll(selector)];
 const previous=slots.map(slot=>slot.firstElementChild),desired=targets.map(slot=>slot.firstElementChild);
 const same=(a,b)=>a&&b&&(a.isEqualNode(b)||(a.matches('img')&&b.matches('img')&&a.className===b.className&&a.getAttribute('src')===b.getAttribute('src')));
 const used=new Set(),chosen=desired.map((node,i)=>{
  if(same(previous[i],node)){used.add(previous[i]);return previous[i];}
  return null;
 });
 for(let i=0;i<desired.length;i++){
  if(chosen[i])continue;
  const match=previous.find(node=>!used.has(node)&&same(node,desired[i]));
  if(match){used.add(match);chosen[i]=match;}
 }
 // Reuse art across slots without replacing the controls, counter or copy.
 for(let i=0;i<slots.length;i++){
  const node=chosen[i]||desired[i]?.cloneNode(true);
  if(node&&slots[i].firstElementChild!==node)slots[i].replaceChildren(node);
 }
 patchOwnerNode(layout,next);
}
function showGameWishDetails(el){
 const state=activeGameContext;if(!state)return;
 const source=el.dataset.source==='recipient'?'recipient':'own';
 const gifts=(source==='recipient'?state.recipient:state.own)||[];
 let index=gifts.findIndex(w=>Number(w.id)===Number(el.dataset.id));
 if(index<0)return;
 const mine=source==='own',count=gifts.length,multiple=count>1;
 const wrap=i=>(i+count)%count;
 function preview(dir){
  const g=gifts[wrap(index+dir)],direction=dir<0?'prev':'next';
  return '<button type="button" class="gift-gallery-peek gift-gallery-'+direction+'" data-gallery-step="'+dir+'" aria-label="'+(dir<0?'Предыдущий подарок: ':'Следующий подарок: ')+attr(g.title)+'"><span class="gift-gallery-preview-art" aria-hidden="true">'+gameGiftDetailImage(g)+'</span><span class="gift-gallery-arrow">'+ico(dir<0?'back':'arrow')+'</span></button>';
 }
 function content(){
  const gift=gifts[index],image='<div class="gift-dialog-media">'+gameGiftDetailImage(gift)+'</div>';
  const media=multiple?'<div class="gift-gallery" role="region" aria-label="Галерея подарков">'+preview(-1)+image+preview(1)+'<p class="gift-gallery-count" aria-live="polite">'+(index+1)+' / '+count+'</p></div>':image;
  const description=gift.description?'<div class="gift-dialog-description" data-render-key="gift-description"><strong>Комментарий</strong><p>'+esc(gift.description)+'</p></div>':'';
  const store=gift.shop_url?'<a class="btn btn-soft" data-render-key="gift-store" href="'+attr(gift.shop_url)+'" target="_blank" rel="noopener noreferrer">В магазин '+ico('external')+'</a>':'';
  const edit=mine?'<button type="button" class="gift-dialog-edit" data-render-key="gift-edit" data-action="edit-game-gift" data-id="'+gift.id+'" aria-label="Изменить подарок" data-tooltip="Изменить">'+ico('edit',20)+'</button>':'';
  return (multiple?'':edit)+media+'<div class="gift-dialog-copy">'+(multiple?edit:'')+'<div class="gift-dialog-price" data-render-key="gift-price">'+money(gift.price_cents,gift.currency)+'</div>'+description+store+'</div>';
 }
 modal({title:gifts[index].title,size:multiple?'gift-deck':'normal',content:'<div class="gift-dialog-layout'+(multiple?' gift-gallery-layout':'')+'">'+content()+'</div>',footer:'<div class="gift-dialog-footer"><button type="button" class="btn btn-dark" data-close>Закрыть</button></div>'});
 const dialog=modalRoot.querySelector('.modal');if(!dialog)return;
 dialog.classList.add('gift-details-modal');if(!multiple)return;
 dialog.classList.add('gift-deck-modal');
 const layout=dialog.querySelector('.gift-dialog-layout');
 function step(dir){
  if(![-1,1].includes(dir))return;
  if(activeGameContext!==state||!dialog.isConnected||dialog.closest('[inert]'))return;
  const focusInside=layout.contains(document.activeElement);
  const focused=document.activeElement?.closest('[data-gallery-step]')?.dataset.galleryStep;
  index=wrap(index+dir);
  const gift=gifts[index];dialog.setAttribute('aria-label',gift.title);
  dialog.querySelector('.modal-fixed-header h2').textContent=gift.title;
  // Reuse already decoded adjacent images. Keep the modal, header and footer
  // mounted and avoid a blank frame while switching between image cards.
  patchGiftGallery(layout,content());
  const scroller=dialog.querySelector('.modal-scroll-area');if(scroller)scroller.scrollTop=0;
  if(focused)layout.querySelector('[data-gallery-step="'+focused+'"]')?.focus({preventScroll:true});
  else if(focusInside)dialog.focus({preventScroll:true});
  const deck=layout.querySelector('.gift-gallery');
  if(!motionReduced()&&deck?.animate){
   deck.querySelector('.gift-dialog-media')?.animate([{opacity:.82,transform:'translateX('+(dir*24)+'px) scale(.985)'},{opacity:1,transform:'translateX(0) scale(1)'}],{duration:220,easing:'cubic-bezier(.2,.7,.2,1)'});
   for(const side of deck.querySelectorAll('.gift-gallery-preview-art'))side.animate([{opacity:.75,transform:'translateX('+(dir*10)+'px)'},{opacity:1,transform:'translateX(0)'}],{duration:220,easing:'ease-out'});
  }
 }
 let suppressClickUntil=0;
 function swipe(dx,dy){if(Math.abs(dx)<=50||Math.abs(dx)<=Math.abs(dy)*1.7)return false;suppressClickUntil=Date.now()+350;step(dx<0?1:-1);return true;}
 dialog.addEventListener('click',e=>{const button=e.target.closest('[data-gallery-step]');if(button){e.preventDefault();if(e.detail>0&&Date.now()<suppressClickUntil)return;step(Number(button.dataset.galleryStep));}});
 dialog.tabIndex=-1;dialog.focus({preventScroll:true});
 dialog.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){if(e.target.matches('input,textarea,select,[contenteditable]'))return;e.preventDefault();step(e.key==='ArrowLeft'?-1:1);}});
 let touch=null;
 dialog.addEventListener('touchstart',e=>{
  touch=null;if(e.touches.length!==1||!e.target.closest('.gift-gallery'))return;
  const t=e.touches[0];touch={id:t.identifier,x:t.clientX,y:t.clientY};
 },{passive:true});
 dialog.addEventListener('touchcancel',()=>{touch=null;},{passive:true});
 dialog.addEventListener('touchend',e=>{
  const start=touch;touch=null;if(!start)return;
  const t=[...e.changedTouches].find(t=>t.identifier===start.id);if(!t)return;
  const dx=t.clientX-start.x,dy=t.clientY-start.y;
  swipe(dx,dy);
 },{passive:true});
 let drag=null;
 dialog.addEventListener('pointerdown',e=>{
  if(e.pointerType==='touch'||e.button!==0||!e.isPrimary||!e.target.closest('.gift-gallery'))return;
  drag={id:e.pointerId,x:e.clientX,y:e.clientY};
 });
 dialog.addEventListener('pointercancel',()=>{drag=null;});
 dialog.addEventListener('pointerup',e=>{
  if(!drag||e.pointerId!==drag.id)return;
  const start=drag;drag=null;swipe(e.clientX-start.x,e.clientY-start.y);
 });
 dialog.addEventListener('pointerleave',()=>{drag=null;});
 let wheelTime=0,wheelDelta=0,wheelStepped=false;
 dialog.addEventListener('wheel',e=>{
  if(!e.target.closest('.gift-gallery')||e.ctrlKey||Math.abs(e.deltaX)<=Math.abs(e.deltaY)*1.7)return;
  e.preventDefault();
  const now=Date.now();if(now-wheelTime>220){wheelDelta=0;wheelStepped=false;}wheelTime=now;
  if(wheelStepped)return;
  wheelDelta+=e.deltaX*(e.deltaMode===1?16:e.deltaMode===2?innerWidth:1);
  if(Math.abs(wheelDelta)>50){wheelStepped=true;step(wheelDelta>0?1:-1);}
 },{passive:false});
}
async function smallGamePhoto(file){
 return compressToWebp(file,{maxDimension:780,maxBytes:235000,maxSourceBytes:12000000});
}
function gameGiftModal(edit=null){
 const state=activeGameContext;if(!state)return;
 const gift=edit||{},isEdit=!!edit;
 const budget=gift.price_cents==null?'':String(gift.price_cents/100);
 modal({title:isEdit?'Редактировать желание':'Добавить желание',
   subtitle:'Как в обычном вишлисте: добавь ссылку, фотографию, цену и уточни, какие подарки подойдут',
   content:field('Ссылка на товар (необязательно)','shop_url','https://...','url',gift.shop_url||'')+
   '<p class="field-hint">Сохраним ссылку, а название, цену и фото можно указать самостоятельно</p>'+
   field('Что хочется?','title','Например, настольная игра','text',gift.title||'',true,'maxlength="130"')+
   textArea('Комментарий','description','Размер, цвет, модель, особенности',gift.description||'')+
   field('Ориентировочная цена','price','Например, 1500','number',budget,false,'min="0" step="0.01"')+
   '<div class="field"><label for="game-gift-photo">Фотография (необязательно)</label>'+
   '<div class="file-picker"><input id="game-gift-photo" name="image" type="file" accept="image/png,image/jpeg,image/webp,image/heic,image/heif,.heic,.heif">'+
   '<div class="field-hint">JPG, PNG, WebP или HEIC до 12 МБ</div></div></div>'+
   (isEdit&&gift.image_data?'<label class="switch-label"><input type="checkbox" id="game-gift-remove-photo"> Удалить фотографию</label>':''),
   submitLabel:isEdit?'Сохранить':'Добавить желание',
   onSubmit:async form=>{
    const data=readForm(form);
    delete data.image;
    const file=form.querySelector('#game-gift-photo')?.files?.[0];
    if(file)data.image_data=await smallGamePhoto(file);
    else if(form.querySelector('#game-gift-remove-photo')?.checked)data.image_data=null;
    else if(!isEdit)data.image_data=null;
    const url=state.base+(state.base.startsWith('/api/santas/')?'/my-wishes':'/wishes')+(isEdit?'/'+gift.id:'');
    await api(url,{method:isEdit?'PATCH':'POST',body:data});
    notice(isEdit?'Подарок обновлён':'Подарок добавлен');
    await refreshGameOwnWishes(state);
   }});
 fixWishModalLayout();
  const desc=modalRoot.querySelector('#fld-description');if(desc)desc.maxLength=800;
}
function setupSantaBoard(state){
 const grid=document.querySelector('.santa-detail-layout');if(!grid||!grid.parentElement)return;
 const main=grid.parentElement,defaultOrder=['progress','participants','event','memory','wishes','exclusions','recipient','link','chat'];
 const cards=new Map([...main.querySelectorAll('[data-santa-block]')].map(card=>[card.dataset.santaBlock,card]));
 if(!cards.has('participants')||!cards.has('progress'))return;
 const order=defaultOrder.filter(id=>cards.has(id)),wideDefault=order.filter(id=>id==='progress'||id==='chat');
 const identity=state.currentUserId?'u:'+state.currentUserId:'g:'+state.memberId;
 const key='shursh-santa-layout-v1:'+identity+':'+state.event.id;
 const defaults=()=>({order:[...order],wide:[...wideDefault]});
 const normalize=value=>{
  if(!value||!Array.isArray(value.order)||!Array.isArray(value.wide))return defaults();
  const valid=ids=>[...new Set(ids.filter(id=>typeof id==='string'&&cards.has(id)))];
  const saved=valid(value.order);return {order:[...saved,...order.filter(id=>!saved.includes(id))],wide:[...new Set([...valid(value.wide),...wideDefault.filter(id=>!saved.includes(id))])]};
 };
 let saved=defaults();try{saved=normalize(JSON.parse(localStorage.getItem(key)));}catch(_){}
 let layout=normalize(saved),editing=false,drag=null,frame=0,disposed=false;
 const toolbar=document.createElement('div');toolbar.className='santa-board-toolbar';
 toolbar.innerHTML='<button type="button" class="btn btn-soft btn-small" data-board-edit aria-expanded="false">Настроить расположение</button><div class="santa-board-actions" data-board-actions hidden><button type="button" class="btn btn-dark btn-small" data-board-save>Готово</button><button type="button" class="btn btn-soft btn-small" data-board-cancel>Отмена</button><button type="button" class="btn btn-soft btn-small" data-board-reset>Сбросить</button></div><p class="note" data-board-hint hidden>Перетащи блок за ручку или используй стрелки на клавиатуре. Ширину можно изменить отдельно.</p><span class="sr-only" role="status" data-board-status></span>';
 const oldColumns=[...grid.children];main.insertBefore(toolbar,grid);grid.dataset.santaBoard='';
 const labels={progress:'Прогресс игры',participants:'Участники',event:'О событии',wishes:'Мои пожелания',exclusions:'Исключения',recipient:'Жеребьёвка и получатель',memory:'Фото на память',link:'Личная ссылка',chat:'Чаты игры'};
 const controls=new Map();
 for(const id of order){const card=cards.get(id);const bar=document.createElement('div');bar.className='santa-board-card-tools';bar.hidden=true;
  const handle=document.createElement('button');handle.type='button';handle.className='btn btn-soft btn-small santa-board-handle';handle.dataset.boardHandle=id;handle.setAttribute('aria-label','Переместить: '+labels[id]);handle.title='Перетащить или нажать стрелки';handle.textContent='⠿ Переместить';
  const width=document.createElement('button');width.type='button';width.className='btn btn-soft btn-small santa-board-width';width.dataset.boardWidth=id;width.setAttribute('aria-label','На всю ширину: '+labels[id]);width.textContent='На всю ширину';
  bar.append(handle,width);card.prepend(bar);controls.set(id,{bar,handle,width});
 }
 for(const id of order)grid.append(cards.get(id));
 for(const col of oldColumns)if(!col.children.length)col.remove();
 const edit=toolbar.querySelector('[data-board-edit]'),actions=toolbar.querySelector('[data-board-actions]'),hint=toolbar.querySelector('[data-board-hint]'),status=toolbar.querySelector('[data-board-status]');
 const announce=value=>{status.textContent=value;};
 const apply=()=>{
  for(let i=0;i<layout.order.length;i++){const card=cards.get(layout.order[i]);if(grid.children[i]!==card)grid.insertBefore(card,grid.children[i]||null);}
  for(const id of layout.order){const full=layout.wide.includes(id);cards.get(id).dataset.wide=String(full);controls.get(id).width.setAttribute('aria-pressed',String(full));}
 };
 const setEditing=value=>{editing=value;grid.classList.toggle('is-board-editing',value);edit.hidden=value;edit.setAttribute('aria-expanded',String(value));actions.hidden=!value;hint.hidden=!value;for(const c of controls.values())c.bar.hidden=!value;};
 const move=(id,to)=>{
  const from=layout.order.indexOf(id);if(from<0||to<0||to>=layout.order.length||to===from)return;
  layout.order.splice(from,1);layout.order.splice(to,0,id);apply();controls.get(id).handle.focus({preventScroll:true});announce(labels[id]+': позиция '+(to+1)+' из '+layout.order.length);
 };
 const hit=()=>{if(!drag)return;const card=document.elementFromPoint(drag.x,drag.y)?.closest('[data-santa-block]');const id=card?.parentElement===grid?card.dataset.santaBlock:null;const next=id!==drag.id&&cards.has(id)?id:null;
  if(drag.target!==next){if(drag.target)cards.get(drag.target).removeAttribute('data-board-drop');drag.target=next;if(next)cards.get(next).dataset.boardDrop='';}
 };
 const tick=()=>{frame=0;if(!drag?.moved||disposed)return;const top=Math.max(0,document.querySelector('.site-header')?.getBoundingClientRect().bottom||0);const edge=64;
  const dy=drag.y<top+edge?-Math.min(18,Math.max(0,(top+edge-drag.y)/4)):drag.y>innerHeight-edge?Math.min(18,(drag.y-innerHeight+edge)/4):0;
  if(dy)window.scrollBy({top:dy,behavior:'instant'});hit();frame=requestAnimationFrame(tick);
 };
 const end=commit=>{if(!drag)return;const {id,target,handle,pointer,moved}=drag;drag=null;cancelAnimationFrame(frame);frame=0;cards.get(id).removeAttribute('data-board-drag');if(target)cards.get(target).removeAttribute('data-board-drop');if(handle.hasPointerCapture(pointer))handle.releasePointerCapture(pointer);if(commit&&moved&&target)move(id,layout.order.indexOf(target));};
 const down=e=>{const handle=e.target.closest('[data-board-handle]');if(!editing||!handle||!grid.contains(handle)||drag||!e.isPrimary||e.button!==0)return;e.preventDefault();handle.focus({preventScroll:true});drag={id:handle.dataset.boardHandle,handle,pointer:e.pointerId,x:e.clientX,y:e.clientY,startX:e.clientX,startY:e.clientY,moved:false,target:null};handle.setPointerCapture(e.pointerId);};
 const motion=e=>{if(!drag||e.pointerId!==drag.pointer)return;drag.x=e.clientX;drag.y=e.clientY;if(!drag.moved&&Math.hypot(drag.x-drag.startX,drag.y-drag.startY)>=6){drag.moved=true;cards.get(drag.id).dataset.boardDrag='';frame=requestAnimationFrame(tick);}if(drag.moved){e.preventDefault();hit();}};
 const up=e=>{if(drag&&e.pointerId===drag.pointer){drag.x=e.clientX;drag.y=e.clientY;hit();end(true);}};
 const cancel=e=>{if(drag&&e.pointerId===drag.pointer)end(false);};
 const keyboard=e=>{const handle=e.target.closest('[data-board-handle]');if(!editing||!handle)return;const id=handle.dataset.boardHandle,i=layout.order.indexOf(id),to={ArrowLeft:i-1,ArrowUp:i-1,ArrowRight:i+1,ArrowDown:i+1,Home:0,End:layout.order.length-1}[e.key];if(to!==undefined){e.preventDefault();end(false);move(id,to);}else if(e.key==='Escape'){e.preventDefault();end(false);}};
 const toggle=e=>{const button=e.target.closest('[data-board-width]');if(!editing||!button)return;const id=button.dataset.boardWidth;if(layout.wide.includes(id))layout.wide=layout.wide.filter(x=>x!==id);else layout.wide.push(id);apply();};
 edit.addEventListener('click',()=>{layout=normalize(saved);setEditing(true);apply();controls.get(layout.order[0]).handle.focus({preventScroll:true});});
 toolbar.querySelector('[data-board-save]').addEventListener('click',()=>{end(false);saved=normalize(layout);let stored=true;try{localStorage.setItem(key,JSON.stringify(saved));}catch(_){stored=false;}setEditing(false);edit.focus({preventScroll:true});if(!stored)notice('Расположение сохранено только до обновления страницы',true);else announce('Расположение сохранено');});
 toolbar.querySelector('[data-board-cancel]').addEventListener('click',()=>{end(false);layout=normalize(saved);apply();setEditing(false);edit.focus({preventScroll:true});});
 toolbar.querySelector('[data-board-reset]').addEventListener('click',()=>{end(false);layout=defaults();apply();announce('Восстановлено исходное расположение');});
 grid.addEventListener('pointerdown',down);grid.addEventListener('pointermove',motion);grid.addEventListener('pointerup',up);grid.addEventListener('pointercancel',cancel);grid.addEventListener('lostpointercapture',cancel);grid.addEventListener('keydown',keyboard);grid.addEventListener('click',toggle);
 apply();setEditing(false);
 gameLifecycleCleanup.push(()=>{disposed=true;end(false);grid.removeEventListener('pointerdown',down);grid.removeEventListener('pointermove',motion);grid.removeEventListener('pointerup',up);grid.removeEventListener('pointercancel',cancel);grid.removeEventListener('lostpointercapture',cancel);grid.removeEventListener('keydown',keyboard);grid.removeEventListener('click',toggle);});
}

function setupGameChat(state){
 const root=document.querySelector('#game-chat');if(!root)return;
 let room='general',displayedRoom=null,displayedRevision=-1,disposed=false,delay=15000;
 const controller=new AbortController(),rooms=new Map(),inflight=new Map();
 const list=root.querySelector('.game-chat-messages'),tabs=[...root.querySelectorAll('[data-chat-room]')];
 const alive=()=>!disposed&&root.isConnected&&activeGameContext===state;
 const syncRoomTabs=()=>{for(const tab of tabs)setAttrIfChanged(tab,'aria-pressed',String(tab.dataset.chatRoom===room));};
 const markup=m=>'<div class="chat-message '+(m.mine?'chat-mine':'')+'" data-message-id="'+attr(m.id)+'"><div class="chat-meta">'+esc(m.author)+'</div><p>'+esc(m.message)+'</p></div>';
 const entryFor=name=>rooms.get(name);
 function merge(name,records,meta={}){
  const before=entryFor(name)||{messages:[],hasOlder:false,fetchedAt:0,revision:0};
  const merged=new Map(before.messages.map(m=>[m.id,m]));
  let changed=meta.hasOlder!==undefined&&meta.hasOlder!==before.hasOlder;
  for(const m of records){const previous=merged.get(m.id);if(!previous||previous.author!==m.author||previous.message!==m.message||previous.mine!==m.mine){merged.set(m.id,m);changed=true;}}
  const entry={...before,...meta,revision:before.revision+(changed?1:0),messages:changed?[...merged.values()].sort((a,b)=>a.id-b.id):before.messages};
  rooms.set(name,entry);return entry;
 }
 function showRoom(name,{bottom=false,prepend=false}={}){
  if(!alive()||name!==room)return;
  const entry=entryFor(name),same=displayedRoom===name;
  const top=list.scrollTop,oldHeight=list.scrollHeight,nearBottom=oldHeight-top-list.clientHeight<48;
  const revision=entry?.revision??-1;
  if(same&&displayedRevision===revision){if(bottom)list.scrollTop=list.scrollHeight;return;}
  if(!same||!entry||!list.querySelector('[data-message-id]')){
   list.innerHTML=entry?
    (entry.hasOlder?'<button type="button" class="btn btn-soft btn-small" data-chat-older>Ранее</button>':'')+
    (entry.messages.length?entry.messages.map(markup).join(''):'<p class="note">Сообщений пока нет. Начни разговор!</p>'):
    '<div class="chat-loading" role="status"><span class="skeleton-bar"></span><span class="skeleton-bar"></span></div>';
  }else{
   // Existing messages keep identity. Only build elements for new/changed IDs.
   let older=list.querySelector('[data-chat-older]');
   if(entry.hasOlder&&!older){older=document.createElement('button');older.type='button';older.className='btn btn-soft btn-small';older.dataset.chatOlder='';older.textContent='Ранее';list.prepend(older);}
   else if(!entry.hasOlder&&older){older.remove();older=null;}
   const existing=new Map([...list.querySelectorAll('[data-message-id]')].map(n=>[n.dataset.messageId,n]));
   let cursor=older?older.nextSibling:list.firstChild;
   for(const m of entry.messages){
    const key=String(m.id);let node=existing.get(key);existing.delete(key);
    if(!node){const template=document.createElement('template');template.innerHTML=markup(m);node=template.content.firstElementChild;}
    else{
     const author=node.querySelector('.chat-meta'),body=node.querySelector('p');
     if(author.textContent!==m.author)author.textContent=m.author;
     if(body.textContent!==m.message)body.textContent=m.message;
     if(node.classList.contains('chat-mine')!==!!m.mine)node.classList.toggle('chat-mine',!!m.mine);
    }
    if(node!==cursor)list.insertBefore(node,cursor);
    cursor=node.nextSibling;
   }
   for(const node of existing.values())node.remove();
  }
  displayedRoom=name;displayedRevision=revision;
  if(entry){
   if(prepend&&same)list.scrollTop=top+list.scrollHeight-oldHeight;
   else if(bottom||!same||nearBottom)list.scrollTop=list.scrollHeight;
  }
 }
 function schedule(){
  if(!alive())return;
  clearTimeout(gameChatTimer);gameChatTimer=null;
  if(!document.hidden)gameChatTimer=setTimeout(async()=>{await load({force:true});schedule();},delay);
 }
 function load({force=false,older=false}={}){
  if(!alive())return Promise.resolve();
  const name=room,existing=entryFor(name);
  if(!force&&!older&&existing&&Date.now()-existing.fetchedAt<12000)return Promise.resolve();
  if(older&&!existing?.hasOlder)return Promise.resolve();
  // An older-page request is not equivalent to a delta poll. Keep one
  // in-flight request per room AND direction, then merge by message ID.
  const requestKey=name+(older?':older':':new');
  if(inflight.has(requestKey))return inflight.get(requestKey);
  const request=(async()=>{
   try{
    const cursor=older?existing?.messages[0]?.id:existing?.cursor;
    const suffix=!isPreview&&cursor?'?'+(older?'before':'after')+'='+cursor:'';
    const result=await api(state.base+'/messages/'+name+suffix,{signal:controller.signal});
    if(!alive()||result.room!==name)return;
    const records=Array.isArray(result.messages)?result.messages:[];
    const latest=entryFor(name);
    const initial=!existing||!suffix;
    const oldCursor=latest?.cursor||0;
    const meta=older?{hasOlder:!!result.has_more}:{
     fetchedAt:Date.now(),cursor:Math.max(oldCursor,...records.map(m=>m.id),0),
     ...(initial?{hasOlder:!!result.has_more}:{}),moreNew:!initial&&!!result.has_more};
    merge(name,records,meta);
    if(name===room){
     showRoom(name,{prepend:older});
     if(!older)delay=records.length?15000:Math.min(60000,delay*2);
    }
   }catch(err){
    if(!alive()||err.name==='AbortError')return;
    delay=Math.min(60000,delay*2);
    if(room===name&&!entryFor(name)){list.innerHTML='<p class="note">Не удалось загрузить сообщения</p><button type="button" class="btn btn-soft btn-small" data-chat-refresh>Повторить</button>';}
   }
  })();
  inflight.set(requestKey,request);
  void request.finally(()=>{
   if(inflight.get(requestKey)===request)inflight.delete(requestKey);
   if(!older&&alive()&&room===name&&entryFor(name)?.moreNew){entryFor(name).moreNew=false;void load({force:true});}
  });
  return request;
 }
 const visibility=()=>{if(!alive())return;if(document.hidden){clearTimeout(gameChatTimer);gameChatTimer=null;}else{delay=15000;void load({force:true}).finally(schedule);}};
 document.addEventListener('visibilitychange',visibility);
 gameLifecycleCleanup.push(()=>{disposed=true;controller.abort();document.removeEventListener('visibilitychange',visibility);rooms.clear();inflight.clear();});
 root.addEventListener('click',ev=>{
  const tab=ev.target.closest('[data-chat-room]');
  if(tab&&tabs.includes(tab)){
   const next=tab.dataset.chatRoom;if(next===room)return;
   room=next;delay=15000;syncRoomTabs();showRoom(room);void load().finally(schedule);
  }
  if(ev.target.closest('[data-chat-refresh]'))void load({force:true}).finally(schedule);
  if(ev.target.closest('[data-chat-older]'))void load({older:true});
 });
 root.querySelector('#game-chat-form').addEventListener('submit',async ev=>{
  ev.preventDefault();const form=ev.currentTarget,button=form.querySelector('button'),data=readForm(form);
  if(!data.message?.trim())return;
  const name=room;button.disabled=true;
  try{
   const sent=await api(state.base+'/messages/'+name,{method:'POST',body:data,signal:controller.signal});
   if(!alive())return;
   form.reset();
   if(sent.message){
    // Do not advance the polling cursor on a local acknowledgement: a
    // concurrent message could have arrived between the GET and POST.
    merge(name,[sent.message]);
    if(room===name)showRoom(name,{bottom:true});
   }
   delay=15000;schedule();
  }catch(err){if(alive()&&err.name!=='AbortError')notice(err.message,true);}
  finally{button.disabled=false;}
 });
 syncRoomTabs();showRoom(room);void load().finally(schedule);
}

/* Small read-only poll: update the roster without reloading game details or
   fetching the private wishlist/image payload. All access is server-checked. */
function santaRosterPerson(p,state){
 const organizer=!!p.is_organizer||(!state.memberView&&p.user_id===state.currentUserId);
 const mine=state.memberView&&p.id===state.memberId;
 const adminActions=!state.memberView&&state.event.status==='open'&&!organizer;
 const profile=!!currentUser&&!!p.user_id;
 return '<div class="person-row" data-person-id="'+attr(p.id)+'"'+(profile?' data-santa-profile="'+attr(p.user_id)+'" role="link" tabindex="0" aria-label="Открыть профиль участника '+attr(p.name)+'"':'')+'><div class="avatar">'+esc(p.name.slice(0,1).toUpperCase())+
  '</div><div class="person-main"><div class="person-topline"><strong class="person-name">'+esc(p.name)+'</strong>'+
  (mine?'<span class="chip">Ты</span>':'')+
  (organizer?'<span class="chip chip-peach organizer-label">Организатор</span>':'')+'</div><small>'+
  ruCount(p.wish_count,'желание','желания','желаний')+'</small></div>'+
  (adminActions?'<div class="person-actions"><button type="button" class="btn btn-soft btn-small" aria-label="Выдать новую личную ссылку" data-tooltip="Выдать новую личную ссылку" data-action="new-player-link" data-id="'+p.id+'">'+ico('link')+'</button>'+
  '<button type="button" class="btn btn-soft btn-small" aria-label="Убрать участника" data-tooltip="Убрать участника" data-action="remove-player" data-id="'+p.id+'">'+ico('trash')+'</button></div>':'')+
  '</div>';
}
/* Santa game progress: server aggregates + viewer's own confirmation only. */
const santaProgressSteps=Object.freeze([
 ['joined','Участники игры','#71966e','<path d="m5 12 4 4L19 6"/>'],
 ['wishes','Указали предпочтения','#b59248','<rect height="16" rx="3" width="18" x="3" y="4"/><circle cx="8.5" cy="9" r="1.7"/><path d="M5.5 15c.4-3 5.6-3 6 0M14 9h4m-4 4h4"/>'],
 ['revealed','Узнали подопечного','#9277ad','<path d="M2 12s3.7-6.5 10-6.5S22 12 22 12s-3.7 6.5-10 6.5S2 12 2 12Z"/><circle cx="12" cy="12" r="2.7"/>'],
 ['sent','Отправили подарок','#ca8068','<path d="m3 4 18 7-8 3-3 7-7-17Zm10 10 8-3M3 4l10 10"/>'],
 ['received','Получили подарок','#739b9d','<rect height="4" rx="1" width="18" x="3" y="8"/><path d="M5 12v8h14v-8M12 8v12M12 8c-6 0-7-5-3-5 2 0 3 3 3 5Zm0 0c6 0 7-5 3-5-2 0-3 3-3 5Z"/>']
]);
function projectSantaProgress(payload){
 const valid=n=>Number.isSafeInteger(n)&&n>=0;
 if(!payload?.progress||!valid(payload.progress.total))return null;
 const p=payload.progress,total=p.total,progress={total};
 for(const [key] of santaProgressSteps)progress[key]=valid(p[key])&&p[key]<=total?p[key]:null;
 const m=payload.my_progress;
 const own=m&&valid(m.revision)&&['sent','received','can_send','can_receive'].every(k=>typeof m[k]==='boolean')?
  {sent:m.sent,received:m.received,revision:m.revision,can_send:m.can_send,can_receive:m.can_receive}:null;
 return {progress,my_progress:own};
}
function initialSantaProgress(participants){
 const total=Array.isArray(participants)?participants.length:0;
 return {progress:{total,joined:null,wishes:null,revealed:null,sent:null,received:null},my_progress:null};
}
function santaProgressInner(value){
 const p=value.progress;
 return `<div class="sp-mascot"><img alt="" aria-hidden="true" width="1254" height="1254" src="${landingArtPrefix}santa-progress.webp" decoding="async"></div><div class="sp-summary"><h2 id="santa-progress-title">Прогресс игры</h2><ol class="sp-steps">${santaProgressSteps.map(([key,label,color,icon])=>{
  const roster=key==='joined',count=roster?p.total:p[key],known=count!==null,determinate=!roster&&known&&p.total>0,done=determinate&&count===p.total;
  const percent=determinate?Math.round(count/p.total*100):null;
  const aria=determinate?`role="progressbar" aria-label="${label}" aria-valuemin="0" aria-valuemax="${p.total}" aria-valuenow="${count}"`:`role="img" aria-label="${label} — ${known?'нет участников':'нет данных'}"`;
  return `<li data-render-key="progress-${key}" class="sp-step${roster?' sp-participants':done?' sp-done':determinate?'':' sp-unknown'}" style="--accent:${color}"><div class="sp-step-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8">${icon}</svg></div><div class="sp-step-content"><div class="sp-step-head"><strong>${label}</strong><span class="sp-count"><b>${known?count:'—'}</b>${roster?'':`<span>/${p.total}</span>`}</span></div>${roster?'':`<div class="sp-step-sub"><div class="sp-track" ${aria}><span style="width:${determinate?count/p.total*100:0}%"></span></div><span class="sp-percent">${percent===null?'—':percent+'%'}</span></div>`}</div></li>`;
 }).join('')}</ol></div>`;
}
function santaProgressControls(state){
 const m=state.progressSnapshot?.my_progress;
 if(!m)return '';
 const locked=state.progressBusy||state.progressNeedsRefresh;
 return ['sent','received'].map(field=>{
  const allowed=m[field==='sent'?'can_send':'can_receive'],on=m[field];
  const label=field==='sent'?(on?'Отменить отметку отправки':'Отметить отправку подарка'):(on?'Отменить отметку получения':'Отметить получение подарка');
  return `<button type="button" class="btn btn-soft btn-small" data-render-key="progress-own-${field}" data-santa-progress-action="${field}" aria-pressed="${on}" aria-disabled="${!!(locked||!allowed)}">${label}</button>`;
 }).join('');
}
function santaProgressMarkup(state){
 const v=state.progressSnapshot;
 if(!v)return '';
 const m=v.my_progress,show=!!m&&state.event.status!=='open';
 return `<section class="postcard santa-progress" data-santa-progress data-render-key="santa-progress" aria-labelledby="santa-progress-title">${santaProgressInner(v)}</section><div class="santa-my-progress" data-santa-progress-controls data-render-key="santa-progress-controls" aria-label="Мои отметки подарков" role="group"${show?'':' hidden'}>${santaProgressControls(state)}</div>`;
}
function patchSantaProgressControls(state){
 const root=document.querySelector('[data-santa-progress-controls]');
 if(!root||activeGameContext!==state||state.progressDisposed)return;
 root.hidden=!state.progressSnapshot?.my_progress||state.event.status==='open';
 patchRenderedMarkup(root,santaProgressControls(state));
}
function acceptSantaProgress(state,payload){
 if(activeGameContext!==state||state.progressDisposed)return false;
 const next=projectSantaProgress(payload),root=document.querySelector('[data-santa-progress]');
 if(!next||!root?.isConnected)return false;
 const prev=state.progressSnapshot;
 // A stale own revision never replaces more recent confirmed UI state.
 if(prev?.my_progress&&next.my_progress&&next.my_progress.revision<prev.my_progress.revision)return false;
 const changed=JSON.stringify(prev)!==JSON.stringify(next),unlock=!!state.progressNeedsRefresh;
 state.progressSnapshot=next;state.progressNeedsRefresh=false;
 if(changed)patchRenderedMarkup(root,santaProgressInner(next));
 if(changed||unlock)patchSantaProgressControls(state);
 return changed;
}
async function changeSantaProgress(state,field){
 if(activeGameContext!==state||state.progressDisposed||state.progressBusy||state.progressNeedsRefresh||!['sent','received'].includes(field))return;
 const own=state.progressSnapshot?.my_progress;
 if(!own||!own[field==='sent'?'can_send':'can_receive'])return;
 // Explicit desired value, not server-side toggle. A single flight per game.
 state.progressEpoch=(state.progressEpoch||0)+1;state.progressBusy=true;
 patchSantaProgressControls(state);
 try{
  const result=await api(state.base+'/progress',{method:'PATCH',body:{field,value:!own[field],revision:own.revision}});
  if(activeGameContext!==state||state.progressDisposed)return;
  const next=projectSantaProgress(result);
  if(!next?.my_progress||next.my_progress[field]===own[field]||next.my_progress.revision<=own.revision)throw new Error('Не удалось подтвердить отметку');
  acceptSantaProgress(state,result);notice('Отметка сохранена');
 }catch(err){
  if(activeGameContext!==state||state.progressDisposed)return;
  // Timeout or conflict may mean the server already committed. No optimistic
  // flip or automatic retry; the next existing roster poll reconciles state.
  state.progressNeedsRefresh=true;notice(err.message||'Не удалось сохранить отметку',true);
 }finally{
  state.progressEpoch=(state.progressEpoch||0)+1;state.progressBusy=false;
  if(activeGameContext===state&&!state.progressDisposed)patchSantaProgressControls(state);
 }
}
document.addEventListener('click',event=>{
 const button=event.target.closest('[data-santa-progress-action]');
 if(!button||!button.isConnected||button.getAttribute('aria-disabled')==='true')return;
 event.preventDefault();const state=activeGameContext;
 if(state)void changeSantaProgress(state,button.dataset.santaProgressAction);
});

function setupSantaRoster(state){
 const root=document.querySelector('[data-santa-roster]');if(!root)return;
 if(gameRosterTimer){clearTimeout(gameRosterTimer);gameRosterTimer=null;}
 const route=state.base+'/roster',controller=new AbortController();
 // Detail and polling projections encode organizer differently. Compare the
 // visible semantics, not the presence of an optional field.
 const rosterSignature=people=>JSON.stringify(people.map(p=>[
  p.id,p.name,p.wish_count,!!p.is_organizer||(!state.memberView&&p.user_id===state.currentUserId),p.user_id??null
 ]));
 let disposed=false,delay=15000,running=false,previous=rosterSignature(state.participants||[]),failures=0;
 const update=async()=>{
  if(disposed||!root.isConnected)return;
  if(document.visibilityState==='hidden'||running)return;
  running=true;
  try{
   const progressEpoch=state.progressEpoch||0;
   const info=await api(route,{signal:controller.signal});
   if(disposed||!root.isConnected||activeGameContext!==state)return;
   failures=0;
   if(info.status!==state.event.status){
    if(state.base.startsWith('/api/santas/'))dropOwnerRead(state.base);
    await render();
    return;
   }
   const progressChanged=!state.progressBusy&&(state.progressEpoch||0)===progressEpoch&&acceptSantaProgress(state,info);
   const signature=rosterSignature(info.participants);
   if(signature===previous){delay=progressChanged?15000:Math.min(60000,delay*2);return;}
   delay=15000;previous=signature;
   const next=root.cloneNode(false);next.innerHTML=info.participants.map(p=>santaRosterPerson(p,state)).join('');patchOwnerNode(root,next);
   document.querySelectorAll('[data-santa-roster-count], [data-santa-event-count]').forEach(node=>{
    node.textContent=String(info.participants.length);
   });
   // An organizer who opened the page alone must be able to draw as soon
   // as the third participant arrives, without refreshing the page.
   const draw=document.querySelector('button[data-action="draw"]');
   if(draw&&info.status==='open')draw.disabled=info.participants.length<3;
   if(!state.memberView&&loadedSanta)loadedSanta.participants=info.participants;
  }catch(err){
   if(disposed||err.name==='AbortError')return;
   failures++;delay=Math.min(60000,delay*2);
   // Polling failure never hides the existing list. Manual actions still work.
   if(failures===3)console.warn('Santa roster refresh unavailable');
  }finally{running=false;}
 };
 const schedule=()=>{if(disposed||!root.isConnected)return;clearTimeout(gameRosterTimer);gameRosterTimer=null;if(!document.hidden)gameRosterTimer=setTimeout(async()=>{await update();schedule();},delay);};
 const visibility=()=>{if(disposed)return;if(document.hidden){clearTimeout(gameRosterTimer);gameRosterTimer=null;}else{delay=15000;void update().finally(schedule);}};
 document.addEventListener('visibilitychange',visibility);
 gameLifecycleCleanup.push(()=>{disposed=true;state.progressDisposed=true;controller.abort();document.removeEventListener('visibilitychange',visibility);});
 schedule();
}

document.addEventListener('click',event=>{const row=event.target.closest('[data-santa-profile]');if(!row||event.target.closest('button,a,input,select,textarea'))return;event.preventDefault();nav('/users/'+row.dataset.santaProfile);});
document.addEventListener('keydown',event=>{if((event.key!=='Enter'&&event.key!==' ')||!event.target.matches('[data-santa-profile]'))return;event.preventDefault();nav('/users/'+event.target.dataset.santaProfile);});
