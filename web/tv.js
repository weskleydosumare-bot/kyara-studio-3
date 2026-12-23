import {$,brand,state,animals,esc,pad,date,face,key,time,guess,count,html,cycle} from './core.js'
const demo=new URLSearchParams(location.search).get('ensaio');
const path=location.pathname;
const requested=new URLSearchParams(location.search).get('rodada');
function review(z){
 if(!requested)return z
 const a=z.Schedule.find(s=>s.Name===requested&&s.Day===z.Day)
 if(!a)return z
 z.Focus=a
 z.Pair=z.Schedule.find(s=>s.Day===a.Day&&s.Name.startsWith('LOOK ')!==a.Name.startsWith('LOOK ')&&Math.abs(time(s)-time(a))<=600000)
 const total=z.Results.filter(r=>key(r)===key(a)||z.Pair&&key(r)===key(z.Pair)).length
 z.Stage=total===(z.Pair?14:7)?'Concluída':'Apuração'
 z.Scene='resultados'
 return z
}
const start=Date.now();
let seen=new Set(),until=0,first=true,previous=0;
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
 if(!z.Focus)z.Results.forEach(r=>{r.Time='11:20';r.Name='PTM'})
 z.Hits=demo=='bingo'?[{Result:z.Results[0],Guess:z.Guesses[0],Bingo:true}]:[]
 return z
}
function picks(z){
 let g=z.Guesses.filter(g=>!g.Slot||!z.Focus||g.Slot===z.Focus.Name||g.Slot===z.Pair?.Name)
 return g.length?`<div class="picks"><h3>Meus palpites</h3><div>${cycle(g,4).map(v=>`<div class="pick">${v.Kind=='Grupo'?face(v.Value):''}<b>${guess(v)}</b><small>${v.Kind=='Grupo'?'G. '+v.Value:v.Kind}${v.Slot?' · '+esc(v.Slot):''}</small></div>`).join('')}</div></div>`:''
}
function waiting(z){
 let next=z.Next
 let line=cycle(z.Results,4)
 const alongside=next&&z.Schedule.find(s=>s.Day===next.Day&&s.Time===next.Time&&s.Name.startsWith('LOOK ')!==next.Name.startsWith('LOOK '))
 const label=alongside?(next.Name.startsWith('LOOK ')?alongside.Name:next.Name)+' + LOOK':next?.Name?.replace(/^LOOK [0-9]{2}$/, 'LOOK')

 return `<div class="wait"><article class="next"><div class="orbit"></div>${face(next?16:23)}
 <div><h3>${next?(next.Day!=z.Day?'Amanhã':'Próxima rodada'):'Agenda'}</h3>
 <h1${alongside?' class=joint':''}>${next?esc(label)+' <i>·</i> '+next.Time:'Em espera'}</h1>
 <div class="count">${count(next,z.Now)}</div>
 <small>${next?(next.Source.startsWith('Estimativa')?'Horário estimado':'Horário de divulgação'):'Aguardando o canal'}</small></div></article>
 <article class="recent"><h3>Resultados de hoje</h3>
 ${line.length?line.map(r=>`<div class="entry"><small>${esc(r.Name)} · ${r.Prize}º</small><b>${r.Number}</b>${face(r.Group)}<span>${animals[r.Group]}</span></div>`).join(''):`<div class="empty"><b>Em breve</b> Aguardando o primeiro resultado do dia</div>`}</article></div>${picks(z)}`
}
function result(z){
 const a=z.Focus||z.Next
 if(z.Pair){
  const cards=[a,z.Pair].sort((x,y)=>Number(x.Name.startsWith('LOOK'))-Number(y.Name.startsWith('LOOK')))
  const card=s=>`<article class="pair-card"><header><h2>${s.Name.startsWith('LOOK')?'LOOK · GOIÁS':s.Name=='FEDERAL'?'FEDERAL':esc(s.Name)+' · RIO'}</h2><small>${s.Time}</small></header>
  ${Array.from({length:7},(_,i)=>{let p=z.Results.find(r=>key(r)==key(s)&&r.Prize===i+1);return `<div class="pair-row"><small>${i+1}º</small><b>${p?esc(p.Number):'––––'}</b>${p?face(p.Group):'<i></i>'}<span>${p?pad(p.Group)+' · '+animals[p.Group]:'Aguardando'}</span></div>`}).join('')}</article>`
  return `<div class="title"><h1>${cards[0].Name=='FEDERAL'?'Federal':'Rio'} <i>+</i> LOOK</h1><b>${z.Stage=='Preparação'?'Começa em '+count(a,z.Now):z.Stage=='Concluída'?'Resultado completo':'Em apuração'}</b></div><div class="pairs">${cards.map(card).join('')}</div>`
 }
 const get=i=>z.Results.find(r=>a&&key(r)==key(a)&&r.Prize===i)
 const r=get(1)
 return `<div class="title"><h1>${a?esc(a.Name)+' <i>·</i> '+a.Time:'Resultados'}</h1><b>${a&&time(a)>z.Now?'Começa em '+count(a,z.Now):z.Stage=='Concluída'?'Resultado completo':'Em apuração'}</b></div>
 <div class="prizes"><article class="winner"><h3>1º prêmio</h3>${r?face(r.Group):'<div class="ghost">1º</div>'}
 <strong>${r?r.Number:'––––'}</strong><b>${r?pad(r.Group)+' · '+animals[r.Group]:'Aguardando'}</b></article>
 <article class="table">${Array.from({length:6},(_,k)=>{let p=get(k+2);return `<div class="entry"><small>${k+2}º</small><b>${p?p.Number:'––––'}</b>${p?face(p.Group):'<i></i>'}<span>${p?pad(p.Group)+' · '+animals[p.Group]:'Aguardando'}</span></div>`}).join('')}</article></div>`
}
function bingo(z){
 let wins=z.Hits.filter(h=>h.Bingo&&(!z.Focus||key(h.Result)==key(z.Focus)||z.Pair&&key(h.Result)==key(z.Pair)))
 const fresh=wins.filter(h=>!seen.has([key(h.Result),h.Result.Prize,h.Result.At,h.Guess.Kind,h.Guess.Value].join('/'))&&z.Now-h.Result.At<10000&&h.Result.Origin!='Arquivo do canal')
 if((!first&&fresh.length)||(first&&demo=='bingo')){
 let h=fresh[0]||wins[0]
 $('#win').innerHTML=`<div class="burst"></div>${face(h.Result.Group)}<div><h3>${esc(h.Result.Name)} • ${h.Result.Prize}º prêmio • ${h.Result.Number}</h3><strong>BINGO!</strong><b>${h.Guess.Kind} · ${guess(h.Guess)}</b></div>`
 $('#win').hidden=false;until=Date.now()+6500
 if(z.Settings.Alert&&window.self==window.top)new Audio('/bingo.wav').play().catch(()=>{})
 }
 for(let h of wins)seen.add([key(h.Result),h.Result.Prize,h.Result.At,h.Guess.Kind,h.Guess.Value].join('/'))
 if(Date.now()>until)$('#win').hidden=true
 first=false
}
function render(z){
 const on=path=='/resultados'||path=='/tv'&&z.Scene=='resultados'
 $('#day').textContent=date(z.Day)
 $('#clock').textContent=new Date(z.Now).toLocaleTimeString('pt-BR',{timeZone:'America/Fortaleza'})
 html($('#board'),on?result(z):waiting(z))
 $('#phase').textContent=on?'Resultados':'Em espera'
 const visible=z.Guesses.filter(g=>!g.Slot||[z.Focus,z.Pair].some(s=>s&&s.Name===g.Slot))
 $('#foot').textContent=on&&visible.length?'Palpites  •  '+cycle(visible,4).map(guess).join('   /   '):'Horário de Brasília'
 let h=cycle(z.Hits.filter(h=>!on || [z.Focus,z.Pair].some(a=>a&&key(a)==key(h.Result))),1,5000)[0]
 $('#hit').textContent=h?(h.Bingo?'BINGO':'ACERTO')+' • '+guess(h.Guess)+' · '+h.Result.Prize+'º':'KYARA  /  STUDIO'
 if(!requested&&(path=='/tv'||(on?z.Scene=='resultados':z.Scene=='espera')))bingo(z)
 else $('#win').hidden=true
}
async function update(){
 try{let s=await state();render(demo?trial(s):review(s));previous=Date.now()}
 catch{if(Date.now()-previous>5000){$('#board').textContent='Aguardando conexão com a central';$('#win').hidden=true;$('#hit').textContent='';$('#clock').textContent=''}}
 setTimeout(update,600)
}
update()
