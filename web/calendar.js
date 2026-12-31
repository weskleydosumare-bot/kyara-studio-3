import {time} from './core.js'

const stamp = ms => new Date(ms).toISOString().replace(/[-:]/g,'').replace(/\.\d{3}Z$/, 'Z')
const escapeText = text => text.replace(/\\/g,'\\\\').replace(/\r\n|\r|\n/g,'\\n').replace(/[,;]/g,'\\$&')

// O limite de uma linha iCalendar é de 75 bytes, incluindo a indentação.
const encoder = new TextEncoder()
function fold(line) {
 let result = '', used = 0
 for (const character of line) {
  const bytes = encoder.encode(character).length
  if (used + bytes > 75) {
   result += '\r\n '
   used = 1
  }
  result += character
  used += bytes
 }
 return result
}

export function calendar(groups, now, remind) {
 const lines = ['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Kyara Studio//Agenda//PT-BR','CALSCALE:GREGORIAN']
 for (const slots of groups) {
  const names = slots.map(slot => slot.Name)
  const id = names.map(encodeURIComponent).sort().join('/')
  const summary = escapeText('Kyara · ' + names.join(' + '))
  const details = slots.map(slot => slot.Time + ' · ' + slot.Name + ' · ' + slot.Source)
  lines.push('BEGIN:VEVENT', 'UID:' + slots[0].Day + '/' + id + '@kyara.local',
   'DTSTAMP:' + stamp(now), 'DTSTART:' + stamp(Math.min(...slots.map(time))),
   'SUMMARY:' + summary, 'DESCRIPTION:' + escapeText('Horário de Brasília\n' + details.join('\n')))
  if (remind) lines.push('BEGIN:VALARM','ACTION:DISPLAY','TRIGGER:-PT10M','DESCRIPTION:' + summary,'END:VALARM')
  lines.push('END:VEVENT')
 }
 lines.push('END:VCALENDAR')
 return lines.map(fold).join('\r\n') + '\r\n'
}
