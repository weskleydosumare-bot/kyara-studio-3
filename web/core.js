export const $=s=>document.querySelector(s);
export function downloadJSON(filename, data) {
 const link = document.createElement('a')
 link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type:'application/json'}))
 link.download = filename
 link.click()
 setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
export const animals=['','Avestruz','Águia','Burro','Borboleta','Cachorro','Cabra','Carneiro','Camelo','Cobra','Coelho','Cavalo','Elefante','Galo','Gato','Jacaré','Leão','Macaco','Porco','Pavão','Peru','Touro','Tigre','Urso','Veado','Vaca'];
export const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const pad=n=>String(n).padStart(2,'0');
export function originalURL(visual, file) {
 return '/media/original/' + encodeURIComponent(file) + '?v=' + encodeURIComponent(visual.Bundle || '')
}
export function originalMedia(visual, file) {
 if (!visual?.OriginalMedia || !visual.Present?.includes(file)) return ''
 return originalURL(visual, file)
}
export function animalImage(group, visual) {
 return originalMedia(visual, 'animal-' + pad(group) + '.png') || '/bichos/' + pad(group) + '.png'
}
export function waitingVideo(data) {
 return originalMedia(data.Visual, 'espera.mp4') || (data.VideoReady ? '/media/kiara.webm' : '')
}
export function bingoSound(visual) {
 return originalMedia(visual, 'bingo.wav') || '/bingo.wav'
}
export function waitingTrack(visual, music) {
 if (music?.ID) return {
  url:'/media/musica?faixa='+encodeURIComponent(music.ID),
  name:music.Name, enabled:music.Enabled, volume:music.Volume
 }
 const url = visual?.Ambient && originalMedia(visual, 'ambiente.wav')
 return url ? {url, name:'Som ambiente do APK', enabled:true, volume:18} : null
}
export const face=g=>`<img class="face" src="/bichos/${pad(g)}.png" alt="${animals[+g]}">`;
export const date=d=>d.split('-').reverse().join('/');
export const key=a=>a.Day+'/'+a.Name;
export function partner(z,s){
 const other=s&&z.Partners?.[key(s)]
 return other?z.Schedule.find(a=>key(a)===other):undefined
}
// O placar pode mostrar uma dupla diferente da prevista na agenda.
export function livePartner(z,slot){
 if(!z.Focus||!slot)return partner(z,slot)
 const id=key(slot), focus=key(z.Focus), pair=z.Pair&&key(z.Pair)
 if(id===focus)return z.Pair||undefined
 if(id===pair)return z.Focus
 const other=partner(z,slot)
 if(other&&key(other)!==focus&&key(other)!==pair)return other
}
export function prizeCount(results,slot){
 const positions=new Set()
 for(const r of results){
  if(r.Day===slot.Day&&r.Name===slot.Name&&Number.isInteger(r.Prize)&&r.Prize>=1&&r.Prize<=7)
   positions.add(r.Prize)
 }
 return positions.size
}
export const time=a=>Date.parse(a.Day+'T'+a.Time+':00-03:00');
export const guess=g=>g.Kind=='Grupo'?animals[+g.Value]:g.Value.replaceAll('-',' · ');
export const guessScope=(g,r)=>!(g.Slot&&g.Slot!==r.Name||g.Time&&g.Time!==r.Time||g.Game==='LOOK'&&!r.Name.startsWith('LOOK')||g.Game==='FEDERAL'&&r.Name!=='FEDERAL'||g.Game==='RIO'&&(r.Name.startsWith('LOOK')||r.Name==='FEDERAL'));
export const guessGroup=g=>g.Kind==='Grupo'?+g.Value:['Dezena','Centena','Milhar'].includes(g.Kind)?Math.floor(((+g.Value.slice(-2)||100)-1)/4)+1:0;
export const guessLine=g=>[g.Slot||[g.Game,g.Time].filter(Boolean).join(' '),g.Kind==='Grupo'||g.Kind.startsWith('Dupla')||g.Kind.startsWith('Terno')?g.Kind:'',g.Value].filter(Boolean).join(' ');
export const count=(a,now)=>{if(!a)return '––:––:––';let s=Math.max(0,Math.ceil((time(a)-now)/1000));return [Math.floor(s/3600),Math.floor(s/60)%60,s%60].map(pad).join(':')};
export const brand=`<div class="brand"><svg viewBox="0 0 42 42" aria-hidden="true"><path fill="#2ce4c0" d="M7 4h10v13L29 4h12L23 22l-6 6v10H7z"/><path fill="#ffc856" d="M21 28l7-7 13 17H29z"/></svg><strong>KYARA</strong></div>`;
export async function state(action){
 const options=action
  ?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(action)}
  :{cache:'no-store',signal:AbortSignal.timeout(4000)}
 if(action)options.signal=AbortSignal.timeout(action.Op==='channel'?6000:12000)
 if(action?.Op==='guess-sheet'&&document.hidden)options.keepalive=true
 const r=await fetch(action?'/api/action':'/api/state',options)
 if(!r.ok)throw Error(await r.text())
 return r.json()
}
export function html(el,next){if(el.rendered!==next){el.innerHTML=next;el.rendered=next}}
export function cycle(list,n,ms=8000){
 if(list.length<=n)return list;
 const p=Math.floor(Date.now()/ms)%Math.ceil(list.length/n);
 return list.slice(n*p,n*p+n)
}
export function picksPage(data,preview=false){
 const rounds=[data.Focus,data.Pair].filter(Boolean)
 const visible=(data.Guesses||[]).filter(g=>(!g.Slot&&!g.Game&&!g.Time)||rounds.some(r=>guessScope(g,r))||preview&&!rounds.length)
 const values=[...new Set(visible.map(guess))]
 const pages=Math.max(1,Math.ceil(values.length/4))
 const index=Math.floor(data.Now/12000)%pages
 return {values:values.slice(index*4,index*4+4),index:index+1,pages}
}

export function downloadText(filename, text) {
 const link = document.createElement('a')
 link.href = URL.createObjectURL(new Blob([text], {type:'text/plain;charset=utf-8'}))
 link.download = filename
 link.click()
 setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
