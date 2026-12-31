import {$, animals, pad, originalMediaURL} from './core.js'

const library = $('#media-library')
const input = $('#media-file')
const drop = $('#media-drop')
const stage = $('#media-stage')
const message = $('#media-message')
const info = $('#media-info')
const clear = $('#clear-media')
const formats = {png:'img', jpg:'img', jpeg:'img', webp:'img', wav:'audio', mp3:'audio', mp4:'video', webm:'video'}
let libraryKey, localURL

function resetPreview() {
 const player = stage.querySelector('audio,video')
 if (player) {
  player.pause()
  player.removeAttribute('src')
  player.load()
 }
 stage.replaceChildren()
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

function showMedia(file, source) {
 resetPreview()
 clear.hidden = false
 const extension = file.name.split('.').pop().toLowerCase()
 if (!Object.hasOwn(formats, extension) || !file.name.includes('.')) {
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
 preview.onerror = () => {
  if (!stage.contains(preview)) return
  info.hidden = true
  preview.hidden = true
  message.dataset.error = 'true'
  message.textContent = 'O navegador não conseguiu abrir a mídia. Confira o arquivo e o formato.'
 }
 const ready = () => {
  if (!stage.contains(preview) || preview.hidden) return
  const width = preview.naturalWidth || preview.videoWidth
  const height = preview.naturalHeight || preview.videoHeight
  info.replaceChildren()
  field('Arquivo', file.name)
  field('Formato', extension.toUpperCase())
  if (file.size != null) {
   const mb = file.size >= 1048576
   const value = file.size / (mb ? 1048576 : 1024)
   field('Tamanho', value.toLocaleString('pt-BR', {maximumFractionDigits:2}) + (mb ? ' MB' : ' KB'))
  }
  if (width && height) {
   field('Dimensões', width + ' × ' + height + ' px')
   field('Orientação', width === height ? 'Quadrada' : width > height ? 'Horizontal' : 'Vertical')
  }
  if (Number.isFinite(preview.duration)) {
   field('Duração', preview.duration.toLocaleString('pt-BR', {maximumFractionDigits:2}) + ' s')
  }
  info.hidden = false
  message.textContent = type === 'audio' && file.size > 48 * 1024 * 1024
   ? 'A faixa excede o limite de 48 MB da música de espera.'
   : ''
 }
 if (type === 'img') preview.onload = ready
 else preview.onloadedmetadata = ready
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
