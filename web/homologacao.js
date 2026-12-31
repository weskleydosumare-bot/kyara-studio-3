import {$, animals, animalImage, bingoSound, downloadJSON, esc, html, originalMedia, state, waitingVideo} from './core.js'
import {sampleVideo, seconds} from './quadros.js'

const labels = {
 pending: 'Pendente', running: 'Em teste', passed: 'Aprovado', failed: 'Falha', inconclusive: 'Inconclusivo', skipped: 'Pulado'
}

// Cada ensaio roda em sua própria saída, sem enviar comandos à central.
async function checkScene(scene, ready) {
 const frame = document.createElement('iframe')
 frame.hidden = true
 frame.src = '/tv?ensaio=' + scene
 document.body.append(frame)
 try {
  const deadline = performance.now() + 6000
  while (performance.now() < deadline) {
   const page = frame.contentDocument
   if (page?.querySelector('#sample:not([hidden])') && ready(page)) return
   await new Promise(resolve => setTimeout(resolve, 100))
  }
  throw Error('A cena não exibiu os dados esperados em 6 segundos.')
 } finally {
  frame.remove()
 }
}

async function checkImages(data) {
 const results = await Promise.allSettled(animals.slice(1).map(async (_, index) => {
  const response = await fetch(animalImage(index + 1, data.Visual), {signal: AbortSignal.timeout(6000)})
  if (!response.ok) throw Error()
  const bitmap = await createImageBitmap(await response.blob())
  bitmap.close()
 }))
 const missing = results.flatMap((result, index) => result.status === 'rejected' ? [animals[index + 1]] : [])
 if (missing.length) throw Error('Falha ao abrir ' + missing.join(', ') + '.')
 return results.length + ' imagens decodificadas.'
}

async function checkSound(data) {
 const response = await fetch(bingoSound(data.Visual), {signal: AbortSignal.timeout(6000)})
 if (!response.ok) throw Error('Alerta de BINGO indisponível.')
 const context = new OfflineAudioContext(1, 1, 48000)
 const audio = await context.decodeAudioData(await response.arrayBuffer())
 for (let channel = 0; channel < audio.numberOfChannels; channel++) {
  const samples = audio.getChannelData(channel)
  if (!samples.some(value => value !== samples[0])) throw Error('Canal de áudio sem sinal.')
 }
 return audio.duration.toLocaleString('pt-BR', {maximumFractionDigits: 2}) + ' s de áudio decodificado.'
}

async function checkVideo(url) {
 let measured = 0
 const {width, height, duration, end, coverage} = await sampleVideo(url, [0, .5, .95], (_, frame) => {
  if (frame.observed !== null) measured++
 })
 const format = width + ' × ' + height + ' · ' + seconds(duration)
 if (coverage === 'early-end') return {status:'failed',
  detail:format + ' · Quadros verificados só até ' + seconds(end) + '. Confira o trecho final.'}
 if (coverage === 'unverified' || measured !== 3) return {status:'inconclusive',
  detail:format + ' · O navegador não confirmou os tempos de todos os quadros.'}
 return {status:'passed', detail:format + ' · 3 pontos conferidos, com quadro no fim.'}
}

const checks = [
 {
  name: 'Espera',
  detail: 'Classificação e resultados do dia',
  run: () => checkScene('espera', page =>
   page.querySelectorAll('#waiting:not([hidden]) .rank').length === 5 &&
   page.querySelectorAll('#firsts .daily').length === 4)
 },
 {
  name: 'Resultados',
  detail: 'Duas tabelas com sete posições',
  run: () => checkScene('resultados', page => {
   const cards = page.querySelectorAll('#board:not([hidden]) .pair-card')
   return cards.length === 2 && [...cards].every(card => card.querySelectorAll('.pair-row img').length === 7)
  })
 },
 {
  name: 'BINGO',
  detail: 'Aviso do primeiro prêmio',
  run: () => checkScene('bingo', page =>
   page.querySelector('#win:not([hidden]) h3')?.textContent.includes('1º prêmio'))
 },
 {name: 'Ilustrações', detail: 'Imagens dos bichos do placar', run: checkImages},
 {name: 'Som de BINGO', detail: 'Leitura silenciosa do alerta', run: checkSound},
 {name: 'Vídeo da espera', detail: 'Início, meio e fim do vídeo opcional', video: waitingVideo},
 {
  name: 'Vídeo de resultados',
  detail: 'Início, meio e fim do vídeo opcional',
  video: data => originalMedia(data.Visual, 'resultados.mp4')
 }
]

function initialRows() {
 return [
  {name: 'API da central', detail: 'Versão, estado do motor e agenda'},
  ...checks.map(({name, detail}) => ({name, detail}))
 ]
}

function showResults(rows) {
 const done = rows.filter(row => settled.includes(row.status)).length
 $('#check-progress').max = rows.length
 $('#check-progress').value = done
 $('#check-count').textContent = done + ' de ' + rows.length
 html($('#check-results'), rows.map(({name, detail, status = 'pending'}) =>
  `<div class="guardian-row" data-status="${status}">
    <div><b>${esc(name)}</b><small>${esc(detail)}</small></div>
    <span class="guardian-pill">${labels[status]}</span>
   </div>`).join(''))
}

const zone = {timeZone:'America/Fortaleza'}
const settled = ['passed', 'failed', 'inconclusive', 'skipped']
let report

function downloadReport(item) {
 downloadJSON('kyara-homologacao-' + item.data.replaceAll(':','-') + '.json', item)
}

async function runChecks() {
 $('#run-checks').disabled = true
 $('#save-checks').disabled = true
 $('#check-summary').textContent = 'Verificação em andamento…'
 const rows = initialRows()
 rows[0].status = 'running'
 showResults(rows)
 let data
 try {
  data = await state()
  if (!data?.Version || !data.Status?.engine || !Array.isArray(data.Schedule)) throw Error()
 } catch {
  data = null
 }
 rows[0].status = data ? 'passed' : 'failed'
 rows[0].detail = data ? 'Kyara Studio ' + data.Version : 'Resposta ausente ou inválida. Confira a conexão com a central.'
 for (const [index, check] of checks.entries()) {
  const row = rows[index + 1]
  if (!data) {
   row.status = 'skipped'
   row.detail = 'Depende da central.'
   continue
  }
  row.status = 'running'
  showResults(rows)
  try {
   if (check.video) {
    const url = check.video(data)
    if (!url) {
     row.status = 'skipped'
     row.detail = 'Vídeo opcional sem arquivo ativo.'
     continue
    }
    Object.assign(row, await checkVideo(url))
   continue
   } else {
    row.detail = await check.run(data) || check.detail
   }
   row.status = 'passed'
  } catch (error) {
   row.status = 'failed'
   row.detail = error.name === 'Error' ? error.message : 'Falha ao carregar ou decodificar a mídia.'
  }
 }
 showResults(rows)
 const finished = new Date()
 const [passed, failed, inconclusive, skipped] = settled.map(status => rows.filter(row => row.status === status).length)
 const clock = finished.toLocaleTimeString('pt-BR', zone)
 $('#check-summary').textContent = `Concluído às ${clock} BRT · ${passed} aprovados · ${failed} com falha · ${inconclusive} inconclusivos · ${skipped} pulados`
 report = {data: finished.toISOString(), versao: data?.Version, testes: rows.map(({name, status, detail}) =>
  ({teste: name, resultado: labels[status], detalhe: detail}))}
 $('#run-checks').textContent = 'Repetir testes'
 $('#run-checks').disabled = false
 $('#save-checks').disabled = false
}

export function renderCheckStatus(data) {
 html($('#check-live'), data ? [
  ['Motor', data.Status.engine],
  ['OBS Studio', data.Settings.Running ? data.Status.obs : 'Leitor pausado'],
  ['Exibição', data.Visual?.Paused ? 'Pausada' : data.Stage]
 ].map(([name, value]) =>
  `<div class="guardian-row"><b>${name}</b><span>${esc(value || 'Aguardando')}</span></div>`
 ).join('') : '<p>Central desconectada.</p>')
}

export function attachChecks() {
 showResults(initialRows())
 $('#run-checks').onclick = runChecks
 $('#save-checks').onclick = () => downloadReport(report)
}
