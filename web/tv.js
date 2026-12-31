import {$,brand,state,animals,esc,pad,date,key,time,guess,count,html,cycle,picksPage,partner,archivedResult,animalImage,originalMedia,waitingVideo,bingoSound,waitingMusic} from './core.js'
const demo=new URLSearchParams(location.search).get('ensaio');
const path=location.pathname;
const requested=new URLSearchParams(location.search).get('rodada');
function review(z){
 if(!requested)return z
 const a=z.Schedule.find(s=>s.Name===requested&&s.Day===z.Day)
 if(!a)return z
 z.Focus=a
 z.Pair=partner(z,a)
 const total=z.Results.filter(r=>key(r)===key(a)||z.Pair&&key(r)===key(z.Pair)).length
 z.Stage=total===(z.Pair?14:7)?'Concluída':'Apuração'
 z.Scene='resultados'
 return z
}
const start=Date.now();
let first=true,previous=0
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
const mediaRetryMs = 5000
let retryWaitingVideoAt = 0
player.addEventListener('error',()=>{
 $('#portrait').hidden=true
 retryWaitingVideoAt=performance.now()+mediaRetryMs
})
player.addEventListener('playing',()=>{$('#portrait').hidden=false})
const waitingAudio=$('#wait-music'), obsOutput=!!window.obsstudio&&!demo&&!requested
let original = {}
function face(group) {
 return '<img class="face" src="' + animalImage(group,original) + '" alt="' + esc(animals[group]) + '">'
}
function sourceVideo(video, src) {
 if (src) {
  if (video.getAttribute('src') !== src) video.src = src
  if (video.paused && !video.error) video.play().catch(() => {})
 } else if (video.getAttribute('src')) {
  video.pause()
  video.removeAttribute('src')
  video.load()
 }
}
const resultsVideo = $('#kiara-resultados')
let resultsRetries = 0, retryResultsVideoAt = 0
resultsVideo.addEventListener('error', () => { retryResultsVideoAt = performance.now() + mediaRetryMs })
resultsVideo.addEventListener('playing', () => { resultsRetries = 0 })
let obsActive=true, audioAllowed=false, musicURL='', track, startingAudio
function showResultsVideo(src) {
 if (resultsVideo.getAttribute('src') !== src) {
  resultsRetries = 0
 } else if (src && obsActive && resultsVideo.error && resultsRetries < 2 && performance.now() >= retryResultsVideoAt) {
  resultsRetries++
  resultsVideo.load()
 }
 sourceVideo(resultsVideo, src)
}
function syncWaitingAudio(){
 if(!obsOutput)return
 const music = waitingMusic(original,track)
 if(music.src!==musicURL){
  musicURL=music.src
  waitingAudio.pause()
  if(musicURL)waitingAudio.src=musicURL
  else {waitingAudio.removeAttribute('src');waitingAudio.load()}
 }
 if(!audioAllowed||!obsActive||!music.enabled){waitingAudio.pause();return}
 waitingAudio.volume=music.volume/100
 if(waitingAudio.paused&&!startingAudio){
  startingAudio=waitingAudio.play().catch(()=>{}).finally(()=>{startingAudio=null})
 }
}
window.addEventListener('obsSourceActiveChanged',event=>{
 obsActive=event.detail?.active!==false
 if(!obsActive)clearBingo()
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
 const source = waitingVideo({...z,Visual:original})
 if (source && obsActive && player.error && player.getAttribute('src') === source && performance.now() >= retryWaitingVideoAt) {
  retryWaitingVideoAt=performance.now()+mediaRetryMs
  player.load()
 }
 sourceVideo(player, source)
 if (!source) $('#portrait').hidden = true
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
 return `<div class="title"><h1>${a?esc(a.Name)+' <i>·</i> '+a.Time:'Resultados'}</h1><b>${a&&(z.Stage=='Preparação'||requested&&time(a)>z.Now)?'Começa em '+count(a,z.Now):z.Stage=='Concluída'?'Resultado completo':'Em apuração'}</b></div>
 <div class="prizes"><article class="winner"><h3>1º prêmio</h3>${r?face(r.Group):'<div class="ghost">1º</div>'}
 <strong>${r?r.Number:'––––'}</strong><b>${r?pad(r.Group)+' · '+animals[r.Group]:'Aguardando'}</b></article>
 <article class="table">${Array.from({length:6},(_,k)=>{let p=get(k+2);return `<div class="entry"><small>${k+2}º</small><b>${p?p.Number:'––––'}</b>${p?face(p.Group):'<i></i>'}<span>${p?pad(p.Group)+' · '+animals[p.Group]:'Aguardando'}</span></div>`}).join('')}</article></div>`
}
const seen = new Set()
let activeBingo, bingoTimer, bingoAudio
function bingoKey({Result:r, Guess:g}) {
 return [key(r), r.Number, r.At, g.Kind, g.Value].join('/')
}
function stopBingoSound() {
 bingoAudio?.pause()
 bingoAudio = undefined
}
function playBingoSound(src) {
 const audio = new Audio(src)
 bingoAudio = audio
 audio.play().catch(() => {
  if (bingoAudio === audio && activeBingo && src !== '/bingo.wav' && audio.error && !audio.currentTime) {
   playBingoSound('/bingo.wav')
  }
 })
}
function clearBingo() {
 if (!activeBingo) return
 clearTimeout(bingoTimer)
 activeBingo = undefined
 stopBingoSound()
 $('#win').hidden = true
 $('#win').replaceChildren()
}
function bingo(z, hits, enabled) {
 const wins = hits.filter(h => !z.Focus || key(h.Result) === key(z.Focus) || z.Pair && key(h.Result) === key(z.Pair))
 if (!enabled || !obsActive || activeBingo && !wins.some(h => bingoKey(h) === activeBingo)) clearBingo()
 if (!z.Settings.Alert) stopBingoSound()

 const next = wins.find(h => {
  if (first) return demo === 'bingo'
  const age = z.Now - h.Result.At
  return age >= 0 && age < 10000 && !seen.has(bingoKey(h))
 })
 // Um prêmio recebido com a exibição oculta não deve soar ao reabrir a saída.
 for (const hit of wins) seen.add(bingoKey(hit))
 first = false
 if (!enabled || !obsActive || !next) return

 clearBingo()
 activeBingo = bingoKey(next)
 const {Result:r, Guess:g} = next
 $('#win').innerHTML = `<div class="burst"></div>${face(r.Group)}<div><h3>${esc(r.Name)} • ${r.Prize}º prêmio • ${esc(r.Number)}</h3><strong>BINGO!</strong><b>${esc(g.Kind)} · ${esc(guess(g))}</b></div>`
 $('#win').hidden = false
 bingoTimer = setTimeout(clearBingo, 6500)
 if (z.Settings.Alert && window.self === window.top) playBingoSound(bingoSound(original))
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
 const hidden = original.Paused || original.HidePrizes
 const hits = z.Hits.filter(h => h.Bingo && h.Result.Prize === 1 && h.Result.Day === z.Day && !archivedResult(h.Result))
 if (hidden) {
  z = {...z, Results: [], Hits: [], Guesses: original.Paused ? [] : z.Guesses}
 }
 $('.footer-results').hidden = !!original.Paused
 const on=path=='/resultados' ||path=='/tv'&&z.Scene=='resultados'
 $('#day').textContent=date(z.Day)
 $('#clock').textContent=new Date(z.Now).toLocaleTimeString('pt-BR',{timeZone:'America/Fortaleza'})
 $('#board').hidden=!on && !original.Paused
 $('#waiting').hidden=on || !!original.Paused
 const clip = on && !original.Paused ? originalMedia(original,'resultados.mp4') : ''
 resultsVideo.hidden = !clip
 showResultsVideo(clip)
 if(original.Paused){
  player.pause()
  html($('#board'),'<div class="title"><h1>Exibição pausada</h1></div>')
 }else if(on){
  if(!player.paused)player.pause()
  html($('#board'),result(z))
 }else waiting(z)
 $('#phase').textContent=original.Paused?'Pausada':on?'Resultados':'Em espera'
 renderFirstPrizes(z)
 const picks=on?picksPage(z).values:cycle([...new Set(z.Guesses.filter(g=>g.Kind==='Grupo').map(guess))],4)
 $('#foot').hidden=!picks.length
 $('#foot').textContent=picks.length?'Palpites  •  '+picks.join('   /   '):''
 const visibleHits = hidden ? [] : hits.filter(h=>!on || [z.Focus,z.Pair].some(a=>a&&key(a)==key(h.Result)))
 const h=cycle(visibleHits,1,5000)[0]
 $('#hit').hidden=!h
 $('#hit').textContent=h?'BINGO • '+guess(h.Guess)+' · '+h.Result.Prize+'º':''
 const currentScene = path === '/tv' || z.Scene === (on ? 'resultados' : 'espera')
 bingo(z, hits, !hidden && !requested && currentScene)
 track=z.Music
 audioAllowed=!original.Paused&&!on&&z.Scene==='espera'&&$('#win').hidden
 syncWaitingAudio()
}
async function update(){
 let interval=600
 try{
  const s=await state()
  render(demo?trial(s):review(s))
  if(!demo&&!requested&&obsActive&&path!=='/espera'&&s.Scene==='resultados'&&s.Stage==='Apuração')interval=300
  previous=Date.now()
 }catch{
  clearBingo()
  $('#hit').hidden=true
  $('#hit').textContent=''
  if(Date.now()-previous>5000){
   $('#board').hidden=false
   $('#waiting').hidden=true
   html($('#board'),'Aguardando conexão com a central')
   player.pause()
   showResultsVideo('')
   resultsVideo.hidden=true
   audioAllowed=false
   syncWaitingAudio()
   $('#foot').hidden=true
   html(prizeTicker,'')
   fitTicker()
   $('#clock').textContent=''
   $('#phase').textContent='Sem conexão'
  }
 }
 setTimeout(update,interval)
}
update()
