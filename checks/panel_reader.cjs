// O teste usa a captura estática de reprise e isola os envios da central real.
const assert=require('node:assert/strict')
const path=require('node:path')
module.exports=async function testReader(context,base,initial){
 const page=await context.newPage(),errors=[],posts=[]
 page.setDefaultTimeout(7500)
 page.on('pageerror',e=>errors.push(e.message))
 const original=[.1,.1,.8,.8]
 const data={...initial,Settings:{...initial.Settings,Crop:original},
  Status:{...initial.Status,reader:initial.Settings.Channel,youtube:'Prévia indisponível · aguardando novo quadro'}}
 const frame=page.locator('#frame')
 let down=false,fail=true,frameReady=false,source=path.join(__dirname,'fixtures/reprise/federal-look-20261223.png')
 const message=text=>page.locator('#crop-state').filter({hasText:text}).waitFor()
 const bounds=async()=>frame.boundingBox()
 const disabled=async ids=>{for(const id of ids)assert.ok(await page.isDisabled('#'+id),id)}
 try{
  await page.route('**/api/state',route=>down?route.abort():route.fulfill({json:data}))
  await page.route('**/frame.jpg?*',route=>frameReady?route.fulfill({
   contentType:'image/png',path:source}):route.fulfill({status:404}))
  await page.route('**/api/action',route=>{
   const body=route.request().postDataJSON()
   posts.push(body)
   if(fail)return route.fulfill({status:409,body:'O perfil está indisponível.'})
   data.Settings={...data.Settings,Crop:body.Settings.Crop}
   return route.fulfill({json:data})
  })
  await page.goto(base+'/#leitor')
  const channel=page.locator('#health')
  await channel.getByText(data.Status.youtube,{exact:true}).waitFor()
  assert.equal(await page.isVisible('#video'),false)
  // O JPEG volta antes do rótulo de estado. A prévia deve reaparecer enquanto
  // /api/state ainda responde com o rótulo anterior, inclusive após outra consulta.
  frameReady=true
  await page.waitForSelector('#video:not([hidden])',{timeout:2800})
  await channel.getByText('Ao vivo · quadro atual',{exact:true}).waitFor()
  await page.waitForResponse(r=>r.url()===base+'/api/state'&&r.request().frame()===page.mainFrame())
  assert.ok(await page.isVisible('#video'))
  data.Status.youtube='Ao vivo · Ensaio'
  assert.equal(await page.textContent('#reader-resolution'),'640 × 360 px')
  assert.equal(await page.textContent('#crop-size'),'512 × 288 px')
  await disabled(['retry'])
  assert.match(await page.textContent('#retry'),/ensaio local/)
  data.Status.startup='Ativado'
  await page.waitForSelector('#retry:enabled')
  for(const width of [1366,1024,901,768,390,320]){
   await page.setViewportSize({width,height:850})
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Leitor excedeu '+width+' px')
   const b=await bounds()
   assert.ok(Math.abs(b.width/b.height-16/9)<.01)
  }
  await page.setViewportSize({width:1280,height:850})
  await page.click('#resetcrop')
  await message('não confirmou')
  assert.deepEqual(posts[0].ExpectedCrop,original)
  assert.deepEqual(posts[0].Settings.Crop,[0,0,0,0])
  assert.ok(await page.isVisible('#box'))
  assert.equal(await page.inputValue('#crop-w'),'80')
  await frame.scrollIntoViewIfNeeded()
  const b=await bounds()
  await page.mouse.move(b.x+20,b.y+20)
  await page.mouse.down()
  await page.mouse.move(b.x+25,b.y+25)
  await page.mouse.up()
  await message('pelo menos 3%')
  await disabled(['crop'])
  await page.click('#crop-cancel')
  await page.fill('#crop-x','30')
  await message('ultrapassa')
  await disabled(['crop'])
  await page.fill('#crop-w','60')
  await page.waitForSelector('#crop:enabled')
  await page.mouse.move(b.x+20,b.y+20)
  await page.mouse.down()
  await page.mouse.move(b.x+25,b.y+25)
  await page.mouse.up()
  await message('Edição anterior preservada')
  assert.equal(await page.inputValue('#crop-w'),'60')
  assert.ok(await page.isEnabled('#crop'))
  // Alterar apenas a largura não pode arredondar as demais coordenadas.
  const precise=[.05049124,.1,.9,.8]
  data.Settings={...data.Settings,Crop:precise}
  await message('outra janela')
  await disabled(['crop','resetcrop','crop-w'])
  assert.equal(await page.inputValue('#crop-w'),'60')
  await page.click('#crop-cancel')
  assert.equal(await page.inputValue('#crop-w'),'90')
  await page.fill('#crop-w','70')
  down=true
  await message('Central desconectada')
  assert.equal(await page.isVisible('#video'),false)
  await disabled(['crop','resetcrop','retry','crop-w'])
  down=false
  await page.waitForSelector('#crop:enabled')
  assert.equal(await page.inputValue('#crop-w'),'70')
  fail=false
  await page.click('#crop')
  await message('recorte salvo')
  assert.deepEqual(posts[1],{Op:'crop',CaptureID:initial.CaptureID,PreviewID:initial.PreviewID,
   ExpectedCrop:precise,Settings:{Crop:[precise[0],.1,.7,.8]}})
  await disabled(['crop'])
  await page.click('#resetcrop')
  await message('usa o quadro inteiro')
  assert.ok(!await page.isVisible('#box'))
  await disabled(['crop','resetcrop'])
  // Uma troca de captura durante o gesto descarta também o rascunho anterior.
  await page.fill('#crop-h','85')
  await frame.scrollIntoViewIfNeeded()
  const rect=await bounds()
  await page.mouse.move(rect.x+20,rect.y+20)
  await page.mouse.down()
  await page.mouse.move(rect.x+200,rect.y+150)
  await page.waitForSelector('#box:not([hidden])')
  source=path.join(__dirname,'../web/bichos/01.png')
  data.PreviewID='b'.repeat(32)
  await page.waitForRequest(r=>r.url().includes('previa='+data.PreviewID))
  await page.mouse.up()
  await page.waitForSelector('#crop-h:enabled')
  assert.equal(await page.inputValue('#crop-h'),'100')
  assert.equal(await page.textContent('#reader-resolution'),'256 × 246 px')
  const other=await bounds()
  assert.ok(Math.abs(other.width/other.height-256/246)<.01)
  await disabled(['crop'])
  const restricted='Consulta ao YouTube restrita · próxima tentativa em 15 s'
  data.Status.youtube=restricted
  await channel.locator('.warn').getByText(restricted,{exact:true}).waitFor()
  await page.locator('#status .st.fail').getByText(restricted,{exact:true}).waitFor({state:'attached'})
  assert.equal(posts.length,3)
  assert.deepEqual(errors,[])
  console.log('Leitor · recuperação antes do estado, recorte, gravação, conflito e troca de captura OK')
 }finally{await page.close()}
}
