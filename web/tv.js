import {$,brand,state,animals,esc,pad,date,key,time,guess,count,html,cycle,picksPage,partner,livePartner,prizeCount,animalImage,bingoSound,waitingTrack,waitingVideo,originalMedia} from './core.js'
const demo=new URLSearchParams(location.search).get('ensaio');
const path=location.pathname;
const requested=new URLSearchParams(location.search).get('rodada');
function review(z){
 if(!requested)return z
 const a=[z.Focus,z.Pair,...z.Schedule].find(s=>s&&s.Name===requested&&s.Day===z.Day)
 if(!a)return z
 const pair=livePartner(z,a)
 z.Focus=a
 z.Pair=pair
 const total=prizeCount(z.Results,a)+(pair?prizeCount(z.Results,pair):0)
 const upcoming=!total&&time(a)>z.Now&&(!pair||time(pair)>z.Now)
 z.Stage=upcoming?'Preparação':total===(pair?14:7)?'Concluída':'Apuração'
 z.Scene='resultados'
 return z
}
const start=Date.now();
let seen=new Set(),until=0,first=true,bingoAudio,connectionTimer,seenDay,activeWin;
$('#logo').innerHTML=brand
$('#sample').hidden=!demo
function trial(z){
 let a={Time:'14:20',Day:z.Day,Name:'PT',Source:'Ensaio'}
 z.Now=time(a)+(demo=='espera'?-2400000:120000)+(Date.now()-start)
 z.Focus=demo=='espera'?null:a
 z.Pair=z.Focus?{...a,Name:'LOOK 14',Source:'Ensaio'}:null
 z.Scene=demo=='espera'?'espera':'resultados'
 z.Stage=z.Focus?'Concluída':'Espera'
 z.Next=z.Focus?{...a,Time:'16:20',Name:'PTV'}:a
 z.Slot=a
 z.Guesses=[16,4,21,9].map(n=>({Kind:'Grupo',Value:pad(n),Slot:''}))
 z.Results=['1764','0933','2013','0076','5541','4084','698'].map((n,i)=>({...a,Number:n,Group:[16,9,4,19,11,21,25][i],Prize:i+1,At:start}))
 if(z.Pair)z.Results.push(...['7953','0289','5379','9290','2867','5778','298'].map((n,i)=>({...z.Pair,Number:n,Group:[14,23,20,23,17,20,25][i],Prize:i+1,At:start})))
 if(!z.Focus){
  z.Results=[['PTM','11:20',11,'0044'],['LOOK 11','11:20',5,'1219'],
   ['PPT','09:20',4,'6716'],['LOOK 09','09:20',18,'9372']].map(([Name,Time,Group,Number])=>({Day:z.Day,Prize:1,Name,Time,Group,Number}))
 }
 z.Delays=Object.fromEntries(['Rio','LOOK'].map((v,i)=>[v,{Total:120,Top:[7,11,17,4,20].map((g,j)=>({Group:g+i,Draws:[63,49,38,32,27][j]+i}))}]))
 z.Hits=demo=='bingo'?[{Result:z.Results[0],Guess:z.Guesses[0],Bingo:true}]:[]
 return z
}
const player=$('#kiara')
const resultsVideo=$('#kiara-resultados')
const waitingAudio=$('#wait-music'), obsOutput=!!window.obsstudio&&!demo&&!requested
const retryAfter=new Map(), mediaRetryMs=5000
let resultsRetries=0
for(const el of [player,resultsVideo,waitingAudio]){
 el.addEventListener('error',()=>{
  retryAfter.set(el,performance.now()+mediaRetryMs)
  if(el===player)$('#portrait').hidden=true
 })
}
player.addEventListener('playing',()=>{$('#portrait').hidden=false})
resultsVideo.addEventListener('playing',()=>{resultsRetries=0})

// play() sozinho não reabre uma fonte que terminou com erro de mídia.
function retryMedia(el){
 if(!el.error||!obsActive||performance.now()<(retryAfter.get(el)||0))return
 if(el===resultsVideo){
  if(resultsRetries>=2)return
  resultsRetries++
 }
 retryAfter.set(el,performance.now()+mediaRetryMs)
 el.load()
}
let original = {}
function face(group) {
 return '<img class="face" src="' + animalImage(group,original) + '" alt="' + esc(animals[group]) + '">'
}
function sourceVideo(video, src) {
 const previous=video.getAttribute('src')||''
 if(video===resultsVideo&&src!==previous)resultsRetries=0
 if (src) {
  if (previous !== src) video.src = src
  else retryMedia(video)
  if (video.paused && !video.error) video.play().catch(() => {})
 } else if (previous) {
  video.pause()
  video.removeAttribute('src')
  video.load()
 }
}
let obsActive=true, audioAllowed=false, musicURL='', track, startingAudio
function syncWaitingAudio(){
 if(!obsOutput)return
 const url=track?.url||''
 if(url!==musicURL){
  musicURL=url
  waitingAudio.pause()
  if(url)waitingAudio.src=url
  else {waitingAudio.removeAttribute('src');waitingAudio.load()}
 }
 if(!audioAllowed||!obsActive||!track?.enabled){waitingAudio.pause();return}
 waitingAudio.volume=Math.max(0,Math.min(1,Number(track.volume)/100||0))
 retryMedia(waitingAudio)
 if(waitingAudio.paused&&!waitingAudio.error&&!startingAudio){
  startingAudio=waitingAudio.play().catch(()=>{}).finally(()=>{startingAudio=null})
 }
}
window.addEventListener('obsSourceActiveChanged',event=>{
 obsActive=event.detail?.active!==false
 syncWaitingAudio()
})
function waiting(z){
 const next=z.Next
 const alongside=partner(z,next)
 const label=alongside?(next.Name.startsWith('LOOK ')?alongside.Name:next.Name)+' + LOOK':next?.Name?.replace(/^LOOK [0-9]{2}$/, 'LOOK')
 $('#upcoming').textContent=next?(next.Day!==z.Day?'Amanhã':'Próxima rodada'):'Agenda'
 $('#round-title').classList.toggle('joint',!!alongside||label?.length>7)
 html($('#round-title'),next?esc(label)+' <i>·</i> '+esc(next.Time):'Em espera')
 $('.count').textContent=count(next,z.Now)
 $('#source').textContent=next?(next.Source.startsWith('Estimativa')?'Horário estimado':'Horário de divulgação'):'Aguardando o canal'
 // A árvore do vídeo permanece montada mesmo quando o relógio muda.
 sourceVideo(player,waitingVideo({Visual:original,VideoReady:z.VideoReady}))
 if(!player.hasAttribute('src'))$('#portrait').hidden=true
 const region=Math.floor(z.Now/10000)%2?'LOOK':'Rio'
 const rank=z.Delays?.[region]
 $('#region').textContent=region
 const publicList=rank?.Public?.length===5
 const rows=publicList?rank.Public:rank?.Top
 $('#period').textContent=publicList?'Bicho Certo · 1º prêmio · dias corridos':
  rank?.Total?'Base local · 1º prêmio · '+rank.Total+' rodadas':'1º prêmio'
 html($('#ranking'),rows?.length===5?rows.map((r,i)=>{
  const value=publicList?r.Days:r.Draws
  const unit=publicList?'dia':'rodada'
  return `<div class="rank"><small>${i+1}º</small>${face(r.Group)}<b>${animals[r.Group]}</b><span>${r.AtLeast?'≥ ':''}${value} <small>${unit}${value===1?'':'s'}</small></span></div>`
 }).join(''):'<div class="empty">Aguardando histórico suficiente</div>')
 const winners=z.Results.filter(r=>r.Prize===1&&r.Day===z.Day)
 const pages=Math.max(1,Math.ceil(winners.length/4))
 const offset=Math.floor(z.Now/8000)%pages*4
 html($('#firsts'),winners.slice(offset,offset+4).map(r=>`<div class="daily">${face(r.Group)}<small>${esc(r.Name.replace(/^LOOK [0-9]{2}$/, 'LOOK'))} · ${esc(r.Time)}</small><b>${animals[r.Group]}</b></div>`).join('')||'<span class="empty">Aguardando o primeiro resultado de hoje</span>')
}
function result(z){
 const a=z.Focus||z.Next
 if(z.Pair){
  const cards=[a,z.Pair].sort((x,y)=>Number(x.Name.startsWith('LOOK'))-Number(y.Name.startsWith('LOOK')))
  const firstDraw=time(a)<=time(z.Pair)?a:z.Pair
  const card=s=>`<article class="pair-card"><header><h2>${s.Name.startsWith('LOOK')?'LOOK · GOIÁS':s.Name=='FEDERAL'?'FEDERAL':esc(s.Name)+' · RIO'}</h2><small>${s.Time}</small></header>
  ${Array.from({length:7},(_,i)=>{let p=z.Results.find(r=>key(r)==key(s)&&r.Prize===i+1);return `<div class="pair-row"><small>${i+1}º</small><b>${p?esc(p.Number):'––––'}</b>${p?face(p.Group):'<i></i>'}<span>${p?pad(p.Group)+' · '+animals[p.Group]:'Aguardando'}</span></div>`}).join('')}</article>`
  return `<div class="title"><h1>${cards[0].Name=='FEDERAL'?'Federal':'Rio'} <i>+</i> LOOK</h1><b>${z.Stage=='Preparação'?'Começa em '+count(firstDraw,z.Now):z.Stage=='Concluída'?'Resultado completo':'Em apuração'}</b></div><div class="pairs">${cards.map(card).join('')}</div>`
 }
 const get=i=>z.Results.find(r=>a&&key(r)==key(a)&&r.Prize===i)
 const r=get(1)
 return `<div class="title"><h1>${a?esc(a.Name)+' <i>·</i> '+a.Time:'Resultados'}</h1><b>${a&&z.Stage=='Preparação'?'Começa em '+count(a,z.Now):z.Stage=='Concluída'?'Resultado completo':'Em apuração'}</b></div>
 <div class="prizes"><article class="winner"><h3>1º prêmio</h3>${r?face(r.Group):'<div class="ghost">1º</div>'}
 <strong>${r?r.Number:'––––'}</strong><b>${r?pad(r.Group)+' · '+animals[r.Group]:'Aguardando'}</b></article>
 <article class="table">${Array.from({length:6},(_,k)=>{let p=get(k+2);return `<div class="entry"><small>${k+2}º</small><b>${p?p.Number:'––––'}</b>${p?face(p.Group):'<i></i>'}<span>${p?pad(p.Group)+' · '+animals[p.Group]:'Aguardando'}</span></div>`}).join('')}</article></div>`
}
function clearBingo(){
 bingoAudio?.pause()
 bingoAudio=null
 until=0
 activeWin=undefined
 $('#win').hidden=true
 $('#win').textContent=''
}
function playBingoSound(){
 bingoAudio?.pause()
 const src=bingoSound(original)
 const audio=bingoAudio=new Audio(src)
 audio.play().catch(()=>{
  if(audio!==bingoAudio||src==='/bingo.wav'||!audio.error||audio.currentTime||Date.now()>=until||$('#win').hidden)return
  bingoAudio=new Audio('/bingo.wav')
  bingoAudio.play().catch(()=>{})
 })
}
function bingo(z){
 if(seenDay!==z.Day){seen.clear();seenDay=z.Day}
 const wins=z.Hits.filter(h=>h.Bingo&&(!z.Focus||key(h.Result)===key(z.Focus)||z.Pair&&key(h.Result)===key(z.Pair)))
 const id=h=>[key(h.Result),h.Result.Prize,h.Result.At,h.Guess.Kind,h.Guess.Value].join('/')
 // A combinação só existe quando a última posição necessária é publicada.
 const fresh=wins.find(h=>{
  if(seen.has(id(h)))return false
  const parts=h.Prizes ? z.Results.filter(r=>key(r)===key(h.Result)&&h.Prizes.includes(r.Prize)) : [h.Result]
  if(h.Prizes&&parts.length!==h.Prizes.length)return false
  if(parts.some(r=>r.Origin==='Arquivo do canal'||r.Origin?.endsWith(' · arquivo')))return false
  return z.Now-Math.max(...parts.map(r=>r.At))<10000
 })
 if((!first&&fresh)||(first&&demo==='bingo')){
  const h=fresh||wins[0]
  activeWin=id(h)
  const prizes=h.Prizes ? h.Prizes.map(n=>n+'º').join(' + ')+' prêmios' : h.Result.Prize+'º prêmio • '+h.Result.Number
  $('#win').innerHTML=`<div class="burst"></div>${face(h.Result.Group)}<div><h3>${esc(h.Result.Name)} • ${esc(prizes)}</h3><strong>BINGO!</strong><b>${esc(h.Guess.Kind)} · ${esc(guess(h.Guess))}</b></div>`
  $('#win').hidden=false
  until=Date.now()+6500
  if(z.Settings.Alert&&window.self===window.top)playBingoSound()
 }
 for(const hit of wins)seen.add(id(hit))
 if(until&&(Date.now()>until||!wins.some(hit=>id(hit)===activeWin)))clearBingo()
 first=false
}
const prizeTicker=$('#first-prize-ticker')
function fitTicker(){
 const track=prizeTicker.querySelector('.ticker-track')
 const width=track?.firstElementChild.getBoundingClientRect().width||0
 const rolling=width>prizeTicker.clientWidth+1
 if(rolling)track.style.setProperty('--ticker-duration',`${Math.max(8,width/Math.max(20,$('#tv').clientWidth*.06))}s`)
 prizeTicker.classList.toggle('rolling',rolling)
}
new ResizeObserver(fitTicker).observe(prizeTicker)
function renderFirstPrizes(z){
 const winners=z.Results.filter(r=>r.Day===z.Day&&r.Prize===1&&r.Number)
 winners.sort((a,b)=>(b.At||0)-(a.At||0)||b.Time.localeCompare(a.Time)||a.Name.localeCompare(b.Name))
 const items=winners.map(r=>`<li><time>${esc(r.Time)}</time><span>${esc(r.Name.replace(/^LOOK [0-9]{2}$/, 'LOOK'))}</span><b>${esc(r.Number)}</b><span class="ticker-group">${esc(animals[r.Group])}</span></li>`).join('')
 const markup=items?`<div class="ticker-track"><ul class="ticker-list">${items}</ul><ul class="ticker-list ticker-copy" aria-hidden="true">${items}</ul></div>`:
  '<span class="ticker-empty">Aguardando o primeiro prêmio de hoje</span>'
 if(prizeTicker.rendered!==markup){html(prizeTicker,markup);fitTicker()}
}
function render(z){
 original = demo ? {} : z.Visual || {}
 $('#tv').classList.toggle('animal-motion', !!original.Animate)
 if (original.Paused || original.HidePrizes) {
  z = {...z, Results: [], Hits: []}
  clearBingo()
 }
 const on=path=='/resultados' ||path=='/tv'&&z.Scene=='resultados'
 $('#day').textContent=date(z.Day)
 $('#clock').textContent=new Date(z.Now).toLocaleTimeString('pt-BR',{timeZone:'America/Fortaleza'})
 $('#board').hidden=!on && !original.Paused
 $('#waiting').hidden=on || !!original.Paused
 const clip = on && !original.Paused ? originalMedia(original,'resultados.mp4') : ''
 resultsVideo.hidden = !clip
 sourceVideo(resultsVideo,clip)
 if(original.Paused){
  player.pause()
  html($('#board'),'<div class="title"><h1>Exibição pausada</h1></div>')
 }else if(on){
  if(!player.paused)player.pause()
  html($('#board'),result(z))
 }else{
  html($('#board'),'')
  waiting(z)
 }
 z.Hits=z.Hits.filter(h=>h.Bingo&&h.Result.Prize===1)
 $('#phase').textContent=original.Paused?'Pausada':on?'Resultados':'Em espera'
 renderFirstPrizes(z)
 const picks=original.Paused?[]:on?picksPage(z).values:cycle([...new Set(z.Guesses.filter(g=>g.Kind==='Grupo').map(guess))],4)
 $('#foot').hidden=!picks.length
 $('#foot').textContent=picks.length?'Palpites  •  '+picks.join('   /   '):''
 let h=cycle(z.Hits.filter(h=>!on || [z.Focus,z.Pair].some(a=>a&&key(a)==key(h.Result))),1,5000)[0]
 $('#hit').hidden=!h
 $('#hit').textContent=h?'BINGO • '+guess(h.Guess)+' · '+h.Result.Prize+'º':''
 if(!requested&&(path=='/tv'||(on?z.Scene=='resultados':z.Scene=='espera')))bingo(z)
 else if(until)clearBingo()
 track=waitingTrack(original,z.Music)
 audioAllowed=!original.Paused&&!on&&z.Scene==='espera'&&$('#win').hidden
 syncWaitingAudio()
}
function disconnected(){
 connectionTimer=undefined
 $('#board').hidden=false
 $('#waiting').hidden=true
 html($('#board'),'Aguardando conexão com a central')
 player.pause()
 sourceVideo(resultsVideo,'')
 resultsVideo.hidden=true
 audioAllowed=false
 syncWaitingAudio()
 clearBingo()
 for(const el of [$('#hit'),$('#foot')]){
  el.hidden=true
  el.textContent=''
 }
 html(prizeTicker,'')
 fitTicker()
 html($('#firsts'),'')
 $('#phase').textContent='Sem conexão'
 $('#day').textContent=''
 $('#clock').textContent=''
}
async function update(){
 let interval=600
 try{
  const s=await state()
  render(demo?trial(s):review(s))
  if(!demo&&!requested&&obsActive&&path!=='/espera'&&s.Scene==='resultados'&&s.Stage==='Apuração')interval=300
  // Uma consulta travada não deve prolongar a exibição do último estado.
  clearTimeout(connectionTimer)
  connectionTimer=setTimeout(disconnected,5000)
 }catch{
  if(!connectionTimer)disconnected()
 }
 setTimeout(update,interval)
}
update()
