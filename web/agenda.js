import {$, date, esc, html, key} from './core.js'

const plan = $('#plan')
const which = $('#which')
const name = $('#name')
const hour = $('#hour')
const cancel = $('#cancel-plan')
const dayButtons = document.querySelectorAll('#agenda [data-day]')
let today, tomorrow, schedule = []
let dayFilter = 'today'

function renderList() {
 const day = dayFilter === 'today' ? today : tomorrow
 for (const button of dayButtons) {
  button.setAttribute('aria-pressed', button.dataset.day === dayFilter)
 }
 $('#agenda-date').textContent = date(day) + ' · Horário de Brasília'
 const rows = schedule.filter(slot => slot.Day === day).map(slot => {
  const id = esc(key(slot))
  const remove = slot.Source === 'Manual'
   ? `<button data-unslot="${id}" aria-label="Remover ajuste de ${esc(slot.Name)}">Remover</button>` : ''
  return `<div class="listitem">
   <time>${esc(slot.Time)}</time>
   <div><b>${esc(slot.Name)}</b><small>${esc(slot.Source)}</small></div>
   <div class="buttons"><button data-edit-slot="${id}" aria-label="Ajustar ${esc(slot.Name)}">Ajustar</button>${remove}</div>
  </div>`
 })
 html($('#list'), rows.join('') || '<p>Sem horários disponíveis.</p>')
}

function resetPlan() {
 which.disabled = name.readOnly = false
 which.value = dayFilter === 'today' ? today : tomorrow
 name.value = hour.value = ''
 $('#plan-title').textContent = 'Ajustar uma rodada'
 cancel.hidden = true
}

export function renderAgenda(data) {
 const previous = today
 today = data.Day
 schedule = data.Schedule
 if (previous !== today) {
  tomorrow = new Date(Date.parse(today) + 86400000).toISOString().slice(0, 10)
  const selected = which.value
  which.replaceChildren(new Option('Hoje', today), new Option('Amanhã', tomorrow))
  if (selected === today) dayFilter = 'today'
  else resetPlan()
 }
 renderList()
}

export function attachAgenda(send) {
 for (const button of dayButtons) {
  button.onclick = () => {
   if (!today) return
   dayFilter = button.dataset.day
   if (!name.value && !hour.value) which.value = dayFilter === 'today' ? today : tomorrow
   renderList()
  }
 }
 $('#list').onclick = event => {
  const edit = event.target.closest('[data-edit-slot]')
  if (!edit) return
  const slot = schedule.find(item => key(item) === edit.dataset.editSlot)
  if (!slot) return
  which.value = slot.Day
  name.value = slot.Name
  hour.value = slot.Time
  which.disabled = name.readOnly = true
  $('#plan-title').textContent = 'Ajustar ' + slot.Name
  cancel.hidden = false
  hour.focus({preventScroll:true})
  $('.plan-card').scrollIntoView({block:'nearest'})
 }
 cancel.onclick = resetPlan
 plan.onsubmit = async event => {
  event.preventDefault()
  const slot = {Day:which.value, Time:hour.value, Name:name.value}
  const save = plan.querySelector('.primary')
  save.disabled = true
  const saved = await send('slot', {Slot:slot}, 'Horário atualizado')
  save.disabled = false
  if (!saved || name.value !== slot.Name || which.value !== slot.Day || hour.value !== slot.Time) return
  dayFilter = slot.Day === today ? 'today' : 'tomorrow'
  resetPlan()
  renderList()
 }
}
