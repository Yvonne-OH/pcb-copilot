// End-to-end against a disposable local process. No existing port or account is used.
const assert=require('node:assert/strict')
const fs=require('node:fs'), path=require('node:path'), os=require('node:os'), net=require('node:net')
const {spawn,execFileSync}=require('node:child_process'), {once}=require('node:events')
const {chromium}=require('playwright-core')
const root=path.resolve(__dirname,'..')
const home=fs.mkdtempSync(path.join(os.tmpdir(),'pcb-browser-'))
const output=path.resolve(process.env.EVIDENCE||home)
fs.mkdirSync(output,{recursive:true})
let server,browser,base,port
async function start(){
 server=spawn('python3',['-m','server','--no-open','--port',String(port)],{cwd:root,stdio:'inherit',env:{...process.env,PCB_COPILOT_HOME:home}})
 for(let i=0;i<120;i++){
  if(server.exitCode!=null)throw Error('server stopped')
  const health=await fetch(base+'/api/health').then(r=>r.json()).catch(()=>null)
  if(health?.pid===server.pid)return
  await new Promise(resolve=>setTimeout(resolve,100))
 }
 throw Error('server timeout')
}
async function stop(){
 if(server?.exitCode===null&&!server.killed){server.kill('SIGTERM');await once(server,'exit')}
}
async function test(){
 const sock=net.createServer().listen(0,'127.0.0.1')
 await once(sock,'listening')
 port=sock.address().port;base='http://127.0.0.1:'+port
 await new Promise(resolve=>sock.close(resolve))
 await start()
 browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM||undefined})
 const p=await browser.newPage({viewport:{width:1540,height:980},colorScheme:'dark'})
 const errors=[]
 p.on('pageerror',err=>errors.push(String(err)))
 p.on('response',r=>{if(r.status()>=400)errors.push([r.status(),r.url()])})
 p.setDefaultTimeout(90000)
 const shot=async name=>{
  await p.waitForFunction(()=>getComputedStyle(document.querySelector('.view.active')).opacity==='1' &&
      !document.querySelector('.view.active').getAnimations().some(a=>a.playState==='running'))
  await p.screenshot({animations:'disabled',path:path.join(output,name+'.png')})
 }
 const tab=async name=>{
  await p.click('[data-view='+name+']')
  await p.waitForSelector('.seg-btn.active[data-view='+name+']')
 }
 const status=async label=>{
  await p.waitForFunction(s=>document.querySelector('#runState').textContent.includes(s),label)
  console.log(await p.innerText('#runState'))
 }
 const download=async (sel,name)=>{
  const [file]=await Promise.all([p.waitForEvent('download'),p.click(sel)])
  await file.saveAs(path.join(output,name))
 }
 await p.goto(base,{waitUntil:'networkidle'})
 await p.waitForSelector('#activeProjStats strong')
 console.log('sample',await p.innerText('#activeProjStats'))
 for(const t of ['settings','knowledge','flow','workbench'])await tab(t)
 await p.check('#backupToggle')
 await p.click('#runWorkflowBtn')
 await p.waitForFunction(()=>document.querySelector('#termTitle').textContent.includes('done'))
 console.log('audit',await p.innerText('#liveLogBody'))
 assert.match(await p.innerText('#liveLogBody'),/backup ->/)
 await shot('01-audit')
 await tab('dev')
 await p.fill('#devWish','为室内温湿度传感器采集板提供 5V 输入，板框 100×90mm，2 层，使用 USB、I2C 和 UART。')
 await p.click('#interpret')
 await p.waitForFunction(()=>document.querySelector('[data-pk=board_length]')?.value==='100')
 await p.fill('[data-pk=name]','Orchid-Logger')
 await p.click('#devPreviewBtn')
 await shot('02-input')
 // Real filesystem error confined to this test's private state, then retry.
 const blocked=path.join(home,'projects')
 fs.writeFileSync(blocked,'blocked',{flag:'wx'})
 await p.click('#devRunBtn')
 await status('失败')
 await shot('02-failure')
 fs.unlinkSync(blocked)
 await p.click('#retry')
 await status('执行中')
 await tab('flow')
 await shot('03-flow')
 await tab('dev')
 await status('生成完成')
 await shot('04-result')
 await download('a[href*="review-HOLD.zip"]','review.zip')
 await p.click('#openProjectBtn')
 await p.waitForFunction(()=>document.querySelector('#sheetPick').options.length===2)
 const motion=async name=>{
  const frames=[]
  for(let i=0;i<2;i++){
   await p.waitForTimeout(900)
   frames.push(await p.locator(name==='3d'?'#view3dCanvas':'#drawing').screenshot({path:path.join(output,name+i+'.png')}))
  }
  assert(!frames[0].equals(frames[1]),name+' frames identical')
 }
 await motion('sch')
 await p.selectOption('#sheetPick',{index:1})
 await motion('pcb')
 await tab('pcb')
 await p.waitForFunction(()=>document.querySelector('#pcbHudTitle').textContent.includes('RS-274X'))
 await shot('05-copper')
 await tab('view3d');await p.click('#v3dSpinBtn');await motion('3d');await shot('05-model')
 await tab('bom')
 await p.waitForSelector('#bomRows tr')
 await shot('06-bom')
 await download('#bomCsv','bom.csv')
 await download('#bomJson','bom.json')
 execFileSync('python3',['scripts/check_download.py',output],{cwd:root,stdio:'inherit'})
 await tab('dev')
 await p.click('#retry');await status('执行中');await p.click('#stopGen');await status('已取消')
 await p.click('#retry');await status('执行中')
 await stop();await start()
 await p.reload({waitUntil:'networkidle'})
 await status('服务中断')
 await shot('07-recovery')
 await p.click('#retry');await status('生成完成')
 await p.reload({waitUntil:'networkidle'});await status('生成完成')
 assert.deepEqual(errors,[])
 console.log('Browser PASS: navigation, audit, backup, filesystem failure, retry, generation, moving canvases, downloads, cancel, interrupted restart, retry, reload.')
}
test().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();await stop()})
