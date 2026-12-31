import {$, downloadJSON} from './core.js'
import {missingFrame, sampleVideo, seconds} from './quadros.js'

function thumbnail(video) {
 const canvas = document.createElement('canvas')
 const scale = Math.min(240 / video.videoWidth, 160 / video.videoHeight)
 canvas.width = Math.max(1, Math.round(scale * video.videoWidth))
 canvas.height = Math.max(1, Math.round(scale * video.videoHeight))
 const ctx = canvas.getContext('2d')
 ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
 const {data} = ctx.getImageData(0, 0, canvas.width, canvas.height)
 let dark = 0
 for (let i = 0; i < data.length; i += 4) {
  if (Math.max(data[i], data[i+1], data[i+2]) <= 16) dark++
 }
 return {canvas, black:dark >= canvas.width * canvas.height * .98}
}

export function videoMap(onChange) {
 const panel = $('#video-map')
 const scan = $('#map-scan')
 const strip = $('#map-frames')
 const status = $('#map-status')
 const save = $('#map-report')
 let request
 let current
 let check
 function stop() {
  if (!request) return
  request.abort()
  request = null
  strip.replaceChildren()
  status.textContent = 'Análise cancelada.'
  scan.textContent = 'Analisar 6 pontos'
 }
 function reset() {
  stop()
  if (current) current.ontimeupdate = null
  current = null
  check = null
  panel.hidden = save.hidden = true
  strip.replaceChildren()
  scan.onclick = save.onclick = null
 }
 function open(player, name) {
  current = player
  panel.hidden = false
  function highlight() {
   for (const button of strip.children) {
    if (Math.abs(player.currentTime - Number(button.dataset.time)) < .05) button.setAttribute('aria-current', 'time')
    else button.removeAttribute('aria-current')
   }
  }
  player.ontimeupdate = highlight
  status.textContent = 'Compare trechos e procure quadros escuros sem mover a prévia.'
  scan.textContent = 'Analisar 6 pontos'
  scan.onclick = async () => {
   if (request) return stop()
   request = new AbortController()
   const {signal} = request
   scan.textContent = 'Cancelar'
   save.hidden = true
   save.onclick = null
   strip.replaceChildren()
   status.textContent = 'Lendo o vídeo…'
   const frames = []
   try {
    const info = await sampleVideo(player.src, [0, .2, .4, .6, .8, .95], (video, frame) => {
     const {canvas, black} = thumbnail(video)
     const warning = frame.missing ? 'Sem quadro' : black ? 'Escuro' : ''
     const button = document.createElement('button')
     button.type = 'button'
     button.dataset.time = frame.time
     const label = seconds(frame.time)
     button.setAttribute('aria-label', 'Ir para ' + label + (warning ? ' · ' + warning : ''))
     button.append(canvas, label)
     if (warning) {
      button.className = 'warning'
      const flag = document.createElement('span')
      flag.textContent = warning
      button.append(flag)
     }
     button.onclick = () => {
      player.pause()
      player.currentTime = frame.time
     }
     strip.append(button)
     frames.push({segundos:frame.time, quadroEmSegundos:frame.observed, semQuadro:frame.missing, escuro:black})
     status.textContent = 'Lendo o vídeo… ' + frames.length + ' de 6'
    }, signal)
    if (signal.aborted) return
    check = info
    onChange()
    highlight()
    const warnings = frames.filter(frame => frame.semQuadro || frame.escuro).length
    const summary = warnings === 1 ? '1 ponto para revisar.' : warnings + ' pontos para revisar.'
    const inconclusive = info.coverage === 'unverified' || frames.some(frame => frame.quadroEmSegundos === null)
    const lastFrames = info.coverage === 'early-end'
     ? ' Quadros verificados até ' + seconds(info.end) + ' de ' + seconds(info.duration) + '.'
     : inconclusive ? ' Conferência do tempo dos quadros inconclusiva.' : ''
    status.textContent = (warnings ? summary + ' ' : 'Seis pontos sem alertas. ') +
     'Selecione uma miniatura para ir ao trecho.' + lastFrames
    save.onclick = () => downloadJSON('kyara-mapa-video.json', {
     arquivo:name, largura:info.width, altura:info.height, duracaoEmSegundos:info.duration,
     fimVerificadoEmSegundos:info.end,
     resultado:info.coverage === 'early-end' ? 'Fim sem quadro' : inconclusive ? 'Inconclusivo' : 'Conferido',
     amostras:frames
    })
    save.hidden = false
   } catch (error) {
    if (signal.aborted) return
    status.textContent = error.name === 'Error' ? error.message : 'Não foi possível analisar o vídeo.'
   } finally {
    if (!signal.aborted) {
     request = null
     scan.textContent = 'Repetir análise'
    }
   }
  }
 }
 return {open, reset, stop, missing:time=>missingFrame(check, time)}
}
