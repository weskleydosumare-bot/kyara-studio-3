import {$, animalImage, animals, bingoSound, esc, html, originalMedia, waitingVideo} from './core.js'
import {mediaCrop} from './recorte.js'
import {seconds} from './quadros.js'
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

function detail(label, value) {
 const entry = document.createElement('div')
 const term = document.createElement('dt')
 const description = document.createElement('dd')
 term.textContent = label
 description.textContent = value
 entry.append(term, description)
 info.append(entry)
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
 detail('Canais', buffer.numberOfChannels)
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
 map.reset()
 if (selected?.file) URL.revokeObjectURL(selected.url)
 selected = preview = undefined
 crop.reset()
 stage.replaceChildren()
 info.replaceChildren()
 $('#media-actions').hidden = true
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
 const element = document.createElement(source.kind)
 preview = element
 stage.replaceChildren(element)
 $('#media-name').textContent = source.name
 notice.textContent = 'Carregando prévia…'
 markSelection()
 element.onerror = () => {
  if (element !== preview) return
  clearSource()
  markSelection()
  notice.textContent = 'Arquivo indisponível ou formato incompatível. Selecione outra mídia.'
 }
 if (source.kind === 'img') {
  element.alt = source.name
  element.onload = () => loaded(element.naturalWidth, element.naturalHeight)
 } else {
  element.controls = true
  element.preload = 'auto'
  element.playsInline = true
  element.onloadeddata = () => loaded(element.videoWidth, element.videoHeight)
 }
 function loaded(width, height) {
  if (element !== preview) return
  notice.textContent = ''
  if (source.file) detail('Tamanho', (source.file.size / 1024).toLocaleString('pt-BR', {maximumFractionDigits:1}) + ' KB')
  if (Number.isFinite(element.duration)) detail('Duração', seconds(element.duration))
  if (source.kind === 'audio') {
   analyzeAudio(source, element)
   return
  }
  if (!width || !height) {
   notice.textContent = 'Arquivo sem imagem. A captura e o OCR exigem uma faixa de vídeo.'
   return
  }
  if (source.kind === 'video') map.open(element, source.name)
  detail('Resolução', width + ' × ' + height)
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
  openFile(event.dataTransfer.files[0])
 }
 $('#midias').onclick = event => {
  const button = event.target.closest('[data-media]')
  if (button) selectSource(sources.find(source => source.id === button.dataset.media))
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
  {id:'music', kind:'audio', name:'Música da espera', url:data.Music?.ID ? '/media/musica?faixa=' + encodeURIComponent(data.Music.ID) :
    data.Visual?.Ambient && originalMedia(data.Visual, 'ambiente.wav')},
  {id:'waiting', kind:'video', name:'Vídeo da espera', url:waitingVideo(data)},
  {id:'results', kind:'video', name:'Vídeo de resultados', url:originalMedia(data.Visual, 'resultados.mp4')}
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
 if (active.url !== selected?.url) selectSource(active)
}
