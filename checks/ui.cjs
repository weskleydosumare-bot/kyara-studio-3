// Perfil descartável. Nenhuma conexão com o OBS, o leitor ou o perfil do operador.
const assert=require('node:assert/strict')
const fs=require('node:fs')
const {createHash}=require('node:crypto')
const os=require('node:os')
const path=require('node:path')
const {spawn}=require('node:child_process')
const {chromium}=require('playwright')
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const home=fs.mkdtempSync(path.join(os.tmpdir(),'kyara-teste-'))
const port=18876, base='http://127.0.0.1:'+port
const clip=process.env.KYARA_VIDEO
const shots=process.env.KYARA_SHOTS
const exe=path.resolve(process.env.KYARA_EXE||'Kyara-Studio-3.exe')
async function waitState(predicate){
 let last
 const until=Date.now()+12000
 while(Date.now()<until){
  last=await (await fetch(base+'/api/state')).json()
  if(predicate(last))return last
  await delay(50)
 }
 throw Error('A central não confirmou a alteração de palpites: '+JSON.stringify(last?.Guesses))
}
async function checkPreparation(page,configured,waitingClip){
 const run=page.locator('#check-run'),save=page.locator('#check-save')
 const ready=()=>page.locator('#check-save:enabled').waitFor({timeout:15000})
 const row=name=>page.locator('.check-item').filter({hasText:name})
 const snapshot=await (await fetch(base+'/api/state')).json()
 await page.locator('nav [data-go="preparo"]').click()
 await ready()
 assert.equal(await page.locator('.check-item').count(),10)
 assert.equal(await page.locator('#check-studio .manual').count(),2)
 assert.equal(await page.locator('#check-media .error').count(),0)
 assert.match(await row('Música da espera').innerText(),/37%/)
 assert.equal(await row('Vídeo de espera').locator('b').innerText(),clip?'OK':'Opcional')
 assert.match(await page.locator('#check-detail').innerText(),/BRT/)
 await page.setViewportSize({width:390,height:844})
 assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
 const saving=page.waitForEvent('download')
 await save.click()
 const saved=await saving
 assert.equal(saved.suggestedFilename(),'KYARA-PREPARO.json')
 const raw=fs.readFileSync(await saved.path(),'utf8')
 for(const hidden of [configured.Name,configured.ID,snapshot.Settings.Channel,snapshot.BootID])assert.ok(!raw.includes(hidden))
 const report=JSON.parse(raw)
 assert.equal(report.modo,'Manual')
 assert.equal(report.verificacoes.length,10)
 assert.deepEqual(Object.keys(report).sort(),['data','modo','verificacoes','versao'])
 await page.setViewportSize({width:1366,height:768})

 // Uma mídia importada tem precedência sobre a do perfil. A falha não pode
 // ser mascarada pela versão local do mesmo item.
 let mock={...snapshot,Status:{...snapshot.Status,engine:'Pronto',obs:'Conectado',program:'Cena externa'},
  Visual:{...snapshot.Visual,OriginalMedia:true,Bundle:'teste',Present:['espera.mp4','animal-16.png','bingo.wav']}}
 await page.route('**/media/original/**',route=>route.fulfill({status:404}))
 await page.route('**/api/state',route=>mock?route.fulfill({json:mock}):route.fulfill({status:503}))
 await page.locator('#check-status').getByText('O estado da central mudou').waitFor()
 assert.ok(await save.isDisabled())
 await run.click()
 await ready()
 assert.equal(await row('OBS Studio').locator('b').innerText(),'Atenção')
 assert.equal(await page.locator('#check-media .error').count(),3)
 assert.match(await row('Ilustrações').innerText(),/grupos 16/)
 mock={...snapshot,VideoReady:true,Visual:{...snapshot.Visual,Paused:true}}
 const checkVideo='**/media/kiara.webm?conferencia=*'
 let body=waitingClip
 await page.route(checkVideo,route=>route.fulfill({contentType:'video/webm',body}))
 await page.locator('#check-save:disabled').waitFor()
 await run.click()
 await ready()
 assert.match(await row('Saída da TV').innerText(),/Exibição pausada/)
 assert.match(await row('Vídeo de espera').innerText(),/32 × 40/)
 body='invalid-video'
 await run.click()
 await ready()
 assert.equal(await row('Vídeo de espera').locator('b').innerText(),'Falhou')
 assert.equal(await page.locator('#check-media .error').count(),1)
 mock=null
 await page.locator('#check-status').getByText('Central desconectada').waitFor()
 assert.ok(await save.isDisabled())
 assert.ok(await page.locator('#preparo-resultados').isHidden())
 await page.unroute('**/api/state')
 await page.unroute('**/media/original/**')
 await page.unroute(checkVideo)
 await run.click()
 await ready()
 assert.equal(await page.locator('#check-media .error').count(),0)
 await row('Música da espera').click()
 await page.locator('#music-save').waitFor()
 const after=await (await fetch(base+'/api/state')).json()
 for(const field of ['Music','Visual','Mode','Results','Guesses'])assert.deepEqual(after[field],snapshot[field])
 console.log('Antes da live · mídias da saída, falhas, reconexão, tela móvel e relatório sem dados pessoais OK')
}

async function checkStaleTrack(page,context,buffer){
 const stale=await context.newPage()
 const old=await (await fetch(base+'/api/state')).json()
 await stale.route('**/api/state',route=>route.fulfill({json:old}))
 await stale.goto(base+'/#ajustes')
 await stale.locator('#music-track').getByText(old.Music.Name).waitFor()
 await page.locator('#music-file').setInputFiles({name:'Nova faixa.wav',mimeType:'audio/wav',buffer})
 await page.getByRole('button',{name:'Adicionar faixa'}).click()
 await page.locator('#music-track').getByText('Nova faixa.wav').waitFor()
 const replacement=(await (await fetch(base+'/api/state')).json()).Music
 assert.notEqual(replacement.ID,old.Music.ID)
 for(const button of ['#music-save','#music-remove']){
  const response=stale.waitForResponse(base+'/api/action')
  await stale.locator(button).click()
  const failure=await response
  assert.equal(failure.request().postDataJSON().Music.ID,old.Music.ID)
  assert.equal(failure.status(),409)
  await stale.locator('#toast').getByText('A faixa mudou.',{exact:false}).waitFor()
  assert.deepEqual((await (await fetch(base+'/api/state')).json()).Music,replacement)
 }
 await stale.close()
 console.log('Música da espera · uma aba desatualizada não altera nem remove a nova faixa OK')
}
async function test(){
 if(clip){
  fs.mkdirSync(path.join(home,'media'))
  fs.copyFileSync(clip,path.join(home,'media','kiara.webm'))
 }
 const server=spawn(exe,['-dir',home,'-quiet','-manual','-port',String(port)],{windowsHide:true})
 let browser
 try{
  let initial
  for(let i=0;i<50;i++){
   await delay(100)
   if(server.exitCode!==null)throw Error('Porta do ensaio ocupada')
   try{initial=await (await fetch(base+'/api/state')).json();break}catch{}
  }
  assert.equal(initial.Status.engine,'Modo manual')
  assert.equal(initial.VideoReady,!!clip)
  browser=await chromium.launch({executablePath:process.env.CHROMIUM_BIN||undefined,args:['--autoplay-policy=no-user-gesture-required']})
  const context=await browser.newContext({viewport:{width:1366,height:768}})
  await require('./acertos.cjs')(context,base,initial)
  await require('./bingo.cjs')(context,base,initial)
  const waitingTab=await context.newPage()
  // Clipe de teste silencioso de 32 × 40, com um segundo de vídeo.
  const waitingClip=Buffer.from([
   'GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAAI0EU2bdLpNu4tTq4QVSalmU6yBoU',
   '27i1OrhBZUrmtTrIHWTbuMU6uEElTDZ1OsggEjTbuMU6uEHFO7a1OsggIe7AEAAAAAAABZAAAAAAAAAAAAAAAAAAAA',
   'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA',
   'AAAAAAAAAVSalmsCrXsYMPQkBNgIxMYXZmNjEuNy4xMDNXQYxMYXZmNjEuNy4xMDNEiYhAj0AAAAAAABZUrmvIrgEA',
   'AAAAAAA/14EBc8WI9PnG6ijd2GucgQAitZyDdW5kiIEAhoVWX1ZQOYOBASPjg4QO5rKA4JCwgSC6gSiagQJVsIRVuY',
   'EBElTDZ0B/c3OfY8CAZ8iZRaOHRU5DT0RFUkSHjExhdmY2MS43LjEwM3Nz2mPAi2PFiPT5xuoo3dhrZ8ilRaOHRU5D',
   'T0RFUkSHmExhdmM2MS4xOS4xMDEgbGlidnB4LXZwOWfIoUWjiERVUkFUSU9ORIeTMDA6MDA6MDEuMDAwMDAwMDAwAB',
   '9DtnXx54EAo62BAACAgkmDQgAB8AJ2ADgkHBhCAAAwYAAAJp///NTN/////7FMH////46HgACjk4EA+gCGAECSnABJ',
   'QAADIAAAC3Sjk4EB9ACGAECSnABKwAADIAAAC3Sjk4EC7gCGAECSnABJwAADIAAAC3QcU7trkbuPs4EAt4r3gQHxgg',
   'Go8IED',
  ].join(''),'base64')
  let videoRequests=0
  await waitingTab.route('**/api/state',route=>route.fulfill({json:{...initial,VideoReady:true}}))
  await waitingTab.route('**/media/kiara.webm',route=>{
   videoRequests++
   return videoRequests===1 ? route.abort('connectionfailed') : route.fulfill({contentType:'video/webm',body:waitingClip})
  })
  await waitingTab.goto(base+'/espera')
  await waitingTab.waitForFunction(()=>document.querySelector('#kiara').error!==null)
  await waitingTab.waitForFunction(()=>!document.querySelector('#portrait').hidden && document.querySelector('#kiara').currentTime>0,
    null,{timeout:12000})
  assert.ok(videoRequests>=2)
  await waitingTab.close()
  await require('./mobile.cjs')(context, base)
  const page=await context.newPage()
  await require('./media_switch.cjs')(context, base, waitingClip)
  await require('./tv_recovery.cjs')(context, base, waitingClip)
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.setDefaultTimeout(6000)
  page.setDefaultNavigationTimeout(30000)
  await page.goto(base+'/#leitor')
  await page.locator('#health').getByText('Modo manual').waitFor()
  assert.equal(await page.locator('#noframe').isVisible(),true)
  await page.reload()
  await page.locator('#health').getByText('Modo manual').waitFor()
  assert.equal(await page.locator('#noframe').isVisible(),true)

  // A prévia deve aparecer quando o motor começa a escrever quadros.
  let reader=initial.Settings.Channel, previewID='', centralDown=false
  const liveLabel='Ao vivo · PPT · '+reader+' · vídeo anunciado'
  const offlineLabel='Prévia indisponível · aguardando novo quadro'
  const channelInfo=page.locator('#health')
  await page.route('**/api/state',route=>centralDown?route.fulfill({status:503}):route.fulfill({
   json:{...initial,PreviewID:previewID,Status:{...initial.Status,reader,youtube:liveLabel}}
  }))
  const frameFile=path.join(home,'motor',`frame-${initial.CaptureID}.jpg`)
  fs.mkdirSync(path.dirname(frameFile),{recursive:true})
  const jpeg=Buffer.from(
   '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAIBAQEBAQIBAQECAgICAgQDAgICAgUEBAMEBgUGBgYFBgYGBwkIBgcJBwYGCA'+
   'sICQoKCgoKBggLDAsKDAkKCgr/wAALCAAJABABAREA/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAA'+
   'AgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3OD'+
   'k6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLD'+
   'xMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oACAEBAAA/APD6KKK//9k='
  ,'base64')
  fs.writeFileSync(frameFile,jpeg)
  const response=await fetch(base+'/frame.jpg')
  assert.equal(response.status,200)
  assert.deepEqual(Buffer.from(await response.arrayBuffer()),jpeg)
  await page.waitForSelector('#video:not([hidden])',{timeout:10000})
  assert.equal(await page.locator('#noframe').isVisible(),false)
  await page.reload()
  await page.waitForSelector('#video:not([hidden])')
  await page.locator('#health').getByText('Modo manual').waitFor()

  // Mesmo que a resposta de estado ainda diga Ao vivo, uma prévia retirada
  // some do Leitor. O próximo JPEG válido restaura o canal sem recarregar.
  await channelInfo.getByText(liveLabel).waitFor()
  fs.unlinkSync(frameFile)
  await channelInfo.getByText(offlineLabel).waitFor()
  assert.equal(await page.locator('#video').isVisible(),false)
  assert.equal(await page.locator('#crop').isDisabled(),true)
  fs.writeFileSync(frameFile,jpeg)
  await channelInfo.getByText(liveLabel).waitFor()
  assert.equal(await page.locator('#video').isVisible(),true)
  centralDown=true
  await channelInfo.getByText('Central desconectada',{exact:true}).waitFor()
  assert.equal(await channelInfo.getByText(liveLabel).count(),0)
  const disconnectedSrc=await page.locator('#video').getAttribute('src')
  centralDown=false
  fs.writeFileSync(frameFile,jpeg)
  await channelInfo.getByText(liveLabel).waitFor()
  await page.waitForFunction(previous=>document.querySelector('#video').src!==previous,disconnectedSrc)

  // Uma resposta lenta ocupa só uma consulta e uma falha breve preserva a imagem da mesma live.
  const originalFrame=await page.locator('#video').getAttribute('src')
  let releaseSlow,slowStarted,previewRequests=0
  const slow=new Promise(resolve=>{releaseSlow=resolve})
  const started=new Promise(resolve=>{slowStarted=resolve})
  const slowFrame=async route=>{
   if(++previewRequests!==1)return route.continue()
   slowStarted()
   await slow
   await route.fulfill({status:503,body:'consulta de ensaio'}).catch(()=>{})
  }
  await page.route('**/frame.jpg?*',slowFrame)
  try{
   await Promise.race([started,delay(7000).then(()=>{throw Error('A prévia parou de consultar o quadro')})])
   await delay(3200)
   assert.equal(previewRequests,1,'Uma consulta lenta iniciou requisições sobrepostas')
   const failed=page.waitForResponse(r=>new URL(r.url()).pathname==='/frame.jpg'&&r.status()===503)
   releaseSlow()
   await failed
   assert.equal(await page.locator('#video').getAttribute('src'),originalFrame)
   assert.equal(await page.locator('#video').isVisible(),true)
   assert.equal(await channelInfo.getByText(liveLabel).count(),1)
  }finally{
   releaseSlow()
   await page.unroute('**/frame.jpg?*',slowFrame)
  }
  fs.writeFileSync(frameFile,jpeg)
  await page.waitForFunction(previous=>document.querySelector('#video').src!==previous,originalFrame)

  // O servidor respondeu, porém o navegador deixou a decodificação de um JPEG pendente.
  const beforeDecode=await page.locator('#video').getAttribute('src')
  await page.evaluate(()=>{
   window.testDecode=HTMLImageElement.prototype.decode
   window.testDecodeStalled=false
   HTMLImageElement.prototype.decode=function(){
    if(this.src.startsWith('blob:')&&!window.testDecodeStalled){
     window.testDecodeStalled=true
     return new Promise(()=>{})
    }
    return window.testDecode.call(this)
   }
  })
  try{
   fs.writeFileSync(frameFile,jpeg)
   await page.waitForFunction(()=>window.testDecodeStalled)
   fs.writeFileSync(frameFile,jpeg)
   await page.waitForFunction(previous=>document.querySelector('#video').getAttribute('src')!==previous,beforeDecode)
   assert.equal(await page.locator('#video').isVisible(),true)
  }finally{
   await page.evaluate(()=>{HTMLImageElement.prototype.decode=window.testDecode})
  }

  // O navegador pode cancelar o recorte sem entregar pointerup.
  const preview=page.locator('#frame')
  const bounds=await preview.boundingBox()
  await preview.evaluate(el=>el.addEventListener('pointerdown',event=>{
   el.dataset.testPointer=event.pointerId
  },{once:true}))
  await page.mouse.move(bounds.x+bounds.width/4,bounds.y+bounds.height/4)
  await page.mouse.down()
  try{
   await page.mouse.move(bounds.x+bounds.width/2,bounds.y+bounds.height/2)
   await page.waitForSelector('#box:not([hidden])')
   const src=await page.locator('#video').getAttribute('src')
   await preview.dispatchEvent('pointercancel',{pointerId:Number(await preview.getAttribute('data-test-pointer')),pointerType:'mouse'})
   fs.writeFileSync(frameFile,jpeg)
   await page.waitForFunction(previous=>document.querySelector('#video').getAttribute('src')!==previous,src)
   assert.equal(await page.locator('#box').isVisible(),false)
   assert.equal(await page.locator('#crop').isDisabled(),true)
  }finally{
   await page.mouse.up()
  }

  previewID='a'.repeat(32)
  const alternate=page.waitForRequest(r=>new URL(r.url()).pathname==='/frame.jpg'&&new URL(r.url()).searchParams.get('previa')===previewID)
  reader=initial.Channels[1]
  await page.locator('#crop-channel').getByText(/canal alternativo/).waitFor()
  await alternate
  await page.locator('#noframe:not([hidden])').waitFor()
  assert.equal(await page.locator('#crop').isDisabled(),true)
  await page.unrouteAll({behavior:'wait'})
  fs.unlinkSync(frameFile)
  await page.waitForSelector('#noframe:not([hidden])')
  assert.deepEqual(errors,[])
  console.log('Leitor da live recupera a imagem após consulta lenta, decodificação travada, falha e recorte cancelado')
  await page.locator('nav [data-go="guardian"]').click()
  await page.locator('#guardian-componentes').getByText('Modo manual').waitFor()
  await page.reload()
  await page.locator('#guardian-componentes').getByText('Modo manual').waitFor()
  assert.equal(await page.locator('#guardian-federal-total').innerText(),'0/7')
  assert.equal(await page.locator('#guardian-canais .guardian-row').count(),6)
  await page.locator('#guardian-recovery-status').getByText('Ensaio local; recuperação suspensa').waitFor()
  assert.equal(await page.locator('#guardian-automatic').isChecked(),true)
  await page.locator('#guardian-automatic').uncheck()
  await page.waitForFunction(()=>!document.querySelector('#guardian-automatic').disabled)
  assert.equal((await (await fetch(base+'/api/guardian/automacao')).json()).Automatic,false)
  await page.reload()
  await page.locator('#guardian-recovery-status').getByText('Ensaio local; recuperação suspensa').waitFor()
  assert.equal(await page.locator('#guardian-automatic').isChecked(),false)
  await page.locator('#guardian-recover').click()
  await page.waitForFunction(()=>!document.querySelector('#guardian-recover').disabled)
  assert.equal((await (await fetch(base+'/api/guardian/automacao')).json()).Events.length,0)
  await page.locator('#guardian-automatic').check()
  await page.waitForFunction(()=>!document.querySelector('#guardian-automatic').disabled)
  console.log('Guardian · opção persistente, API de recuperação e suspensão no ensaio OK')
  await page.locator('#guardian-resultados-status').getByText(/Última conferência/).waitFor()
  assert.equal(await page.locator('#guardian-resultados > .guardian-row').count(),2)
  assert.match(await page.innerText('#guardian-resultados'),new RegExp(initial.Day))
  const verification=await (await fetch(base+'/api/guardian/resultados')).json()
  assert.equal(verification.GraceMinutes,15)
  assert.equal(verification.IntervalSeconds,60)
  assert.equal(verification.Days.length,2)
  const recoveryPath='**/api/guardian/automacao'
  const verificationPath='**/api/guardian/resultados'
  await page.route(recoveryPath,route=>route.fulfill({status:503}))
  await page.route(verificationPath,route=>route.fulfill({json:{
   ...verification,At:new Date(Date.now()-3*60_000).toISOString()
  }}))
  await page.reload()
  await page.locator('#guardian-componentes').getByText('Modo manual').waitFor()
  await page.locator('#guardian-recovery-status').getByText(/Recuperação indisponível/).waitFor()
  await page.locator('#guardian-resultados-status').getByText(/Conferência desatualizada/).waitFor()
  assert.equal(await page.locator('#guardian-resultados > .guardian-row').count(),2)
  await page.unroute(recoveryPath)
  await page.unroute(verificationPath)
  await page.locator('#guardian-resultados-status').getByText(/Última conferência/).waitFor({timeout:12000})
  await page.locator('#guardian-recovery-status').getByText('Ensaio local; recuperação suspensa').waitFor()
  console.log('Guardian · exibe conferência antiga e retoma as consultas após falha isolada')
  const getProof=route=>route.fulfill({json:[{
   SHA256:'a'.repeat(64),At:initial.Now,Scene:'Kyara 3 | Resultados',Recording:false,Streaming:false,
   Rounds:[{Name:'PTV',Time:'16:20',Prizes:[{Origin:'OCR',Reader:'@canal',ReadAt:initial.Now}]},
    {Name:'LOOK 16',Time:'16:20',Prizes:[{Origin:'LOOK · Fácil',Reader:'@canal',ReadAt:initial.Now}]}]
  }]})
  await page.route('**/api/guardian/programa',getProof)
  await page.locator('#guardian-refresh').click()
  await page.getByText('Publicação · OCR 0 · portal 1',{exact:true}).waitFor({timeout:10000})
  assert.match(await page.innerText('#program-history'),/Publicação · OCR 1 · portal 0/)
  assert.equal(await page.locator('#program-history a').getAttribute('href'),'/api/guardian/programa/'+'a'.repeat(64))
  await page.unroute('**/api/guardian/programa',getProof)
  await page.locator('#guardian-ai').getByRole('heading',{name:'KIARA GUARDIAN AI'}).waitFor()
  assert.equal(await page.locator('#guardian-ai-analyze').isDisabled(),true)
  let localAIAvailable=false
  await page.route('**/api/guardian/modelos',route=>route.fulfill({json:{
   available:localAIAvailable,models:localAIAvailable?['modelo-local:1']:[],components:{obs:'OBS Studio'}
  }}))
  await page.locator('#guardian-ai-list').click()
  await page.locator('#guardian-ai-status').getByText(/Ollama local está indisponível/).waitFor()
  assert.equal(await page.locator('#guardian-ai-analyze').isDisabled(),true)
  localAIAvailable=true
  await page.route('**/api/guardian/assessor',route=>{
   assert.deepEqual(route.request().postDataJSON(),{modelo:'modelo-local:1',componente:'obs'})
   return route.fulfill({json:{hypotheses:['Confira a conexão. <b>Texto do ensaio</b>'],evidenceRefs:['E1'],insufficientEvidence:false}})
  })
  await page.locator('#guardian-ai-list').click()
  await page.locator('#guardian-ai-analyze').click()
  await page.locator('#guardian-ai-suggestions li').getByText('Confira a conexão. <b>Texto do ensaio</b>').waitFor()
  assert.equal(await page.locator('#guardian-ai-suggestions b').count(),0)
  let gatewayCalls=0, gatewaySaved=false
  await page.route('**/api/guardian/freellmapi',route=>{
   gatewayCalls++
   switch(route.request().method()){
    case 'PUT':
     assert.deepEqual(route.request().postDataJSON(),{porta:31415,chave:'chave-ficticia-do-ensaio'})
     gatewaySaved=true
     return route.fulfill({status:204})
    case 'DELETE':
     gatewaySaved=false
     return route.fulfill({status:204})
    default:
     return route.fulfill({json:{porta:31415,configurado:gatewaySaved}})
   }
  })
  const provider=page.locator('#guardian-ai-provider')
  assert.equal(await provider.inputValue(),'ollama')
  assert.equal(await page.locator('#guardian-gateway').isHidden(),true)
  assert.equal(gatewayCalls,0)
  await provider.selectOption('freellmapi')
  await page.locator('#guardian-gateway-status').getByText(/Informe a chave/).waitFor()
  await page.locator('#guardian-gateway-key').fill('chave-ficticia-do-ensaio')
  await page.locator('#guardian-gateway-save').click()
  await page.locator('#guardian-gateway-status').getByText(/guardada no perfil/).waitFor()
  assert.equal(await page.locator('#guardian-gateway-key').inputValue(),'')
  await page.route('**/api/guardian/modelos?provedor=freellmapi',route=>route.fulfill({json:{
   available:true,models:['modelo-ensaio'],components:{obs:'OBS Studio'}
  }}))
  await page.route('**/api/guardian/assessor',route=>{
   assert.deepEqual(route.request().postDataJSON(),{modelo:'modelo-ensaio',componente:'obs',provedor:'freellmapi'})
   return route.fulfill({json:{hypotheses:['O retorno do OBS exige confirmação.'],evidenceRefs:['E1'],insufficientEvidence:false}})
  })
  await page.locator('#guardian-ai-list').click()
  await page.locator('#guardian-ai-analyze').click()
  await page.locator('#guardian-ai-suggestions li').getByText('O retorno do OBS exige confirmação.').waitFor()
  await page.locator('#guardian-gateway-remove').click()
  await page.locator('#guardian-gateway-status').getByText(/Informe a chave/).waitFor()
  await provider.selectOption('ollama')
  assert.equal(await page.locator('#guardian-gateway').isHidden(),true)
  assert.equal(await page.locator('#guardian-ai-analyze').isDisabled(),true)
  console.log('KIARA GUARDIAN AI · Ollama padrão, escolha do FreeLLMAPI, formulário da chave e saída consultiva OK')
  await page.locator('#guardian-audit').click()
  await page.waitForFunction(()=>document.querySelector('#guardian-audit-out').textContent.includes('arquivos conferem'))
  const download=page.waitForEvent('download')
  await page.locator('#guardian-export').click()
  const diagnosticDownload=await download
  assert.equal(diagnosticDownload.suggestedFilename(),'KYARA-GUARDIAN.json')
  const diagnostic=JSON.parse(fs.readFileSync(await diagnosticDownload.path(),'utf8'))
  assert.equal(diagnostic.recuperacao.Automatic,true)
  assert.equal(diagnostic.recuperacao.Events.length,0)
  await page.route('**/api/guardian/ocr?*',route=>route.fulfill({json:{
   message:'FEDERAL · 1/7',rows:[{prize:1,number:'3701',confidence:.99,accepted:true}]
  }}))
  await page.locator('#guardian-data').fill('2026-12-23')
  await page.locator('#guardian-hora').fill('20:00')
  await page.locator('#guardian-amostra').setInputFiles({name:'amostra.jpg',mimeType:'image/jpeg',buffer:jpeg})
  await page.locator('#guardian-gabarito').fill('3701')
  await page.locator('#guardian-testar').click()
  await page.waitForSelector('#guardian-ocr-posicoes .guardian-row')
  assert.match(await page.innerText('#guardian-ocr-out'),/1\/1 iguais/)
  assert.match(await page.innerText('#guardian-ocr-posicoes'),/3701/)

  await require('./update.cjs')(context, base)
  await page.route('**/api/atualizacao',route=>route.fulfill({json:{
   State:'disponivel',Latest:'3.1.0',Automatic:true,Page:'https://github.com/weskleydosumare-bot/kyara-studio-3/releases/tag/v3.1.0'
  }}))
  const sample=Buffer.from('MZarquivo usado apenas na conferência do painel')
  const checksum=createHash('sha256').update(sample).digest('hex')
  const sha512=createHash('sha512').update(sample).digest('hex')
  let officialInstall=false, localInstall=false
  await page.route('**/api/atualizacao/instalar',route=>{
   const request=route.request(), headers=request.headers()
   if(headers['content-type']==='application/json'){
    assert.deepEqual(request.postDataJSON(),{Version:'3.1.0'})
    officialInstall=true
   }else{
    assert.equal(headers['content-type'],'application/octet-stream')
    assert.equal(headers['x-kyara-sha512'],sha512)
    assert.deepEqual(request.postDataBuffer(),sample)
    localInstall=true
   }
   return route.fulfill({status:202,json:{Version:'3.1.0',SHA512:sha512,BootID:initial.BootID}})
  })
  await page.locator('nav [data-go="atualizacao"]').click()
  await page.locator('#atualizacao-status').getByText(/3.1.0/).waitFor()
  page.once('dialog',dialog=>dialog.accept())
  await page.locator('#atualizacao-instalar').click()
  await page.locator('#atualizacao-status').getByText(/reiniciando com o mesmo perfil/).waitFor()
  assert.equal(officialInstall,true)
  await page.locator('#atualizacao-exe').setInputFiles({name:'Kyara-Studio-3.exe',mimeType:'application/octet-stream',buffer:sample})
  assert.equal(await page.locator('#atualizacao-encerrar').isDisabled(),true)
  await page.locator('#atualizacao-hash').fill('f'.repeat(64))
  await page.locator('#atualizacao-conferir').click()
  await page.locator('#atualizacao-comprovacao').getByText(/diverge/).waitFor()
  assert.equal(await page.locator('#atualizacao-encerrar').isDisabled(),true)
  const receipt=Buffer.from(JSON.stringify({projeto:'kyara-studio-3',central:{nome:'Kyara-Studio-3.exe',bytes:sample.length,sha256:checksum}}))
  await page.locator('#atualizacao-recibo').setInputFiles({name:'COMPROVACAO-ENTREGA.json',mimeType:'application/json',buffer:receipt})
  await page.waitForFunction(expected=>document.querySelector('#atualizacao-hash').value===expected,checksum)
  await page.locator('#atualizacao-conferir').click()
  await page.waitForSelector('#atualizacao-encerrar:not([disabled])')
  await page.locator('#atualizacao-hash').fill('1'.repeat(64))
  assert.equal(await page.locator('#atualizacao-encerrar').isDisabled(),true)
  await page.locator('#atualizacao-recibo').setInputFiles({name:'SHA512.txt',mimeType:'text/plain',buffer:Buffer.from(sha512+'  Kyara-Studio-3.exe\r\n')})
  await page.waitForFunction(expected=>document.querySelector('#atualizacao-hash').value===expected,sha512)
  await page.locator('#atualizacao-conferir').click()
  await page.locator('#atualizacao-comprovacao').getByText(/SHA-512 conferido/).waitFor()
  assert.equal(await page.locator('#atualizacao-encerrar').isEnabled(),true)
  page.once('dialog',dialog=>dialog.accept())
  await page.locator('#atualizacao-encerrar').click()
  await page.locator('#atualizacao-comprovacao').getByText(/reiniciando com o mesmo perfil/).waitFor()
  assert.equal(localInstall,true)
  const reopenedState=await (await fetch(base+'/api/state')).json()
  await page.route('**/api/state',route=>route.fulfill({json:{...reopenedState,BootID:'central-reaberta'}}))
  await page.waitForEvent('load')
  await page.unroute('**/api/state')
  assert.match(page.url(),/#atualizacao$/)
  console.log('Guardian, auditoria, exportação, ensaio e conferência da atualização OK')
  await page.locator('nav [data-go="ajustes"]').click()
  await page.waitForSelector('#channels a')
  assert.equal(await page.locator('#channels a').count(),6)
  assert.equal(await page.locator('#handle option').count(),6)
  assert.equal(await page.locator('#handle option').last().textContent(),'@palpitesdoxerifaojb')
  await page.locator('#port').fill('4499')
  await page.locator('#source').fill('Ajuste em edição')
  const change=page.waitForResponse(response=>response.url()===base+'/api/action'&&response.request().postDataJSON()?.Op==='channel')
  await page.locator('#handle').selectOption('@palpitesdoxerifaojb')
  const changed=await (await change).json()
  assert.equal(changed.Settings.Channel,'@palpitesdoxerifaojb')
  assert.equal(changed.Settings.Port,initial.Settings.Port)
  assert.equal(changed.Settings.Source,initial.Settings.Source)
  assert.notEqual(changed.CaptureID,initial.CaptureID)
  await page.locator('#live-channel').getByText('Atualizando canal').waitFor()
  assert.equal(await page.locator('#port').inputValue(),'4499')
  assert.equal(await page.locator('#source').inputValue(),'Ajuste em edição')
  for(const channel of ['@BomPalpiteOficial','@JB.palpites','@palpitesdoxerifaojb']){
   await page.locator('#handle').selectOption(channel)
   await page.waitForFunction(expected=>{
    const select=document.querySelector('#handle')
    return !select.disabled&&select.value===expected
   },channel)
  }
  assert.equal((await (await fetch(base+'/api/state')).json()).Settings.Channel,'@palpitesdoxerifaojb')
  await page.reload()
  await page.waitForFunction(()=>document.querySelector('#handle').value==='@palpitesdoxerifaojb')
  console.log('Troca imediata de canal preserva os ajustes do OBS em edição')
  await page.locator('nav [data-go="mesa"]').click()
  await page.locator('[data-scene="resultados"]').click()
  await page.waitForSelector('[data-scene="resultados"].active')
  assert.equal(await page.locator('dialog[open],#focus,#sel').count(),0)
  assert.ok((await (await fetch(base+'/api/state')).json()).Focus)
  await page.locator('[data-scene="auto"]').click()
  await page.waitForSelector('[data-scene="auto"].active')
  await page.setViewportSize({width:1024,height:600})
  assert.ok(await page.locator('#quit').evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight))
  await page.setViewportSize({width:390,height:844})
  const menu=page.locator('#menu-toggle')
  await menu.click()
  await page.keyboard.press('Escape')
  assert.equal(await menu.getAttribute('aria-expanded'),'false')
  await menu.click()
  assert.ok(await page.locator('nav [data-go="guardian"]').evaluate(el=>el.getBoundingClientRect().right<=innerWidth))
  await page.locator('nav [data-go="ensaio"]').click()
  assert.equal(await menu.getAttribute('aria-expanded'),'false')
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
  const exercise=async count=>{
   await page.locator('#trial-run').click()
   await page.locator('#trial-status').getByText(count+' de 3 cenas aprovadas.',{exact:true}).waitFor({timeout:27000})
   assert.equal(await page.locator('#trial-list .passed').count(),count)
   const saving=page.waitForEvent('download')
   await page.locator('#trial-download').click()
   const saved=await saving
   assert.equal(saved.suggestedFilename(),'KYARA-ENSAIO.json')
   const report=JSON.parse(fs.readFileSync(await saved.path(),'utf8'))
   assert.equal(report.aprovadas,count)
   return report.verificacoes
  }
  assert.deepEqual(await exercise(3),['Espera','Resultados','BINGO'].map(cena=>({cena,erro:null})))
  await page.route('**/bichos/16.png',route=>route.fulfill({status:404}))
  const failedScenes=await exercise(1)
  assert.equal(failedScenes[0].erro,null)
  for(const item of failedScenes.slice(1))assert.match(item.erro,/16\.png/)
  await page.unroute('**/bichos/16.png')
  await page.goBack()
  await page.locator('#scene-label').waitFor()
  assert.equal(await page.locator('#trial-screen iframe').count(),0)
  assert.equal((await (await fetch(base+'/api/state')).json()).Mode,'auto')
  await page.setViewportSize({width:1366,height:768})
  console.log('Menu compacto, ensaio local, ilustração ausente e relatório JSON OK')
  await page.goto(base+'/tv?ensaio=espera')
  await page.waitForSelector('.rank')
  assert.equal(await page.locator('.rank').count(),5)
  assert.equal(await page.locator('.daily').count(),4)
  assert.match(await page.innerText('#period'),/Base local/)
  assert.doesNotMatch(await page.innerText('body'),/@palpitesdoxerifaojb/i)
  assert.equal(await page.locator('.next img').count(),0)
  if(clip){
   await page.waitForFunction(()=>document.querySelector('video').currentTime>.2)
   await page.evaluate(()=>{window.player=document.querySelector('video');window.n=player.currentTime})
   await delay(1250)
   assert.ok(await page.evaluate(()=>player===document.querySelector('video')&&player.loop&&player.muted&&player.currentTime>n+.25))
  }
  for(const [width,height] of [[1366,768],[1920,1080],[800,450]]){
   await page.setViewportSize({width,height})
   const bad=await page.evaluate(()=>Array.from(document.querySelectorAll('.daily b,.daily small,.rank,.count,#round-title,#firsts')).filter(el=>el.scrollWidth>el.clientWidth+2).map(el=>el.textContent))
   assert.deepEqual(bad,[])
  }
  await page.setViewportSize({width:1366,height:768})
  const save=async name=>{if(shots)await page.screenshot({path:path.join(shots,name+'.png')})}
  await save('espera-rio')
  await page.waitForFunction(()=>document.querySelector('#region').textContent==='LOOK',null,{timeout:13000})
  assert.equal(await page.locator('.rank').count(),5)
  if(clip)assert.ok(await page.evaluate(()=>player===document.querySelector('video')&&!player.paused&&!player.error&&player.played.end(0)>4))
  await save('espera-look')
  await page.goto(base+'/tv?ensaio=resultados')
  await page.waitForSelector('.pair-row')
  assert.equal(await page.locator('.pair-row').count(),14)
  await save('apuracao')
  await page.goto(base+'/tv?ensaio=bingo')
  await page.waitForSelector('#win:not([hidden])')
  assert.match(await page.innerText('#win'),/1º prêmio/i)

  // O OBS usa a mesma página de resultados, que deve se recuperar sem recarregar.
  const liveRound={Name:'PT',Time:'14:20',Day:initial.Day,Source:'Canal'}
  const live={...initial,Now:Date.parse(initial.Day+'T13:00:00-03:00'),Scene:'resultados',Stage:'Apuração',Focus:liveRound,Pair:null,
   Results:[{...liveRound,Prize:1,Number:'4034',Group:9,Origin:'OCR',At:initial.Now}]}
  const seventh={...liveRound,Prize:7,Number:'356',Group:14,Origin:'OCR',At:initial.Now+1}
  await page.goto('about:blank')
  let requests=0,stalled
  const stallOnce=route=>{
   requests++
   if(requests===2){stalled=route;return}
   return route.fulfill({json:requests===1?live:{...live,Results:[...live.Results,seventh]}})
  }
  await page.route('**/api/state',stallOnce)
  try{
   await page.goto(base+'/resultados')
   await page.locator('#board').getByText('4034',{exact:true}).waitFor()
   await page.locator('#board').getByText('Em apuração',{exact:true}).waitFor()
   await page.locator('#board').getByText('356',{exact:true}).waitFor({timeout:10000})
   assert.ok(requests>=3)
  }finally{
   if(stalled)await stalled.abort().catch(()=>{})
   await page.unroute('**/api/state',stallOnce)
  }
  console.log('Placar recebe novo prêmio automaticamente após consulta travada')

  const laterRound={...liveRound,Name:'LOOK 14',Time:'14:23'}
  const beforePair={...live,Now:Date.parse(initial.Day+'T14:19:00-03:00'),
    Stage:'Preparação',Focus:laterRound,Pair:liveRound,Results:[]}
  beforePair.Schedule=[liveRound,laterRound]
  beforePair.Partners={[initial.Day+'/PT']:initial.Day+'/LOOK 14',[initial.Day+'/LOOK 14']:initial.Day+'/PT'}
  const pairedCountdown=route=>route.fulfill({json:beforePair})
  await page.route('**/api/state',pairedCountdown)
  try {
    await page.goto(base+'/resultados')
    await page.getByText('Começa em 00:01:00',{exact:true}).waitFor()
    await page.goto(base+'/#mesa')
    await page.locator('#schedule').getByText('PT + LOOK',{exact:true}).waitFor()
    assert.equal(await page.locator('#schedule .slot').count(),1)
    assert.equal(await page.innerText('#schedule time'),'14:20 / 14:23')
    assert.match(await page.innerText('#scene-label'),/PT \+ LOOK/)
    await page.goto(base+'/tv?rodada=LOOK%2014')
    await page.waitForSelector('.pair-card')
    assert.equal(await page.locator('.pair-row').count(),14)
  } finally {
    await page.unroute('**/api/state',pairedCountdown)
  }

  const guess={ID:1,Kind:'Grupo',Value:'14',Slot:''}
  const numeric={ID:2,Kind:'Dezena',Value:'53',Slot:''}
  const one={Day:initial.Day,Name:'PTM',Time:'11:20',Prize:1,Group:11,Number:'5042',At:initial.Now}
  const two={...one,Prize:2,Group:14,Number:'7953'}
  const mock={...initial,Scene:'espera',Results:[two,one],
   Hits:[{Result:two,Guess:guess,Bingo:true},{Result:two,Guess:numeric,Bingo:false}],Guesses:[guess,numeric]}
  const delayed={Public:[12,16,22,24,17].map((Group,i)=>({Group,Days:[8,5,5,5,1][i]}))}
  mock.Delays={Rio:delayed,LOOK:delayed}
  await page.route('**/api/state',route=>route.fulfill({json:mock}))
  await page.goto(base+'/tv')
  await page.waitForSelector('.daily')
  assert.equal(await page.locator('.daily').count(),1)
  assert.match(await page.innerText('#firsts'),/Cavalo/)
  assert.match(await page.innerText('#period'),/Bicho Certo/)
  assert.equal(await page.locator('.rank').count(),5)
  assert.match(await page.locator('.rank').first().innerText(),/Elefante.*8\s*dias/is)
  assert.match(await page.locator('.rank').last().innerText(),/Macaco.*1\s*dia$/is)
  await save('bicho-certo')
  assert.doesNotMatch(await page.innerText('#waiting'),/Gato|5042|7953/i)
  assert.match(await page.innerText('#foot'),/Palpites\s+•\s+Gato$/)
  assert.doesNotMatch(await page.innerText('footer'),/BINGO|ACERTO/i)
  assert.equal(await page.locator('#win').isVisible(),false)
  mock.Visual={...mock.Visual,Paused:true}
  await page.getByText('Exibição pausada',{exact:true}).waitFor()
  assert.equal(await page.locator('#foot').isVisible(),false)
  assert.equal(await page.locator('.footer-results').isVisible(),false)
  mock.Visual.Paused=false
  await page.locator('#foot').waitFor()
  assert.equal(await page.locator('.footer-results').isVisible(),true)
  mock.Guesses=[]
  await page.locator('#foot').waitFor({state:'hidden'})
  const ticker=page.locator('#first-prize-ticker')
  const tickerNumbers=ticker.locator('.ticker-list:not(.ticker-copy) b')
  assert.deepEqual(await tickerNumbers.allTextContents(),['5042'])
  assert.doesNotMatch(await page.innerText('footer'),/Horário de Brasília|KYARA\s*\/\s*STUDIO|7953/)
  const earlier=['PPT','LOOK 09','LOOK 11','PT','LOOK 14','PTV','LOOK 16'].map((Name,i)=>({
   ...one,Name,Time:['09:20','09:20','11:20','14:20','14:20','16:20','16:20'][i],
   Number:String(616+i).padStart(4,'0'),At:initial.Now-100-i,
  }))
  const yesterday=new Date(Date.parse(initial.Day+'T12:00:00Z')-86400000).toISOString().slice(0,10)
  mock.Results=[two,one,...earlier,{...one,Day:yesterday,Number:'9999'}]
  await page.locator('#first-prize-ticker.rolling').waitFor()
  assert.deepEqual(await tickerNumbers.allTextContents(),['5042',...earlier.map(r=>r.Number)])
  assert.equal(await ticker.locator('.ticker-copy').getAttribute('aria-hidden'),'true')
  await page.evaluate(()=>{window.tickerTrack=document.querySelector('.ticker-track')})
  await page.waitForFunction(()=>window.tickerTrack===document.querySelector('.ticker-track')&&
   window.tickerTrack.getAnimations().some(animation=>animation.currentTime>900))
  await save('faixa-primeiros-premios')
  mock.Results=[two,{...one,Number:'0042',At:initial.Now+1},...earlier]
  await page.waitForFunction(()=>document.querySelector('.ticker-list b')?.textContent==='0042')
  assert.equal(await tickerNumbers.count(),8)
  mock.Day=new Date(Date.parse(initial.Day+'T12:00:00Z')+86400000).toISOString().slice(0,10)
  await ticker.getByText('Aguardando o primeiro prêmio de hoje').waitFor()
  assert.equal(await tickerNumbers.count(),0)
  mock.Day=initial.Day
  mock.Results=[two,one]
  mock.Guesses=[guess,numeric]
  await page.goto(base+'/#palpites')
  await page.locator('#pick-inspection summary').click()
  await page.locator('#picks').getByText('Acerto · PTM · 2º prêmio').waitFor()
  assert.doesNotMatch(await page.innerText('#picks'),/BINGO/i)
  await page.locator('#pick-filter').selectOption('hit')
  assert.equal(await page.locator('.pick-item').count(),1)
  await page.locator('#pick-filter').selectOption('bingo')
  assert.equal(await page.locator('.pick-item').count(),0)
  await page.unroute('**/api/state')
  await page.locator('#pick-filter').selectOption('all')
  await page.locator('#pick-manual summary').click()
  await page.locator('#animals button[data-group="08"]').click()
  await page.locator('#animals button[data-group="15"]').click()
  await page.getByRole('button',{name:'Salvar 2 palpites'}).click()
  await page.locator('#picks').getByText('Camelo',{exact:true}).waitFor()
  await page.locator('#picks').getByText('Jacaré',{exact:true}).waitFor()
  assert.equal(await page.locator('#animals button[data-group="15"]').isDisabled(),true)
  await page.locator('#kind').selectOption('Milhar')
  await page.locator('#number').fill('0073')
  await page.getByRole('button',{name:'Salvar palpite',exact:true}).click()
  await page.locator('#picks').getByText('0073',{exact:true}).waitFor()
  await page.locator('#pick-filter').selectOption('number')
  assert.equal(await page.locator('.pick-item').count(),1)
  await page.locator('#pick-filter').selectOption('group')
  assert.equal(await page.locator('.pick-item').count(),2)
  await page.locator('#pick-filter').selectOption('all')
  const editor=page.locator('#guess-sheet')
  await editor.fill('0784\n087\nGrupo 22\n02 + 22\nLOOK 09:20 6307')
  await page.locator('#pick-save-status').getByText('Lista salva e atualizada na saída.').waitFor()
  await waitState(s=>s.Guesses.length===5)
  const saved=(await (await fetch(base+'/api/state')).json()).Guesses
  assert.deepEqual(saved.map(g=>g.Value),['0784','087','22','02-22','6307'])
  assert.equal(saved.at(-1).Slot,'LOOK 09')
  assert.equal(await page.locator('.pick-preview-row').count(),5)
  assert.match(await page.locator('.pick-preview-row').nth(3).innerText(),/Dupla de dezenas.*02 · 22/s)
  await page.locator('#pick-files').setInputFiles({name:'palpites.txt',mimeType:'text/plain',buffer:Buffer.from('0784\n5102\nlinha de título')})
  await page.locator('#pick-save-status').getByText(/Importação concluída/).waitFor()
  await waitState(s=>s.Guesses.length===6)
  await page.locator('#pick-undo').click()
  await waitState(s=>s.Guesses.length===5)
  assert.deepEqual((await (await fetch(base+'/api/state')).json()).Guesses,saved)
  await page.reload()
  await page.waitForFunction(()=>document.querySelector('#guess-sheet').value.includes('LOOK 09 6307'))
  console.log('Meus Palpites · edição automática, importação TXT, desfazer, prévia e recarga OK')

  // Texto longo da aba de referência: só modalidades e destinos seguem à saída.
  const originalSheet=(await (await fetch(base+'/api/state')).json()).Picks
  await editor.fill('Ainda escrevendo o roteiro')
  await page.locator('#pick-save-status').getByText(/lista anterior foi preservada/).waitFor()
  await page.locator('#pick-undo').click()
  assert.equal(await editor.inputValue(),originalSheet.Text)
  await editor.fill('Roteiro do dia 28/12/2026\nSempre apresentar com novas palavras.\nPIX 1234\n'+originalSheet.Text+'\nTG 01-08-25\nDupla de passe 02-22\nMilhar e centena 1234\n\nLOOK\nDezenas\n10 11')
  await waitState(s=>s.Guesses.length===11)
  await page.waitForFunction(()=>document.querySelectorAll('.pick-preview-row').length===11)
  assert.equal(await page.locator('.pick-preview-row').count(),11)
  assert.doesNotMatch(await page.locator('#pick-preview').innerText(),/Roteiro|Sempre|PIX/)
  await page.locator('#pick-inspection summary').click()
  await page.locator('#pick-round-filter').selectOption({label:'LOOK'})
  assert.equal(await page.locator('.pick-item').count(),2)
  await page.locator('#pick-round-filter').selectOption('')
  await page.locator('#pick-inspection summary').click()
  const outputPages=await page.evaluate(async()=>{
   const {picksPage}=await import('/core.js')
   const data={Focus:{Name:'PT',Time:'14:20'},Guesses:[...Array.from({length:8},(_,i)=>({Kind:'Dezena',Value:String(i).padStart(2,'0')})),{Kind:'Dezena',Value:'22',Game:'RIO'},{Kind:'Dezena',Value:'99',Game:'LOOK'}]}
   return [0,12000,24000].map(Now=>picksPage({...data,Now}))
  })
  assert.deepEqual(outputPages.map(p=>p.values.length),[4,4,1])
  assert.deepEqual(outputPages[2].values,['22'])
  await page.locator('#pick-undo').click()
  await waitState(s=>s.Guesses.length===5)
  const baseline=await (await fetch(base+'/api/state')).json()
  const second=await page.context().newPage()
  second.on('pageerror',e=>errors.push(e.message))
  await second.route('**/api/state',route=>route.fulfill({json:baseline}))
  await second.goto(base+'/#palpites')
  await second.waitForFunction(()=>document.querySelector('#guess-sheet').value.includes('6307'))
  await editor.fill(baseline.Picks.Text+'\n1111')
  await waitState(s=>s.Guesses.some(g=>g.Value==='1111'))
  let releaseMerge,mergeStarted
  const mergeReady=new Promise(resolve=>{mergeStarted=resolve})
  const mergeWait=new Promise(resolve=>{releaseMerge=resolve})
  let firstMerge=true
  await second.route('**/api/action',async route=>{
   if(route.request().postDataJSON()?.Op==='guess-sheet'&&firstMerge){
    firstMerge=false
    const response=await route.fetch()
    mergeStarted()
    await mergeWait
    await route.fulfill({response})
   }else await route.continue()
  })
  await second.locator('#guess-sheet').fill(baseline.Picks.Text+'\n2222')
  await mergeReady
  await second.locator('#guess-sheet').fill(baseline.Picks.Text+'\n3333')
  releaseMerge()
  await waitState(s=>{
   const g=s.Guesses
   return g.length===7&&g.some(x=>x.Value==='1111')&&g.some(x=>x.Value==='3333')&&!g.some(x=>x.Value==='2222')
  })
  await second.locator('#pick-save-status').getByText(/reunidas automaticamente/).waitFor()
  await second.unroute('**/api/state')
  await second.close()
  await page.waitForFunction(()=>document.querySelector('#guess-sheet').value.includes('3333'))

  // Falha de rede e recarregamento não descartam o rascunho local.
  const merged=await (await fetch(base+'/api/state')).json()
  await page.route('**/api/action',route=>route.abort('failed'))
  await editor.fill(merged.Picks.Text+'\n4444')
  await page.waitForFunction(()=>Object.keys(localStorage).some(k=>k.startsWith('kyara3:palpites:rascunho:')&&localStorage.getItem(k).includes('4444')))
  await page.reload()
  await page.waitForFunction(()=>document.querySelector('#guess-sheet').value.includes('4444'))
  await page.unroute('**/api/action')
  await waitState(s=>s.Guesses.some(g=>g.Value==='4444'))
  await page.locator('.pick-history summary').click()
  await page.locator(`[data-pick-restore="${originalSheet.Revision}"]`).first().click()
  await waitState(s=>s.Guesses.length===5)
  assert.deepEqual((await (await fetch(base+'/api/state')).json()).Guesses,saved)
  console.log('Meus Palpites · texto livre, combinações, duas janelas, rascunho e restauração aprovados')

  const silentWav=Buffer.alloc(16044)
  silentWav.write('RIFF',0);silentWav.writeUInt32LE(16036,4);silentWav.write('WAVEfmt ',8)
  silentWav.writeUInt32LE(16,16);silentWav.writeUInt16LE(1,20);silentWav.writeUInt16LE(1,22)
  silentWav.writeUInt32LE(8000,24);silentWav.writeUInt32LE(16000,28);silentWav.writeUInt16LE(2,32)
  silentWav.writeUInt16LE(16,34);silentWav.write('data',36);silentWav.writeUInt32LE(16000,40)
  await page.locator('nav [data-go="ajustes"]').click()
  await page.locator('#music-file').setInputFiles({name:'Ensaio de áudio.wav',mimeType:'audio/wav',buffer:silentWav})
  await page.getByRole('button',{name:'Adicionar faixa'}).click()
  await page.locator('#music-track').getByText('Ensaio de áudio.wav').waitFor()
  assert.equal(await page.locator('#music-enabled').isChecked(),false)
  await page.locator('#music-listen').click()
  await page.waitForFunction(()=>document.querySelector('#music-preview').currentTime>.1)
  await page.locator('#music-enabled').check()
  await page.locator('#music-volume').fill('37')
  await page.locator('#music-save').click()
  await page.locator('#toast').getByText('Áudio salvo').waitFor()
  const configured=(await (await fetch(base+'/api/state')).json()).Music
  assert.ok(configured.Enabled)
  assert.equal(configured.Volume,37)
  await checkPreparation(page,configured,waitingClip)
  await page.locator('#music-file').setInputFiles({name:'Incompleto.wav',mimeType:'audio/wav',buffer:silentWav.subarray(0,12)})
  const rejectedTrack=page.waitForResponse(r=>r.url().startsWith(base+'/api/musica?'))
  await page.getByRole('button',{name:'Adicionar faixa'}).click()
  assert.equal((await rejectedTrack).status(),415)
  assert.deepEqual((await (await fetch(base+'/api/state')).json()).Music,configured)
  await page.goto(base+'/espera')
  await page.waitForSelector('#waiting:not([hidden])')
  assert.equal(await page.locator('#wait-music').evaluate(el=>el.hasAttribute('src')),false)
  const obs=await browser.newPage()
  await obs.addInitScript(()=>{window.obsstudio={}})
  await obs.route('**/api/state',route=>route.fulfill({json:{...mock,Scene:mock.Scene,Music:configured}}))
  await obs.goto(base+'/tv')
  await obs.waitForFunction(()=>document.querySelector('#wait-music').currentTime>.1)
  assert.equal(await obs.locator('#wait-music').evaluate(el=>el.volume),.37)
  mock.Scene='resultados'
  await obs.waitForFunction(()=>document.querySelector('#wait-music').paused)
  mock.Scene='espera'
  await obs.waitForFunction(()=>!document.querySelector('#wait-music').paused)
  await obs.evaluate(()=>window.dispatchEvent(new CustomEvent('obsSourceActiveChanged',{detail:{active:false}})))
  assert.equal(await obs.locator('#wait-music').evaluate(el=>el.paused),true)
  await obs.close()
  await page.goto(base+'/#ajustes')
  await checkStaleTrack(page,context,silentWav)
  await page.locator('#music-remove').click()
  await page.locator('#music-track').getByText('Nenhuma faixa adicionada').waitFor()
  await page.locator('nav [data-go="agenda"]').click()
  await page.setViewportSize({width:390,height:844})
  await page.click('#plan-tomorrow')
  const planDay=await page.inputValue('#which')
  assert.notEqual(planDay,initial.Day)
  await page.fill('#plan-search','PPT')
  assert.equal(await page.locator('#list .plan-group').count(),1)
  assert.equal(await page.locator('#list .plan-slot').count(),2)
  const downloadPlan=async()=>{
   const saving=page.waitForEvent('download')
   await page.click('#export-plan')
   const result=await saving
   assert.equal(result.suggestedFilename(),'KYARA-AGENDA-'+planDay+'.ics')
   const ics=fs.readFileSync(await result.path(),'utf8')
   assert.ok(ics.endsWith('END:VCALENDAR\r\n'))
   assert.ok(ics.split('\r\n').every(line=>Buffer.byteLength(line)<=75))
   return ics.replace(/\r\n /g,'')
  }
  const planned=await downloadPlan()
  assert.equal(planned.match(/BEGIN:VEVENT/g).length,1)
  assert.ok(planned.includes('DTSTART:'+planDay.replaceAll('-','')+'T122000Z'))
  assert.ok(planned.includes('PPT')&&planned.includes('LOOK 09'))
  assert.ok(!planned.includes('VALARM'))
  await page.check('#plan-alarm')
  assert.match(await downloadPlan(),/TRIGGER:-PT10M/)
  const editPPT=page.locator('[data-edit-slot$="/PPT"]')
  await editPPT.click()
  assert.equal(await page.inputValue('#hour'),'09:20')
  assert.ok(await page.locator('#plan').evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight))
  await page.fill('#hour','09:25')
  // Outra janela altera a rodada enquanto a primeira ainda tem um rascunho.
  const changedSlot=await fetch(base+'/api/action',{method:'POST',headers:{'Content-Type':'application/json',Origin:base},
   body:JSON.stringify({Op:'slot',Slot:{Day:planDay,Name:'PPT',Time:'09:22'}})})
  assert.equal(changedSlot.status,200)
  await page.locator('#plan-note.warning').waitFor()
  assert.ok(await page.isDisabled('#plan button'))
  assert.equal(await page.inputValue('#hour'),'09:25')
  await page.click('#plan-cancel')
  await editPPT.click()
  assert.equal(await page.inputValue('#hour'),'09:22')
  await page.fill('#hour','09:24')
  await page.click('#plan button')
  await page.locator('#list time').getByText('09:24',{exact:true}).waitFor()
  await editPPT.click()
  page.once('dialog',dialog=>dialog.accept())
  await page.click('#remove-plan')
  await page.locator('#plan-editor').waitFor({state:'hidden'})
  assert.equal(await editPPT.textContent(),'Ajustar')
  await page.click('#plan-today')
  await page.click('#plan-new')
  assert.ok(await page.isVisible('#name'))
  assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth))
  await page.setViewportSize({width:1366,height:768})
  console.log('Agenda móvel, duplas, calendário, edição em duas janelas e remoção do ajuste OK')
  await page.fill('#name','ENSAIO')
  await page.fill('#hour','00:00')
  await page.click('#plan button')
  await page.locator('#list').getByText(/ENSAIO/).first().waitFor()
  await page.locator('nav [data-go="resultados"]').click()
  const keyToday=(await (await fetch(base+'/api/state')).json()).Day+'/ENSAIO'
  await page.selectOption('#round',keyToday)
  await page.fill('#value','0044')
  await page.click('#publish button')
  await page.locator('#history').getByText('0044',{exact:true}).waitFor()
  await page.locator('#history button[data-edit="1"]').first().click()
  assert.equal(await page.inputValue('#value'),'0044')
  assert.ok(await page.isDisabled('#publish button'))
  await page.check('#replace')
  await page.selectOption('#prize','2')
  assert.ok(!await page.isChecked('#replace'))
  assert.equal(await page.inputValue('#value'),'')
  await page.selectOption('#prize','1')
  await page.fill('#value','0064')
  await page.check('#replace')
  await page.click('#publish button')
  await page.locator('#history').getByText('0064',{exact:true}).waitFor()
  await page.fill('#result-query','leao')
  await page.locator('#history').getByText('16 · Leão',{exact:true}).waitFor()
  const yesterdayURL='**/api/resultados/ontem'
  await page.route(yesterdayURL,route=>route.fulfill({status:503}))
  await page.click('#yesterday')
  await page.locator('#history').getByText(/Falha ao consultar/).waitFor()
  assert.ok(await page.isDisabled('#result-export'))
  await page.unroute(yesterdayURL)
  const archiveDate='2026-12-30'
  const archived={Name:'LOOK 23',Time:'23:20',Prize:1,Number:'0044',Group:11,Origin:'OCR'}
  await page.route(yesterdayURL,route=>route.fulfill({json:{Day:archiveDate,Results:[
   archived,{...archived,Name:'PTN',Time:'18:20',Number:'0053',Group:14}
  ]}}))
  await page.click('#refresh-archive')
  await page.locator('#history').getByText('0044',{exact:true}).waitFor()
  assert.ok(!await page.isVisible('#publish'))
  assert.equal(await page.locator('#history button').count(),0)
  assert.equal(await page.locator('.prize-card').count(),2)
  await page.selectOption('#result-round','LOOK 23')
  assert.equal(await page.locator('.prize-row').count(),1)
  const archivedDownload=page.waitForEvent('download')
  await page.click('#result-export')
  const archiveFile=await archivedDownload
  assert.equal(archiveFile.suggestedFilename(),'KYARA-RESULTADOS-'+archiveDate+'.json')
  const archiveJSON=JSON.parse(fs.readFileSync(await archiveFile.path(),'utf8'))
  assert.deepEqual(archiveJSON,{data:archiveDate,resultados:[
   {rodada:'LOOK 23',horario:'23:20',premio:1,numero:'0044',grupo:11,animal:'Cavalo',origem:'OCR'}
  ]})
  await page.unroute(yesterdayURL)
  await page.click('#today')
  await page.locator('#history').getByText('0064',{exact:true}).waitFor()
  assert.ok(!await page.isChecked('#replace'))
  console.log('Resultados de hoje e ontem, correção, recuperação de falha, busca e exportação filtrada OK')
  assert.deepEqual(errors,[])
  console.log('Palpites em lote, filtros, faixa local, volume e pausa na apuração OK')
  await require('./video_map.cjs')(context, base)
  console.log('Faixa do Programa: primeiros prêmios do dia, passagem contínua, correção e virada de data OK')
  console.log('Mesa automática, alternância, 1º prêmio, BINGO, 14 posições e três tamanhos OK')
  if(clip)console.log('WebM de espera com reprodução contínua e repetição OK')
 }finally{
  if(browser)await browser.close()
  if(server.exitCode===null){
   const end=new Promise(resolve=>server.once('exit',resolve))
   server.kill()
   await end
  }
  fs.rmSync(home,{recursive:true,force:true,maxRetries:4})
 }
}
test().catch(err=>{console.error(err);process.exitCode=1})
