import {$,animals,date,downloadText,esc,face,guess,html} from './core.js'

const round = $('#hit-round')
const search = $('#hit-search')
const buttons = document.querySelectorAll('[data-hit]')
const labels = {bingo:'BINGO', hit:'Acerto', late:'Tardio'}
const pageSize = 20
const clock = new Intl.DateTimeFormat('pt-BR', {timeZone:'America/Fortaleza', timeStyle:'medium'})
const normalize = text => text.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().trim()
const category = h => h.Late ? 'late' : h.Bingo ? 'bingo' : 'hit'
const positions = entry => entry.Prizes || [entry.Result.Prize]
let day, entries = [], published, results, filtered = [], active = 'all', page = 0

export function prizeLabel(entry) {
 const list = positions(entry)
 return list.map(n => Number(n) + 'º').join(' + ') + (list.length === 1 ? ' prêmio' : ' prêmios')
}

function numbers(entry) {
 const {Result:r} = entry
 return positions(entry).map(place => place === r.Prize ? r : results.get(r.Name)?.get(place)).filter(Boolean)
}

function pick(g) {
 return g.Kind === 'Grupo' ? 'G' + g.Value + ' · ' + guess(g) : guess(g)
}

function timing(h) {
 const placed = h.Guess.PlacedAt || h.Guess.ID
 const first = published.get(h.Result.Name)
 const sameSecond = Math.floor(placed / 1000) === Math.floor(first / 1000)
 const format = stamp => {
  if (!stamp || !Number.isFinite(new Date(stamp).getTime())) return 'sem horário'
  return clock.format(stamp) + (sameSecond ? ',' + String(stamp % 1000).padStart(3,'0') : '')
 }
 return 'Cadastro ' + format(placed) + ' · Primeira publicação ' + format(first)
}

function row(entry) {
 const {Guess:g, Result:r} = entry
 const type = category(entry)
 const prizes = numbers(entry)
 return `<details class="hit-item">
  <summary>
   <span class="hit-kind ${type}">${labels[type]}</span>
   <span class="hit-slot"><b>${esc(r.Name)}</b><small>${esc(r.Time)}</small></span>
   <span class="hit-pick"><b>${esc(pick(g))}</b><small>${esc(g.Kind)}</small></span>
   <span class="hit-numbers">${prizes.map(item => `<span><small>${item.Prize}º</small> ${esc(item.Number)}</span>`).join('')}</span>
  </summary>
  <div class="hit-detail">
   <div class="row"><b>${timing(entry)}</b>
    <a href="/tv?rodada=${encodeURIComponent(r.Name)}" target="_blank" rel="noopener">Ver placar</a></div>
   ${entry.Late ? '<p>O palpite foi registrado quando a rodada já tinha resultado publicado.</p>' : ''}
   ${prizes.map(item => `<div class="listitem">${face(item.Group)}<b>${item.Prize}º · ${esc(item.Number)}</b>
    <span>${animals[item.Group]}</span><small>${esc(item.Origin)}</small></div>`).join('')}
  </div>
 </details>`
}

function clearFilters() {
 round.value = search.value = ''
 active = 'all'
 page = 0
}

function renderList() {
 const query = normalize(search.value)
 const counts = {all:0,bingo:0,hit:0,late:0}
 filtered = entries.filter(entry => {
  const {Result:r,Guess:g} = entry
  if (round.value && r.Name !== round.value) return false
  if (query) {
   const terms = [g.Kind, pick(g), g.Value, r.Name, ...numbers(entry).flatMap(item => [item.Number, animals[item.Group]])]
   if (!normalize(terms.join(' ')).includes(query)) return false
  }
  const type = category(entry)
  counts.all++
  counts[type]++
  return active === 'all' || active === type
 })
 for (const button of buttons) {
  const type = button.dataset.hit
  button.setAttribute('aria-pressed', active === type)
  button.querySelector('strong').textContent = counts[type]
 }
 const total = filtered.length
 const pages = Math.max(1,Math.ceil(total / pageSize))
 page = Math.min(page,pages-1)
 $('#hit-pages').hidden = pages === 1
 $('#hit-prev').disabled = page === 0
 $('#hit-next').disabled = page === pages-1
 $('#hit-page').textContent = (page + 1) + ' de ' + pages
 $('#hit-clear').disabled = !(round.value || search.value || active !== 'all')
 $('#hit-export').disabled = !total
 const caption = total === 1 ? '1 registro' : total + ' registros'
 if ($('#hit-count').textContent !== caption) $('#hit-count').textContent = caption
 const message = entries.length ? 'Nenhum registro com estes filtros.' : 'Os acertos aparecem aqui quando a central confere os resultados com seus palpites.'
 html($('#hits'), filtered.slice(page*pageSize,(page+1)*pageSize).map(row).join('') || `<p class="empty">${message}</p>`)
}

export function renderHits(data, matches, firstPublished) {
 if (data.Day !== day) clearFilters()
 day = data.Day
 entries = [...matches]
 published = firstPublished
 results = new Map()
 for (const result of data.Results) {
  if (!results.has(result.Name)) results.set(result.Name, new Map())
  results.get(result.Name).set(result.Prize, result)
 }
 if (!$('#acertos').hidden) showHits()
}

export function showHits() {
 if (!day) return
 const selected = round.value
 const rounds = new Set(entries.map(h => h.Result.Name))
 html(round, '<option value="">Todas as rodadas</option>' + [...rounds].map(name =>
  `<option value="${esc(name)}">${esc(name)}</option>`).join(''))
 if (rounds.has(selected)) round.value = selected
 // O motor já classificou os acertos. A ordenação afeta apenas a conferência local.
 entries.sort((a,b) => Number(b.Bingo)-Number(a.Bingo) || Number(!!a.Late)-Number(!!b.Late) ||
  b.Result.At-a.Result.At || a.Result.Prize-b.Result.Prize)
 renderList()
}

for (const button of buttons) button.onclick = () => {
 active = button.dataset.hit
 page = 0
 renderList()
}
round.onchange = search.oninput = () => {page = 0; renderList()}
$('#hit-clear').onclick = () => {clearFilters(); renderList()}
for (const [id,step] of [['#hit-prev',-1],['#hit-next',1]]) $(id).onclick = () => {
 page += step
 renderList()
 $('#hits').scrollIntoView({block:'start'})
}
$('#hit-export').onclick = () => {
 const lines = ['Kyara Studio · Conferência de acertos · ' + date(day), 'Horários de Brasília']
 for (const entry of filtered) {
  const {Guess:g, Result:r} = entry
  lines.push('', [labels[category(entry)],r.Name,r.Time,g.Kind,pick(g)].join(' · '), timing(entry))
  for (const item of numbers(entry)) lines.push(`${item.Prize}º · ${item.Number} · ${animals[item.Group]} · ${item.Origin}`)
 }
 downloadText('kyara-acertos-' + day + '.txt', lines.join('\r\n') + '\r\n')
}
