import {$} from './core.js'

// A área é sempre medida em pixels da mídia, inclusive ao redimensionar a janela.
export function mediaCrop(onChange) {
 const frame = $('#media-frame')
 const layer = $('#media-area')
 const box = $('#media-box')
 const toggle = $('#media-crop')
 let source, full, selection, drag

 function select(rect) {
  selection = rect
  box.style.left = 100 * rect.x / full.width + '%'
  box.style.top = 100 * rect.y / full.height + '%'
  box.style.width = 100 * rect.width / full.width + '%'
  box.style.height = 100 * rect.height / full.height + '%'
  $('#media-size').textContent = rect.width + ' × ' + rect.height + ' px'
  onChange()
 }

 function edit(open) {
  drag = null
  if (source instanceof HTMLVideoElement) {
   source.pause()
   source.controls = !open
  }
  toggle.setAttribute('aria-expanded', String(open))
  toggle.textContent = open ? 'Cancelar recorte' : 'Recortar'
  layer.hidden = $('#media-crop-tools').hidden = !open
  if (full) select(full)
 }

 function point(event) {
  const rect = layer.getBoundingClientRect()
  const pixel = (n, limit) => Math.max(0, Math.min(limit, Math.round(n * limit)))
  return {
   x: pixel((event.clientX - rect.left) / rect.width, full.width),
   y: pixel((event.clientY - rect.top) / rect.height, full.height)
  }
 }

 layer.onpointerdown = event => {
  if (drag || event.button !== 0) return
  event.preventDefault()
  layer.setPointerCapture(event.pointerId)
  drag = {id:event.pointerId, start:point(event), previous:selection}
 }
 layer.onpointermove = event => {
  if (drag?.id !== event.pointerId) return
  const {x, y} = drag.start
  const end = point(event)
  const width = Math.abs(x - end.x), height = Math.abs(y - end.y)
  select(width && height
   ? {x:Math.min(x, end.x), y:Math.min(y, end.y), width, height}
   : drag.previous)
 }
 layer.onpointerup = event => {
  if (drag?.id !== event.pointerId) return
  layer.onpointermove(event)
  drag = null
 }
 layer.onlostpointercapture = layer.onpointercancel = event => {
  if (drag?.id !== event.pointerId) return
  select(drag.previous)
  drag = null
 }
 toggle.onclick = () => edit(layer.hidden)
 $('#media-full').onclick = () => select(full)
 $('#media-left').onclick = () => select({...full, width:Math.ceil(full.width / 2)})
 $('#media-right').onclick = () => {
  const x = Math.ceil(full.width / 2)
  select({...full, x, width:full.width - x})
 }
 return {
  load(element, width, height) {
   source = element
   full = {x:0, y:0, width, height}
   frame.style.setProperty('--aspect', width / height)
   frame.classList.add('visual')
   $('#media-left').disabled = $('#media-right').disabled = width < 2
   select(full)
  },
  reset() {
   source = full = selection = null
   frame.classList.remove('visual')
   edit(false)
  },
  bounds: () => selection,
  isPartial: () => selection.width !== full.width || selection.height !== full.height
 }
}
