// Central simulada. O ensaio nunca publica números na instância do operador.
const assert=require('node:assert/strict')

async function testManualResults(context,base,initial){
 const page=await context.newPage(), errors=[], posts=[]
 page.on('pageerror',e=>errors.push(e.message))
 page.setDefaultTimeout(7000)
 const pt={Day:initial.Day,Name:'PT',Time:'14:20',Source:'Canal'}
 const extra={...pt,Name:'EXTRA',Time:'14:25',Source:'Manual'}
 const first={...pt,Prize:1,Number:'0012',Group:3,Origin:'OCR',At:initial.Now}
 const data={...initial,Schedule:[pt,extra],Results:[],Pending:[{Result:{...first,Prize:2},Note:'Revisar leitura'}]}
 let offline=false, held
 await page.route('**/api/state',route=>offline?route.abort():route.fulfill({json:data}))
 await page.route('**/api/action',route=>{
  posts.push(route.request().postDataJSON())
  held=route
 })
 const note=pattern=>page.locator('#published-value').getByText(pattern).waitFor()
 try{
  await page.goto(base+'/#resultados')
  await page.selectOption('#round',pt.Day+'/EXTRA')
  await page.fill('#value','0044')
  data.Schedule=[extra,pt]
  await page.waitForFunction(()=>document.querySelector('#round option:not(:disabled)')?.value.endsWith('/EXTRA'))
  assert.equal(await page.inputValue('#round'),pt.Day+'/EXTRA')
  assert.equal(await page.inputValue('#value'),'0044')

  // A remoção não pode transferir 0044 para a primeira rodada da lista.
  data.Schedule=[pt]
  await note(/Rodada indisponível/)
  assert.equal(await page.inputValue('#round'),'')
  assert.equal(await page.inputValue('#value'),'0044')
  assert.ok(await page.isDisabled('#publish button'))
  data.Schedule.push(extra)
  await page.waitForSelector('#round option[value$="/EXTRA"]',{state:'attached'})
  assert.equal(await page.inputValue('#round'),'')
  await page.selectOption('#round',pt.Day+'/EXTRA')
  assert.equal(await page.inputValue('#value'),'0044')
  await page.selectOption('#round',pt.Day+'/PT')
  assert.equal(await page.inputValue('#value'),'')
  data.Results=[first]
  await note(/0012/)
  await page.fill('#value','0033')
  await page.check('#replace')
  first.Origin='Operador'
  await note(/Operador/)
  assert.equal(await page.isChecked('#replace'),false)
  await page.check('#replace')

  offline=true
  await note(/desconectada/)
  for(const selector of ['#replace','#publish button','[data-approve]','[data-drop]'])assert.ok(await page.isDisabled(selector))
  assert.equal(await page.isChecked('#replace'),false)
  offline=false
  await note(/0012/)
  assert.equal(await page.inputValue('#value'),'0033')
  assert.ok(await page.isDisabled('#publish button'))
  assert.deepEqual(posts,[])

  // Um POST atrasado não pode apagar outra digitação do mesmo valor, nem reverter uma consulta mais nova.
  const old=structuredClone(data)
  await page.check('#replace')
  const request=page.waitForRequest('**/api/action')
  await page.click('#publish button')
  await request
  assert.ok(await page.isDisabled('#replace'))
  assert.equal(await page.isChecked('#replace'),false)
  await page.fill('#value','0055')
  await page.fill('#value','0033')
  first.Number='0066'
  data.Now+=1000
  data.Pending[0].Note='Conferir novamente'
  await page.locator('#review').getByText('Conferir novamente').waitFor()
  assert.ok(await page.isDisabled('[data-approve]'))
  await held.fulfill({json:old})
  await page.waitForSelector('#replace:enabled')
  assert.match(await page.innerText('#published-value'),/0066/)
  assert.equal(await page.inputValue('#value'),'0033')
  assert.ok(await page.isDisabled('#publish button'))
  assert.equal(await page.isChecked('#replace'),false)
  assert.deepEqual(posts,[{Op:'result',Focus:pt.Day+'/PT',ExpectedNumber:'0012',ExpectedPending:'',Replace:true,
   Result:{Prize:1,Number:'0033'}}])
  assert.deepEqual(errors,[])
  console.log('Resultados · troca e remoção de rodada, reconexão e confirmação atrasada OK')
 }finally{await page.close()}
}

async function testResultWorkflow(context,base,initial){
 const page=await context.newPage(), errors=[], posts=[]
 page.on('pageerror',e=>errors.push(e.message))
 page.setDefaultTimeout(7000)
 const pt={Day:initial.Day,Name:'PT',Time:'14:20',Source:'Canal'}
 const draw=pt.Day+'/PT'
 const result=(prize,number,fields={})=>({...pt,Prize:prize,Number:number,Group:3,Origin:'Operador',At:initial.Now,...fields})
 const look=result(1,'6234',{Name:'LOOK 14',Origin:'Portal'})
 const data={...initial,Schedule:[pt,look],Results:[result(1,'0012',{Origin:'= Origem "editada"; ensaio'}),result(4,'0048'),look],
  Pending:[{Result:result(3,'0079'),Note:'Conferir a leitura'}]}
 let reply, received
 await page.route('**/api/state',route=>route.fulfill({json:data}))
 await page.route('**/api/action',route=>{
  posts.push(route.request().postDataJSON())
  reply=route
  received()
 })
 const note=text=>page.locator('#published-value').getByText(text).waitFor()
 async function publish(){
  const sent=page.waitForRequest('**/api/action')
  const routed=new Promise(resolve=>{received=resolve})
  await page.click('#publish button')
  await sent
  await routed
  return posts.at(-1)
 }
 try{
  await page.goto(base+'/#resultados')
  await page.selectOption('#round',draw)
  await page.locator('#result-progress-label').getByText('2 publicados · 1 em revisão · 4 livres',{exact:true}).waitFor()
  for(const width of [320,390,768,1024,1366]){
   await page.setViewportSize({width,height:780})
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Resultados excedeu '+width+' px')
  }
  assert.equal(await page.isChecked('#result-advance'),false)
  await page.locator('#result-positions [data-prize="3"]').click()
  await note(/Aguardando conferência · 0079/)
  assert.equal(await page.inputValue('#prize'),'3')
  await page.locator('#result-positions [data-prize="1"]').click()
  await page.click('#result-next')
  assert.equal(await page.inputValue('#prize'),'2')
  assert.equal(await page.evaluate(()=>document.activeElement.id),'value')
  await page.check('#result-advance')
  await page.fill('#value','0034')
  assert.deepEqual(await publish(),{Op:'result',Focus:draw,Replace:false,Result:{Prize:2,Number:'0034'},
   ExpectedNumber:'',ExpectedPending:''})
  assert.ok(await page.isDisabled('#result-next'))
  assert.equal(await page.inputValue('#prize'),'2')
  await reply.fulfill({status:409,body:'Perfil indisponível.'})
  await page.locator('#toast').getByText('Perfil indisponível.').waitFor()
  await page.waitForSelector('#publish button:enabled')
  assert.equal(await page.inputValue('#prize'),'2')
  assert.equal(await page.inputValue('#value'),'0034')

  assert.deepEqual(await publish(),{Op:'result',Focus:draw,Replace:false,Result:{Prize:2,Number:'0034'},
   ExpectedNumber:'',ExpectedPending:''})
  data.Now+=1000
  data.Results.push(result(2,'0034'))
  await reply.fulfill({json:data})
  await page.waitForFunction(()=>document.querySelector('#prize').value==='5')
  assert.equal(await page.inputValue('#value'),'')
  assert.equal(await page.getAttribute('#result-positions [data-prize="5"]','aria-pressed'),'true')
  assert.equal(posts.length,2)

  await page.selectOption('#result-round',draw)
  await page.fill('#result-search','0012')
  const file=page.waitForEvent('download')
  await page.click('#export-results')
  const csvFile=await file
  assert.equal(csvFile.suggestedFilename(),'kyara-resultados-'+pt.Day+'.csv')
  const chunks=[]
  for await(const chunk of await csvFile.createReadStream())chunks.push(chunk)
  const csv=Buffer.concat(chunks).toString()
  assert.ok(csv.startsWith('\uFEFF'))
  const lines=csv.trim().split('\r\n')
  assert.equal(lines.length,2)
  assert.match(lines[0],/"Data";"Rodada";"Horário";"Prêmio";"Número";"Grupo";"Animal";"Origem"/)
  assert.ok(lines[1].includes('"PT";"14:20";"1";"0012";"03"'))
  assert.ok(lines[1].includes("\"'= Origem \"\"editada\"\"; ensaio\""))
  assert.doesNotMatch(csv,/6234|0048|0079/)
  await page.fill('#result-search','sem resultado')
  assert.ok(await page.isDisabled('#export-results'))
  assert.deepEqual(errors,[])
  console.log('Resultados · posições, avanço após confirmação e exportação do filtro OK')
 }finally{await page.close()}
}

module.exports=async function testResults(context,base,initial){
 await testManualResults(context,base,initial)
 await testResultWorkflow(context,base,initial)
}
