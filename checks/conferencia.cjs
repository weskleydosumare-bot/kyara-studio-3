const assert=require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')

async function download(page,selector) {
 const ready=page.waitForEvent('download')
 await page.click(selector)
 const file=await ready
 return fs.readFileSync(await file.path(),'utf8')
}

async function checkHits(page,base,shots) {
 const s=await (await page.request.get(base+'/api/state')).json()
 const {Day}=s
 const slot=name=>s.Schedule.find(r=>r.Day===Day&&r.Name===name)
 const baseTime=Date.parse(Day+'T14:21:00-03:00')
 const row=(name,Prize,Number,delay=0)=>({...slot(name),Prize,Number,Group:Math.ceil((+Number.slice(-2)||100)/4),At:baseTime+delay,Origin:'Operador'})
 const pt=row('PT',1,'2084'),second=row('PT',2,'0022',10000),third=row('PT',3,'0005',20000)
 const look=row('LOOK 14',1,'0933',1000),last=row('LOOK 14',2,'3041',22000)
 const g=(Kind,Value,id,delay=-3600000)=>({Kind,Value,ID:baseTime+id,PlacedAt:baseTime+delay,Day,Slot:''})
 s.Results=[pt,second,third,look,last]
 s.Hits=[
  {Result:pt,Bingo:true,Guess:g('Dupla de dezenas','22-84',1),Prizes:[1,2]},
  {Result:pt,Bingo:true,Guess:g('Grupo','21',2)},
  {Result:last,Bingo:false,Guess:g('Centena','041',3)},
  {Result:third,Bingo:false,Guess:g('Milhar','0005',4)}]
 s.LateHits=[{Result:look,Bingo:false,Guess:g('Dezena','33',5,1001)}]
 s.Guesses=[...s.Hits,...s.LateHits].map(h=>h.Guess)
 await page.route('**/api/state',route=>route.fulfill({json:s}))
 await page.goto(base+'/#acertos')
 await page.waitForSelector('#hits summary')
 assert.deepEqual(await page.locator('[data-hit] strong').allTextContents(),['5','2','2','1'])
 await page.click('#hits summary')
 const details=page.locator('#hits details[open]')
 assert.equal(await details.locator('.listitem').count(),2)
 assert.match(await details.innerText(),/2084[\s\S]*0022/)
 assert.match(await details.innerText(),/Cadastro 13:21:00 · Primeira publicação 14:21:00/)
 for(const width of [1440,1024,901,768,390,320]){
  await page.setViewportSize({width,height:900})
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width)
  if(shots&&[390,1024].includes(width)){
   await page.screenshot({path:path.join(shots,'conferencia-de-acertos-'+width+'.png')})
  }
 }
 await page.click('[data-hit="late"]')
 await page.click('#hits summary')
 assert.match(await details.innerText(),/14:21:01,001 · Primeira publicação 14:21:01,000/)
 await page.selectOption('#hit-round','PT')
 assert.ok(await page.isDisabled('#hit-export'))
 await page.click('[data-hit="bingo"]')
 await page.fill('#hit-search','cabra')
 assert.equal(await page.locator('#hits details').count(),1)
 const txt=await download(page,'#hit-export')
 assert.match(txt,/BINGO · PT/)
 assert.match(txt,/1º · 2084 · Touro[\s\S]*2º · 0022 · Cabra/)
 assert.doesNotMatch(txt,/LOOK|G21|0005/)
 await page.click('#hit-clear')
 await page.fill('#hit-search','MILHAR')
 assert.match(await page.innerText('#hits'),/0005/)
 await page.click('#hit-clear')
 const combo=s.Hits[0]
 s.Hits=Array.from({length:21},(_,i)=>({...combo,Guess:{...combo.Guess,ID:i+10}}))
 s.LateHits=[]
 await page.waitForSelector('#hit-next:enabled')
 await page.click('#hit-next')
 assert.equal(await page.locator('#hits details').count(),1)
 assert.equal((await download(page,'#hit-export')).match(/BINGO · PT/g).length,21)
 s.Hits=[combo]
 await page.waitForSelector('#hit-pages',{state:'hidden'})
 assert.equal(await page.locator('#hits details').count(),1)

 // A dupla fica completa somente quando chega o segundo número.
 s.Focus=slot('PT')
 s.Pair=null
 s.Scene='resultados'
 s.Stage='Apuração'
 s.Now=baseTime+20000
 s.Settings.Alert=false
 s.Hits=[]
 s.Results=[pt]
 await page.setViewportSize({width:1366,height:768})
 await page.goto(base+'/tv')
 await page.waitForSelector('.winner')
 s.Results=[pt,{...second,At:s.Now}]
 s.Hits=[combo]
 await page.waitForSelector('#win:not([hidden])')
 assert.match(await page.innerText('#win'),/1º \+ 2º prêmios/i)
 s.Hits=[]
 await page.waitForSelector('#win',{state:'hidden',timeout:3000})
 console.log('Conferência de acertos · horários, filtros, combinações, paginação, TXT e alerta da dupla OK')
}

async function checkDrafts(context,base) {
 const [a,b]=await Promise.all([context.newPage(),context.newPage()])
 await context.route('**/api/action',route=>route.abort('failed'))
 await Promise.all([a,b].map(async page=>{
  await page.goto(base+'/#palpites')
  await page.waitForSelector('#guess-sheet:enabled')
 }))
 await a.click('#pick-manual summary')
 await a.selectOption('#bet-slot','PT')
 await a.selectOption('#kind','Milhar')
 await a.fill('#number','0123')
 await a.selectOption('#bet-slot','PPT')
 assert.equal(await a.inputValue('#number'),'')
 await a.fill('#guess-sheet','0421')
 await a.getByText(/Tentando salvar novamente/).waitFor()
 await b.goto('about:blank')
 const count=()=>a.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('kyara3:palpites:rascunho:')).length)
 assert.equal(await count(),1)
 await b.goto(base+'/#palpites')
 await b.waitForSelector('#guess-sheet:enabled')
 assert.equal(await b.inputValue('#guess-sheet'),'')
 await b.click('#other-drafts summary')
 assert.equal(await download(b,'#draft-files button'),'0421')
 await b.fill('#guess-sheet','0510')
 assert.equal(await count(),2)
 await Promise.all([a.reload(),b.reload()])
 for(const [tab,value] of [[a,'0421'],[b,'0510']]){
  await tab.waitForSelector('#guess-sheet:enabled')
  assert.equal(await tab.inputValue('#guess-sheet'),value)
  assert.equal(await download(tab,'#pick-download'),value)
 }
 await b.click('#pick-undo')
 assert.equal(await count(),1)
 assert.equal(await a.inputValue('#guess-sheet'),'0421')
 // Encerre com os dois formulários limpos. O envio keepalive ao fechar a
 // última aba pode chegar à central depois que a rota simulada for removida.
 await a.click('#pick-undo')
 assert.equal(await count(),0)
 const saved=await (await a.request.get(base+'/api/state')).json()
 assert.deepEqual(saved.Guesses,[])
 console.log('Rascunhos · troca de destino, duas janelas sem rede, cópias locais e recarga independente OK')
}

module.exports=async(browser,base,shots)=>{
 const context=await browser.newContext({locale:'pt-BR'})
 context.setDefaultTimeout(8000)
 context.setDefaultNavigationTimeout(30000)
 const errors=[]
 context.on('page',page=>page.on('pageerror',error=>errors.push(error.message)))
 try{
  const page=await context.newPage()
  await checkHits(page,base,shots)
  await page.close()
  await checkDrafts(context,base)
  assert.deepEqual(errors,[])
 }finally{
  await context.close()
 }
}
