import {$, animals, archivedResult, destination, downloadJSON, esc, face, firstPublications, guess, html, key, pad} from './core.js'

const list = $('#hits'), search = $('#hit-search'), rounds = $('#hit-round')
const save = $('#hit-download'), clear = $('#hit-clear')
const filters = document.querySelectorAll('[data-hits]')
const names = {bingo:'BINGO', hit:'Acerto', late:'Tardio'}
const pageSize = 20
const clock = new Intl.DateTimeFormat('pt-BR', {
 timeZone:'America/Fortaleza', hour:'2-digit', minute:'2-digit', second:'2-digit', fractionalSecondDigits:3
})
const stamp = ms => Number.isFinite(ms) && ms > 0 ? clock.format(ms) : 'Indisponível'
const normalize = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim()
let day, selection = 'all', page = 0, records = [], filtered = []

// O cálculo das combinações é da central. Use as posições escolhidas por ela
// para exibir a mesma conferência na lista, nos detalhes e no arquivo baixado.
function collect(data) {
 const first = firstPublications(data.Results)
 const prizes = new Map(data.Results.map(r => [key(r) + '/' + r.Prize, r]))
 const rows = []
 function add(entry, late) {
  const {Guess:g, Result:r, Prizes, Bingo} = entry
  if (r.Day !== data.Day || Bingo && r.Prize !== 1) return
  const parts = Prizes?.length ? Prizes.map(n => prizes.get(key(r) + '/' + n)) : [r]
  if (parts.some(p => !p)) return
  const archive = parts.some(archivedResult)
  const type = late ? 'late' : Bingo && !archive ? 'bingo' : 'hit'
  const term = normalize([r.Name, r.Time, g.Kind, g.Value, guess(g), destination(g),
   ...parts.flatMap(p => [p.Number, pad(p.Group), animals[p.Group]])].join(' '))
  rows.push({g, r, type, parts, term, archive, cutoff:first.get(r.Name)})
 }
 for (const hit of data.Hits) add(hit, false)
 for (const hit of data.LateHits || []) add(hit, true)
 return rows.sort((a,b) => b.r.Time.localeCompare(a.r.Time) || a.r.Name.localeCompare(b.r.Name) ||
  a.r.Prize - b.r.Prize || a.g.ID - b.g.ID)
}

function explanation(row) {
 if (row.type === 'late') return 'Palpite registrado a partir da primeira publicação da rodada. Não conta para BINGO.'
 if (row.archive) return 'Resultado recuperado de arquivo. O acerto fica no histórico, sem alerta de BINGO.'
 if (row.type === 'bingo') return 'Registro no prazo e acerto no 1º prêmio.'
 return 'Registro no prazo. O acerto não inclui o 1º prêmio.'
}

function card(row) {
 const {g, r, type, parts, cutoff} = row
 const positions = parts.map(p => p.Prize + 'º').join(' · ')
 const number = parts.length > 1 ? positions : r.Number
 const title = g.Kind === 'Grupo' ? g.Value + ' · ' + guess(g) : guess(g)
 const detail = parts.map(p => `<li>
  <strong>${p.Prize}º · ${esc(p.Number)}</strong>
  <span>${pad(p.Group)} · ${animals[p.Group]}</span>
  <small>${esc(p.Origin || 'Origem indisponível')}</small>
 </li>`).join('')
 return `<details class="hit-record" data-hit="${esc([g.ID,key(r),r.Prize].join('/'))}">
  <summary>
   <span class="hit-pick">${face(r.Group)}<span><strong>${esc(title)}</strong><small>${esc(g.Kind)}</small></span></span>
   <span class="hit-slot"><strong>${esc(r.Name)}</strong><small>${esc(r.Time)}</small></span>
   <span class="hit-prize"><strong>${esc(number)}</strong><small>${parts.length > 1 ? 'Prêmios' : positions + ' prêmio'}</small></span>
   <span class="hit-tag ${type}">${names[type]}</span>
   <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m3 6 5 5 5-5"/></svg>
  </summary>
  <div class="hit-info">
   <p>${explanation(row)}</p>
   <dl>
    <div><dt>Cadastro · BRT</dt><dd>${stamp(g.PlacedAt || g.ID)}</dd></div>
    <div><dt>Limite da rodada · BRT</dt><dd>${stamp(cutoff)}</dd></div>
    <div><dt>Destino do palpite</dt><dd>${esc(destination(g))}</dd></div>
   </dl>
   <ul>${detail}</ul>
  </div>
 </details>`
}

function draw() {
 const term = normalize(search.value)
 const matches = records.filter(row => (!rounds.value || rounds.value === row.r.Name) && row.term.includes(term))
 for (const button of filters) {
  const type = button.dataset.hits
  button.setAttribute('aria-pressed', type === selection)
  button.querySelector('strong').textContent = type === 'all' ? matches.length : matches.filter(row => row.type === type).length
 }
 filtered = selection === 'all' ? matches : matches.filter(row => row.type === selection)
 const count = filtered.length, pages = Math.ceil(count / pageSize)
 page = Math.min(page, Math.max(0, pages - 1))
 const start = page * pageSize
 clear.hidden = !term && !rounds.value && selection === 'all'
 save.disabled = !count
 $('#hit-count').textContent = count + (count === 1 ? ' registro' : ' registros') +
  (pages > 1 ? ' · exibindo ' + (start + 1) + ' a ' + Math.min(start + pageSize, count) : '')
 $('#hit-pages').hidden = pages < 2
 $('#hit-prev').disabled = page === 0
 $('#hit-next').disabled = page + 1 >= pages
 $('#hit-page').textContent = (page + 1) + ' de ' + pages
 const empty = records.length ? 'Nenhum acerto corresponde aos filtros.' : 'Nenhum acerto registrado hoje.'
 const markup = filtered.slice(start, start + pageSize).map(card).join('') || `<p class="empty">${empty}</p>`
 if (list.rendered !== markup) {
  const opened = new Set([...list.querySelectorAll('details[open]')].map(el => el.dataset.hit))
  html(list, markup)
  for (const el of list.querySelectorAll('details')) el.open = opened.has(el.dataset.hit)
 }
}

function reset() {
 search.value = rounds.value = ''
 selection = 'all'
 page = 0
}

export function renderHits(data) {
 const offline = !data
 for (const el of [search, rounds, ...filters]) el.disabled = offline
 if (offline) {
  records = filtered = []
  save.disabled = clear.hidden = $('#hit-pages').hidden = true
  for (const button of filters) button.querySelector('strong').textContent = '–'
  $('#hit-count').textContent = ''
  html(list, '<p class="empty">' + (data === null ? 'Aguardando a reconexão com a central.' : 'Consultando a central…') + '</p>')
  return
 }
 if (day !== data.Day) reset()
 day = data.Day
 records = collect(data)
 const before = rounds.value
 const options = [...new Set(records.map(row => row.r.Name))]
 // Uma correção pode retirar o último acerto da rodada selecionada.
 // Preserve o filtro para não incluir outras rodadas na próxima exportação.
 if (before && !options.includes(before)) options.push(before)
 html(rounds, '<option value="">Todas as rodadas</option>' +
  options.map(name => `<option>${esc(name)}</option>`).join(''))
 rounds.value = before
 draw()
}

for (const button of filters) {
 button.onclick = () => { selection = button.dataset.hits; page = 0; draw() }
}
search.oninput = rounds.onchange = () => { page = 0; draw() }
clear.onclick = () => { reset(); draw(); search.focus() }
function move(offset) {
 page += offset
 draw()
 $('#hit-count').scrollIntoView({block:'start'})
 list.querySelector('summary')?.focus({preventScroll:true})
}
$('#hit-prev').onclick = () => move(-1)
$('#hit-next').onclick = () => move(1)

save.onclick = () => {
 if (!filtered.length) return
 downloadJSON('KYARA-ACERTOS-' + day + '.json', {
  data:day, fuso:'America/Fortaleza',
  acertos:filtered.map(({type,g,r,parts,cutoff}) => ({
   situacao:names[type], rodada:r.Name, horario:r.Time, modalidade:g.Kind, palpite:g.Value,
   destino:destination(g), cadastro:stamp(g.PlacedAt || g.ID), limite:stamp(cutoff),
   premios:parts.map(p => ({posicao:p.Prize, numero:p.Number, grupo:pad(p.Group), origem:p.Origin}))
  }))
 })
}
