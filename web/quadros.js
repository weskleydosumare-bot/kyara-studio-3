function decodedFrame(video) {
 if (typeof VideoFrame !== 'function') return null
 let frame
 try {
  frame = new VideoFrame(video)
  if (!Number.isFinite(frame.timestamp)) return null
  return {start: frame.timestamp / 1e6, duration: frame.duration > 0 ? frame.duration / 1e6 : null}
 } catch {
  return null
 } finally {
  frame?.close()
 }
}

function waitFor(video, event, signal) {
 return new Promise((resolve, reject) => {
  signal.throwIfAborted()
  const ready = () => finish()
  const failed = () => finish(Error('Não foi possível decodificar o vídeo.'))
  const cancel = () => finish(signal.reason)
  const timeout = setTimeout(() => finish(Error('Tempo esgotado ao buscar um quadro.')), 8000)
  function finish(error) {
   clearTimeout(timeout)
   video.removeEventListener(event, ready)
   video.removeEventListener('error', failed)
   signal.removeEventListener('abort', cancel)
   if (error) reject(error)
   else resolve()
  }
  video.addEventListener(event, ready)
  video.addEventListener('error', failed)
  signal.addEventListener('abort', cancel)
 })
}

async function seekFrame(video, time, signal) {
 signal.throwIfAborted()
 // O relógio pode mudar antes do quadro e pode avançar além do último quadro.
 if (Math.abs(video.currentTime - time) > .00001) {
  const ready = waitFor(video, 'seeked', signal)
  video.currentTime = time
  await ready
 }
 let frame
 for (const delay of [0, 20, 50, 100, 200]) {
  if (delay) await new Promise(resolve => setTimeout(resolve, delay))
  signal.throwIfAborted()
  if (video.error) throw Error('Não foi possível decodificar o quadro em ' + seconds(time) + '.')
  if (video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) continue
  if (typeof VideoFrame !== 'function') return null
  frame = decodedFrame(video)
  if (frame && frame.start - .1 <= time && time <= frame.start + (frame.duration || 0) + .25) return frame
 }
 if (video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) throw Error('Quadro indisponível em ' + seconds(time) + '.')
 return frame ?? null
}

export function missingFrame(check, time) {
 return check?.coverage === 'early-end' && time > check.end + check.margin
}

// Teste a cauda antes de marcar lacunas. Quadros válidos podem ficar visíveis
// por vários segundos em vídeos com intervalos variáveis entre apresentações.
export async function sampleVideo(url, points, onFrame, signal = new AbortController().signal) {
 const video = document.createElement('video')
 video.muted = true
 video.preload = 'auto'
 try {
  const loading = waitFor(video, 'loadeddata', signal)
  video.src = url
  await loading
  if (!video.videoWidth || !video.videoHeight) throw Error('Vídeo sem imagem.')
  const duration = video.duration
  if (!Number.isFinite(duration) || duration <= 0) throw Error('O arquivo não informa uma duração válida.')
  const last = await seekFrame(video, duration - Math.min(.005, duration / 10), signal)
  const margin = .05 + Math.min(.2, duration * .03)
  const end = last ? last.start + (last.duration || 0) : null
  let coverage = 'unverified'
  if (last && duration - end <= margin) coverage = 'confirmed'
  else if (last?.duration) coverage = 'early-end'
  const info = {width:video.videoWidth, height:video.videoHeight, duration, end, margin, coverage}
  for (const ratio of points) {
   const time = Math.round(ratio * duration * 1e6) / 1e6
   const frame = await seekFrame(video, time, signal)
   onFrame(video, {time, observed:frame?.start ?? null, missing:missingFrame(info, time)})
  }
  return info
 } finally {
  video.removeAttribute('src')
  video.load()
 }
}

export function seconds(time) {
 return time.toLocaleString('pt-BR', {maximumFractionDigits:2}) + ' s'
}
