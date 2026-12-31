import {$, esc, html} from './core.js'

let active = false
let pending
let current
let visualDirty = false
const fields = ['Paused', 'HidePrizes', 'Animate', 'OriginalMedia', 'Ambient']
const option = value => '<option value="' + esc(value) + '">' + esc(value) + '</option>'

async function mobileRequest(action) {
 const options = action ? {
  method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(action)
 } : {cache: 'no-store'}
 const response = await fetch('/api/mobile', {...options, signal: AbortSignal.timeout(action ? 10000 : 5000)})
 const data = await response.json()
 if (!response.ok) throw Error(data.error || 'Falha na conexão Android.')
 return data
}

function showConnection(data) {
 current = data
 $('#mobile-status').textContent = data.problem || (data.enabled ? 'Conexão ativa' : 'Conexão desativada')
 $('#mobile-enable').textContent = (data.enabled || data.configured) ? 'Desativar conexão' : 'Ativar conexão'
 const select = $('#mobile-address')
 const previous = select.value
 html(select, data.addresses.map(option).join(''))
 if (data.addresses.includes(previous)) select.value = previous
 $('#mobile-code').value = data.code || ''
 $('#mobile-code-box').hidden = !data.code
 html($('#mobile-devices'), data.devices.map(device =>
  '<div class="row"><span>' + esc(device.Name) + '</span><button type="button" data-revoke="' +
  esc(device.ID) + '">Revogar acesso</button></div>').join('') || '<p>Nenhum aparelho conectado.</p>')
}

function updateButtons() {
 const saving = !!pending?.action
 $('#mobile-enable').disabled = saving
 $('#mobile-pair').disabled = saving || !current?.enabled || !current.addresses.length
 for (const button of document.querySelectorAll('#mobile-devices [data-revoke]')) button.disabled = saving
}

async function refresh(action) {
 if (pending?.action || (!action && (!active || pending))) return
 // Um comando tem prioridade sobre a consulta periódica ainda em andamento.
 const request = {action}
 pending = request
 if (action) updateButtons()
 try {
  const data = await mobileRequest(action)
  if (pending === request) showConnection(data)
 } catch (error) {
  if (pending === request) {
   $('#mobile-status').textContent = error.name === 'TimeoutError'
    ? 'Tempo esgotado. Aguarde a próxima consulta à central.' : error.message
  }
 } finally {
  if (pending === request) {
   pending = undefined
   updateButtons()
  }
 }
}

export function enterMobile(yes) {
 active = yes
 if (yes) refresh()
 else $('#original-preview').pause()
}

export function attachMobile(render) {
 $('#mobile-enable').onclick = () => refresh({
  Op: current?.enabled || current?.configured ? 'disable' : 'enable'
 })
 $('#mobile-pair').onclick = () => refresh({Op: 'pair', Address: $('#mobile-address').value})
 $('#mobile-copy').onclick = async () => {
  try {
   await navigator.clipboard.writeText($('#mobile-code').value)
   $('#mobile-status').textContent = 'Código copiado. Cole em Conectar ao PC no Android.'
  } catch { $('#mobile-code').select() }
 }
 $('#mobile-devices').onclick = event => {
  const button = event.target.closest('[data-revoke]')
  if (button) refresh({Op: 'revoke', ID: button.dataset.revoke})
 }
 $('#original-upload').onsubmit = async event => {
  event.preventDefault()
  const apk = $('#original-apk').files[0]
  if (!apk) return
  const status = $('#original-status')
  status.textContent = 'Importando mídias…'
  try {
   const response = await fetch('/api/visual/importar', {method: 'POST', body: apk})
   if (!response.ok) throw Error(await response.text())
   visualDirty = false
   render(await response.json())
   const preview = $('#original-preview')
   if (!preview.hidden && preview.error) preview.load()
   status.textContent = 'Mídias importadas para este perfil.'
  } catch (error) { status.textContent = error.message }
 }
 $('#visual-options').onchange = () => { visualDirty = true }
 $('#visual-options').onsubmit = async event => {
  event.preventDefault()
  const options = Object.fromEntries(fields.map(key => [key, $('#visual-' + key).checked]))
  const status = $('#visual-status')
  try {
   const response = await fetch('/api/visual', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(options)
   })
   if (!response.ok) throw Error(await response.text())
   visualDirty = false
   render(await response.json())
   status.textContent = 'Visual salvo.'
  } catch (error) { status.textContent = error.message }
 }
 $('#original-clip').onchange = syncPreview
}

let previewBundle = ''
function syncPreview() {
 const video = $('#original-preview')
 const file = $('#original-clip').value
 const src = file ? '/media/original/' + file + '?v=' + encodeURIComponent(previewBundle) : ''
 if ((video.getAttribute('src') || '') === src) return
 video.pause()
 video.hidden = !src
 if (src) video.src = src
 else {
  video.removeAttribute('src')
  video.load()
 }
}

export function renderMobile(state) {
 const visual = state.Visual || {}
 if (!visualDirty) for (const field of fields) $('#visual-' + field).checked = !!visual[field]
 const present = visual.Present || []
 const labels = {'espera.mp4': 'Kiara na espera', 'resultados.mp4': 'Kiara nos resultados',
  'abertura.mp4': 'Vinheta de abertura', 'encerramento.mp4': 'Vinheta de encerramento'}
 const select = $('#original-clip')
 const previous = select.value
 html(select, '<option value="">Escolha um vídeo</option>' + Object.entries(labels)
  .filter(([file]) => present.includes(file)).map(([file, title]) =>
   '<option value="' + file + '">' + title + '</option>').join(''))
 if (present.includes(previous)) select.value = previous
 previewBundle = visual.Bundle || ''
 syncPreview()
 $('#original-ready').textContent = present.length ? present.length + ' mídias disponíveis neste perfil.' : 'Nenhuma mídia importada.'
}

setInterval(() => refresh(), 3000)
