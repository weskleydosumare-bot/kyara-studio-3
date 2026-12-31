import {$, downloadJSON} from './core.js'

const screen = $('#trial-screen')
const run = $('#trial-run')
const download = $('#trial-download')
const status = $('#trial-status')
const choices = [...document.querySelectorAll('[data-sample]')]
let activeRun, report

// A conferência usa a página de saída real com os exemplos locais de tv.js.
const scenes = [
 {
  id: 'espera', name: 'Espera', description: 'Contagem e cinco grupos', images: '.rank img', count: 5,
  ready(doc) {
   return doc.querySelector('#waiting:not([hidden])') &&
    /^\d{2}:\d{2}:\d{2}$/.test(doc.querySelector('.count')?.textContent) &&
    doc.querySelectorAll('.rank').length === 5
  }
 },
 {
  id: 'resultados', name: 'Resultados', description: 'Duas tabelas com sete prêmios', images: '.pair-row img', count: 14,
  ready(doc) {
   const cards = [...doc.querySelectorAll('#board:not([hidden]) .pair-card')]
   return cards.length === 2 && cards.every(card => {
    const numbers = [...card.querySelectorAll('.pair-row b')]
    return numbers.length === 7 && numbers.every(item => /^\d{3,5}$/.test(item.textContent))
   })
  }
 },
 {
  id: 'bingo', name: 'BINGO', description: 'Alerta visual do primeiro prêmio', images: '#win img', count: 1,
  ready(doc) {
   return doc.querySelector('#win:not([hidden]) strong')?.textContent === 'BINGO!' &&
    doc.querySelector('#win h3')?.textContent.includes('1º prêmio')
  }
 }
]

function showScene(scene) {
 const frame = document.createElement('iframe')
 frame.title = 'Ensaio de ' + scene.name
 frame.src = '/tv?ensaio=' + scene.id
 screen.replaceChildren(frame)
 for (const button of choices) button.setAttribute('aria-pressed', button.dataset.sample === scene.id)
 return frame
}

function showResults(results) {
 const list = $('#trial-list')
 list.replaceChildren()
 for (const [index, scene] of scenes.entries()) {
  const result = results[index]
  const row = document.createElement('li')
  const name = document.createElement('strong')
  const detail = document.createElement('small')
  const label = document.createElement('span')
  name.textContent = scene.name
  detail.textContent = result?.erro || scene.description
  if (result) {
   label.textContent = result.erro ? 'Falhou' : 'OK'
   row.className = result.erro ? 'failed' : 'passed'
  } else {
   label.textContent = activeRun && index === results.length ? 'Testando…' : 'Pendente'
  }
  row.append(name, label, detail)
  list.append(row)
 }
}

async function inspect(scene, signal) {
 const frame = showScene(scene)
 const deadline = performance.now() + 8000
 while (performance.now() < deadline) {
  signal.throwIfAborted()
  const doc = frame.contentDocument
  if (doc?.querySelector('#sample:not([hidden])') && scene.ready(doc)) {
   const images = [...doc.querySelectorAll(scene.images)]
   if (images.length !== scene.count) return 'Quantidade de ilustrações diferente da esperada.'
   const broken = images.find(image => image.complete && !image.naturalWidth)
   if (broken) return 'Falha ao carregar ' + broken.getAttribute('src') + '.'
   if (images.every(image => image.complete)) return null
  }
  await new Promise(resolve => setTimeout(resolve, 100))
 }
 return 'A cena não ficou pronta em 8 segundos. Confira a conexão com a central.'
}

export function enterRehearsal(visible) {
 if (visible) {
  if (!screen.firstChild) showScene(scenes[0])
  return
 }
 activeRun?.abort()
 screen.replaceChildren()
}

run.onclick = async () => {
 if (activeRun) return
 activeRun = new AbortController()
 run.disabled = download.disabled = true
 for (const button of choices) button.disabled = true
 const results = []
 report = null
 try {
  for (const scene of scenes) {
   status.textContent = 'Testando ' + scene.name + '…'
   showResults(results)
   const error = await inspect(scene, activeRun.signal)
   activeRun.signal.throwIfAborted()
   results.push({cena: scene.name, erro: error})
  }
  const passed = results.filter(item => !item.erro).length
  report = {data: new Date().toISOString(), aprovadas: passed, verificacoes: results}
  status.textContent = passed + ' de ' + scenes.length + ' cenas aprovadas.'
  download.disabled = false
 } catch (error) {
  status.textContent = activeRun.signal.aborted ? 'Ensaio interrompido ao sair da tela.' : error.message
 } finally {
  activeRun = null
  run.disabled = false
  for (const button of choices) button.disabled = false
  showResults(results)
 }
}

download.onclick = () => {
 if (report) downloadJSON('KYARA-ENSAIO.json', report)
}
for (const button of choices) {
 button.onclick = () => showScene(scenes.find(scene => scene.id === button.dataset.sample))
}
showResults([])
