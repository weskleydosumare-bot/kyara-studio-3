const assert = require('node:assert/strict')

// Usa o perfil descartável do ensaio de interface, após a remoção da primeira faixa.
module.exports = async function checkWaitingMusic(browser, base, silentWav) {
 const initial = await (await fetch(base + '/api/state')).json()
 assert.equal(initial.Music.ID, '')
 const settings = await browser.newPage()
 const obs = await browser.newPage()
 const post = async (path, type, body) => {
  const response = await fetch(base + path, {
   method: 'POST', headers: {Origin: base, 'Content-Type': type}, body
  })
  assert.equal(response.status, 200)
  return (await response.json()).Music
 }
 const upload = (name, id) => post('/api/musica?nome=' + name + '&faixa=' + id, 'application/octet-stream', silentWav)
 const changeVolume = (id, volume) => post('/api/action', 'application/json', JSON.stringify({
  Op: 'music', Music: {ID: id, Enabled: true, Volume: volume}
 }))
 try {
  const first = await upload('primeira.wav', '')
  let track = await changeVolume(first.ID, 32)
  let attempts = 0
  await obs.addInitScript(() => { window.obsstudio = {} })
  await obs.route('**/api/state', route => route.fulfill({json: {...initial, Scene:'espera', Music:track}}))
  await obs.route('**/media/musica?*', route => {
   attempts++
   return attempts === 1 ? route.abort('connectionfailed') : route.continue()
  })
  await obs.goto(base + '/tv')
  await obs.waitForFunction(() => document.querySelector('#wait-music').error !== null)

  await settings.goto(base + '/#ajustes')
  await settings.click('#music-listen')
  await settings.waitForFunction(() => document.querySelector('#music-preview').currentTime > .1)
  await settings.fill('#music-volume', '55')
  await settings.fill('#music-volume', '32')
  track = await changeVolume(first.ID, 7)
  await settings.waitForFunction(() => document.querySelector('#music-volume').value === '7')
  assert.equal(await settings.locator('#music-preview').evaluate(audio => audio.volume), .07)

  await obs.waitForFunction(() => document.querySelector('#wait-music').currentTime > .1, null, {timeout:12000})
  assert.ok(attempts >= 2)
  const player = obs.locator('#wait-music')
  assert.equal(await player.evaluate(audio => audio.volume), .07)
  await player.evaluate(audio => { audio.currentTime = audio.duration - .1 })
  await obs.waitForFunction(() => {
   const audio = document.querySelector('#wait-music')
   return !audio.paused && audio.currentTime > .1 && audio.currentTime < .7
  })

  // Outra aba conclui a troca da faixa antes de a remoção pendente chegar à central.
  await settings.route('**/api/action', async route => {
   track = await upload('segunda.wav', first.ID)
   await route.continue()
  }, {times:1})
  const removed = settings.waitForResponse(base + '/api/action')
  await settings.click('#music-remove')
  assert.equal((await removed).status(), 409)
  await settings.getByText('segunda.wav', {exact:true}).waitFor()
  assert.equal(await settings.locator('#music-preview').isHidden(), true)
  await obs.waitForFunction(id => {
   const audio = document.querySelector('#wait-music')
   return audio.paused && audio.src.endsWith(id)
  }, track.ID)
  track = await changeVolume(track.ID, initial.Music.Volume)
  await obs.waitForFunction(() => document.querySelector('#wait-music').currentTime > .1)
  // A segunda remoção deve usar os ajustes mais recentes observados pela Mesa.
  await settings.waitForFunction(volume => {
   const enabled = document.querySelector('#music-enabled')
   return enabled.checked && Number(document.querySelector('#music-volume').value) === volume
  }, track.Volume)
  const cleared = settings.waitForResponse(base + '/api/action')
  await settings.click('#music-remove')
  assert.equal((await cleared).status(), 200)
  await settings.getByText('Nenhuma faixa adicionada', {exact:true}).waitFor()
  track = (await (await fetch(base + '/api/state')).json()).Music
  await obs.waitForFunction(() => !document.querySelector('#wait-music').hasAttribute('src'))
  console.log('Música de espera · reconexão, repetição, volume e troca em duas abas OK')
 } finally {
  await settings.close()
  await obs.close()
 }
}
