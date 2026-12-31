const assert=require('node:assert/strict')

module.exports=async function testPanelMedia(context,base,initial,waitingClip){
 const page=await context.newPage()
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 page.setDefaultTimeout(12000)
 const visual={...initial.Visual,Paused:true}
 const data={...initial,VideoReady:true,Visual:visual,Guesses:[{Kind:'Grupo',Value:'04'}]}
 await page.route('**/api/state',route=>route.fulfill({json:data}))
 let broken=true
 const video=route=>route.fulfill({contentType:'video/webm',body:broken?Buffer.from('inválido'):waitingClip})
 await page.route('**/media/kiara.webm',video)
 await page.route('**/bichos/02.png',route=>broken?route.abort():route.continue())
 try{
  await page.goto(base+'/#mesa')
  const tv=page.frameLocator('iframe[title="Prévia da transmissão"]')
  await tv.getByText('Exibição pausada').waitFor()
  assert.equal(await tv.locator('#foot').isVisible(),false)
  assert.equal(await tv.locator('#foot').textContent(),'')
  await page.click('nav [data-go=midias]')
  await page.click('#media-profile > summary')
  await page.waitForSelector('#media-summary[data-state=failed]')
  assert.equal(await page.innerText('#media-total'),'24 / 25')
  assert.match(await page.innerText('#media-profile-gallery [data-state=failed]'),/Águia/)
  assert.match(await page.innerText('#media-files [data-state=failed]'),/Vídeo da espera/)
  broken=false
  await page.click('#media-refresh')
  await page.waitForSelector('#media-summary[data-state=ready]')
  assert.match(await page.innerText('#media-summary'),/^27 arquivos/)
  assert.equal(await page.innerText('#media-total'),'25 / 25')
  assert.match(await page.innerText('#media-files'),/32 × 40 px/)
  assert.equal(await page.locator('#media-files [data-state=ready]').count(),2)
  for(const width of [320,390,768,1024,1366]){
   await page.setViewportSize({width,height:720})
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Mídias em '+width)
  }

  // A substituição do APK deve atualizar a prévia e a origem do alerta.
  await page.route('**/media/original/espera.mp4?*',video)
  await page.route('**/media/original/bingo.wav?*',route=>route.fulfill({status:404}))
  Object.assign(visual,{Bundle:'aaa',OriginalMedia:true,Present:['espera.mp4','bingo.wav']})
  await page.waitForSelector('#media-summary[data-state=failed]')
  assert.match(await page.innerText('#media-files [data-state=failed]'),/Alerta de BINGO/)
  assert.match(await page.innerText('#media-files'),/espera.mp4 · APK/)
  await page.click('nav [data-go=mobile]')
  await page.selectOption('#original-clip','espera.mp4')
  const preview=page.locator('#original-preview')
  assert.equal(await preview.getAttribute('src'),'/media/original/espera.mp4?v=aaa')
  visual.Bundle='bbb'
  await page.waitForSelector('#original-preview[src$="v=bbb"]')
  visual.Bundle='ccc'
  visual.Present=['resultados.mp4']
  await preview.waitFor({state:'hidden'})
  assert.equal(await preview.getAttribute('src'),null)
  assert.equal(await page.inputValue('#original-clip'),'')
  await page.click('nav [data-go=mesa]')
  visual.Paused=false
  await tv.locator('#foot').getByText(/Borboleta/).waitFor()
  assert.deepEqual(errors,[])
  console.log('Mídias · falha e nova leitura, pausa da saída, troca de APK e cinco larguras OK')
 }finally{await page.close()}
 await Promise.all(['espera','resultados'].map(scene=>testDisconnected(context,base,initial,waitingClip,scene)))
 console.log('Saída · queda durante consulta pendente, limpeza de palpites e retorno nas duas cenas OK')
}

// Durante uma consulta pendente, um segundo erro da API pode levar mais de oito segundos.
async function testDisconnected(context,base,initial,waitingClip,scene){
 const page=await context.newPage()
 const results=scene==='resultados'
 const round={Name:'PT',Time:'14:20',Day:initial.Day,Source:'Canal'}
 const result={...round,Prize:1,Number:'0013',Group:4,Origin:'OCR',At:initial.Now}
 const guess={Kind:'Grupo',Value:'04'}
 const data={...initial,Scene:scene,Stage:results?'Apuração':'Espera',Focus:results?round:null,Pair:null,
  Settings:{...initial.Settings,Alert:false},Visual:{OriginalMedia:true,Bundle:'aaa',Present:['resultados.mp4']},
  VideoReady:true,Music:{ID:'teste',Enabled:true,Volume:10},Guesses:[guess],Results:[result],Hits:[]}
 let offline=false
 const pending=[],errors=[]
 page.on('pageerror',error=>errors.push(error.message))
 page.setDefaultTimeout(7000)
 await page.addInitScript(()=>{window.obsstudio={}})
 await page.route('**/api/state',route=>{
  if(offline){pending.push(route);return}
  return route.fulfill({json:data})
 })
 const clip=route=>route.fulfill({contentType:'video/webm',body:waitingClip})
 await page.route('**/media/kiara.webm',clip)
 await page.route('**/media/original/resultados.mp4?*',clip)
 await page.route('**/media/musica?*',route=>route.fulfill({path:require('node:path').join(__dirname,'../web/bingo.wav')}))
 const playing=()=>page.waitForFunction(on=>{
  const video=document.querySelector(on?'#kiara-resultados':'#kiara')
  return !video.paused&&video.currentTime>0&&document.querySelector('#wait-music').paused===on
 },results)
 try{
  await page.goto(base+'/tv')
  await playing()
  if(results){
   data.Hits=[{Result:result,Guess:guess,Bingo:true}]
   await page.waitForSelector('#win:not([hidden])')
   assert.match(await page.innerText('#hit'),/Borboleta/)
  }
  assert.match(await page.innerText('#foot'),/Borboleta/)
  offline=true
  await page.getByText('Aguardando conexão com a central',{exact:true}).waitFor()
  assert.equal(await page.textContent('#phase'),'Sem conexão')
  assert.ok(await page.evaluate(()=>[...document.querySelectorAll('video,audio')].every(el=>el.paused)))
  for(const id of ['win','foot','hit','first-prize-ticker','clock','day']){
   assert.equal(await page.textContent('#'+id),'',id+' reteve dados sem conexão')
  }
  assert.equal(await page.getAttribute('#kiara-resultados','src'),null)
  data.Guesses=[{Kind:'Grupo',Value:'02'}]
  data.Hits=[]
  data.Results=[{...result,Number:'0005',Group:2}]
  offline=false
  await Promise.all(pending.map(route=>route.abort().catch(()=>{})))
  await playing()
  assert.equal(await page.textContent('#phase'),results?'Resultados':'Em espera')
  assert.match(await page.innerText('#foot'),/Águia/)
  assert.match(await page.innerText('#first-prize-ticker'),/0005/)
  assert.equal(await page.isVisible('#win'),false)
  assert.deepEqual(errors,[])
 }finally{await page.close()}
}
