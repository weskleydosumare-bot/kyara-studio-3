import {$, date, downloadBlob, esc, html, key, partner} from './core.js'
import {calendar} from './calendar.js'

const list = $('#list'), form = $('#plan'), editor = $('#plan-editor')
const name = $('#name'), hour = $('#hour'), which = $('#which'), search = $('#plan-search')
const save = $('#plan button'), remove = $('#remove-plan'), cancel = $('#plan-cancel')
const today = $('#plan-today'), tomorrow = $('#plan-tomorrow'), download = $('#export-plan')
let data, days, view, groups = [], shown = [], expected, editing = false, busy = false

// A mesa, a lista e o calendário usam o pareamento já calculado pela central.
export function scheduleGroups(state, day) {
 const grouped = [], seen = new Set()
 for (const slot of state.Schedule) {
  if (slot.Day !== day || seen.has(key(slot))) continue
  const other = partner(state, slot)
  if (other) seen.add(key(other))
  grouped.push(other ? [slot, other] : [slot])
 }
 return grouped
}

function snapshot() {
 const Name = name.value.trim().toUpperCase(), Day = which.value
 const match = data.Schedule.find(slot => slot.Day === Day && slot.Name === Name)
 return {Name, Day, Time:match?.Time || '', Source:match?.Source || ''}
}

function controls() {
 const current = snapshot()
 const stale = expected && (expected.Time !== current.Time || expected.Source !== current.Source)
 const dirty = !!(name.value || hour.value || editing)
 const existing = !!expected?.Time
 $('#plan-title').textContent = editing ? 'Ajustar horário' : 'Novo horário'
 $('#plan-note').textContent = stale ? 'A agenda mudou. Cancele e selecione a rodada novamente.' :
  existing ? 'Horário atual · ' + expected.Time + ' · ' + expected.Source :
  'Use a sigla da rodada. O ajuste manual tem prioridade sobre o horário automático.'
 $('#plan-note').classList.toggle('warning', !!stale)
 save.textContent = busy ? 'Salvando…' : existing ? 'Salvar ajuste' : 'Salvar horário'
 save.disabled = busy || !!stale || !current.Name || !hour.value
 remove.hidden = !editing || expected?.Source !== 'Manual'
 remove.disabled = busy || !!stale
 cancel.hidden = !dirty && !editor.classList.contains('opened')
 name.readOnly = editing
 which.disabled = busy || editing
 name.disabled = hour.disabled = cancel.disabled = busy
 $('#plan-new').disabled = today.disabled = tomorrow.disabled = busy
}

function start(slot) {
 editing = !!slot
 name.value = slot?.Name || ''
 hour.value = slot?.Time || ''
 which.value = slot?.Day || view
 expected = snapshot()
 editor.classList.add('opened')
 controls()
 editor.scrollIntoView({block:'nearest'})
 const field = editing ? hour : name
 field.focus()
}

function clearEditor() {
 editor.classList.remove('opened')
 editing = false
 expected = undefined
 name.value = hour.value = ''
 which.value = view
 controls()
}

function row(slot) {
 const manual = slot.Source === 'Manual'
 const current = [data.Focus,data.Pair].some(active => active && key(active) === key(slot))
 const next = !data.Focus && data.Next && key(data.Next) === key(slot)
 const badge = current ? 'Na tela' : next ? 'Próxima' : ''
 return `<div class="plan-slot">
  <time>${esc(slot.Time)}</time>
  <div><b>${esc(slot.Name)}</b>${badge ? '<span>'+badge+'</span>' : ''}
   <small class="${manual ? 'manual' : ''}">${esc(slot.Source)}</small>
  </div>
  <button type="button" class="line" data-edit-slot="${esc(key(slot))}" aria-label="Ajustar ${esc(slot.Name)} às ${esc(slot.Time)}">${manual?'Editar':'Ajustar'}</button>
 </div>`
}

function showList() {
 const term = search.value.trim().toLocaleLowerCase('pt-BR')
 shown = groups.filter(slots => slots.some(slot =>
  [slot.Name, slot.Time, slot.Source].join(' ').toLocaleLowerCase('pt-BR').includes(term)))
 const total = shown.reduce((sum,slots) => sum + slots.length, 0)
 $('#plan-count').textContent = total + (total === 1 ? ' rodada' : ' rodadas') +
  ' · ' + shown.length + (shown.length === 1 ? ' evento' : ' eventos')
 download.disabled = !shown.length
 html(list, shown.map(slots =>
  `<article class="plan-group${slots.length === 2 ? ' paired' : ''}">${slots.map(row).join('')}</article>`
 ).join('') || '<p class="empty">Nenhum horário encontrado.</p>')
}

function displayDay(day) {
 view = day
 today.setAttribute('aria-pressed', day === data.Day)
 tomorrow.setAttribute('aria-pressed', day !== data.Day)
 $('#plan-date').textContent = date(day)
 groups = day === data.Day ? days.today : days.tomorrow
 html($('#plan-names'), data.Schedule.filter(slot => slot.Day === day).map(slot =>
  `<option value="${esc(slot.Name)}"></option>`).join(''))
 showList()
}

function changeDay(day) {
 if (day === view) return
 if (editing && hour.value !== expected.Time && !confirm('Descartar a alteração de horário em andamento?')) return
 search.value = ''
 displayDay(day)
 if (editing) clearEditor()
 else {
  which.value = day
  expected = snapshot()
  controls()
 }
}

export function renderSchedule(state, todayGroups) {
 const rollover = data && data.Day !== state.Day
 data = state
 const next = new Date(Date.parse(data.Day) + 86400000).toISOString().slice(0,10)
 days = {today:todayGroups, tomorrow:scheduleGroups(data,next)}
 if (!view || rollover) {
  html(which, `<option value="${data.Day}">Hoje</option><option value="${next}">Amanhã</option>`)
  if (view !== data.Day) {
   view = data.Day
   clearEditor()
  }
 }
 displayDay(view)
 controls()
}

export function attachSchedule(send) {
 today.onclick = () => changeDay(data.Day)
 tomorrow.onclick = () => changeDay(which.options[1].value)
 which.onchange = () => changeDay(which.value)
 $('#plan-new').onclick = () => start()
 name.oninput = () => { expected = snapshot(); controls() }
 hour.oninput = controls
 search.oninput = showList
 cancel.onclick = clearEditor
 list.onclick = event => {
  const button = event.target.closest('[data-edit-slot]')
  if (!button || busy) return
  const slot = data.Schedule.find(item => key(item) === button.dataset.editSlot)
  if (slot) start(slot)
 }
 async function update(op) {
  if (busy || !expected) return
  busy = true
  controls()
  const deleting = op === 'unslot'
  const payload = deleting ? {Focus:key(expected)} : {Slot:{Day:which.value, Name:expected.Name, Time:hour.value}}
  try {
   if (await send(op, {...payload, ExpectedSlot:expected}, deleting ? 'Ajuste manual removido' : 'Horário salvo')) {
    clearEditor()
    search.value = ''
    showList()
   }
  } finally {
   busy = false
   controls()
  }
 }
 form.onsubmit = event => {
  event.preventDefault()
  if (!save.disabled) update('slot')
 }
 remove.onclick = () => {
  if (confirm('Remover o ajuste de ' + expected.Name + ' às ' + expected.Time + ' em ' + date(expected.Day) + '?')) update('unslot')
 }
 download.onclick = () => {
  if (!shown.length) return
  const contents = calendar(shown, data.Now, $('#plan-alarm').checked)
  downloadBlob('KYARA-AGENDA-' + view + '.ics', new Blob([contents], {type:'text/calendar;charset=utf-8'}))
 }
}
