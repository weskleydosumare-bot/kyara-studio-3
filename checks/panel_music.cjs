const assert=require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')

// O perfil descartável da suíte começa sem faixa. Os dois painéis usam a mesma central.
module.exports=async function testPanelMusic(context,base,initial){
 const current=async()=>(await fetch(base+'/api/state')).json()
 assert.equal((await current()).Music.ID,'')
 const a=await context.newPage(), b=await context.newPage(), errors=[]
 const buffer=fs.readFileSync(path.join(__dirname,'../web/bingo.wav'))
 const choose=async(page,name)=>{
  await page.locator('#music-file').setInputFiles({name,mimeType:'audio/wav',buffer})
  await page.waitForSelector('#music-upload button:enabled')
  assert.match(await page.textContent('#music-info'),/WAV.*\d.* s/)
 }
 const upload=async(page,name,id)=>{
  await choose(page,name)
  const sent=page.waitForRequest('**/api/musica?*')
  await page.click('#music-upload button')
  assert.equal(new URL((await sent).url()).searchParams.get('esperado'),id)
  await page.locator('#music-track').getByText(name).waitFor()
 }
 const save=async(page,level)=>{
  await page.fill('#music-volume',String(level))
  await page.click('#music-save')
  await page.waitForSelector('#music-state[data-state=ready]',{state:'attached'})
 }
 try{
  for(const page of [a,b]){
   page.setDefaultTimeout(7000)
   page.on('pageerror',e=>errors.push(e.message))
   await page.goto(base+'/#ajustes')
   await page.waitForSelector('#music-file:enabled')
  }
  await upload(a,'Primeira.wav','')
  assert.match(await a.textContent('#music-info'),/^WAV.*\d.* s/)
  const first=(await current()).Music
  await b.locator('#music-track').getByText(first.Name).waitFor()
  // Um cabeçalho WAV sem áudio não deve substituir a faixa existente.
  await a.locator('#music-file').setInputFiles({name:'Inválida.wav',mimeType:'audio/wav',buffer:buffer.subarray(0,12)})
  await a.waitForSelector('#music-state[data-state=error]')
  assert.ok(await a.isDisabled('#music-upload button'))
  assert.equal((await current()).Music.ID,first.ID)
  await a.click('#music-reload')
  await a.locator('#music-preview').evaluate(el=>{el.muted=true})
  await a.route('**/media/musica?*',route=>route.abort(),{times:1})
  await a.click('#music-listen')
  await a.waitForSelector('#music-state[data-state=error]')
  assert.equal(await a.getAttribute('#music-preview','src'),null)
  await a.click('#music-listen')
  await a.waitForFunction(()=>document.querySelector('#music-preview').currentTime>0)

  await a.fill('#music-volume','37')
  await a.waitForSelector('#music-state[data-state=changed]')
  await a.fill('#music-volume',String(first.Volume))
  assert.ok(await a.isDisabled('#music-save'))
  await a.fill('#music-volume','37')
  await save(b,42)
  await a.waitForSelector('#music-state[data-state=conflict]')
  assert.equal(await a.inputValue('#music-volume'),'37')
  assert.ok(await a.isDisabled('#music-save')&&await a.isDisabled('#music-remove'))
  await a.click('#music-reload')
  assert.equal(await a.inputValue('#music-volume'),'42')

  // A faixa muda depois da consulta e antes do POST da primeira janela.
  const before=await current()
  await a.route('**/api/state',route=>route.fulfill({json:before}))
  await a.check('#music-enabled')
  await a.fill('#music-volume','71')
  await upload(b,'Segunda.wav',first.ID)
  const rejected=a.waitForResponse(r=>r.url()===base+'/api/action'&&r.request().postDataJSON()?.Op==='music')
  await a.click('#music-save')
  const response=await rejected
  assert.equal(response.status(),409)
  assert.deepEqual(response.request().postDataJSON().ExpectedMusic,{ID:first.ID,Volume:42,Enabled:false})
  const second=(await current()).Music
  assert.equal(second.Volume,42)
  assert.equal(second.Enabled,false)
  assert.notEqual(second.ID,first.ID)
  await a.unroute('**/api/state')
  await a.waitForSelector('#music-state[data-state=conflict]')
  assert.equal(await a.getAttribute('#music-preview','src'),null)
  await a.click('#music-reload')
  assert.equal(await a.textContent('#music-track'),'Segunda.wav')
  assert.equal(await a.isChecked('#music-enabled'),false)
  assert.equal(await a.inputValue('#music-volume'),'42')

  if(initial.Music.Volume!==42)await save(a,initial.Music.Volume)
  const removal=a.waitForRequest(r=>r.url()===base+'/api/action'&&r.postDataJSON()?.Op==='remove-music')
  await a.click('#music-remove')
  assert.deepEqual((await removal).postDataJSON().ExpectedMusic,{ID:second.ID,Volume:initial.Music.Volume,Enabled:false})
  await a.locator('#music-track').getByText('Nenhuma faixa adicionada').waitFor()
  assert.deepEqual(errors,[])
  console.log('Música · leitura local, recuperação da prévia, conflito de volume e troca entre janelas OK')
 }finally{await Promise.all([a.close(),b.close()])}
}
