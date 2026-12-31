const assert = require('node:assert/strict')
const {createHash} = require('node:crypto')

module.exports = async function checkUpdate(context, base) {
 const page = await context.newPage()
 page.setDefaultTimeout(6000)
 const writes = []
 try {
  await page.route('**/api/atualizacao', route => route.fulfill({json:{State:'em-dia', Page:base}}))
  await page.route('**/api/atualizacao/instalar', route => {
   writes.push(route.request().url())
   return route.abort()
  })
  await page.goto(base + '/#atualizacao')
  const file = page.locator('#atualizacao-exe')
  const hash = page.locator('#atualizacao-hash')
  const check = page.locator('#atualizacao-conferir')
  const install = page.locator('#atualizacao-encerrar')
  const result = page.locator('#atualizacao-comprovacao')
  const choose = text => file.setInputFiles({
   name:'Kyara-Studio-3.exe', mimeType:'application/octet-stream', buffer:Buffer.from(text)
  })
  // Atrase apenas a leitura dos arquivos de ensaio. O cálculo usa o navegador.
  await page.evaluate(() => {
   window.releaseRead = []
   const read = File.prototype.arrayBuffer
   File.prototype.arrayBuffer = async function () {
    const data = await read.call(this)
    await new Promise(resolve => window.releaseRead.push(resolve))
    return data
   }
  })
  const latest = 'MZsegunda amostra'
  await hash.fill(createHash('sha512').update(latest).digest('hex'))
  await choose('MZprimeira amostra')
  await check.click()
  await page.waitForFunction(() => window.releaseRead.length === 1)
  assert.ok(await check.isDisabled())
  await choose(latest)
  assert.ok(await check.isEnabled(), 'Trocar o arquivo deve liberar a nova conferência imediatamente')
  assert.ok(await install.isDisabled())
  await check.click()
  await page.waitForFunction(() => window.releaseRead.length === 2)
  await page.evaluate(() => window.releaseRead[0]())
  assert.ok(await check.isDisabled())
  assert.match(await result.innerText(), /Conferindo/)
  await page.evaluate(() => window.releaseRead[1]())
  await result.getByText(/SHA-512 conferido/).waitFor()
  assert.ok(await install.isEnabled())
  assert.ok(await check.isEnabled())
  await hash.fill('1'.repeat(64))
  assert.ok(await install.isDisabled())
  assert.equal(await result.innerText(), '')
  assert.deepEqual(writes, [])
  console.log('Atualização · troca de executável durante a conferência e descarte da leitura anterior OK')
 } finally {
  await page.close()
 }
}
