import {$} from './core.js'

const form = $('#guardian-ai-form')
const refresh = $('#guardian-ai-list')
const analyze = $('#guardian-ai-analyze')
const component = $('#guardian-ai-component')
const model = $('#guardian-ai-model')
const status = $('#guardian-ai-status')
const suggestions = $('#guardian-ai-suggestions')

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
 return response.json()
}

refresh.onclick=async()=>{
 const previousComponent=component.value,previousModel=model.value
 refresh.disabled=true
 analyze.disabled=true
 model.disabled=true
 show('Consultando os modelos instalados…')
 try{
  const reply=await guardianRequest('modelos',{signal:AbortSignal.timeout(6000)})
  loadOptions(component,Object.entries(reply.components),previousComponent)
  if(!reply.available||!reply.models?.length){
   loadOptions(model,[['','Nenhum modelo local disponível']],'')
   show(reply.available ? 'O Ollama respondeu, mas ainda não tem um modelo local disponível.' : 'O Ollama local está indisponível. O Guardian continua supervisionando a central por regras.')
   return
  }
  loadOptions(model,reply.models.map(name=>[name,name]),previousModel)
  show('Modelos locais disponíveis para análise.')
  model.disabled=false
  analyze.disabled=false
 }catch(e){show(e.message||'A consulta ao Ollama local não foi concluída.')}
 finally{refresh.disabled=false}
}

form.onsubmit=async e=>{
 e.preventDefault()
 if (analyze.disabled||!model.value||!component.value) return
 const selection={modelo:model.value,componente:component.value}
 refresh.disabled=true
 analyze.disabled=true
 model.disabled=true
 component.disabled=true
 show('Analisando o estado do componente neste computador…')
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
  analyze.disabled=false
 }
}
