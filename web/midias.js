import {$, animals, pad, originalMediaURL} from './core.js'

const library = $('#media-library')
const input = $('#media-file')
const drop = $('#media-drop')
const stage = $('#media-stage')
const message = $('#media-message')
const info = $('#media-info')
const clear = $('#clear-media')
const formats = {png:'img', jpg:'img', jpeg:'img', webp:'img', wav:'audio', mp3:'audio', mp4:'video', webm:'video'}
const wavHeaderLimit = 64 * 1024
let libraryKey, localURL, inspection

function resetPreview() {
 inspection?.abort()
 const previous = stage.firstElementChild
 stage.replaceChildren()
 if (previous) {
  previous.pause?.()
  previous.removeAttribute('src')
  previous.load?.()
 }
 if (localURL) URL.revokeObjectURL(localURL)
 localURL = undefined
 info.replaceChildren()
 info.hidden = clear.hidden = true
 message.textContent = ''
 message.removeAttribute('data-error')
}

function clearPreview() {
 resetPreview()
 input.value = library.value = ''
 stage.textContent = 'Escolha uma mídia para ver a prévia'
}

function field(label, value) {
 const row = document.createElement('div')
 const name = document.createElement('dt')
 const data = document.createElement('dd')
 name.textContent = label
 data.textContent = value
 row.append(name, data)
 info.append(row)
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

function showMedia(file, source) {
 resetPreview()
 clear.hidden = false
 const extension = file.name.split('.').pop().toLowerCase()
 if (!Object.hasOwn(formats, extension) || !file.name.includes('.')) {
  input.value = ''
  message.dataset.error = 'true'
  message.textContent = 'Formato não suportado. Escolha um dos tipos indicados.'
  return
 }
 const type = formats[extension]
 const preview = document.createElement(type)
 stage.append(preview)
 message.textContent = 'Lendo mídia…'
 if (type === 'img') preview.alt = file.name
 else {
  preview.controls = true
  preview.preload = 'metadata'
  preview.playsInline = true
 }
 function fail(reason) {
  if (!stage.contains(preview)) return
  resetPreview()
  input.value = library.value = ''
  clear.hidden = false
  message.dataset.error = 'true'
  message.textContent = reason
 }
 preview.onerror = () => fail('O navegador não conseguiu abrir a mídia. Confira o arquivo e o formato.')
 inspection = new AbortController()
 const details = inspectMedia(file, source, extension === 'wav', inspection.signal)
  .catch(() => ({size:file.size}))
 const ready = async () => {
  const {size, pcm, invalid} = await details
  if (!stage.contains(preview)) return
  if (invalid) return fail('O WAV está incompleto ou sem áudio. Confira o arquivo de origem.')
  const width = preview.naturalWidth || preview.videoWidth
  const height = preview.naturalHeight || preview.videoHeight
  info.replaceChildren()
  field('Arquivo', file.name)
  field('Formato', extension.toUpperCase())
  if (size > 0 && Number.isSafeInteger(size)) field('Tamanho', formatSize(size))
  if (width && height) {
   field('Dimensões', width + ' × ' + height + ' px')
   field('Proporção', aspectRatio(width, height))
   field('Orientação', width === height ? 'Quadrada' : width > height ? 'Horizontal' : 'Vertical')
  }
  if (Number.isFinite(preview.duration)) {
   field('Duração', formatDuration(preview.duration))
  }
  if (pcm) {
   const label = {1:' · Mono', 2:' · Estéreo'}[pcm.channels] || ''
   field('Canais', pcm.channels + label)
   field('Taxa de amostragem', pcm.rate.toLocaleString('pt-BR') + ' Hz')
   field('Profundidade', pcm.bits + ' bits')
  }
  info.hidden = false
  message.textContent = type === 'audio' && file.size > 48 * 1024 * 1024
   ? 'A faixa excede o limite de 48 MB da música de espera.'
   : ''
 }
 if (type === 'img') preview.onload = ready
 else {
  preview.onloadedmetadata = ready
  preview.ondurationchange = () => {
   if (preview.readyState >= HTMLMediaElement.HAVE_METADATA) ready()
  }
 }
 if (!source) localURL = URL.createObjectURL(file)
 preview.src = source || localURL
}

export function renderLibrary({Music, Visual, VideoReady}) {
 const next = JSON.stringify([Music?.ID, Visual?.Bundle, Visual?.Present, VideoReady])
 if (next === libraryKey) return
 libraryKey = next
 const selected = library.value
 library.length = 1
 function add(title, name, src) {
  const option = new Option(title, src)
  option.dataset.file = name
  library.add(option)
 }
 add('Alerta BINGO', 'bingo.wav', '/bingo.wav')
 if (Music?.ID) add('Música da espera', Music.Name, '/media/musica?faixa=' + encodeURIComponent(Music.ID))
 if (VideoReady) add('Vídeo da espera', 'kiara.webm', '/media/kiara.webm')
 for (const name of Visual?.Present || []) {
  add('Kiara · ' + name, name, originalMediaURL(name, Visual.Bundle))
 }
 for (let i = 1; i < animals.length; i++) {
  const name = pad(i) + '.png'
  add(pad(i) + ' · ' + animals[i], name, '/bichos/' + name)
 }
 library.value = selected
 if (selected && !library.value) clearPreview()
}

export function pauseMedia() {
 stage.querySelector('audio,video')?.pause()
}

library.onchange = () => {
 if (!library.value) return clearPreview()
 input.value = ''
 showMedia({name:library.selectedOptions[0].dataset.file}, library.value)
}
input.onchange = () => {
 if (!input.files.length) return
 library.value = ''
 showMedia(input.files[0])
}
drop.ondragover = event => {
 event.preventDefault()
 drop.classList.add('dragging')
}
drop.ondragleave = () => drop.classList.remove('dragging')
drop.ondrop = event => {
 event.preventDefault()
 drop.classList.remove('dragging')
 const files = event.dataTransfer.files
 if (files.length !== 1) {
  clearPreview()
  message.textContent = 'Solte um arquivo por vez.'
  return
 }
 input.value = library.value = ''
 showMedia(files[0])
}
clear.onclick = clearPreview
clearPreview()
