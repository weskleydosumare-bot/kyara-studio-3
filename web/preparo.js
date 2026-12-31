import {$, animalImage, bingoSound, downloadJSON, esc, originalMedia, pad, state, waitingMusic, waitingVideo} from './core.js'

const run = $('#check-run'), save = $('#check-save'), results = $('#preparo-resultados')
const labels = {ok: 'OK', review: 'Atenção', error: 'Falhou', optional: 'Opcional', manual: 'Ensaio', off: 'Desligado'}
let current, report

function item(name, page, status, detail) {
 return {name, page, status, detail}
}

function operation(z) {
 const {Settings, Status, Visual} = z
 const manual = Status.engine === 'Modo manual'
 const running = Settings.Running && Status.engine === 'Pronto'
 const live = running && Status.youtube?.startsWith('Ao vivo')
 const scene = z.Scene === 'espera' ? 'Espera' : 'Resultados'
 const connected = running && Status.obs?.startsWith('Conectado')
 const external = Status.program === 'Cena externa' || Status.obs?.includes('cena externa ativa')
 const confirmed = connected && !external && Status.program === 'Kyara 3 | ' + scene
 const hidden = Visual.Paused || Visual.HidePrizes
 const today = z.Schedule.filter(slot => slot.Day === z.Day).length
 const pending = z.Conflict || z.Pending.length
 return [
  item('Leitor da live', 'leitor', manual ? 'manual' : live ? 'ok' : 'review',
   manual ? 'Modo manual · sem captura de vídeo' : !Settings.Running ? 'Leitor pausado' :
   !running ? 'Motor ainda não está pronto' : live ? 'Sinal com imagem recente' : 'Sem imagem recente da live'),
  item('OBS Studio', 'ajustes', manual ? 'manual' : confirmed ? 'ok' : 'review',
   manual ? 'Conexão não testada no modo manual' : !connected ? 'Conexão sem confirmação' :
   external ? 'Cena externa no Programa' : confirmed ? 'Programa em ' + scene : 'Confira a cena no Programa'),
  item('Saída da TV', hidden ? 'mobile' : 'mesa', hidden || z.Mode !== 'auto' ? 'review' : 'ok',
   Visual.Paused ? 'Exibição pausada' : Visual.HidePrizes ? 'Prêmios ocultos' :
   scene + (z.Mode === 'auto' ? ' · modo automático' : ' · seleção temporária')),
  item('Agenda de hoje', 'agenda', today ? 'ok' : 'review',
   today ? today + (today === 1 ? ' rodada programada' : ' rodadas programadas') : 'Nenhum horário para hoje'),
  item('Resultados', 'resultados', pending ? 'review' : 'ok',
   z.Conflict ? 'Divergência entre fontes' : z.Pending.length ? 'Posições a conferir · ' + z.Pending.length : 'Sem pendências de conferência')
 ]
}

function sources(z) {
 return {
  pictures: Array.from({length:25}, (_, i) => animalImage(i + 1, z.Visual)),
  alert: bingoSound(z.Visual), enabled: z.Settings.Alert,
  waiting: waitingVideo(z),
  results: originalMedia(z.Visual, 'resultados.mp4'),
  music: waitingMusic(z.Visual, z.Music)
 }
}

// Não tocar nem anexar os elementos à página. Liberar os decodificadores também
// ao sair da tela, ao repetir a conferência ou ao esgotar o tempo de leitura.
function probe(type, src, signal) {
 return new Promise(resolve => {
  const el = document.createElement(type)
  function finish(value) {
   clearTimeout(timer)
   signal.removeEventListener('abort', cancel)
   el.onload = el.onloadeddata = el.onerror = null
   el.removeAttribute('src')
   if (type !== 'img') el.load()
   resolve(value)
  }
  const cancel = () => finish(null)
  const timer = setTimeout(cancel, 8000)
  signal.addEventListener('abort', cancel, {once:true})
  el.onerror = cancel
  if (type === 'img') {
   el.onload = () => finish(el.naturalWidth && el.naturalHeight)
  } else {
   el.muted = true
   el.preload = 'auto'
   el.onloadeddata = () => {
    if (!Number.isFinite(el.duration) || el.duration <= 0 ||
        type === 'video' && (!el.videoWidth || !el.videoHeight)) return cancel()
    const duration = el.duration.toLocaleString('pt-BR', {maximumFractionDigits:2}) + ' s'
    finish(type === 'video' ? el.videoWidth + ' × ' + el.videoHeight + ' · ' + duration : duration)
   }
  }
  // Um vídeo já aberto na TV pode continuar no cache do decodificador
  // mesmo após o arquivo ser substituído no disco.
  const url = new URL(src, location.href)
  url.searchParams.set('conferencia', Date.now())
  el.src = url.href
 })
}

async function mediaChecks(files, signal) {
 const {music} = files
 async function pictures() {
  const loaded = await Promise.all(files.pictures.map(url => probe('img', url, signal)))
  const failed = loaded.flatMap((ok, i) => ok ? [] : [pad(i + 1)])
  return item('Ilustrações dos grupos', 'mobile', failed.length ? 'error' : 'ok',
   failed.length ? 'Falha nos grupos ' + failed.join(', ') : '25 de 25 imagens carregadas')
 }
 async function check(name, page, type, src, status = 'ok', note = '') {
  if (!src) return item(name, page, 'optional', 'Sem arquivo selecionado')
  const info = await probe(type, src, signal)
  return info ? item(name, page, status, info + note) :
   item(name, page, 'error', 'Falha ao ler o arquivo neste navegador')
 }
 return Promise.all([
  pictures(),
  check('Alerta de BINGO', 'ajustes', 'audio', files.alert, files.enabled ? 'ok' : 'off',
   files.enabled ? ' · som ativado' : ' · som desativado'),
  check('Vídeo de espera', files.waiting.includes('/original/') ? 'mobile' : 'ajustes', 'video', files.waiting),
  check('Vídeo de resultados', 'mobile', 'video', files.results),
  check('Música da espera', 'ajustes', 'audio', music.src, !music.enabled ? 'off' : music.volume ? 'ok' : 'review',
   music.enabled ? ' · volume ' + music.volume + '%' : ' · faixa desativada')
 ])
}

function rows(items) {
 return items.map(({name, page, status, detail}) =>
  `<li><button class="check-item" data-go="${page}">
   <span>${esc(name)}<small>${esc(detail)}</small></span>
   <b class="${status}">${labels[status]}</b>
   <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m6 3 5 5-5 5"/></svg>
  </button></li>`).join('')
}

function reset(title, detail) {
 current?.abort()
 current = report = null
 $('.check-summary').classList.remove('attention')
 results.hidden = save.disabled = true
 run.disabled = false
 $('#check-status').textContent = title
 $('#check-detail').textContent = detail
}

async function verify() {
 reset('Verificando a central…', 'Lendo as configurações e as mídias da saída.')
 run.disabled = true
 const job = current = new AbortController()
 try {
  const z = await state()
  if (job.signal.aborted) return
  const studio = operation(z), files = sources(z)
  job.signature = JSON.stringify([z.BootID, studio, files])
  const media = await mediaChecks(files, job.signal)
  if (job.signal.aborted) return
  const all = [...studio, ...media]
  const issues = all.filter(row => ['review','error'].includes(row.status)).length
  const date = new Date(z.Now)
  const manual = z.Status.engine === 'Modo manual'
  // Lista explícita para não gravar nomes, endereços, canais ou IDs no relatório.
  report = {
   data: date.toISOString(), versao: z.Version, modo: manual ? 'Manual' : 'Normal',
   verificacoes: all.map(row => ({item: row.name, estado: labels[row.status], detalhe: row.detail}))
  }
  $('#check-studio').innerHTML = rows(studio)
  $('#check-media').innerHTML = rows(media)
  $('.check-summary').classList.toggle('attention', issues > 0)
  $('#check-status').textContent = issues ? issues + (issues === 1 ? ' item pede atenção' : ' itens pedem atenção') :
   manual ? 'Ensaio local · OBS sem confirmação' : 'Verificação local concluída'
  const clock = date.toLocaleTimeString('pt-BR', {timeZone:'America/Fortaleza'})
  $('#check-detail').textContent = clock + ' BRT · ' + all.length + ' itens analisados' + (manual ? ' · modo manual' : '')
  results.hidden = save.disabled = run.disabled = false
 } catch {
  if (!job.signal.aborted) reset('Verificação interrompida', 'Confira a conexão com a central e tente novamente.')
 }
}

export function observePreparation(data) {
 if (!current) return
 if (!data) reset('Central desconectada', 'Aguarde a reconexão e verifique novamente.')
 else if (current.signature && current.signature !== JSON.stringify([data.BootID, operation(data), sources(data)])) {
  reset('O estado da central mudou', 'Verifique novamente para atualizar o relatório.')
 }
}

export function enterPreparation(visible) {
 if (visible) verify()
 else if (current) reset('', '')
}

run.onclick = verify
save.onclick = () => { if (report) downloadJSON('KYARA-PREPARO.json', report) }
