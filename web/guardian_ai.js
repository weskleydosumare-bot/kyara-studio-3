import {$} from './core.js'

const form = $('#guardian-ai-form')
const refresh = $('#guardian-ai-list')
const analyze = $('#guardian-ai-analyze')
const provider = $('#guardian-ai-provider')
const component = $('#guardian-ai-component')
const model = $('#guardian-ai-model')
const status = $('#guardian-ai-status')
const suggestions = $('#guardian-ai-suggestions')
const gateway = $('#guardian-gateway')
const gatewayPort = $('#guardian-gateway-port')
const gatewayKey = $('#guardian-gateway-key')
const gatewayStatus = $('#guardian-gateway-status')
const gatewaySave = $('#guardian-gateway-save')
const gatewayRemove = $('#guardian-gateway-remove')
const usingGateway = ()=>provider.value==='freellmapi'

function loadOptions(select, values, previous){
 select.replaceChildren()
 for (const [value,label] of values) select.add(new Option(label,value))
 if(values.some(([value])=>value===previous))select.value=previous
}

function show(text){
 status.textContent=text
 suggestions.replaceChildren()
 suggestions.hidden=true
}

async function guardianRequest(path, options={}){
 const response=await fetch('/api/guardian/'+path, {cache:'no-store',...options})
 if(!response.ok)throw Error((await response.text()).trim())
 if(response.status===204)return
 return response.json()
}

function clearModels(){
 loadOptions(model,[['','Consulte os modelos disponíveis']],'')
 model.disabled=true
 analyze.disabled=true
}

async function readGateway(){
 gatewayRemove.disabled=true
 try{
  const reply=await guardianRequest('freellmapi',{signal:AbortSignal.timeout(6000)})
  gatewayPort.value=reply.porta
  gatewayStatus.textContent=reply.configurado?'Chave unificada guardada no perfil.':'Informe a chave disponível no aplicativo FreeLLMAPI.'
  gatewayRemove.disabled=!reply.configurado
 }catch(e){gatewayStatus.textContent=e.message||'A configuração local está indisponível.'}
}

provider.onchange=()=>{
 const enabled=usingGateway()
 gateway.hidden=!enabled
 refresh.textContent=enabled?'Consultar FreeLLMAPI':'Consultar Ollama local'
 analyze.textContent=enabled?'Analisar com FreeLLMAPI':'Analisar neste computador'
 gatewayKey.value=''
 clearModels()
 show('')
 if(enabled)readGateway()
}

async function changeGateway(method, body){
 if(refresh.disabled||gatewaySave.disabled)return
 gatewaySave.disabled=true
 gatewayRemove.disabled=true
 refresh.disabled=true
 provider.disabled=true
 try{
  const options={method,signal:AbortSignal.timeout(6000)}
  if(body){options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(body)}
  await guardianRequest('freellmapi',options)
  gatewayKey.value=''
  clearModels()
  show('')
  await readGateway()
 }catch(e){
  await readGateway()
  gatewayStatus.textContent=e.message||'Não foi possível atualizar a configuração.'
 }finally{
  gatewaySave.disabled=false
  refresh.disabled=false
  provider.disabled=false
 }
}

$('#guardian-gateway-form').onsubmit=e=>{
 e.preventDefault()
 changeGateway('PUT',{porta:gatewayPort.valueAsNumber,chave:gatewayKey.value})
}
gatewayRemove.onclick=()=>changeGateway('DELETE')

refresh.onclick=async()=>{
 const remote=usingGateway()
 const previousComponent=component.value,previousModel=model.value
 refresh.disabled=true
 provider.disabled=true
 analyze.disabled=true
 model.disabled=true
 show(remote?'Consultando modelos do FreeLLMAPI…':'Consultando os modelos instalados…')
 try{
  const reply=await guardianRequest(remote?'modelos?provedor=freellmapi':'modelos',{signal:AbortSignal.timeout(6000)})
  loadOptions(component,Object.entries(reply.components),previousComponent)
  if(!reply.available||!reply.models?.length){
   loadOptions(model,[['',remote?'Nenhum modelo disponível':'Nenhum modelo local disponível']],'')
   show(remote?(reply.message||'Habilite um modelo disponível no aplicativo FreeLLMAPI.'):
    (reply.available?'O Ollama respondeu, mas ainda não tem um modelo local disponível.':'O Ollama local está indisponível. O Guardian continua supervisionando a central por regras.'))
   return
  }
  loadOptions(model,reply.models.map(name=>[name,name]),previousModel)
  show(remote?'Modelos disponíveis no FreeLLMAPI.':'Modelos locais disponíveis para análise.')
  model.disabled=false
  analyze.disabled=false
 }catch(e){show(e.message||'A consulta ao provedor não foi concluída.')}
 finally{refresh.disabled=false;provider.disabled=false}
}

form.onsubmit=async e=>{
 e.preventDefault()
 if (refresh.disabled||analyze.disabled||!model.value||!component.value) return
 const remote=usingGateway()
 const selection={modelo:model.value,componente:component.value}
 if(remote)selection.provedor='freellmapi'
 refresh.disabled=true
 provider.disabled=true
 analyze.disabled=true
 model.disabled=true
 component.disabled=true
 show(remote?'Analisando o componente com FreeLLMAPI…':'Analisando o estado do componente neste computador…')
 try {
  const result=await guardianRequest('assessor',{
   method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(selection),signal:AbortSignal.timeout(45000)
  })
  show(result.insufficientEvidence?'O modelo encontrou evidência insuficiente.':'Hipóteses para conferência')
  for (const entry of result.hypotheses){
   const item=document.createElement('li')
   item.textContent=entry
   suggestions.append(item)
  }
  suggestions.hidden=!suggestions.childElementCount
 }catch(e){show(e.message||'O diagnóstico de IA não foi concluído.')}
 finally{
  component.disabled=false
  model.disabled=false
  refresh.disabled=false
  provider.disabled=false
  analyze.disabled=false
 }
}
