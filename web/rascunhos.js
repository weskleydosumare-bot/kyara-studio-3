import {$, downloadText} from './core.js'

// A aba guarda a referência. O conteúdo fica disponível para recuperação
// em outra janela do mesmo navegador, inclusive depois de fechar a aba.
const prefix = day => 'kyara3:palpites:rascunho:' + day
let day, own, last

function read(key) {
 const raw = localStorage.getItem(key)
 const draft = JSON.parse(raw || 'null')
 if (draft?.day !== day || typeof draft.text !== 'string' || !Array.isArray(draft.base)) return
 return {raw, draft}
}

function listCopies() {
 const files = $('#draft-files')
 files.replaceChildren()
 try {
  for (const key of Object.keys(localStorage)) {
   if (key === own || !key.startsWith(prefix(day) + ':')) continue
   const saved = read(key)
   if (!saved) continue
   const {text, at} = saved.draft
   const row = document.createElement('div')
   row.className = 'listitem'
   const clock = new Date(at).toLocaleTimeString('pt-BR', {timeZone:'America/Fortaleza'})
   row.textContent = clock + ' · ' + text.length + ' caracteres'
   const button = document.createElement('button')
   button.textContent = 'Baixar TXT'
   button.onclick = () => downloadText('kyara-rascunho-' + day + '-' + clock.replaceAll(':','') + '.txt', text)
   row.append(button)
   files.append(row)
  }
 } catch {}
 $('#other-drafts').hidden = !files.childElementCount
}

window.addEventListener('storage', event => {
 if (day && (!event.key || event.key.startsWith(prefix(day)))) listCopies()
})

export function openDraft(today) {
 day = today
 own = last = null
 try {
  const key = sessionStorage.getItem(prefix(day)) || prefix(day) // Compatível com o rascunho único anterior.
  if (key !== prefix(day) && !key.startsWith(prefix(day) + ':')) return
  const saved = read(key)
  if (!saved) return
  own = key
  last = saved.raw
  return saved.draft
 } catch {
  return
 } finally {
  listCopies()
 }
}

export function keepDraft(snapshot) {
 if (!day || snapshot.day !== day) return
 try {
  // Abas duplicadas podem herdar o mesmo sessionStorage. Separe-as ao divergir.
  if (!own || localStorage.getItem(own) !== last) own = prefix(day) + ':' + crypto.randomUUID()
  const raw = JSON.stringify({...snapshot, at:Date.now()})
  localStorage.setItem(own, raw)
  last = raw
  sessionStorage.setItem(prefix(day), own)
 } catch {
  return false
 }
 return true
}

export function clearDraft() {
 if (!own) return
 try {
  if (localStorage.getItem(own) === last) localStorage.removeItem(own)
  sessionStorage.removeItem(prefix(day))
 } catch {}
 own = last = null
}
