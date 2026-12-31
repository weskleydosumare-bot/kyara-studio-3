const assert=require('node:assert/strict')

module.exports=async function testDesk(context,base,initial){
 const page=await context.newPage(),errors=[],pending=[]
 page.setDefaultTimeout(8000)
 page.on('pageerror',error=>errors.push(error.message))
 const only=selector=>page.locator(selector)
 const power=only('#power'), actions=only('#modes button:enabled')
 const click=selector=>page.click(selector)
 const scene=only('#scene-label')
 const assertWidth=async width=>{
  await page.setViewportSize({width,height:800})
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'rolagem lateral a '+width+' px')
 }
 try{
  await page.goto(base+'/#mesa')
  await page.waitForSelector('#power:enabled')
  for(const width of [1366,1024,901,768,390,320]){
   await assertWidth(width)
   assert.ok(await scene.isVisible())
  }
  // Deixe a resposta em aberto enquanto o operador clica de novo.
  await page.route('**/api/action',route=>{pending.push(route)})
  const first=page.waitForRequest('**/api/action')
  await power.dblclick()
  assert.deepEqual((await first).postDataJSON(),{Op:'power',Running:false})
  assert.ok(await power.isDisabled())
  assert.equal(pending.length,1)
  await pending.shift().continue()
  await page.getByRole('button',{name:'Retomar leitor'}).waitFor()
  await page.unroute('**/api/action')
  await power.click()
  await page.getByRole('button',{name:'Pausar leitor'}).waitFor()
  assert.equal((await(await fetch(base+'/api/state')).json()).Settings.Running,true)
  await click('#desk-audio')
  await page.waitForSelector('#music-file:enabled')
  assert.ok(await page.evaluate(()=>document.activeElement.id==='music-card'))
  assert.ok(await page.isDisabled('#Startup'))
  assert.ok(await page.isVisible('#startup-note'))
  for(const width of [320,390,768,1024,1366])await assertWidth(width)

  const Day=initial.Day
  const early={Day,Name:'EXTRA',Time:'07:00',Source:'Manual'}
  const live={...early,Name:'PT',Time:'14:20'}
  const next={...early,Name:'PTV',Time:'16:20'}
  const data={...initial,Schedule:[early,live,next],Partners:{},Scene:'resultados',Stage:'Apuração',Focus:live,Pair:null,Next:next,
   Now:Date.parse(Day+'T14:25:00-03:00'),Music:{ID:'EXEMPLO',Enabled:true,Volume:32,Name:'Teste'},
   Results:[...Array.from({length:7},(_,i)=>({...early,Prize:i+1,Number:'0021',Group:6,At:initial.Now})),
    {...live,Prize:1,Number:'0021',Group:6,At:initial.Now}]}
  let down=false
  await page.route('**/api/state',route=>down?route.abort():route.fulfill({json:data}))
  await page.goto(base+'/#mesa')
  await page.locator('#schedule .slot.now').filter({hasText:'1/7'}).waitFor()
  assert.equal(await page.innerText('#desk-total'),'1 de 3 concluídas')
  assert.equal(await page.textContent('#desk-volume'),'32%')
  await click('[data-desk-filter=partial]')
  assert.equal(await only('#schedule .slot').count(),1)
  assert.equal(await page.innerText('#schedule small'),'1/7')
  await click('[data-desk-filter=future]')
  assert.equal(await only('#schedule .slot').count(),1)
  assert.equal(await page.innerText('#schedule b'),'PTV')
  await click('[data-desk-filter=all]')
  await click('[data-try=resultados]')
  await page.frameLocator('#demo iframe').locator('.pair-row').first().waitFor()
  await page.keyboard.press('Escape')
  await page.waitForSelector('#demo iframe',{state:'detached'})

  down=true
  await scene.filter({hasText:'Sem conexão'}).waitFor()
  assert.ok(await power.isDisabled())
  assert.equal(await actions.count(),0)
  assert.equal(await only('#modes .active').count(),0)
  assert.equal(await only('#schedule .now').count(),0)
  assert.equal(await page.textContent('#desk-volume'),'Indisponível')
  data.Visual={...data.Visual,Paused:true}
  down=false
  await scene.filter({hasText:'Exibição pausada'}).waitFor()
  assert.equal(await actions.count(),3)
  assert.ok(await power.isEnabled())
  assert.deepEqual(errors,[])
  console.log('Mesa · filtros de apuração, atalho de áudio, pausa sem duplicação e recuperação da conexão OK')
 }finally{await page.close()}
}
