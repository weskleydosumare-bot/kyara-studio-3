import {$,waitingMusic} from './core.js'

const player=$('#music-preview'), file=$('#music-file'), volume=$('#music-volume'), enabled=$('#music-enabled')
let track,editing=false,busy=false

function setControls(){
 const hasTrack=!!track?.ID
 for(const el of [enabled,volume,$('#music-save'),$('#music-listen'),$('#music-remove')])el.disabled=busy||!hasTrack
 file.disabled=$('#music-upload button').disabled=busy
}

export function renderMusic(data){
 const next=data.Music
 if(!next)return
 if(next.ID!==track?.ID){
  editing=false
  player.pause()
  player.removeAttribute('src')
  player.load()
  player.hidden=true
 }
 if(next.ID && !editing && track?.Volume!==next.Volume)player.volume=waitingMusic(null,next).volume/100
 track=next
 $('#music-track').textContent=next.ID?next.Name:'Nenhuma faixa adicionada'
 if(!editing){enabled.checked=next.Enabled;volume.value=next.Volume}
 $('#music-volume-label').textContent=`${volume.value}%`
 setControls()
}

export function attachMusic(send,request,toast){
 function lock(action){
  if(busy)return
  busy=true;setControls()
  return action().finally(()=>{busy=false;setControls()})
 }
 volume.oninput=()=>{editing=true;$('#music-volume-label').textContent=`${volume.value}%`;player.volume=+volume.value/100}
 enabled.onchange=()=>{editing=true}
 $('#music-upload').onsubmit=e=>{
  e.preventDefault()
  const chosen=file.files[0]
  if(!chosen)return
  if(chosen.size>48*1024*1024){toast('O arquivo excede 48 MB.');return}
  lock(async()=>{
   const ok=await request(async()=>{
    const t=await fetch(`/api/musica?${new URLSearchParams({nome:chosen.name})}`,{
     method:'POST',headers:{'Content-Type':'application/octet-stream'},body:chosen,signal:AbortSignal.timeout(90000)})
    if(!t.ok)throw Error((await t.text()).trim())
    return t.json()
   },'Faixa adicionada. Ative a música para tocar no OBS.')
   if(ok)file.value=''
  })
 }
 $('#music-options').onsubmit=e=>{
  e.preventDefault()
  lock(async()=>{
   if(await send('music',{Music:{ID:track.ID,Enabled:enabled.checked,Volume:+volume.value}},'Áudio salvo'))editing=false
  })
 }
 $('#music-remove').onclick=()=>lock(()=>send('remove-music',{Music:{ID:track.ID}},'Faixa removida do perfil'))
 $('#music-listen').onclick=()=>{
  if(!track?.ID)return
  if(!player.hasAttribute('src'))player.src=waitingMusic(null,track).src
  player.hidden=false
  player.volume=+volume.value/100
  player.play().catch(()=>toast('Não foi possível tocar esta faixa. Confira o arquivo de áudio.'))
 }
}

export function pauseLocalMusic(){player.pause()}
