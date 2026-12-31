const assert = require('node:assert/strict')

async function checkMobile(context, base) {
 const page = await context.newPage()
 page.setDefaultTimeout(6500)
 const api = base + '/api/mobile'
 const address = '192.168.1.20'
 const devices = [{Name: 'Celular de ensaio', ID: 'ensaio'}]
 const initial = {enabled: false, addresses: [address], devices, code: ''}
 const actions = []
 let connection = initial
 let release
 const delayed = new Promise(resolve => { release = resolve })
 try {
  // Retenha o estado anterior até a ativação terminar.
  let first = true
  await page.route(api, async route => {
   const request = route.request()
   if (request.method() === 'GET') {
    const snapshot = connection
    if (!first) await delayed
    first = false
    return route.fulfill({json: snapshot})
   }
   const action = request.postDataJSON()
   actions.push(action)
   switch (action.Op) {
    case 'enable': connection = {...connection, enabled: true}; break
    case 'pair': connection = {...connection, code: 'codigo-de-ensaio'}; break
    case 'revoke': connection = {...connection, devices: []}; break
    case 'disable': connection = {...connection, enabled: false, configured: false, code: ''}; break
   }
   return route.fulfill({json: connection})
  })
  await page.goto(base + '/#mobile')
  const status = page.locator('#mobile-status')
  await status.getByText('Conexão desativada').waitFor()
  await page.waitForRequest(request => request.url() === api && request.method() === 'GET')
  await page.locator('#mobile-enable').click()
  await status.getByText('Conexão ativa').waitFor({timeout: 2500})
  const oldResponse = page.waitForResponse(response =>
   response.url() === api && response.request().method() === 'GET')
  release()
  await (await oldResponse).finished()
  await page.locator('#mobile-pair').click({timeout: 1500})
  await page.locator('#mobile-code-box').waitFor()
  assert.equal(await page.locator('#mobile-code').inputValue(), 'codigo-de-ensaio')
  await page.locator('#mobile-devices [data-revoke]').click()
  await page.getByText('Nenhum aparelho conectado.').waitFor()
  await page.locator('#mobile-enable').click()
  await status.getByText('Conexão desativada').waitFor()
  assert.ok(await page.locator('#mobile-pair').isDisabled())
  assert.deepEqual(actions, [
   {Op: 'enable'}, {Op: 'pair', Address: address}, {Op: 'revoke', ID: 'ensaio'}, {Op: 'disable'}
  ])
  connection = {...initial, configured: true, devices: [], problem: 'Não foi possível ler os pareamentos no PC'}
  await status.getByText(/Não foi possível ler os pareamentos/).waitFor()
  assert.equal(await page.locator('#mobile-enable').innerText(), 'Desativar conexão')
  assert.ok(await page.locator('#mobile-pair').isDisabled())
  const disabling = page.waitForRequest(request => request.url() === api && request.method() === 'POST')
  await page.locator('#mobile-enable').click()
  assert.equal((await disabling).postDataJSON().Op, 'disable')
  await page.getByRole('button', {name:'Ativar conexão', exact:true}).waitFor()
  console.log('Android · comandos preservados durante consulta lenta e resposta antiga descartada')
 } finally {
  release()
  await page.close()
 }
}

module.exports = checkMobile
