import {$, animalImage, animals, bingoSound, esc, html, originalMedia, pad, waitingVideo} from './core.js'
import {mediaCrop} from './recorte.js'
import {videoMap} from './mapa_video.js'

const stage = $('#media-content')
const info = $('#media-info')
const notice = $('#media-notice')
const crop = mediaCrop(refreshActions)
const map = videoMap(refreshActions)
let sources = []
let libraryKey
let selected
let preview
let inspection
const wavHeaderLimit = 64 * 1024

function detail(label, value) {
 const entry = document.createElement('div')
 const term = document.createElement('dt')
 const description = document.createElement('dd')
 term.textContent = label
 description.textContent = value
 entry.append(term, description)
 info.append(entry)
}

function formatSize(size) {
 if (size === 1) return '1 byte'
 const units = ['bytes', 'KB', 'MB', 'GB']
 let unit = 0
 while (size >= 1024 && unit < units.length - 1) {
  size /= 1024
  unit++
 }
 return size.toLocaleString('pt-BR', {maximumFractionDigits:2}) + ' ' + units[unit]
}

function formatDuration(seconds) {
 const ms = Math.round(seconds * 1000)
 const hours = Math.floor(ms / 3600000)
 const minutes = Math.floor(ms / 60000) % 60
 const fraction = String(ms % 1000).padStart(3, '0').replace(/0+$/, '')
 return (hours ? pad(hours) + ':' : '') + pad(minutes) + ':' + pad(Math.floor(ms / 1000) % 60)
  + (fraction ? ',' + fraction : '')
}

function aspectRatio(width, height) {
 let a = width, b = height
 while (b) [a, b] = [b, a % b]
 return width / a + ':' + height / a
}

function pcmDetails(data, start, length) {
 const format = data.getUint16(start, true)
 // WAVE_FORMAT_EXTENSIBLE identifica PCM pelo GUID do subformato.
 const extendedPCM = format === 0xfffe && length >= 40 &&
  data.getUint32(start + 24, true) === 1 && data.getUint32(start + 28) === 0x00001000 &&
  data.getUint32(start + 32) === 0x800000aa && data.getUint32(start + 36) === 0x00389b71
 if (format !== 1 && !extendedPCM) return
 const channels = data.getUint16(start + 2, true)
 const rate = data.getUint32(start + 4, true)
 const validBits = extendedPCM ? data.getUint16(start + 18, true) : 0
 const bits = validBits || data.getUint16(start + 14, true)
 if (channels && rate && bits) return {channels, rate, bits}
}

function inspectWav(buffer, size) {
 const data = new DataView(buffer)
 const tag = offset => String.fromCharCode(...new Uint8Array(buffer, offset, 4))
 if (data.byteLength < 12 || tag(0) !== 'RIFF' || tag(8) !== 'WAVE') return {size}
 // Em WAV gravado por streaming, 0xffffffff indica tamanho desconhecido.
 const truncated = (start, length) => size > 0 && length !== 0xffffffff && start + length > size
 if (truncated(8, data.getUint32(4, true))) return {invalid:true}
 let pcm
 // Blocos adicionais podem preceder "fmt " e usam alinhamento de dois bytes.
 for (let pos = 12; pos + 8 <= data.byteLength;) {
  const length = data.getUint32(pos + 4, true)
  const start = pos + 8
  if (truncated(start, length)) return {invalid:true}
  if (tag(pos) === 'data') {
   if (!length || start === size) return {invalid:true}
   break
  }
  if (tag(pos) === 'fmt ' && length >= 16 && start + length <= data.byteLength) {
   pcm = pcmDetails(data, start, length)
  }
  pos = start + length + length % 2
 }
 return {size, pcm}
}

async function inspectMedia(file, source, wav, signal) {
 if (!source) {
  if (wav) return inspectWav(await file.slice(0, wavHeaderLimit).arrayBuffer(), file.size)
  return {size:file.size}
 }
 const response = await fetch(source, {
  method: wav ? 'GET' : 'HEAD',
  headers: wav ? {Range:'bytes=0-' + (wavHeaderLimit - 1)} : {},
  signal:AbortSignal.any([signal, AbortSignal.timeout(4000)])
 })
 if (!response.ok) return {}
 const length = Number(response.headers.get('Content-Length'))
 const range = response.headers.get('Content-Range')
 const size = response.status === 206 ? Number(range?.split('/')[1]) : length
 // Se o servidor ignorar o Range, não baixe uma segunda cópia da faixa.
 if (wav && length > 0 && length <= wavHeaderLimit && !response.headers.has('Content-Encoding')) {
  return inspectWav(await response.arrayBuffer(), size)
 }
 await response.body?.cancel()
 return {size}
}

function showWaveform(buffer) {
 const canvas = document.createElement('canvas')
 canvas.width = 960
 canvas.height = 300
 canvas.setAttribute('aria-label', 'Picos de áudio ao longo da faixa')
 const context = canvas.getContext('2d')
 const bars = new Float32Array(192)
 const silent = []
 for (let channel = 0; channel < buffer.numberOfChannels; channel++) {
  const samples = buffer.getChannelData(channel)
  let hasSignal = false
  for (let i = 0; i < samples.length; i++) {
   if (samples[i] !== samples[0]) hasSignal = true
   const index = Math.floor(i * bars.length / samples.length)
   bars[index] = Math.max(bars[index], Math.abs(samples[i]))
  }
  if (!hasSignal) silent.push(channel + 1)
 }
 for (const [index, value] of bars.entries()) {
  const height = Math.max(2, Math.min(1, value) * 280)
  context.fillStyle = value >= 1 ? '#ffd071' : '#41e0bd'
  context.fillRect(index * 5, (canvas.height - height) / 2, 3, height)
 }
 stage.prepend(canvas)
 const peak = Math.max(...bars)
 if (!Array.from(info.querySelectorAll('dt')).some(term => term.textContent === 'Canais')) {
  detail('Canais', buffer.numberOfChannels)
 }
 detail('Pico decodificado', peak ? (20 * Math.log10(peak)).toLocaleString('pt-BR', {maximumFractionDigits:2}) + ' dBFS' : 'Silêncio')
 if (silent.length) notice.textContent = 'Sem variação de sinal nos canais ' + silent.join(', ') + '.'
 else if (peak >= 1) notice.textContent = 'O sinal atingiu o limite digital. Confira a distorção nos trechos em amarelo.'
}

async function analyzeAudio(source, player) {
 // A reprodução usa streaming. A análise mantém todas as amostras em memória.
 if (player.duration > 180 || source.file?.size > 48 * 1024 * 1024) {
  notice.textContent = 'Prévia disponível. A forma de onda aceita até 3 minutos e 48 MB.'
  return
 }
 try {
  const file = source.file || await fetch(source.url, {signal:AbortSignal.timeout(8000)}).then(response => response.blob())
  if (player !== preview) return
  const audio = new OfflineAudioContext(1, 1, 48000)
  const buffer = await audio.decodeAudioData(await file.arrayBuffer())
  if (player === preview) showWaveform(buffer)
 } catch {
  if (player === preview) notice.textContent = 'Não foi possível analisar o sinal de áudio.'
 }
}

export function pauseMedia() {
 preview?.pause?.()
 map.stop()
}

function markSelection() {
 document.querySelectorAll('[data-media]').forEach(button => {
  button.setAttribute('aria-pressed', String(button.dataset.media === selected?.id))
 })
}

function clearSource() {
 pauseMedia()
 inspection?.abort()
 inspection = undefined
 map.reset()
 if (selected?.file) URL.revokeObjectURL(selected.url)
 const element = preview
 selected = preview = undefined
 element?.removeAttribute('src')
 element?.load?.()
 crop.reset()
 stage.replaceChildren()
 info.replaceChildren()
 $('#media-actions').hidden = true
 $('#media-name').textContent = 'Prévia local'
 $('#clear-media').hidden = true
 notice.textContent = ''
 notice.removeAttribute('data-error')
}

function frameProblem() {
 if (!(preview instanceof HTMLVideoElement)) return ''
 if (preview.seeking || preview.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return 'Buscando o quadro…'
 return map.missing(preview.currentTime) ? 'Trecho sem quadro confirmado. Escolha outro ponto antes de capturar.' : ''
}

function refreshActions() {
 const bounds = crop.bounds()
 if (!bounds) return
 const {width, height} = bounds
 const problem = frameProblem()
 const invalidSize = width < 32 || height < 18 || width > 6000 || height > 4000 || width * height > 16000000
 $('#media-crop').disabled = $('#media-save').disabled = !!problem
 $('#media-ocr').disabled = !!problem || invalidSize
 notice.textContent = problem || (invalidSize
  ? 'O OCR aceita de 32 × 18 a 6000 × 4000 pixels, até 16 megapixels.' : '')
}

function selectSource(source) {
 clearSource()
 selected = source
 const filename = source.filename || source.file?.name ||
  decodeURIComponent(new URL(source.url, location.href).pathname.split('/').at(-1))
 const extension = filename.split('.').at(-1)
 const element = document.createElement(source.kind)
 preview = element
 stage.replaceChildren(element)
 $('#media-name').textContent = source.name
 $('#clear-media').hidden = false
 notice.textContent = 'Carregando prévia…'
 markSelection()
 function fail(message) {
  if (element !== preview) return
  clearSource()
  markSelection()
  notice.dataset.error = 'true'
  notice.textContent = message
 }
 element.onerror = () => fail('Arquivo indisponível ou formato incompatível. Selecione outra mídia.')
 inspection = new AbortController()
 const details = inspectMedia(source.file, source.file ? '' : source.url,
  extension.toLowerCase() === 'wav', inspection.signal).catch(() => ({size:source.file?.size}))
 details.then(meta => {
  if (meta.invalid) fail('O WAV está incompleto ou sem áudio. Confira o arquivo de origem.')
 })
 if (source.kind === 'img') {
  element.alt = source.name
  element.onload = () => loaded(element.naturalWidth, element.naturalHeight)
 } else {
  element.controls = true
  element.preload = 'auto'
  element.playsInline = true
  element.onloadeddata = () => loaded(element.videoWidth, element.videoHeight)
 }
 async function loaded(width, height) {
  const {size, pcm, invalid} = await details
  if (element !== preview) return
  if (invalid) return fail('O WAV está incompleto ou sem áudio. Confira o arquivo de origem.')
  notice.textContent = ''
  info.replaceChildren()
  detail('Arquivo', filename)
  detail('Formato', extension.toUpperCase())
  if (Number.isSafeInteger(size) && size > 0) detail('Tamanho', formatSize(size))
  if (Number.isFinite(element.duration)) detail('Duração', formatDuration(element.duration))
  if (pcm) {
   const label = {1:' · Mono', 2:' · Estéreo'}[pcm.channels] || ''
   detail('Canais', pcm.channels + label)
   detail('Taxa de amostragem', pcm.rate.toLocaleString('pt-BR') + ' Hz')
   detail('Profundidade', pcm.bits + ' bits')
  }
  if (source.kind === 'audio') {
   analyzeAudio(source, element)
   return
  }
  if (!width || !height) {
   notice.textContent = 'Arquivo sem imagem. A captura e o OCR exigem uma faixa de vídeo.'
   return
  }
  if (source.kind === 'video') map.open(element, source.name)
  detail('Dimensões', width + ' × ' + height + ' px')
  detail('Proporção', aspectRatio(width, height))
  detail('Orientação', width === height ? 'Quadrada' : width > height ? 'Horizontal' : 'Vertical')
  $('#media-actions').hidden = false
  $('#media-save').textContent = source.kind === 'video' ? 'Baixar quadro PNG' : 'Baixar PNG'
  crop.load(element, width, height)
  element.onseeking = element.onseeked = element.oncanplay = element.onpause = () => {
   if (preview === element) refreshActions()
  }
 }
 element.src = source.url
}

function openFile(file) {
 if (!file) return
 const extension = file.name.split('.').pop().toLowerCase()
 const types = {mp4:'video', webm:'video', jpg:'img', jpeg:'img', webp:'img', png:'img', mp3:'audio', wav:'audio'}
 if (!Object.hasOwn(types, extension) || !file.size) {
  clearSource()
  markSelection()
  $('#media-name').textContent = file.name
  notice.dataset.error = 'true'
  notice.textContent = 'Escolha um arquivo válido em um dos formatos indicados.'
  return
 }
 selectSource({file, name:file.name, kind:types[extension], url:URL.createObjectURL(file)})
}

function captureFrame(sendToLab) {
 preview?.pause?.()
 const current = preview
 if (frameProblem()) {
  refreshActions()
  return
 }
 const {x, y, width, height} = crop.bounds()
 const canvas = document.createElement('canvas')
 canvas.width = width
 canvas.height = height
 const context = canvas.getContext('2d')
 if (!context || !canvas.width || !canvas.height) {
  notice.textContent = 'Quadro indisponível. Confira a resolução do arquivo.'
  return
 }
 context.drawImage(current, x, y, width, height, 0, 0, width, height)
 const base = current.tagName === 'VIDEO' ? 'quadro-' + Math.round(current.currentTime * 1000) + 'ms' : 'imagem'
 const name = base + (crop.isPartial() ? '-recorte' : '') + '.png'
 canvas.toBlob(blob => {
  if (preview !== current || $('#midias').hidden) return
  if (!blob) {
   notice.textContent = 'Não foi possível gerar o PNG.'
  } else if (sendToLab) {
   if (blob.size > 8 * 1024 * 1024) {
    notice.textContent = 'A imagem em PNG ultrapassa os 8 MB aceitos pelo laboratório.'
    return
   }
   sendToLab(new File([blob], name, {type:'image/png'}))
  } else {
   const link = document.createElement('a')
   link.href = URL.createObjectURL(blob)
   link.download = name
   link.click()
   setTimeout(() => URL.revokeObjectURL(link.href), 1000)
  }
 })
}

export function attachMedia(sendToLab) {
 const input = $('#media-file')
 $('#media-open').onclick = () => input.click()
 $('#clear-media').onclick = () => {
  clearSource()
  markSelection()
 }
 input.onchange = () => {
  openFile(input.files[0])
  input.value = ''
 }
 const inspector = $('#media-inspector')
 inspector.ondragover = event => {
  event.preventDefault()
  inspector.classList.add('dragging')
 }
 inspector.ondragleave = () => inspector.classList.remove('dragging')
 inspector.ondrop = event => {
  event.preventDefault()
  inspector.classList.remove('dragging')
  if (event.dataTransfer.files.length === 1) openFile(event.dataTransfer.files[0])
  else {
   clearSource()
   markSelection()
   notice.textContent = 'Solte um arquivo por vez.'
  }
 }
 $('#midias').onclick = event => {
  const button = event.target.closest('[data-media]')
  if (button) {
   const source = sources.find(item => item.id === button.dataset.media)
   if (source) selectSource(source)
  }
 }
 $('#media-save').onclick = () => captureFrame()
 $('#media-ocr').onclick = () => captureFrame(sendToLab)
}

export function renderMedia(data) {
 const key = JSON.stringify([data.VideoReady, data.Music?.ID, data.Visual?.OriginalMedia,
  data.Visual?.Ambient, data.Visual?.Bundle, data.Visual?.Present])
 if (key === libraryKey) return
 libraryKey = key
 const tracks = [
  {id:'alert', kind:'audio', name:'Alerta de BINGO', url:bingoSound(data.Visual)},
  {id:'music', kind:'audio', name:'Música da espera', filename:data.Music?.Name, url:data.Music?.ID ? '/media/musica?faixa=' + encodeURIComponent(data.Music.ID) :
    data.Visual?.Ambient && originalMedia(data.Visual, 'ambiente.wav')},
  {id:'waiting', kind:'video', name:'Vídeo da espera', url:waitingVideo(data)},
  {id:'results', kind:'video', name:'Vídeo de resultados', url:originalMedia(data.Visual, 'resultados.mp4')},
  {id:'open', kind:'video', name:'Vinheta de abertura', url:originalMedia(data.Visual, 'abertura.mp4')},
  {id:'end', kind:'video', name:'Vinheta de encerramento', url:originalMedia(data.Visual, 'encerramento.mp4')}
 ].filter(track => track.url)
 const gallery = animals.slice(1).map((name, index) => ({
  id:'animal-' + index, kind:'img', name, url:animalImage(index + 1, data.Visual)
 }))
 sources = [...tracks, ...gallery]
 html($('#media-tracks'), tracks.map(track =>
  `<button data-media="${track.id}">${track.name}</button>`).join(''))
 html($('#media-gallery'), gallery.map(item =>
  `<button data-media="${item.id}" title="${esc(item.name)}"><img src="${item.url}" alt="${esc(item.name)}"></button>`
 ).join(''))
 markSelection()
 if (selected?.file) return
 const active = sources.find(source => source.id === selected?.id) || tracks[0]
 if (active && active.url !== selected?.url) selectSource(active)
}
