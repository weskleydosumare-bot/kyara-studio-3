import {$, animals, date, esc, face, html, key, pad} from './core.js'

const filter = $('#result-filter')
const download = $('#result-export')
const round = $('#round')
const prize = $('#prize')
const number = $('#value')
const replace = $('#replace')
const notice = $('#result-change')
const submit = $('#publish .primary')
let day, groups = new Map(), pending = []
let published = '', proposal = '', saving = false

function position(id, place) {
 return groups.get(id)?.find(r => r.Prize === place)?.Number || ''
}

function showPosition(reset = false, reason = '') {
 const current = position(round.value, +prize.value)
 const incoming = pending.find(({Result:r}) => key(r) === round.value && r.Prize === +prize.value)?.Result.Number || ''
 if (reset || current !== published || incoming !== proposal) {
  if (!reset && !saving && (number.value || replace.checked)) {
   reason = 'A posição mudou durante a edição. Confira os valores e digite novamente.'
  }
  number.value = ''
  replace.checked = false
  published = current
  proposal = incoming
  notice.hidden = !reason
  notice.textContent = reason
 }
 const status = $('#published')
 status.hidden = !round.value
 html(status, (published ? 'Publicado <b>' + esc(published) + '</b>' : 'Sem número publicado') +
  (proposal ? '<br>Pendente <b>' + esc(proposal) + '</b> · o lançamento resolve esta pendência.' : ''))
 replace.parentElement.hidden = !published
 replace.required = !!published
 round.disabled = prize.disabled = replace.disabled = saving
 number.disabled = submit.disabled = saving || !round.value
 submit.textContent = published ? 'Salvar correção' : 'Publicar resultado'
}

function reviewRow({Result:r, Note}) {
 const id = key(r)
 const saved = position(id, r.Prize)
 const repeated = Note === `Conferir ${r.Origin} · salvo ${saved} · recebido ${r.Number}`
 return `<div class="review-item" data-key="${esc(id)}" data-prize="${r.Prize}" data-number="${esc(r.Number)}" data-saved="${esc(saved)}">
  <b>${esc(r.Name)} · ${r.Prize}º prêmio</b> <small>${esc(r.Origin)}</small>
  <div class="row">
   <div class="comparison"><span>Publicado<b>${esc(saved) || '—'}</b></span><span>Recebido<b>${esc(r.Number)}</b></span></div>
   <div class="buttons"><button class="gold" data-decision="accept">Confirmar ${esc(r.Number)}</button>
    <button class="line" data-decision="discard">Descartar</button></div>
  </div>
  ${Note && !repeated ? '<small>' + esc(Note) + '</small>' : ''}
 </div>`
}

function resultRow(r) {
 return `<div class="result-line">
  <span>${r.Prize}º</span><strong>${esc(r.Number)}</strong>
  ${face(r.Group)}<div>${pad(r.Group)} · ${animals[r.Group]}<small>${esc(r.Origin)}</small></div>
  <button class="line" data-round="${esc(key(r))}" data-place="${r.Prize}" aria-label="Conferir ${esc(r.Name)}, ${r.Prize}º prêmio">Conferir</button>
 </div>`
}

function visibleGroups() {
 return filter.value ? [groups.get(filter.value)] : [...groups.values()]
}

function renderHistory() {
 const selected = visibleGroups()
 const count = selected.reduce((total, rows) => total + rows.length, 0)
 $('#result-count').textContent = count === 1 ? '1 posição' : count + ' posições'
 download.disabled = !count
 html($('#history'), selected.map(rows => {
  const {Name, Time} = rows[0]
  return `<div class="result-group">
   <div class="row"><b>${esc(Name)} <small>${esc(Time)} · ${rows.length}/7</small></b>
   <a href="/tv?rodada=${encodeURIComponent(Name)}" target="_blank" rel="noopener" title="Abrir em outra aba sem alterar a cena">Ver placar</a></div>
   ${rows.map(resultRow).join('')}
  </div>`
 }).join('') || '<p class="empty">Nenhum resultado publicado hoje.</p>')
}

function exportText() {
 const lines = ['Kyara Studio · Resultados publicados · ' + date(day)]
 for (const rows of visibleGroups()) {
  lines.push('', rows[0].Name + ' · ' + rows[0].Time)
  for (const r of rows) lines.push(`${r.Prize}º · ${r.Number} · ${pad(r.Group)} ${animals[r.Group]} · ${r.Origin}`)
 }
 const link = document.createElement('a')
 link.href = URL.createObjectURL(new Blob([lines.join('\r\n') + '\r\n'], {type:'text/plain;charset=utf-8'}))
 link.download = 'kyara-resultados-' + day + '.txt'
 link.click()
 setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

function options(select, label, slots) {
 const previous = select.value
 html(select, `<option value="">${label}</option>` + slots.map(a =>
  `<option value="${esc(key(a))}">${esc(a.Name)} · ${esc(a.Time)}</option>`).join(''))
 if (select.value !== previous) select.value = slots.some(a => key(a) === previous) ? previous : ''
}

export function renderResults(data) {
 day = data.Day
 pending = data.Pending
 groups = new Map()
 for (const r of data.Results) {
  if (!groups.has(key(r))) groups.set(key(r), [])
  groups.get(key(r)).push(r)
 }
 for (const rows of groups.values()) rows.sort((a,b) => a.Prize - b.Prize)
 const selected = round.value
 options(round, 'Escolha a rodada', data.Schedule.filter(a => a.Day === day))
 options(filter, 'Todas as rodadas', [...groups.values()].map(rows => rows[0]))
 if (selected && !round.value) showPosition(true, 'A rodada saiu da agenda de hoje. Escolha outra rodada.')
 else showPosition()
 $('#review-card').hidden = !pending.length
 $('#review-count').textContent = pending.length === 1 ? '1 posição para conferir' : pending.length + ' posições para conferir'
 html($('#review'), pending.map(reviewRow).join(''))
 renderHistory()
}

export function attachResults(send) {
 prize.innerHTML = Array.from({length:7}, (_,i) => `<option value="${i+1}">${i+1}º prêmio</option>`).join('')
 filter.onchange = renderHistory
 download.onclick = exportText
 round.onchange = prize.onchange = () => showPosition(true)
 $('#manual-jump').onclick = () => {
  round.focus({preventScroll:true})
  $('#result-entry').scrollIntoView({block:'start'})
 }
 $('#history').onclick = event => {
  const button = event.target.closest('[data-place]')
  if (!button || saving) return
  round.value = button.dataset.round
  prize.value = button.dataset.place
  showPosition(true)
  number.focus({preventScroll:true})
  $('#result-entry').scrollIntoView({block:'nearest'})
 }
 $('#review').onclick = async event => {
  const button = event.target.closest('[data-decision]')
  if (!button) return
  const item = button.closest('.review-item')
  const data = item.dataset
  const buttons = item.querySelectorAll('button')
  for (const b of buttons) b.disabled = true
  await send(button.dataset.decision, {
   Focus:data.key, Result:{Prize:+data.prize, Number:data.number}, ExpectedNumber:data.saved
  }, button.dataset.decision === 'accept' ? 'Número confirmado' : 'Proposta descartada')
  for (const b of buttons) b.disabled = false
 }
 $('#publish').onsubmit = async event => {
  event.preventDefault()
  if (!round.value || saving) return
  saving = true
  showPosition()
  const saved = await send('result', {
   Focus:round.value, Result:{Number:number.value, Prize:+prize.value}, Replace:replace.checked,
   ExpectedNumber:published, ExpectedPending:proposal
  }, 'Posição registrada')
  saving = false
  showPosition(saved)
 }
}
