import {$,esc,brand,pad,guess,animals,date,key,state,face,html,time} from './core.js'
import {enterMaintenance,renderMaintenance} from './guardian.js'
const tabs={mesa:['Mesa de transmissão','M3 4h18v13H3z M8 21h8M12 17v4M10 8l5 3-5 3z'],agenda:['Agenda','M4 5h16v16H4zM4 10h16M8 3v4M16 3v4M8 14h2M14 14h2M8 17h2'],palpites:['Palpites','M12 2l3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z'],resultados:['Resultados','M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1'],acertos:['BINGO','M6 3h12v6a6 6 0 1 1-12 0zM6 5H2v2q0 5 5 5M18 5h4v2q0 5-5 5M12 15v5M8 21h8'],leitor:['Leitor da live','M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6M3 12h18'],ajustes:['OBS e ajustes','M3 6h6m4 0h8M3 17h10m4 0h4M9 3h4v6H9zM13 14h4v6h-4z'],guardian:['Kyara Guardian','M12 2l8 4v5c0 5-4 8-8 11-4-3-8-6-8-11V6zM8 12l3 3 5-6'],atualizacao:['Atualização','M4 12a8 8 0 1 1 3 6M4 4v8h7']}
const icon=k=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="${tabs[k][1]}"/></svg>`
$('#mark').innerHTML=brand
$('nav').innerHTML=Object.keys(tabs).map(k=>`<button data-go="${k}">${icon(k)}${tabs[k][0]}</button>`).join('')
$('#animals').innerHTML=animals.map((a,i)=>i?`<button data-group="${pad(i)}">${face(i)}<b>${a}</b><span>${pad(i)}</span></button>`:'').join('')
$('#prize').innerHTML=Array.from({length:7},(_,i)=>`<option value="${i+1}">${i+1}º prêmio</option>`).join('')
let z,timer,crop,tab='mesa',lastRequest=0,pendingActions=0,changingChannel=false
function toast(t){clearTimeout(timer);$('#toast').textContent=t;$('#toast').hidden=false;timer=setTimeout(()=>$('#toast').hidden=true,4500)}
function go(page){
 if(!Object.hasOwn(tabs,page))page='mesa'
 const entering=tab!==page
 tab=page
 if(page!='leitor')finishCrop(true)
 document.querySelectorAll('main>section').forEach(el=>el.hidden=el.id!=page)
 document.querySelectorAll('nav button').forEach(el=>el.classList.toggle('selected',el.dataset.go==page))
 $('#title').textContent=tabs[page][0];location.hash=page;window.scrollTo(0,0)
 if(z&&entering&&page=='ajustes')settings()
 if(page=='leitor')image()
 enterMaintenance(page)
}
function settings(){
 const s=z.Settings
 options('#handle',z.Channels.map(c=>'<option>'+esc(c)+'</option>').join(''))
 $('#port').value=s.Port;$('#source').value=s.Source;$('#handle').value=s.Channel
 $('#handle').disabled=changingChannel
 for(const id of ['Launch','Switch','Alert','Voice','Remember','Startup'])$('#'+id).checked=s[id]
}
async function send(Op,data={},message=''){
 const v=++lastRequest
 pendingActions++
 try{
  const fresh=await state({Op,...data})
  if(v===lastRequest){lastRequest++;render(fresh)}
  if(message)toast(message)
  return true
 }catch(e){
  toast(Op==='channel'&&e.name==='TimeoutError'?'A central ainda não confirmou a troca do canal.':e.message)
  return false
 }finally{
  pendingActions--
 }
}
function options(id,contents){
 const el=$(id),v=el.value;html(el,contents)
 if([...el.options].some(o=>o.value==v))el.value=v
}
const empty=t=>`<p class="empty">${t}</p>`
function status(key,name,page){
 let t=z.Status[key]||'Em espera'
 if(!z.Settings.Running&&key!='engine')t='Pausado'
 let style=/^Pronto|^Conectado|^Ao vivo|^Ouvindo|^\d/.test(t)?'ok':/Falha|Verifique/.test(t)?'fail':''
 return `<button data-go="${page}" class="st ${style}"><span><i></i>${name}</span><b>${esc(t)}</b></button>`
}
function render(data){
 const init=!z, changedPreview=!init&&(data.CaptureID!==z.CaptureID||data.Status.reader!==z.Status.reader)
 z=data
 if(init)settings()
 if(changedPreview)resetPreview()
 if(!changingChannel)$('#handle').value=z.Settings.Channel
 renderMaintenance(data)
 $('#date').textContent=new Date(z.Now).toLocaleDateString('pt-BR',{weekday:'long',day:'numeric',month:'long',timeZone:'America/Fortaleza'})
 $('#clock').textContent=z.Clock+'  •  BRT'
 $('#power').textContent=z.Settings.Running?'Pausar leitor':'Retomar leitor'
 const reader=z.Settings.Running&&z.Status.reader
 const alternative=reader&&reader!==z.Settings.Channel
 $('#channel').href='https://www.youtube.com/'+(reader||z.Settings.Channel)+'/live'
 $('#live-channel').textContent=reader?`Leitor em ${reader}${alternative?' (canal alternativo)':''}`:z.Settings.Running?(z.Status.youtube||'Aguardando live'):'Leitor pausado'
 $('#crop-channel').hidden=!alternative
 $('#error').hidden=!z.Pending.length&&!z.Conflict&&!z.Status.engine.startsWith('Falha')
 $('#error').textContent=z.Conflict||(z.Pending.length?z.Pending.length+' posições aguardam conferência em Resultados.':z.Status.engine+' · consulte Leitor da live.')
 $('#scene-label').textContent=z.Stage+(z.Focus?' · '+z.Focus.Name:'')+(z.Mode==='auto'?'':' · temporário')
 document.querySelectorAll('[data-scene]').forEach(b=>b.classList.toggle('active',b.dataset.scene==z.Mode))
 const slots=z.Schedule.filter(a=>a.Day==z.Day)
 const grouped=new Map()
 for(const slot of slots){
  if(!grouped.has(slot.Time))grouped.set(slot.Time,[])
  grouped.get(slot.Time).push(slot)
 }
 const rows=[...grouped].map(([clock,group])=>{
  const active=group.some(s=>[z.Focus,z.Pair].some(f=>f&&key(f)==key(s)))
  const next=!z.Focus&&group.some(s=>z.Next&&key(s)==key(z.Next))
  const n=z.Results.filter(r=>group.some(a=>key(r)==key(a))).length
  const labels=group.map(a=>a.Name.startsWith('LOOK ')?'LOOK':a.Name).sort((a,b)=>Number(a=='LOOK')-Number(b=='LOOK'))
  const desc=n?n+'/'+7*group.length:(active?'Na tela':next?'Próxima':time(group[0])<z.Now?'Em busca':group.some(a=>a.Source.startsWith('Canal'))?'Anunciada':'Prevista')
  const tag=n?'a':'div'
  const link=n?'href="/tv?rodada='+encodeURIComponent(group[0].Name)+'" target="_blank" rel="noopener" title="Conferir placar sem mudar o OBS"':''
  return `<${tag} ${link} class="slot ${active||next?'now':''}"><time>${clock}</time><b>${esc(labels.join(' + '))}</b><small class="${n===7*group.length?'full':''}">${desc}</small></${tag}>`
 })
 html($('#schedule'),rows.join('')||empty('Sem horários de hoje.'))
 $('#agendanote').textContent=z.Status.agenda||'Horários de Brasília'
 html($('#channels'),z.Channels.map((c,i)=>`<div class="listitem"><a target="_blank" rel="noreferrer" href="https://www.youtube.com/${encodeURI(c)}/streams">${esc(c)}</a><small>${esc(z.Status['channel'+i]||'Aguardando')}</small></div>`).join(''))
 html($('#status'),status('engine','Motor','leitor')+status('youtube','YouTube','leitor')+status('look','LOOK Goiás','leitor')+status('rio','Rio','leitor')+status('obs','OBS Studio','ajustes'))
 html($('#list'),z.Schedule.map(a=>`<div class="listitem"><b>${a.Time}</b> ${esc(a.Name)} · ${date(a.Day)}<small>${esc(a.Source)}</small>${a.Source=='Manual'?`<button data-unslot="${esc(key(a))}">Remover</button>`:''}</div>`).join('')||empty('Sem horários disponíveis.'))
 const opt=a=>`<option value="${esc(key(a))}">${esc(a.Name)} · ${a.Time}${a.Day!=z.Day?' · amanhã':''}</option>`
 options('#bet-slot','<option value="">Dia todo</option>'+slots.map(a=>`<option value="${esc(a.Name)}">${esc(a.Name)} · ${a.Time}</option>`).join(''))
 options('#round',slots.map(opt).join(''))
 options('#which',`<option value="${z.Day}">Hoje</option><option value="${new Date(Date.parse(z.Day)+86400000).toISOString().slice(0,10)}">Amanhã</option>`)
 $('#gcount').textContent=z.Guesses.length
 const otherHits=new Map()
 for(const h of z.Hits){
  if(h.Bingo)continue
  const g=h.Guess,r=h.Result
  const matches=otherHits.get(g.ID)||[]
  matches.push(`<p>Acerto · ${esc(r.Name)} · ${r.Prize}º prêmio</p>`)
  otherHits.set(g.ID,matches)
 }
 html($('#picks'),z.Guesses.slice().reverse().map(g=>`<div class="listitem">${g.Kind=='Grupo'?face(g.Value):''}<div><b>${guess(g)}</b><p>${g.Kind} · ${esc(g.Slot)||'Dia todo'}</p>${otherHits.get(g.ID)?.join('')||''}</div><button class="delete" data-delete="${g.ID}" aria-label="Remover ${guess(g)}">×</button></div>`).join('')||empty('Nenhum palpite cadastrado hoje.'))
 html($('#review'),z.Pending.map(({Result:r,Note:n})=>`<div class="listitem"><strong>${esc(n)}</strong><div>${r.Prize}º · ${esc(r.Number)}</div><button data-approve="${r.Prize}" data-key="${esc(key(r))}">Confirmar</button><button data-drop="${r.Prize}" data-key="${esc(key(r))}">Descartar</button></div>`).join(''))
 html($('#history'),z.Results.map(r=>`<div class="listitem">${face(r.Group)}<div><b>${esc(r.Name)} · ${r.Prize}º · ${r.Number}</b><p>${pad(r.Group)} · ${animals[r.Group]}</p></div><small>${esc(r.Origin)}</small></div>`).join('')||empty('Nenhum resultado lido ou cadastrado hoje.'))
 html($('#hits'),z.Hits.filter(h=>h.Bingo&&h.Result.Prize===1).map(({Guess:g,Result:r})=>`<div class="listitem">${face(r.Group)}<strong>★ BINGO</strong> ${g.Kind} · ${guess(g)}<small>${esc(r.Name)} · ${r.Prize}º · ${r.Number}</small></div>`).join('')||empty('Nenhum BINGO no 1º prêmio hoje.'))
 let labels={engine:'Motor',startup:'Início no Windows',youtube:'Canal',agenda:'Agenda',ocr:'Imagem',ocrCheck:'Última conferência do OCR',voice:'Voz',rio:'Rio · portais',look:'LOOK Goiás',archive:'Gravações',history:'Histórico de atrasos',obs:'OBS Studio'}
 html($('#health'),Object.entries(labels).map(([k,v])=>`<div class="listitem">${v}<small>${esc(z.Status[k]||'Em espera')}</small></div>`).join('')+`<p>Última consulta · ${z.Checked?new Date(z.Checked).toLocaleTimeString('pt-BR'):'pendente'}</p><p>Última leitura · ${esc(z.Last)||'aguardando'}</p>`)
 $('#obsstatus').textContent=z.Status.obs
 $('#media-status').textContent=z.VideoReady?'Vídeo da Kiara disponível neste PC.':'Para usar o vídeo na espera, salve media/kiara.webm no perfil da Kyara.'
 $('#retry').textContent=z.Status.engine.startsWith('Falha')?'Reparar motor':'Reiniciar leitor'
 $('#retry').disabled=z.Status.engine.startsWith('Instalando')
}
async function poll(){
 const v=lastRequest
 try{
  if(pendingActions)return
  const fresh=await state()
  if(v===lastRequest)render(fresh)
 }catch{
  if(v===lastRequest){$('#error').hidden=false;$('#error').textContent='Central desconectada. Abra a Kyara Studio para reconectar.'}
 }finally{setTimeout(poll,1200)}
}
const bet=value=>send('guess',{Guess:{Value:value,Kind:$('#kind').value,Slot:$('#bet-slot').value}},'Palpite salvo')
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return
 const d=b.dataset
 if(d.go)go(d.go)
 if(d.approve||d.drop)send(d.approve?'accept':'discard',{Focus:d.key,Result:{Prize:Number(d.approve||d.drop)}})
 if(d.group)bet(d.group)
 if(d.delete)send('remove',{ID:Number(d.delete)})
 if(d.unslot)send('unslot',{Focus:d.unslot})
 if(d.scene)send('scene',{Scene:d.scene})
 if(d.try){
 $('#demo .viewport').innerHTML=`<iframe title="Ensaio" src="/tv?ensaio=${d.try}"></iframe>`
 $('#demo').showModal()
 if(d.try=='bingo'&&z.Settings.Alert)new Audio('/bingo.wav').play().catch(()=>{})
 }
})
$('#power').onclick=()=>send('power')
$('#retry').onclick=()=>send('retry',{},'Reinício solicitado')
$('#quit').onclick=async()=>{if(confirm('Encerrar a central e interromper a saída de vídeo?')&&await send('quit'))document.body.textContent='Central encerrada. Você pode fechar esta janela.'}
$('#close').onclick=()=>$('#demo').close()
$('#demo').onclose=()=>$('#demo .viewport').replaceChildren()
$('#kind').onchange=e=>{
 let n=[0,2,3,4][e.target.selectedIndex];$('#animals').hidden=!!n;$('#number-form').hidden=!n
 $('#number').maxLength=n;$('#number').pattern=`[0-9]{${n}}`;$('#number').placeholder='0'.repeat(n);$('#number').value=''
}
$('#number-form').onsubmit=async e=>{e.preventDefault();if(await bet($('#number').value))$('#number').value=''}
$('#plan').onsubmit=e=>{e.preventDefault();send('slot',{Slot:{Day:$('#which').value,Time:$('#hour').value,Name:$('#name').value}},'Horário atualizado')}
$('#publish').onsubmit=async e=>{e.preventDefault();if(await send('result',{Result:{Number:$('#value').value,Prize:+$('#prize').value},Replace:$('#replace').checked,Focus:$('#round').value},'Posição registrada')){$('#value').value='';$('#replace').checked=false}}
$('#handle').onchange=async e=>{
 if(!z||changingChannel)return
 const select=e.target
 changingChannel=select.disabled=true
 try{
  await send('channel',{Channel:select.value},'Canal preferencial salvo')
 }finally{
  select.value=z.Settings.Channel
  changingChannel=select.disabled=false
 }
}
$('#prefs').onsubmit=async e=>{
 e.preventDefault()
 const Settings={Port:+$('#port').value,Source:$('#source').value}
 for(let k of ['Launch','Switch','Voice','Alert','Remember','Startup'])Settings[k]=$('#'+k).checked
 if(await send('settings',{Settings,Password:$('#pwd').value},'Configurações salvas'))$('#pwd').value=''
}
$('#sound').onclick=()=>new Audio('/bingo.wav').play().catch(()=>toast('Verifique a permissão de áudio'))
$('#copy').onclick=async()=>{try{await navigator.clipboard.writeText(location.origin+'/tv');toast('Endereço copiado')}catch{prompt('Endereço da saída',location.origin+'/tv')}}
const frame=$('#frame')
let drag
function image(){
 if(!drag)$('#video').src='/frame.jpg?'+new URLSearchParams({captura:z?.CaptureID||'',t:Date.now()})
}
function resetPreview(){
 finishCrop(true,false)
 crop=undefined
 $('#video').hidden=true
 $('#video').removeAttribute('src')
 $('#noframe').hidden=false
 $('#crop').disabled=true
 box()
 if(tab=='leitor')image()
}
$('#video').onload=()=>{$('#video').hidden=false;$('#noframe').hidden=true;box(crop||z?.Settings.Crop)}
$('#video').onerror=()=>{$('#video').hidden=true;$('#noframe').hidden=false;$('#box').hidden=true}
function canCrop(){return z?.Settings.Running&&z.Status.reader===z.Settings.Channel&&!$('#video').hidden}
function box(c){
 if(!canCrop()||!c?.[2]){$('#box').hidden=true;return}
 $('#box').hidden=false
 ;['left','top','width','height'].forEach((k,i)=>$('#box').style[k]=c[i]*100+'%')
}
function xy(e){let b=frame.getBoundingClientRect();return [(e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height].map(n=>Math.max(0,Math.min(1,n)))}
function finishCrop(cancelled,refresh=true){
 if(!drag)return
 const {pointer,previous}=drag
 drag=null
 if(frame.hasPointerCapture(pointer))frame.releasePointerCapture(pointer)
 if(cancelled){
  crop=previous
  box(crop||z?.Settings.Crop)
 }
 $('#crop').disabled=!crop
 if(refresh&&tab=='leitor')image()
}
frame.onpointerdown=e=>{
 if(!canCrop()||drag||e.button!==0)return
 e.preventDefault()
 frame.setPointerCapture(e.pointerId)
 drag={pointer:e.pointerId,start:xy(e),previous:crop}
}
frame.onpointermove=e=>{
 if(e.pointerId!==drag?.pointer)return
 const [x,y]=drag.start,[a,b]=xy(e)
 crop=[Math.min(x,a),Math.min(y,b),Math.abs(a-x),Math.abs(b-y)]
 box(crop)
}
frame.onpointerup=e=>{if(e.pointerId===drag?.pointer)finishCrop(false)}
frame.onpointercancel=frame.onlostpointercapture=e=>{if(e.pointerId===drag?.pointer)finishCrop(true)}
window.addEventListener('blur',()=>finishCrop(true))
$('#crop').onclick=()=>{if(canCrop()&&crop)send('crop',{CaptureID:z.CaptureID,Settings:{Crop:crop}},'Recorte atualizado')}
$('#resetcrop').onclick=()=>{
 if(!z)return
 crop=[0,0,0,0]
 box(crop)
 send('crop',{CaptureID:z.CaptureID,Settings:{Crop:crop}},'Quadro completo')
}
// O endereço pode abrir direto no leitor. Inicialize os controles antes de pedir o primeiro quadro.
window.onhashchange=()=>go(location.hash.slice(1))
go(location.hash.slice(1))
poll()
setInterval(()=>{if(tab=='leitor')image()},3000)
