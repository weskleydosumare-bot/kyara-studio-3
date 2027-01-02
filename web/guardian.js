import './guardian_ai.js'
import {$,esc,html,state} from './core.js'

let selectedTab, latestCaptures=[], latestReport, latestVerification, latestRecovery, lastAudit, refreshPending
let recoveryPending=false
let receipt, fileChecked, verification = 0
let updatePending=false, updateChecked=false, officialVersion=''
let restartingBoot=''
const timestamp = value => new Date(value).toLocaleString('pt-BR',{timeZone:'America/Fortaleza'})
const placeholder = (text) => '<p class="empty">'+esc(text)+'</p>'

async function localRequest(path, options={}){
 const response = await fetch(path,{cache:'no-store',...options})
 if (!response.ok) throw Error((await response.text()).trim() || 'A central não concluiu a solicitação.')
 return response.status===204 ? null : response.json()
}

export function enterMaintenance(tab){
 selectedTab=tab
 if (tab==='guardian') refreshGuardian()
 if (tab==='atualizacao' && !updateChecked) checkUpdate()
}

export function renderMaintenance(data){
 if(restartingBoot && data.BootID && data.BootID!==restartingBoot){
  restartingBoot=''
  window.location.reload()
  return
 }
 $('#atualizacao-instalada').textContent=data.Version
 const observed=data.Settings.Running&&data.Status.obs?.startsWith('Conectado')&&data.Status.program
 $('#program-scene').textContent=observed||'Sem confirmação'
 $('#program-notice').textContent=[observed&&data.Status.programAt?'Cena observada desde '+data.Status.programAt:'',data.Status.proof].filter(Boolean).join(' · ')
 const channels=$('#guardian-canal'), previous=channels.value
 html(channels,data.Channels.map(channel=>'<option>'+esc(channel)+'</option>').join(''))
 channels.value=previous || data.Settings.Channel
 const rounds=['FEDERAL','LOOK','PPT','PTM','PT','PTV','PTN','COR']
 html($('#guardian-rodada'),rounds.map(name=>'<option>'+name+'</option>').join(''))
 $('#guardian-data').defaultValue=data.Day
 if (!$('#guardian-data').value) $('#guardian-data').value=data.Day
 if (!$('#guardian-hora').value) {
  const federal=data.Schedule.find(slot=>slot.Day===data.Day && slot.Name==='FEDERAL')
  if (federal) $('#guardian-hora').value=federal.Time
 }
}

function componentRows(items){
 return items.map(({Label,State,Detail})=>{
  const tone=State==='Ativo' ? 'active' : State==='Atenção' ? 'attention' : ''
  return `<div class="guardian-row"><div><b>${esc(Label)}</b><small>${esc(Detail)}</small></div><span class="guardian-pill ${tone}">${esc(State)}</span></div>`
 }).join('')
}

function renderGuardian(report){
 const federal=report.Federal
 $('#guardian-federal-total').textContent=federal.Prizes+'/7'
 $('#guardian-federal-hora').textContent=federal.Time ?
  federal.Time+(federal.Source.startsWith('Estimativa')?' · estimativa':'') : 'Sem horário na agenda'
 $('#guardian-federal-leitura').textContent=federal.Prizes
  ? federal.OCR+'/7 publicados pelo OCR ao vivo'+(federal.Archive?' · '+federal.Archive+' de gravação':'')
  : federal.Time ? 'Aguardando a publicação da Federal.' : 'Aguardando o próximo anúncio.'
 const bar=$('#guardian-federal-meter')
 bar.setAttribute('aria-valuenow',federal.Prizes)
 html(bar,Array.from({length:7},(_,i)=>'<span'+(i<federal.Prizes?' class="filled"':'')+'></span>').join(''))
 $('#guardian-ultima').textContent=report.OCRCheck || 'Aguardando uma leitura do dia.'
 $('#guardian-pendentes').textContent=report.Pending ? (report.Pending===1?'1 resultado':report.Pending+' resultados')+' em conferência.' : 'Nenhum resultado em conferência.'
 html($('#guardian-componentes'),componentRows(report.Components))
 html($('#guardian-canais'),componentRows(report.Channels))
 $('#guardian-journal-status').hidden=report.JournalOK
 $('#guardian-journal-status').textContent='O diário local está indisponível. O estado atual continua acima.'
 html($('#guardian-diario'),(report.Events||[]).slice(-18).reverse().map(event=>
  `<div class="guardian-row"><div><b>${esc(event.Label)}</b><small>${esc(timestamp(event.At))}</small></div><span>${esc(event.State)}</span></div>`
 ).join('')||placeholder('Aguardando o primeiro registro.'))
 $('#guardian-conexao').textContent='Consultado às '+timestamp(report.At)+'.'
 $('#guardian-export').disabled=false
}

async function refreshGuardian(){
 if (refreshPending) return refreshPending
 refreshPending=(async()=>{
  try {
   const [report,audit,recovery,captures]=await Promise.allSettled([
    localRequest('/api/guardian',{signal:AbortSignal.timeout(6000)}),
    localRequest('/api/guardian/resultados',{signal:AbortSignal.timeout(6000)}),
    localRequest('/api/guardian/automacao',{signal:AbortSignal.timeout(6000)}),
    localRequest('/api/guardian/programa',{signal:AbortSignal.timeout(4000)})
   ])
   if(report.status==='fulfilled'){
    latestReport=report.value
    renderGuardian(latestReport)
   }else{
    $('#guardian-conexao').textContent='Diagnóstico indisponível. A consulta será repetida.'
   }
   if(audit.status==='fulfilled'){
    latestVerification=audit.value
    renderVerification(latestVerification)
   }else{
    $('#guardian-resultados-status').textContent='Conferência indisponível. A consulta será repetida.'
   }
   if(!recoveryPending){
    if(recovery.status==='fulfilled'){
     latestRecovery=recovery.value
     renderRecovery(latestRecovery)
    }else{
     $('#guardian-recovery-status').textContent='Recuperação indisponível. A consulta será repetida.'
    }
   }
   if(captures.status==='fulfilled'){
    latestCaptures=captures.value
    renderCaptures(latestCaptures)
   }else{
    latestCaptures=[]
    html($('#program-history'),placeholder('Capturas indisponíveis. A consulta será repetida.'))
   }
  } catch(e) {
   $('#guardian-conexao').textContent=e.message
  } finally {
   refreshPending=null
  }
 })()
 return refreshPending
}

function renderCaptures(list){
 const rows=list.map(capture=>{
  const details=capture.Rounds.map(round=>{
   const rows=round.Prizes
   const live=rows.filter(p=>p.Origin.startsWith('OCR')).length
   const portal=rows.filter(p=>/^(Rio|LOOK) · /.test(p.Origin)).length
   const archive=rows.filter(p=>p.Origin==='Arquivo do canal').length
   const rest=rows.length-live-portal-archive
   const readers=[...new Set(rows.map(p=>p.Reader).filter(Boolean))]
   const read=rows.filter(p=>p.ReadAt).length
   const sources=['OCR '+live, 'portal '+portal,archive?'gravação '+archive:'',rest?'outras origens '+rest:''].filter(Boolean)
   return `<small>${esc(round.Name)} · ${esc(round.Time)} · ${read}/7 lidos na live${readers.length?' em '+esc(readers.join(', ')):''}</small><small>Publicação · ${sources.join(' · ')}</small>`
  }).join('')
  return `<div class="guardian-row"><div><b>${esc(timestamp(capture.At))}</b>${details}<small>Transmissão ${capture.Streaming?'ativa':'inativa'} · Gravação ${capture.Recording?'ativa':'inativa'}</small></div><a href="/api/guardian/programa/${encodeURIComponent(capture.SHA256)}" target="_blank" rel="noopener">Ver captura ↗</a></div>`
 })
 html($('#program-history'),rows.join('')||placeholder('Aguardando o primeiro placar completo no Programa.'))
}

function renderRecovery(report){
 $('#guardian-automatic').checked=report.Automatic
 $('#guardian-recovery-status').textContent=report.StorageError || report.State+(report.Issue?' · '+report.Issue:'')
 const age=value=>value===null?'aguardando sinal':value+' s'
 $('#guardian-recovery-progress').textContent='Últimos sinais · motor: '+age(report.WorkerAgeSeconds)+' · leitor: '+age(report.ReaderAgeSeconds)+' · controle do OBS: '+age(report.OBSAgeSeconds)+'.'
 $('#guardian-recovery-limit').textContent='Máximo de '+report.HourlyLimit+' tentativas por hora, com intervalo de '+report.CooldownSeconds/60+' minutos. Retorno conferido por até '+report.VerifySeconds/60+' minutos.'+(report.NextAttempt?' Próxima tentativa permitida a partir de '+timestamp(report.NextAttempt)+'.':'')
 const causes={'motor-sem-resposta':'Motor sem resposta','leitor-sem-progresso':'Leitor sem progresso','controle-obs-sem-progresso':'Controle do OBS sem progresso'}
 html($('#guardian-recovery-events'),(report.Events||[]).slice(-8).reverse().map(event=>
  `<div class="guardian-row"><div><b>${esc(causes[event.Cause]||'Recuperação')}</b><small>${esc(timestamp(event.At))}${event.Finished?' · conferido em '+esc(timestamp(event.Finished)):''}</small>${event.Action?'<small>'+esc(event.Action)+'</small>':''}${event.Evidence?.length?'<small>'+esc(event.Evidence.join(' · '))+'</small>':''}</div><span>${esc(event.State)}</span></div>`
 ).join('')||placeholder('Nenhuma recuperação foi necessária.'))
}

async function recoveryAction(path,body){
 if(recoveryPending)return
 recoveryPending=true
 $('#guardian-automatic').disabled=true
 $('#guardian-recover').disabled=true
 try{
  latestRecovery=await localRequest('/api/guardian/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(6000)})
  renderRecovery(latestRecovery)
 }catch(e){
  if(latestRecovery)renderRecovery(latestRecovery)
  $('#guardian-recovery-status').textContent=e.message
 }finally{
  recoveryPending=false
  $('#guardian-automatic').disabled=false
  $('#guardian-recover').disabled=false
 }
}
$('#guardian-automatic').onchange=e=>recoveryAction('automacao',{Automatic:e.target.checked})
$('#guardian-recover').onclick=()=>recoveryAction('recuperar',{})

function verificationProgramRow(program){
 if(!program?.State)return ''
 const label=esc(program.State)
 const capture=/^[a-f0-9]{64}$/.test(program.SHA256||'')
 return `<small>Programa · ${capture?`<a href="/api/guardian/programa/${program.SHA256}" target="_blank" rel="noopener">${label}</a>`:label}</small>`
}

function renderVerification(report){
 const days=report.Days||[]
 const age=Math.abs(Date.now()-Date.parse(report.At))
 const stale=!Number.isFinite(age)||age>2*report.IntervalSeconds*1000
 const lastCheck=Number.isFinite(age)?' · '+timestamp(report.At):''
 const status=report.StorageError || (days.length
  ? (stale?'Conferência desatualizada':'Última conferência')+lastCheck
    +(stale?' · aguardando nova leitura.':' · verificação automática a cada '+report.IntervalSeconds+' segundos.')
  : 'Aguardando a primeira conferência automática.')
 $('#guardian-resultados-status').textContent=status+(report.ProgramError?' '+report.ProgramError:'')
 html($('#guardian-resultados'),days.map(day=>{
  const incomplete=day.Slots.filter(slot=>slot.State==='Incompleta')
  const closure=day.ClosedAt?`<small>Fechamento · ${esc(timestamp(day.ClosedAt))}</small>`:''
  const proof=day.ProgramExpected?`<small>Programa · ${day.ProgramMatched}/${day.ProgramExpected} com captura compatível${day.ProgramDivergent?' · '+day.ProgramDivergent+' divergente(s)':''}</small>`:''
  const missing=incomplete.map(slot=>`<small>${esc(slot.Name)} · ${esc(slot.Time)}${slot.Estimated?' · estimativa':''} · ${slot.Count}/7 · faltam ${slot.Missing.map(n=>n+'º').join(', ')}</small>`).join('')
  return `<div class="guardian-row"><div><b>${esc(day.Day)} · ${esc(day.State)}</b>${closure}<small>${day.Complete}/${day.Due} rodadas vencidas completas · ${day.Missing} prêmios ausentes em horários confirmados · ${day.EstimatedMissing} em estimativas · ${day.OCRCount} prêmios publicados por OCR</small>${proof}${missing}</div></div>`
 }).join('')||placeholder('Nenhuma conferência disponível.'))
 html($('#guardian-duplas'),days.flatMap(day=>[
  ...day.Pairs.map(pair=>`<div class="guardian-row"><div><b>${esc(day.Day)} · ${esc(pair.Rio)} + ${esc(pair.Look)}</b><small>${esc(pair.RioTime)} / ${esc(pair.LookTime)} · ${pair.RioCount}/7 + ${pair.LookCount}/7 · OCR ${pair.RioOCR}/7 + ${pair.LookOCR}/7</small>${verificationProgramRow(pair.Program)}</div><span>${esc(pair.State)}</span></div>`),
  ...day.Slots.filter(slot=>slot.SoloRio||slot.Program?.State).map(slot=>`<div class="guardian-row"><div><b>${esc(day.Day)} · ${esc(slot.Name)} · ${esc(slot.Time)}</b>${slot.SoloRio?'<small>Sem dupla na agenda</small>':''}${verificationProgramRow(slot.Program)}</div><span>${slot.Count}/7</span></div>`)
 ]).join('')||placeholder('Aguardando a agenda.'))
 html($('#guardian-regressoes'),days.flatMap(day=>[...day.Issues,...(day.Changes||[])].map(issue=>
  `<div class="guardian-row"><div><b>${esc(day.Day)} · ${esc(issue.Round)}${issue.Prize?' · '+issue.Prize+'º':''}</b><small>${esc(issue.Detail)} · ${esc(timestamp(issue.At))}</small></div></div>`
 )).join('')||placeholder('Nenhuma inconsistência ou alteração detectada desde a primeira conferência.'))
}

$('#guardian-refresh').onclick=refreshGuardian
setInterval(()=>{if(selectedTab==='guardian')refreshGuardian()},5000)
$('#guardian-audit').onclick=async e=>{
 const button=e.currentTarget, output=$('#guardian-audit-out')
 button.disabled=true
 output.textContent='Conferindo os arquivos do motor…'
 try {
  lastAudit=await localRequest('/api/guardian/auditoria')
  const missing=lastAudit.Missing||[], changed=lastAudit.Different||[]
  output.textContent=lastAudit.Equal+' de '+lastAudit.Checked+' arquivos conferem com o executável.'
   +(missing.length?' Ausentes · '+missing.join(', ')+'.':'')
   +(changed.length?' Diferentes · '+changed.join(', ')+'.':'')
   +' O config.py é personalizável.'
 }catch(e){output.textContent=e.message}
 finally{button.disabled=false}
}

$('#guardian-export').onclick=()=>{
 if (!latestReport) return
 const file=new Blob([JSON.stringify({status:latestReport,programa:latestCaptures,resultados:latestVerification||null,recuperacao:latestRecovery||null,auditoria:lastAudit||null},null,2)],{type:'application/json'})
 const url=URL.createObjectURL(file)
 const link=document.createElement('a')
 link.href=url
 link.download='KYARA-GUARDIAN.json'
 link.click()
 setTimeout(()=>URL.revokeObjectURL(url),1000)
}

let activeSample
function resetSample() {
 activeSample?.abort()
 activeSample = null
 $('#guardian-testar').disabled = false
 $('#guardian-ocr-out').textContent = ''
 $('#guardian-ocr-posicoes').replaceChildren()
}
$('#guardian-lab').addEventListener('input', resetSample)

export function prepareSample(file) {
 resetSample()
 const selection = new DataTransfer()
 selection.items.add(file)
 $('#guardian-amostra').files = selection.files
 const channel = $('#guardian-canal')
 const lab = $('#guardian-lab')
 channel.focus({preventScroll:true})
 lab.scrollIntoView({block:'center'})
 // A primeira consulta do Guardian pode expandir os painéis acima do laboratório.
 refreshPending?.then(() => {
  if (document.activeElement === channel && selectedTab === 'guardian') {
   lab.scrollIntoView({block:'center'})
  }
 })
}

function readSample(sample, params, signal) {
 return localRequest('/api/guardian/ocr?' + new URLSearchParams(params), {
  method:'POST', body:sample, signal:AbortSignal.any([signal, AbortSignal.timeout(90000)])
 })
}

$('#guardian-lab').onsubmit=async e=>{
 e.preventDefault()
 if (activeSample) return
 const button=$('#guardian-testar'), output=$('#guardian-ocr-out'), positions=$('#guardian-ocr-posicoes')
 const sample=$('#guardian-amostra').files[0]
 const expected=$('#guardian-gabarito').value.trim().split(/[\s,]+/).filter(Boolean)
 positions.replaceChildren()
 if (!sample || sample.size>8*1024*1024) {output.textContent='Escolha uma imagem JPEG ou PNG de até 8 MB.';return}
 if (expected.length>7 || expected.some(n=>!/^\d{3,5}$/.test(n))) {output.textContent='Informe até sete números em ordem, com os zeros à esquerda.';return}
 const params={
  canal:$('#guardian-canal').value,rodada:$('#guardian-rodada').value,
  data:$('#guardian-data').value,hora:$('#guardian-hora').value
 }
 const request = new AbortController()
 activeSample = request
 button.disabled=true
 output.textContent='Lendo a imagem com o PaddleOCR…'
 try {
  const result=await readSample(sample,params,request.signal)
  if (request !== activeSample) return
  const rows=new Map(result.rows.map(row=>[row.prize,row]))
  const count=expected.filter((number,i)=>rows.get(i+1)?.number===number).length
  output.textContent=result.message+(expected.length?' · '+count+'/'+expected.length+' iguais ao gabarito':'')
  for(let i=1;i<=7;i++){
   const row=rows.get(i), correct=expected[i-1]
   const detail=row ? (correct ? (row.number===correct?'Igual ao gabarito':'Diverge · esperado '+correct) : (row.accepted?'Alta confiança':'Precisa de confirmação'))+
    ' · '+Math.round(row.confidence*100)+'%' : 'Sem leitura'
   const line=document.createElement('div')
   line.className='guardian-row'
   const label=document.createElement('b'), value=document.createElement('small')
   label.textContent=i+'º · '+(row?.number||'—')
   value.textContent=detail
   line.append(label,value)
   positions.append(line)
  }
 }catch(e){
  if (request === activeSample) output.textContent=e.name==='TimeoutError'?'Tempo de leitura esgotado. Tente novamente.':e.message
 }finally{
  if (request === activeSample) {
   activeSample = null
   button.disabled = false
  }
 }
}

async function checkUpdate(){
 if(updatePending)return
 const button=$('#atualizacao-verificar'), output=$('#atualizacao-status')
 const install=$('#atualizacao-instalar')
 updatePending=updateChecked=button.disabled=true
 officialVersion=''
 install.hidden=true
 output.textContent='Consultando o GitHub…'
 try {
  const info=await localRequest('/api/atualizacao',{signal:AbortSignal.timeout(10000)})
  const labels={
   'disponivel':'Atualização disponível. Versão '+info.Latest+'.',
   'em-dia':'A Kyara já está na última versão publicada.',
   'instalada-mais-recente':'A sua instalação é mais recente que a versão publicada.',
   'sem-publicacao':'Nenhuma versão para download foi publicada no GitHub.'
  }
  output.textContent=labels[info.State] || 'O GitHub não informou uma atualização.'
  $('#atualizacao-github').href=info.Page
  if(info.Automatic && info.State==='disponivel'){
   officialVersion=info.Latest
   install.hidden=false
  }
 }catch(e){output.textContent=e.message}
 finally{updatePending=button.disabled=false}
}
$('#atualizacao-verificar').onclick=checkUpdate

async function installUpdate(button,output,options){
 if(!confirm('Atualizar o executável em uso e reabrir a Kyara? Faça isso durante uma pausa da apuração.'))return
 button.disabled=true
 output.textContent='Preparando a atualização e conferindo o SHA-512…'
 try{
  const update=await localRequest('/api/atualizacao/instalar',{method:'POST',signal:AbortSignal.timeout(100000),...options})
  restartingBoot=update.BootID
  output.textContent='SHA-512 conferido. A Kyara está reiniciando com o mesmo perfil.'
 }catch(e){
  output.textContent=e.message
  button.disabled=false
 }
}
$('#atualizacao-instalar').onclick=e=>{
 if(!officialVersion)return
 installUpdate(e.currentTarget,$('#atualizacao-status'),{headers:{'Content-Type':'application/json'},body:JSON.stringify({Version:officialVersion})})
}

const approval=$('#atualizacao-comprovacao')
const hashInput=$('#atualizacao-hash')
const exeInput=$('#atualizacao-exe')
const verifyButton=$('#atualizacao-conferir')
const endUpdate=$('#atualizacao-encerrar')
const expectedName='Kyara-Studio-3.exe'
const updateLimit=96*1024*1024
const sha512Manifest=/^([0-9a-f]{128})[ \t]+\*?Kyara-Studio-3\.exe$/i

function updateHashAlgorithm(value){
 if(typeof value!=='string')return ''
 if(/^[0-9a-f]{128}$/i.test(value))return 'SHA-512'
 if(/^[0-9a-f]{64}$/i.test(value))return 'SHA-256'
 return ''
}

function invalidateVerification(){
 fileChecked=null
 verification++
 verifyButton.disabled=false
 endUpdate.disabled=true
 endUpdate.textContent='Encerrar para atualizar'
 approval.textContent=''
}

exeInput.onchange=invalidateVerification
hashInput.oninput=()=>{
 receipt=null
 $('#atualizacao-recibo').value=''
 invalidateVerification()
}
$('#atualizacao-recibo').onchange=async e=>{
 const field=e.currentTarget, sample=field.files[0]
 invalidateVerification()
 receipt=null
 hashInput.value=''
 if(!sample)return
 try {
  if(sample.size>1048576)throw Error()
  const text=(await sample.text()).trim()
  if(field.files[0]!==sample)return
  const manifest=sha512Manifest.exec(text)
  if(manifest){
   hashInput.value=manifest[1]
   approval.textContent='SHA-512 lido. Selecione o executável da mesma entrega.'
   return
  }
  const proof=JSON.parse(text)
  const spec=proof.instalador?.nome===expectedName ? proof.instalador : proof.central
  const expected=spec?.sha512 ?? spec?.sha256
  const algorithm=spec?.sha512!=null?'SHA-512':'SHA-256'
  if(proof.projeto!=='kyara-studio-3' || spec?.nome!==expectedName || updateHashAlgorithm(expected)!==algorithm ||
    !Number.isSafeInteger(spec.bytes) || spec.bytes<=0 || spec.bytes>updateLimit)throw Error()
  receipt=spec
  hashInput.value=expected
  approval.textContent='Comprovante lido. Confira o executável da mesma entrega.'
 }catch{
  if(field.files[0]===sample)approval.textContent='Selecione o SHA512.txt ou o comprovante da Kyara Studio 3.'
 }
}

$('#atualizacao-conferencia').onsubmit=async e=>{
 e.preventDefault()
 if(verifyButton.disabled)return
 invalidateVerification()
 const generation=verification, file=exeInput.files[0], expected=hashInput.value.trim().toLowerCase()
 if(!file || file.name.toLowerCase()!==expectedName.toLowerCase() || file.size<2 || file.size>updateLimit){
  approval.textContent='Escolha o executável Kyara-Studio-3.exe de até 96 MB.';return
 }
 const algorithm=updateHashAlgorithm(expected)
 if(!algorithm){approval.textContent='Informe os 128 caracteres do SHA-512 ou os 64 do SHA-256.';return}
 if(receipt && file.size!==receipt.bytes){approval.textContent='O tamanho do executável diverge do comprovante.';return}
 verifyButton.disabled=true
 approval.textContent='Conferindo o executável no computador…'
 try {
  const data=await file.arrayBuffer()
  if(generation!==verification)return
  const signature=new Uint8Array(data,0,2)
  if(signature[0]!==77 || signature[1]!==90)throw Error('O arquivo selecionado não é um executável Windows.')
  const digest=await crypto.subtle.digest(algorithm,data)
  const actual=Array.from(new Uint8Array(digest),byte=>byte.toString(16).padStart(2,'0')).join('')
  if(generation!==verification)return
  if(actual!==expected){approval.textContent=`O ${algorithm} diverge da entrega. Selecione o executável correto.`;return}
  fileChecked={file,expected,algorithm}
  endUpdate.disabled=false
  endUpdate.textContent=algorithm==='SHA-512'?'Atualizar e reabrir':'Encerrar para atualizar'
  approval.textContent=`${algorithm} conferido. Atualize durante uma pausa da apuração.`
 }catch(e){if(generation===verification)approval.textContent=e.message || 'A conferência do executável falhou.'}
 finally{if(generation===verification)verifyButton.disabled=false}
}
$('#atualizacao-downloads').onclick=async()=>{
 try {
  await localRequest('/api/atualizacao/pasta',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"abrir":true}'})
 } catch(e) {approval.textContent=e.message}
}
endUpdate.onclick=async()=>{
 if (!fileChecked || fileChecked.file!==exeInput.files[0] ||
     fileChecked.expected!==hashInput.value.trim().toLowerCase()) return
 if(fileChecked.algorithm==='SHA-512'){
  await installUpdate(endUpdate,approval,{headers:{'Content-Type':'application/octet-stream','X-Kyara-SHA512':fileChecked.expected},body:fileChecked.file})
  return
 }
 if(!confirm('Encerrar a Kyara para atualizar? A coleta e a saída do OBS ficam em pausa até você reabrir a central.'))return
 endUpdate.disabled=true
 try{
  await state({Op:'quit'})
  approval.textContent='Central encerrada. Coloque o executável conferido na pasta da Kyara e abra-o dessa pasta.'
 }catch(e){endUpdate.disabled=false;approval.textContent=e.message}
}
