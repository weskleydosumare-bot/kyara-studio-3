const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const fixture = name => path.join(__dirname, 'fixtures', 'video', name)

// Simula as leituras por intervalo que a central oferece com http.ServeFile.
function serveClip(route, clip) {
 const range = route.request().headers().range?.match(/^bytes=(\d+)-(\d*)$/)
 const start = range ? Number(range[1]) : 0
 const end = Math.min(clip.length - 1, range?.[2] ? Number(range[2]) : clip.length - 1)
 if (start > end) return route.fulfill({status:416, headers:{'Content-Range':'bytes */' + clip.length}})
 const headers = {'Accept-Ranges':'bytes'}
 if (range) headers['Content-Range'] = 'bytes ' + start + '-' + end + '/' + clip.length
 return route.fulfill({status:range ? 206 : 200, headers, contentType:'video/webm', body:clip.subarray(start, end + 1)})
}

async function checkVideoMap(context, base) {
 // Clipes sintéticos. O primeiro tem 12 s e um trecho preto entre 4 e 8 s.
 // O segundo tem quadros em 0, 4, 10 e 16 s, com a duração íntegra.
 const full = fs.readFileSync(fixture('trechos.webm'))
 const sparse = fs.readFileSync(fixture('quadros-espacados.webm'))
 const broken = full.subarray(0, Math.floor(full.length / 3))
 const page = await context.newPage()
 const errors = []
 page.setDefaultTimeout(14000)
 page.on('pageerror', error => errors.push(error.message))
 page.on('request', r => { if (r.method() === 'POST') errors.push(r.url()) })
 try {
  await page.setViewportSize({width:320,height:600})
  await page.goto(base + '/#midias')
  const file = page.locator('#media-file')
  await file.setInputFiles(fixture('so-audio.webm'))
  await page.locator('#media-notice').getByText(/sem imagem/).waitFor()
  assert.ok(await page.locator('#media-actions').isHidden())
  assert.ok(await page.locator('#video-map').isHidden())
  await file.setInputFiles(fixture('trechos.webm'))
  const scan = page.locator('#map-scan')
  const save = page.locator('#map-report')
  const frames = page.locator('#map-frames button')
  const video = page.locator('#media-stage video')
  const report = async button => {
   const next = page.waitForEvent('download')
   await button.click()
   return JSON.parse(fs.readFileSync(await (await next).path(), 'utf8'))
  }
  await scan.waitFor()
  await scan.evaluate(el => { el.click(); el.click() })
  await page.locator('#map-status').getByText(/cancelada/).waitFor()
  assert.equal(await frames.count(), 0)
  await scan.click()
  await save.waitFor()
  assert.equal(await frames.count(), 6)
  assert.equal(await page.locator('#map-frames .warning').count(), 2)
  assert.equal(await video.evaluate(v => v.currentTime), 0)
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  const regular = await report(save)
  assert.equal(regular.resultado, 'Conferido')
  assert.deepEqual(regular.amostras.map(f => f.escuro), [false,false,true,true,false,false])
  await frames.nth(2).click()
  await page.waitForFunction(() => {
   const v = document.querySelector('#media-stage video')
   return v.paused && !v.seeking && Math.abs(v.currentTime - 4.8) < .05
  })
  await frames.nth(2).and(page.locator('[aria-current="time"]')).waitFor()
  assert.ok(await page.locator('#media-ocr').isEnabled())
  await file.setInputFiles(fixture('quadros-espacados.webm'))
  await scan.click()
  await save.waitFor()
  const spaced = await report(save)
  assert.equal(spaced.resultado, 'Conferido')
  assert.ok(spaced.amostras.some(f => f.segundos - f.quadroEmSegundos > 1))
  assert.ok(spaced.amostras.every(f => !f.semQuadro))
  await frames.last().click()
  await page.waitForFunction(target => {
   const node = document.querySelector('#media-stage video')
   return node.paused && !node.seeking && Math.abs(node.currentTime - target) < .05
  }, spaced.amostras.at(-1).segundos)
  const png = page.waitForEvent('download')
  await page.locator('#media-save:enabled').click()
  const frame = fs.readFileSync(await (await png).path())
  assert.equal(frame.toString('ascii', 12, 16), 'IHDR')
  assert.deepEqual([frame.readUInt32BE(16), frame.readUInt32BE(20)], [96,54])
  await file.setInputFiles({name:'cortado.webm', mimeType:'video/webm', buffer:broken})
  assert.ok(await save.isHidden())
  assert.equal(await frames.count(), 0)
  await scan.click()
  await save.waitFor()
  const truncated = await report(save)
  assert.equal(truncated.resultado, 'Fim sem quadro')
  assert.ok(truncated.amostras.at(-1).semQuadro)
  await frames.last().click()
  await page.locator('#media-notice').getByText(/sem quadro confirmado/).waitFor()
  assert.ok(await page.locator('#media-save').isDisabled())
  assert.ok(await page.locator('#media-ocr').isDisabled())
  await frames.first().click()
  await page.locator('#media-save:enabled').waitFor()
  await page.locator('#media-gallery button').first().click()
  assert.ok(await page.locator('#video-map').isHidden())

  const initial = await (await fetch(base + '/api/state')).json()
  await page.route(base + '/api/state', route => route.fulfill({json:{...initial, VideoReady:true}}))
  let clip = broken
  await page.route(base + '/media/kiara.webm', route => serveClip(route, clip))
  await page.goto(base + '/#homologacao')
  const run = async expected => {
   await page.locator('#run-checks').click()
   await page.locator('#save-checks:enabled').waitFor()
   const row = page.locator('#check-results .guardian-row').filter({hasText:'Vídeo da espera'})
   assert.equal(await row.getAttribute('data-status'), expected)
   return row.innerText()
  }
  assert.match(await run('failed'), /Quadros verificados só até/)
  clip = sparse
  assert.match(await run('passed'), /3 pontos conferidos, com quadro no fim/)
  clip = full
  assert.match(await run('passed'), /3 pontos conferidos, com quadro no fim/)
  await page.evaluate(() => { window.VideoFrame = undefined })
  clip = broken
  assert.match(await run('inconclusive'), /O navegador não confirmou/)
  const verification = await report(page.locator('#save-checks'))
  assert.equal(verification.testes.find(t => t.teste === 'Vídeo da espera').resultado, 'Inconclusivo')
  assert.deepEqual(errors, [])
  console.log('Mapa de vídeo · quadros espaçados, truncamento, ausência de confirmação, áudio sem imagem e JSON OK')
 } finally {
  await page.close()
 }
}

module.exports = checkVideoMap
