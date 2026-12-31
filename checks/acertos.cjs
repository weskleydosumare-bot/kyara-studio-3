const assert = require('node:assert/strict')
const fs = require('node:fs')

module.exports = async function checkHits(context, base, initial) {
 const page = await context.newPage()
 const errors = []
 page.on('pageerror', error => errors.push(error.message))
 page.setDefaultTimeout(6000)
 try {
  const day = initial.Day
  const at = Date.parse(day + 'T09:21:10.321-03:00')
  const first = {Day:day, Name:'PPT', Time:'09:20', Number:'1764', Prize:1, Group:16, Origin:'Operador', At:at+2000, FirstAt:at}
  const second = {...first, Number:'0007', Prize:2, Group:2, At:at+1, FirstAt:0}
  const archive = {...first, Name:'LOOK 09', Number:'0044', Group:11, Origin:'LOOK · Loterias · arquivo'}
  const guess = (ID, Kind, Value, PlacedAt = at-1) => ({Day:day, ID, Kind, Value, PlacedAt, Slot:''})
  const duo = guess(1, 'Dupla de dezenas', '07-64')
  const early = guess(2, 'Milhar', '0044')
  const late = guess(3, 'Dezena', '64', at)
  const data = {...initial, Results:[archive, second, first], Guesses:[duo,early,late],
   Hits:[{Guess:duo, Result:first, Prizes:[1,2], Bingo:true}, {Guess:early, Result:archive, Bingo:false}],
   LateHits:[{Guess:late, Result:first, Bingo:false}]}
  let snapshot = data
  await page.route('**/api/state', route => snapshot ? route.fulfill({json:snapshot}) : route.fulfill({status:503}))
  await page.goto(base + '/#acertos')
  const records = page.locator('#hits details')
  const search = page.locator('#hit-search')
  const save = page.locator('#hit-download')
  const totals = () => page.locator('[data-hits] strong').allTextContents()
  const download = async () => {
   const saving = page.waitForEvent('download')
   await save.click()
   const file = await saving
   assert.equal(file.suggestedFilename(), 'KYARA-ACERTOS-' + day + '.json')
   const report = JSON.parse(fs.readFileSync(await file.path(), 'utf8'))
   assert.deepEqual(Object.keys(report).sort(), ['acertos','data','fuso'])
   assert.doesNotMatch(JSON.stringify(report), /"(ID|Video|Settings|Guesses|Picks|Channels|Revision)":/)
   return report.acertos
  }
  await page.getByText('3 registros', {exact:true}).waitFor()
  assert.deepEqual(await totals(), ['3','1','1','1'])
  await search.fill('aguia')
  assert.equal(await records.count(), 1)
  await records.locator('summary').click()
  assert.equal(await records.locator('li').count(), 2)
  assert.match(await records.innerText(), /0007/)
  const [combo] = await download()
  assert.equal(combo.cadastro, '09:21:10,320')
  assert.equal(combo.limite, '09:21:10,321')
  assert.deepEqual(combo.premios.map(p => p.numero), ['1764','0007'])
  await page.locator('#hit-clear').click()
  await page.locator('[data-hits=late]').click()
  const [after] = await download()
  assert.equal(after.situacao, 'Tardio')
  assert.equal(after.cadastro, after.limite)
  await page.locator('#hit-clear').click()
  await page.locator('#hit-round').selectOption({label:'LOOK 09'})
  await records.locator('summary').click()
  assert.match(await records.innerText(), /recuperado de arquivo/)
  await search.fill('0044')
  assert.equal((await download())[0].situacao, 'Acerto')

  // Sem acertos após correção, o filtro não deve passar para todas as rodadas.
  snapshot = {...data, Hits:data.Hits.slice(0,1), Results:[first,second]}
  await page.locator('#hit-download:disabled').waitFor()
  assert.equal(await page.locator('#hit-round').inputValue(), 'LOOK 09')
  await page.locator('#hit-clear').click()
  await page.setViewportSize({width:320,height:640})
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  snapshot = null
  await page.locator('#hits').getByText(/reconexão/).waitFor()
  assert.equal(await records.count(), 0)
  assert.ok(await save.isDisabled())

  const many = Array.from({length:23}, (_,i) => ({...second, Name:'Rodada ' + i}))
  snapshot = {...data, Results:many, Hits:many.map(Result => ({Guess:guess(4, 'Dezena','07'), Result, Bingo:false})), LateHits:[]}
  await page.locator('#hit-next:enabled').waitFor()
  assert.equal(await records.count(), 20)
  await page.locator('#hit-next').click()
  assert.equal(await records.count(), 3)
  assert.equal((await download()).length, 23)
  await search.fill('0007')
  const tomorrow = new Date(at + 86400000).toISOString().slice(0,10)
  snapshot = {...initial, Day:tomorrow, Now:initial.Now+86400000}
  await page.locator('#hits').getByText(/Nenhum acerto registrado hoje/).waitFor()
  assert.equal(await search.inputValue(), '')
  assert.equal(await records.count(), 0)
  assert.deepEqual(errors, [])
  console.log('Acertos · prazos, combinações, arquivos, filtros, exportação, reconexão e virada de dia OK')
 } finally {
  await page.close()
 }
}
