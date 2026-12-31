// Usa somente o perfil descartável da central iniciada por ui.cjs.
const assert=require('node:assert/strict')

module.exports=async function testAgenda(context,base,initial){
 const page=await context.newPage()
 const other=await context.newPage()
 const errors=[]
 for(const tab of [page,other]){
  tab.setDefaultTimeout(7000)
  tab.on('pageerror',e=>errors.push(e.message))
 }
 const tomorrow=new Date(Date.parse(initial.Day)+86400000).toISOString().slice(0,10)
 const extra='[data-edit-slot="'+tomorrow+'/ENSAIO"]'
 const action=async(tab,button)=>{
  const response=tab.waitForResponse(r=>r.url()===base+'/api/action')
  await tab.click(button)
  const result=await response
  assert.equal(result.status(),200)
  return result.request().postDataJSON()
 }
 const note=text=>page.locator('#plan-state').filter({hasText:text}).waitFor()
 try{
  await page.goto(base+'/#agenda')
  await page.waitForSelector('.agenda-row')
  for(const width of [1366,1162,1024,901,768,390,320]){
   await page.setViewportSize({width,height:740})
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Agenda excedeu '+width+' px')
  }
  await page.fill('#agenda-search','look 07')
  await page.selectOption('#agenda-source','estimate')
  assert.equal(await page.locator('.agenda-row').count(),1)
  await page.click('[data-edit-slot$="/LOOK 07"]')
  assert.ok(await page.locator('#hour').evaluate(el=>el===document.activeElement&&el.getBoundingClientRect().bottom<=innerHeight))
  await page.fill('#name','look 7')
  await note('LOOK 07')
  await page.click('#agenda-back')
  assert.ok(await page.locator('#agenda-today').evaluate(el=>el===document.activeElement&&el.getBoundingClientRect().top>50))
  await page.click('#agenda-clear')
  await page.click('#agenda-tomorrow')
  assert.equal(await page.inputValue('#which'),initial.Day,'Filtrar a lista não pode mudar uma edição em curso')
  await page.click('#agenda-new')
  assert.equal(await page.inputValue('#which'),tomorrow)
  await page.fill('#name','ensaio')
  await page.fill('#hour','09:31')
  assert.deepEqual(await action(page,'#plan-save'),{Op:'slot',Slot:{Day:tomorrow,Name:'ENSAIO',Time:'09:31'},ExpectedSlot:{}})
  await page.selectOption('#agenda-source','manual')
  await page.fill('#agenda-search','09:31')
  await page.click(extra)
  assert.equal(await page.inputValue('#hour'),'09:31')
  await page.fill('#hour','09:32')

  await other.goto(base+'/#agenda')
  await other.waitForSelector('.agenda-row')
  await other.click('#agenda-tomorrow')
  await other.click(extra)
  await other.fill('#hour','09:33')
  const changed=await action(other,'#plan-save')
  assert.deepEqual(changed.ExpectedSlot,{Day:tomorrow,Name:'ENSAIO',Time:'09:31',Source:'Manual'})
  await page.waitForSelector('#plan-reload')
  await note('09:33')
  assert.equal(await page.inputValue('#hour'),'09:32')
  for(const id of ['#plan-remove','#plan-save'])assert.ok(await page.isDisabled(id))
  await page.click('#plan-reload')
  assert.equal(await page.inputValue('#hour'),'09:33')
  await page.click('#agenda-clear')
  await page.waitForSelector(extra)
  page.once('dialog',dialog=>dialog.accept())
  assert.deepEqual(await action(page,'#plan-remove'),{Op:'unslot',Focus:tomorrow+'/ENSAIO',ExpectedSlot:{...changed.Slot,Source:'Manual'}})
  await page.waitForSelector(extra,{state:'detached'})
  assert.ok(!(await (await fetch(base+'/api/state')).json()).Schedule.some(s=>s.Name==='ENSAIO'))
  console.log('Agenda responsiva, filtros, edição em duas janelas e remoção OK')

  // Mesmo que duas janelas atravessem a meia-noite, a data escolhida é absoluta.
  let current=initial, offline=false, polls=0
  for(const tab of [page,other]){
   await tab.route('**/api/state',route=>{
    if(tab===page&&route.request().frame()===page.mainFrame())polls++
    return offline?route.abort():route.fulfill({json:current})
   })
   await tab.reload()
   await tab.waitForSelector('.agenda-row')
  }
  await other.click('#agenda-tomorrow')
  for(const tab of [page,other]){
   await tab.click('[data-edit-slot$="/PPT"]')
   await tab.fill('#hour','09:29')
  }
  current={...initial,Day:tomorrow,Now:Date.parse(tomorrow+'T00:00:01-03:00'),Schedule:initial.Schedule.filter(s=>s.Day===tomorrow)}
  await note('O dia da edição passou')
  assert.equal(await page.inputValue('#which'),'')
  assert.ok(await page.isDisabled('#plan-save'))
  assert.equal(await page.inputValue('#hour'),'09:29')
  await other.waitForFunction(day=>document.querySelector('#agenda-today').value===day,tomorrow)
  assert.equal(await other.inputValue('#which'),tomorrow)
  assert.equal(await other.inputValue('#hour'),'09:29')
  assert.ok(await other.isEnabled('#plan-save'))
  await page.selectOption('#which',tomorrow)
  offline=true
  await note('Central desconectada')
  assert.ok(await page.isDisabled('#plan-save'))
  assert.equal(await page.locator('#status .st.fail').count(),5)
  offline=false
  await page.waitForSelector('#plan-save:enabled')
  assert.equal(await page.inputValue('#hour'),'09:29')

  let held, posts=0
  await page.route('**/api/action',route=>{posts++;held=route})
  const before=polls
  await page.click('#plan-save')
  await note('Aguardando confirmação')
  assert.ok(await page.isDisabled('#hour'))
  await page.locator('#toast').filter({hasText:'não confirmou a ação'}).waitFor({timeout:17000})
  assert.ok(polls>before+1,'A central deixou de ser consultada durante o envio')
  assert.equal(posts,1)
  assert.equal(held.request().postDataJSON().Slot.Day,tomorrow)
  await held.abort().catch(()=>{})
  assert.ok(await page.isEnabled('#plan-save'))
  assert.equal(await page.inputValue('#hour'),'09:29')
  assert.deepEqual(errors,[])
  console.log('Virada do dia, reconexão e limite de espera sem reenvio da agenda OK')
 }finally{
  await Promise.all([other.close(),page.close()])
 }
}
