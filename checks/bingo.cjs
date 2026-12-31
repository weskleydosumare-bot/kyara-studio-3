const assert = require('node:assert/strict')

module.exports = async function checkBingo(context, base, initial) {
 const page = await context.newPage()
 try {
  page.setDefaultTimeout(4000)
  await page.addInitScript(() => {
   // Mantenha o áudio tocando em silêncio até a TV interromper o alerta.
   const AudioPlayer = window.Audio
   window.alerts = []
   window.Audio = function (src) {
    const sound = new AudioPlayer(src)
    sound.muted = true
    sound.loop = true
    window.alerts.push(sound)
    return sound
   }
  })
  const round = {Name:'PT', Time:'14:20', Day:initial.Day}
  const pick = {Kind:'Grupo', Value:'16', Slot:''}
  const start = Date.parse(initial.Day + 'T14:20:00-03:00')
  const live = {...initial, Now:start, Focus:round, Pair:null, Scene:'resultados', Stage:'Apuração',
   Guesses:[pick], Results:[], Hits:[], Settings:{...initial.Settings, Alert:true}}
  const bingo = (at, origin = 'OCR') => {
   const result = {...round, At:at, Number:'1764', Group:16, Prize:1, Origin:origin}
   return {...live, Results:[result], Hits:[{Result:result, Guess:pick, Bingo:true}]}
  }
  let snapshot = live
  await page.route('**/api/state', route => snapshot ? route.fulfill({json:snapshot}) : route.fulfill({status:503}))
  await page.goto(base + '/tv')
  await page.locator('#board h1').waitFor()
  let now = start
  async function render(data) {
   now += 1000
   snapshot = {...data, Now:now}
   await page.waitForFunction(time => document.querySelector('#clock').textContent ===
    new Date(time).toLocaleTimeString('pt-BR', {timeZone:'America/Fortaleza'}), now)
  }
  async function win() {
   await render(bingo(now))
   await page.locator('#win').waitFor()
   await page.waitForFunction(() => window.alerts.at(-1)?.paused === false)
  }
  async function cleared() {
   assert.equal(await page.locator('#win').isVisible(), false)
   assert.equal(await page.locator('#win').textContent(), '')
   assert.equal(await page.locator('#hit').isVisible(), false)
   assert.ok(await page.evaluate(() => window.alerts.every(sound => sound.paused)))
  }

  await win()
  assert.equal(await page.locator('#hit').isVisible(), true)
  await render({...live, Results:[{...round, Number:'0001', Group:1, Prize:1, At:now}]})
  await cleared()
  await win()
  await render(live)
  await cleared()
  for (const origin of ['Arquivo do canal', 'LOOK · Loterias · arquivo']) {
   await render(bingo(now, origin))
   await cleared()
  }
  assert.equal(await page.evaluate(() => window.alerts.length), 2)
  await win()
  await render({...snapshot, Visual:{...initial.Visual, HidePrizes:true}})
  await cleared()
  const pausedWin = bingo(now)
  await render({...pausedWin, Visual:{...initial.Visual, Paused:true}})
  await cleared()
  await render(pausedWin)
  assert.equal(await page.locator('#win').isVisible(), false)
  assert.equal(await page.evaluate(() => window.alerts.length), 3)
  await win()
  const beforeLoss = snapshot
  snapshot = null
  await page.locator('#win').waitFor({state:'hidden'})
  await cleared()
  await render(beforeLoss)
  assert.equal(await page.locator('#win').isVisible(), false)
  assert.equal(await page.evaluate(() => window.alerts.length), 4)
  console.log('BINGO · correção, remoção, arquivos, privacidade e reconexão OK')
 } finally {
  await page.close()
 }
}
