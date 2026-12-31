import {$} from './core.js'

const player=$('#music-preview'), file=$('#music-file'), volume=$('#music-volume'), enabled=$('#music-enabled')
let track,busy=false

function setControls(){
 const hasTrack=!!track?.ID
 for(const el of [enabled,volume,$('#music-save'),$('#music-listen'),$('#music-remove')])el.disabled=busy||!hasTrack
 file.disabled=$('#music-upload button').disabled=busy
}

export function renderMusic(data){
 const next=data.Music
 if(!next)return
 const changed=!track || next.ID!==track.ID
 if(changed){
  player.pause()
  player.removeAttribute('src')
  player.load()
  player.hidden=true
 }
 // Preserve só os campos editados aqui e acompanhe mudanças das outras janelas.
 if(changed || enabled.checked===track.Enabled)enabled.checked=next.Enabled
 if(changed || +volume.value===track.Volume){
  volume.value=next.Volume
  if(changed || next.Volume!==track.Volume)player.volume=+volume.value/100
 }
 track=next
 $('#music-track').textContent=next.ID?next.Name:'Nenhuma faixa adicionada'
 $('#music-volume-label').textContent=`${volume.value}%`
 setControls()
}

export function attachMusic(send,request,toast){
 function lock(action){
  if(busy)return
  busy=true;setControls()
  return action().finally(()=>{busy=false;setControls()})
 }
 volume.oninput=()=>{$('#music-volume-label').textContent=`${volume.value}%`;player.volume=+volume.value/100}
 $('#music-upload').onsubmit=e=>{
  e.preventDefault()
  const chosen=file.files[0]
  if(!chosen)return
  if(chosen.size>48*1024*1024){toast('O arquivo excede 48 MB.');return}
  lock(async()=>{
   const ok=await request(async()=>{
    const params=new URLSearchParams({nome:chosen.name})
    if(track)params.set('faixa',track.ID)
    const t=await fetch(`/api/musica?${params}`,{
     method:'POST',headers:{'Content-Type':'application/octet-stream'},body:chosen,signal:AbortSignal.timeout(90000)})
    if(!t.ok)throw Error((await t.text()).trim())
    return t.json()
   },'Faixa adicionada. Ative a música para tocar no OBS.')
   if(ok)file.value=''
  })
 }
 $('#music-options').onsubmit=e=>{
  e.preventDefault()
  lock(()=>send('music',{Music:{ID:track.ID,Enabled:enabled.checked,Volume:+volume.value}},'Áudio salvo'))
 }
 $('#music-remove').onclick=()=>lock(()=>send('remove-music',{Music:{ID:track.ID}},'Faixa removida do perfil'))
 $('#music-listen').onclick=()=>{
  if(!track?.ID)return
  if(!player.hasAttribute('src'))player.src=`/media/musica?faixa=${encodeURIComponent(track.ID)}`
  else if(player.error)player.load()
  player.hidden=false
  player.volume=+volume.value/100
  player.play().catch(error=>{
   if(error.name!=='AbortError')toast('Não foi possível tocar esta faixa. Confira o arquivo de áudio.')
  })
 }
}

export function pauseLocalMusic(){player.pause()}
