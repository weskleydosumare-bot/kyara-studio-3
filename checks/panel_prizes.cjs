// Somente respostas simuladas de /api/state. Nenhum prêmio é publicado.
const assert=require('node:assert/strict')

module.exports=async function testPrizes(context,base,initial){
 const page=await context.newPage()
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 page.setDefaultTimeout(7000)
 const Day=initial.Day
 const rio={Day,Name:'PTN',Time:'18:20',Source:'Canal'}
 const look={...rio,Name:'LOOK 18'}
 const federal={...rio,Name:'FEDERAL',Time:'20:00'}
 const prizes=slot=>Array.from({length:7},(_,i)=>({
  ...slot,Prize:i+1,Number:i===6?'001':'0001',Group:1,Origin:'OCR',At:initial.Now
 }))
 const rows=prizes(look)
 const snapshot={...initial,Scene:'resultados',Stage:'Apuração',Focus:rio,Pair:look,Next:null,
  Schedule:[rio,look,federal],
  Partners:{[Day+'/PTN']:Day+'/LOOK 18',[Day+'/LOOK 18']:Day+'/PTN'},
  Results:[...prizes(rio),...rows.slice(0,6),rows[0]]}
 const agendaRow=name=>page.locator('.agenda-row').filter({has:page.getByText(name,{exact:true})})
 const review=async name=>{
  await page.goto(base+'/tv?rodada='+encodeURIComponent(name))
  await page.waitForSelector('.pair-row')
  assert.equal(await page.locator('.pair-row').count(),14)
  assert.equal(await page.innerText('#board .title b'),'Em apuração')
  assert.equal(await page.locator('.pair-row').filter({hasText:'Aguardando'}).count(),1)
 }
 try{
  await page.route('**/api/state',route=>route.fulfill({json:snapshot}))
  await page.goto(base+'/#mesa')
  assert.equal(await page.innerText('#schedule a.slot small'),'13/14')
  assert.equal(await page.locator('#desk-progress').evaluate(el=>el.value),0)
  await page.goto(base+'/#agenda')
  assert.equal(await agendaRow('LOOK 18').locator('a').innerText(),'6/7')
  await review('LOOK 18')
  snapshot.Results.push(rows[6])
  await page.locator('#board .title').getByText('Resultado completo').waitFor()
  await page.goto(base+'/#mesa')
  assert.equal(await page.innerText('#schedule a.slot small.full'),'14/14')
  assert.equal(await page.locator('#desk-progress').evaluate(el=>el.value),1)

  // A live exibe Federal e LOOK 18 mesmo se a grade ligar a LOOK à PTN.
  snapshot.Focus=federal
  snapshot.Results=[...prizes(federal),...rows.slice(0,6),{...rows[0],Prize:8}]
  await page.reload()
  await page.waitForSelector('#schedule .slot')
  assert.equal(await page.locator('#schedule .slot').count(),2)
  assert.equal(await page.innerText('#schedule a.slot b'),'FEDERAL + LOOK')
  assert.equal(await page.innerText('#schedule a.slot small'),'13/14')
  await page.goto(base+'/#agenda')
  assert.match(await agendaRow('LOOK 18').innerText(),/Dupla com FEDERAL/)
  assert.doesNotMatch(await agendaRow('PTN').innerText(),/Dupla com/)
  assert.equal(await agendaRow('FEDERAL').locator('a').innerText(),'7/7')
  await review('FEDERAL')
  await review('LOOK 18')
  assert.match(await page.innerText('#board h1'),/Federal/)

  // O vídeo pode antecipar a divulgação. A hora prevista não apaga a apuração.
  snapshot.Pair=null
  snapshot.Now=Date.parse(Day+'T19:58:00-03:00')
  snapshot.Results=prizes(federal)
  await page.goto(base+'/tv?rodada=FEDERAL')
  assert.equal(await page.innerText('#board .title b'),'Resultado completo')
  snapshot.Results.pop()
  await page.locator('#board .title').getByText('Em apuração').waitFor()
  snapshot.Results=[]
  await page.locator('#board .title').getByText('Começa em 00:02:00').waitFor()
  assert.deepEqual(errors,[])
  console.log('Mesa, Agenda e placar conferem posições únicas e a dupla da live fora da grade.')
 }finally{
  await page.close()
 }
}
