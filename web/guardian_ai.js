import {$} from './core.js'

const form = $('#guardian-ai-form')
const refresh = $('#guardian-ai-list')
const analyze = $('#guardian-ai-analyze')
const provider = $('#guardian-ai-provider')
const component = $('#guardian-ai-component')
const model = $('#guardian-ai-model')
const status = $('#guardian-ai-status')
const suggestions = $('#guardian-ai-suggestions')
const freePanel = $('#guardian-freellm-panel')
const freeForm = $('#guardian-freellm-form')
const freePort = $('#guardian-freellm-port')
const freeKey = $('#guardian-freellm-key')
const freeClear = $('#guardian-freellm-clear')
const freeStatus = $('#guardian-freellm-status')
let settingsInFlight = false

function loadOptions(select, values, previous){
 select.replaceChildren()
 for(const [value,label] of values) select.add(new Option(label,value))
 if(values.some(([value])=>value===previous))select.value=previous
}

function show(text){
 status.textContent=text
 suggestions.replaceChildren()
 suggestions.hidden=true
}

async function guardianRequest(path, options={}){
 const response=await fetch('/api/guardian/'+path,{cache:'no-store',...options})
 if(!response.ok)throw Error((await response.text()).trim())
 return response.json()
}

function invalidateModels(){
 loadOptions(model,[['','Consulte os modelos']],'')
 model.disabled=true
 analyze.disabled=true
 show('')
}

function showFreeSettings(reply){
 freePort.value=reply.port
 freeKey.value=''
 freeKey.placeholder=reply.configured?'Chave cadastrada':'Cole a chave do painel FreeLLMAPI'
 freeClear.disabled=!reply.configured&&!reply.problem
 freeStatus.textContent=reply.problem?'A chave salva não pôde ser lida. Informe uma nova.':
  !reply.configured?'Cadastre a chave unificada do roteador.':
  reply.persistent?'Chave protegida no perfil do Windows.':'Chave disponível nesta sessão.'
}

async function freeSettings(payload){
 if(settingsInFlight)return
 settingsInFlight=true
 provider.disabled=true
 refresh.disabled=true
 analyze.disabled=true
 const submit=freeForm.querySelector('[type=submit]')
 submit.disabled=true
 freeClear.disabled=true
 try{
  const options={signal:AbortSignal.timeout(6000)}
  if(payload)Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
  showFreeSettings(await guardianRequest('freellmapi',options))
  if(payload)invalidateModels()
 }catch(error){
  freeStatus.textContent=error.message
  freeClear.disabled=false
 }finally{
  settingsInFlight=false
  submit.disabled=false
  provider.disabled=false
  refresh.disabled=false
 }
}

provider.onchange=()=>{
 invalidateModels()
 const free=provider.value==='freellmapi'
 freePanel.hidden=!free
 freeKey.value=''
 if(free){
  freePanel.open=true
  freeSettings()
 }
}

freeForm.onsubmit=event=>{
 event.preventDefault()
 freeSettings({porta:Number(freePort.value),chave:freeKey.value})
}
freeClear.onclick=()=>freeSettings({apagar:true})

refresh.onclick=async()=>{
 if(settingsInFlight)return
 const previousComponent=component.value,previousModel=model.value
 const free=provider.value==='freellmapi'
 refresh.disabled=true
 provider.disabled=true
 analyze.disabled=true
 model.disabled=true
 freePanel.inert=true
 show(free?'Consultando o FreeLLMAPI…':'Consultando os modelos instalados…')
 try{
  const reply=await guardianRequest(free?'modelos?provedor=freellmapi':'modelos',{signal:AbortSignal.timeout(6000)})
  loadOptions(component,Object.entries(reply.components),previousComponent)
  if(!reply.available||!reply.models?.length){
   loadOptions(model,[['','Nenhum modelo disponível']],'')
   show(free?(reply.error||'O FreeLLMAPI respondeu sem modelos prontos. Confira os provedores no roteador.'):
    reply.available?'O Ollama respondeu, mas ainda não tem um modelo local disponível.':'O Ollama local está indisponível. O Guardian continua supervisionando a central por regras.')
   return
  }
  loadOptions(model,reply.models.map(name=>[name,name==='auto'&&free?'Automático (auto)':name]),previousModel)
  show(free?'Selecione um modelo do FreeLLMAPI.':'Modelos locais disponíveis para análise.')
  model.disabled=false
  analyze.disabled=false
 }catch(error){show(error.message||'A consulta aos modelos não foi concluída.')}
 finally{
  refresh.disabled=false
  provider.disabled=false
  freePanel.inert=false
 }
}

form.onsubmit=async event=>{
 event.preventDefault()
 if(analyze.disabled||!model.value||!component.value)return
 const selection={modelo:model.value,componente:component.value}
 const free=provider.value==='freellmapi'
 if(free)selection.provedor='freellmapi'
 refresh.disabled=true
 provider.disabled=true
 analyze.disabled=true
 model.disabled=true
 component.disabled=true
 freePanel.inert=true
 show(free?'Consultando o FreeLLMAPI…':'Analisando o estado do componente neste computador…')
 try{
  const result=await guardianRequest('assessor',{
   method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(selection),signal:AbortSignal.timeout(46000)
  })
  show(result.insufficientEvidence?'O modelo encontrou evidência insuficiente.':'Hipóteses para conferência')
  for(const entry of result.hypotheses){
   const item=document.createElement('li')
   item.textContent=entry
   suggestions.append(item)
  }
  suggestions.hidden=!suggestions.childElementCount
 }catch(error){show(error.message||'O diagnóstico de IA não foi concluído.')}
 finally{
  component.disabled=false
  model.disabled=false
  refresh.disabled=false
  provider.disabled=false
  analyze.disabled=false
  freePanel.inert=false
 }
}
