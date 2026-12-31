import {$, animals, date, downloadJSON, esc, face, html, key, pad} from './core.js'

const round = $('#round'), prize = $('#prize'), number = $('#value'), replace = $('#replace')
const search = $('#result-query'), filter = $('#result-round'), save = $('#publish button')
const refresh = $('#refresh-archive'), download = $('#result-export')
let today, archive, request, selected, busy = false, visible = false, yesterday = false
let filtered = [], archiveError = false

function selectOptions(select, markup) {
 const previous = select.value
 html(select, markup)
 if ([...select.options].some(option => option.value === previous)) select.value = previous
}

function published(slot, position) {
 return today.Results.find(r => key(r) === slot && r.Prize === position)
}

function resetApproval() {
 replace.checked = false
 selected = undefined
}

function renderManual() {
 const saved = published(round.value, +prize.value)
 if (selected !== saved?.Number) resetApproval()
 $('#replace-label').hidden = !saved
 $('#published-slot').textContent = saved ? 'Publicado · ' + saved.Number + ' · ' + animals[saved.Group] : 'Posição sem publicação'
 save.textContent = saved ? 'Corrigir resultado' : 'Publicar resultado'
 save.disabled = busy || !round.value || (!!saved && !replace.checked)
 for (const control of [round, prize, number, replace]) control.disabled = busy
}

function renderReview() {
 html($('#review'), today.Pending.map(({Result:r, Note}) =>
  `<article><strong>Conferir ${esc(r.Name)} · ${r.Prize}º · ${esc(r.Number)}</strong><p>${esc(Note)}</p>
  <div class="buttons">${['accept','discard'].map(action =>
   `<button data-review="${action}" data-slot="${esc(key(r))}" data-prize="${r.Prize}" data-number="${esc(r.Number)}" ${busy?'disabled':''}>${action === 'accept'?'Confirmar':'Descartar'}</button>`
  ).join('')}</div></article>`).join(''))
}

const normalize = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim()

function card(name, rows) {
 const heading = `<div class="row"><h2>${esc(name)} <span>${esc(rows[0].Time)}</span></h2>
  <small>${rows.length} ${rows.length === 1 ? 'prêmio' : 'prêmios'}</small></div>`
 const entries = rows.map(r => `<div class="prize-row${r.Prize === 1 ? ' first' : ''}">
  <span>${r.Prize}º</span><strong>${esc(r.Number)}</strong>
  <div>${face(r.Group)}<b>${pad(r.Group)} · ${animals[r.Group] || 'Sem grupo'}</b></div>
  <small>${esc(r.Origin)}</small>
  ${yesterday ? '' : `<button class="link" data-edit="${r.Prize}" data-slot="${esc(key(r))}" aria-label="Revisar ${r.Prize}º de ${esc(name)}">Revisar</button>`}
 </div>`).join('')
 return `<article class="prize-card">${heading}${entries}</article>`
}

function draw() {
 const data = yesterday ? archive : today
 $('#today').setAttribute('aria-pressed', !yesterday)
 $('#yesterday').setAttribute('aria-pressed', yesterday)
 $('#result-date').textContent = data ? date(data.Day) : ''
 $('#result-manual').hidden = $('#show-manual').hidden = $('#review').hidden = yesterday
 $('#result-archive').hidden = !yesterday
 refresh.disabled = !!request
 search.disabled = filter.disabled = !data
 const rows = [...(data?.Results || [])].sort((a,b) =>
  b.Time.localeCompare(a.Time) || a.Name.localeCompare(b.Name) || a.Prize - b.Prize)
 const rounds = [...new Set(rows.map(r => r.Name))]
 selectOptions(filter, '<option value="">Todas as rodadas</option>' +
  rounds.map(name => `<option value="${esc(name)}">${esc(name)}</option>`).join(''))
 const term = normalize(search.value)
 $('#clear-results').hidden = !term && !filter.value
 filtered = rows.filter(r => (!filter.value || r.Name === filter.value) &&
  normalize([r.Name, r.Time, r.Number, animals[r.Group], r.Origin].join(' ')).includes(term))
 download.disabled = !filtered.length
 const groups = new Map()
 for (const item of filtered) {
  if (!groups.has(item.Name)) groups.set(item.Name, [])
  groups.get(item.Name).push(item)
 }
 const total = filtered.length
 $('#result-count').textContent = !data ? (archiveError ? 'Consulta indisponível' : 'Consultando…') :
  total + (total === 1 ? ' prêmio em ' : ' prêmios em ') + groups.size + (groups.size === 1 ? ' rodada' : ' rodadas')
 let empty = 'Aguardando a primeira publicação de hoje.'
 if (rows.length) empty = 'Nenhum resultado corresponde aos filtros.'
 else if (yesterday) empty = archiveError ? 'Falha ao consultar o arquivo. Tente atualizar novamente.' :
  data ? 'Nenhuma publicação salva para ontem.' : 'Carregando o arquivo de ontem…'
 html($('#history'), [...groups].map(([name,items]) => card(name,items)).join('') ||
  `<article class="result-empty"><h2>${empty}</h2></article>`)
 if (yesterday) {
  html($('#archive-summary'), data ?
   `<div><dt>Rodadas</dt><dd>${rounds.length}</dd></div><div><dt>Prêmios salvos</dt><dd>${rows.length}</dd></div>` : '')
 } else if (today) {
  renderManual()
  renderReview()
 }
}

async function loadArchive() {
 request?.abort()
 const current = request = new AbortController()
 archive = undefined
 archiveError = false
 draw()
 try {
  const signal = AbortSignal.any([current.signal, AbortSignal.timeout(6500)])
  const response = await fetch('/api/resultados/ontem', {cache:'no-store', signal})
  if (!response.ok) throw Error()
  const record = await response.json()
  if (!Array.isArray(record.Results) || !record.Day) throw Error()
  if (current === request) archive = record
 } catch {
  if (current === request) archiveError = true
 } finally {
  if (current === request) {
   request = undefined
   draw()
  }
 }
}

function switchDay(previous) {
 request?.abort()
 request = undefined
 yesterday = previous
 search.value = filter.value = ''
 resetApproval()
 if (yesterday) loadArchive()
 else draw()
}

export function enterResults(open) {
 visible = open
 if (!visible) {
  request?.abort()
  request = undefined
  resetApproval()
 } else if (yesterday) loadArchive()
 else draw()
}

export function renderResults(data) {
 const rollover = today && today.Day !== data.Day
 today = data
 const previous = round.value
 selectOptions(round, data.Schedule.filter(slot => slot.Day === data.Day).map(slot =>
  `<option value="${esc(key(slot))}">${esc(slot.Name)} · ${esc(slot.Time)}</option>`).join(''))
 if (rollover || round.value !== previous) {
  number.value = ''
  resetApproval()
 }
 if (!visible) return
 if (rollover) switchDay(yesterday)
 else if (!yesterday) draw()
}

export function attachResults(send) {
 prize.innerHTML = Array.from({length:7},(_,i) => `<option value="${i+1}">${i+1}º prêmio</option>`).join('')
 $('#today').onclick = () => switchDay(false)
 $('#yesterday').onclick = () => switchDay(true)
 refresh.onclick = loadArchive
 search.oninput = filter.onchange = draw
 $('#clear-results').onclick = () => {
  search.value = filter.value = ''
  draw()
  search.focus()
 }
 download.onclick = () => {
  const day = (yesterday ? archive : today)?.Day
  if (!day || !filtered.length) return
  downloadJSON('KYARA-RESULTADOS-' + day + '.json', {
   data:day, resultados:filtered.map(r => ({
    rodada:r.Name, horario:r.Time, premio:r.Prize, numero:r.Number, grupo:r.Group, animal:animals[r.Group], origem:r.Origin
   }))
  })
 }
 round.onchange = prize.onchange = () => {
  resetApproval()
  number.value = ''
  renderManual()
 }
 replace.onchange = () => {
  selected = replace.checked ? published(round.value, +prize.value)?.Number : undefined
  renderManual()
 }
 $('#show-manual').onclick = () => round.focus()
 $('#history').onclick = event => {
  const button = event.target.closest('button[data-edit]')
  if (!button || busy || yesterday) return
  const {slot, edit} = button.dataset
  const saved = published(slot, +edit)
  if (!saved) return
  round.value = slot
  prize.value = edit
  resetApproval()
  number.value = saved.Number
  renderManual()
  number.focus()
  number.select()
 }
 async function submit(op, payload) {
  if (busy || yesterday) return
  busy = true
  draw()
  try {
   if (await send(op, payload, op === 'discard' ? 'Pendência descartada' : 'Posição registrada')) {
    if (op === 'result') number.value = ''
   }
  } finally {
   busy = false
   resetApproval()
   draw()
  }
 }
 $('#publish').onsubmit = event => {
  event.preventDefault()
  if (save.disabled) return
  submit('result', {Focus:round.value, Result:{Prize:+prize.value, Number:number.value},
   Replace:replace.checked, ExpectedNumber:selected || ''})
 }
 $('#review').onclick = event => {
  const button = event.target.closest('button[data-review]')
  if (!button) return
  const {review, slot, prize, number} = button.dataset
  submit(review, {Focus:slot, Result:{Prize:+prize, Number:number}, ExpectedNumber:published(slot,+prize)?.Number || ''})
 }
}
