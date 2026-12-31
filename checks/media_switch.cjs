const assert = require('node:assert/strict')

module.exports = async function checkMediaSwitch(context, base, waitingClip) {
 const page = await context.newPage()
 page.setDefaultTimeout(6500)
 try {
  const initial = await (await fetch(base + '/api/state')).json()
  const waiting = 'espera.mp4'
  let visual = {Bundle:'antigo', Present:[waiting], OriginalMedia:false, Paused:true}
  const state = () => ({...initial, Visual:visual})
  await page.route(base + '/api/state', route => route.fulfill({json:state()}))
  await page.route(base + '/api/visual/importar', route => {
   visual = {Bundle:'novo', Present:[waiting], OriginalMedia:true, Paused:true}
   return route.fulfill({json:state()})
  })
  await page.goto(base + '/#mobile')
  const select = page.locator('#original-clip')
  const preview = page.locator('#original-preview')
  // A prévia é independente da opção de exibir as mídias na saída.
  await select.selectOption(waiting)
  await preview.waitFor()
  const oldSource = await preview.getAttribute('src')
  await page.locator('#original-apk').setInputFiles({
   name:'novo.apk', mimeType:'application/octet-stream', buffer:Buffer.from('ensaio')
  })
  await page.locator('#original-upload button').click()
  await page.locator('#original-status').getByText(/Mídias importadas/).waitFor()
  assert.equal(await select.inputValue(), waiting)
  assert.notEqual(await preview.getAttribute('src'), oldSource)
  assert.equal(await preview.getAttribute('src'), '/media/original/espera.mp4?v=novo')

  // A reimportação do mesmo pacote repara o arquivo sem mudar a URL.
  const media = base + '/media/original/espera.mp4?v=novo'
  await page.route(media, route => route.fulfill({status:404}), {times:1})
  await preview.evaluate(video => video.play().catch(() => {}))
  assert.ok(await preview.evaluate(video => !!video.error))
  await page.route(media, route => route.fulfill({contentType:'video/webm', body:waitingClip}))
  const imported = page.waitForResponse(base + '/api/visual/importar')
  await page.locator('#original-upload button').click()
  await imported
  await page.waitForFunction(() => !document.querySelector('#original-preview').error)
  await preview.evaluate(video => video.play())
  await page.waitForFunction(() => document.querySelector('#original-preview').currentTime > 0)

  // A central também pode receber outro APK em uma segunda aba.
  visual = {...visual, Bundle:'outro', Present:['resultados.mp4']}
  await select.locator('option[value="resultados.mp4"]').waitFor({state:'attached'})
  assert.equal(await select.inputValue(), '')
  assert.ok(await preview.isHidden())
  assert.equal(await preview.getAttribute('src'), null)
  assert.ok(await preview.evaluate(video => video.paused))
  console.log('Prévia do APK atualizada ao substituir, reparar ou remover o vídeo OK')
 } finally {
  await page.close()
 }
}
