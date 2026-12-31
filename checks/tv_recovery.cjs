const assert = require('node:assert/strict')

module.exports = async function checkTVRecovery(context, base, clip) {
 const page = await context.newPage()
 const errors = []
 page.on('pageerror', error => errors.push(error.message))
 try {
  const state = await (await fetch(base + '/api/state')).json()
  const round = {Day:state.Day, Name:'PT', Time:'14:20', Source:'Ensaio'}
  const result = {...round, Number:'1764', Group:16, Prize:1, At:state.Now, Origin:'Ensaio'}
  const guess = {Kind:'Grupo', Value:'16'}
  const visual = {OriginalMedia:true, Bundle:'ensaio', Present:['resultados.mp4','bingo.wav']}
  const data = {...state, Scene:'resultados', Focus:round, Pair:null, Results:[result], Guesses:[guess],
   Visual:visual, Settings:{...state.Settings, Alert:true}}
  const alerts = []
  let videoRequests = 0, bingo = false
  await page.route(base + '/api/state', route => route.fulfill({
   json:{...data, Hits:bingo ? [{Result:result, Guess:guess, Bingo:true}] : []}
  }))
  await page.route(base + '/media/original/resultados.mp4?v=ensaio', route => {
   if (++videoRequests === 1) return route.fulfill({status:404})
   return route.fulfill({contentType:'video/webm', body:clip})
  })
  await page.route(base + '/media/original/bingo.wav?v=ensaio', route => {
   alerts.push('importado')
   return route.fulfill({status:404})
  })
  await page.route(base + '/bingo.wav', route => {
   alerts.push('embutido')
   return route.continue()
  })
  await page.goto(base + '/resultados')
  await page.waitForFunction(() => !!document.querySelector('#kiara-resultados').error)
  await page.locator('.winner strong').getByText('1764').waitFor()
  bingo = true
  await page.locator('#win:not([hidden]) h3').getByText(/1764/).waitFor()
  await page.waitForFunction(() => {
   const video = document.querySelector('#kiara-resultados')
   return !video.error && !video.paused && video.currentTime > 0
  }, null, {timeout:10000})
  assert.ok(videoRequests >= 2)
  assert.deepEqual(alerts, ['importado', 'embutido'])
  assert.deepEqual(errors, [])
  console.log('Resultados · vídeo retomado após HTTP 404 e alerta embutido usado uma vez')
 } finally {
  await page.close()
 }
}
