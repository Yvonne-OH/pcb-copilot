// Draw only coordinates parsed from the selected EDA source.
(() => {
  const el = id => document.getElementById(id);
  const canvas = el('drawing'), pick = el('sheetPick'), scrub = el('scrub');
  let project, files, drawing, request=0;
  const clamp = v => Math.max(0,Math.min(1,v));
  function animate(c,data,filter='',speed=5500) {
    cancelAnimationFrame(c.raf);
    const {items,lines,dots}=data, pcb=data.kind==='pcb';
    const query=filter.trim().toLowerCase();
    const hit=v=>query && String(v).toLowerCase()===query;
    const focus=items.find(([ref,x,y,pins,id])=>hit(ref)||hit(id));
    const net=lines.filter(([name])=>hit(name));
    const points=items.map(i=>i.slice(1,3)).concat(lines.flatMap(l=>l[2]),dots);
    const ctx=c.getContext('2d'), w=c.width,h=c.height;
    let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
    for(const [x,y] of points){
      minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);
    }
    const scale=Math.min((w-148)/Math.max(1,maxX-minX),(h-86)/Math.max(1,maxY-minY))*(focus?2.4:1);
    const X=x=>w/2+(x-(focus?focus[1]:(maxX+minX)/2))*scale;
    const Y=y=>h/2-(y-(focus?focus[2]:(maxY+minY)/2))*scale;
    const dot=(x,y,r,col)=>{ctx.beginPath();ctx.arc(X(x),Y(y),r,0,Math.PI*2);ctx.fillStyle=col;ctx.fill()};
    const start=performance.now();
    function draw(t){
      ctx.fillStyle='#081522';ctx.fillRect(0,0,w,h);
      ctx.fillStyle='#173040';
      for(let x=16;x<w;x+=32)for(let y=16;y<h;y+=32)ctx.fillRect(x,y,2,2);
      ctx.lineJoin=ctx.lineCap='round';
      ctx.textAlign='center';
      const n=Math.ceil(clamp(t/.36)*items.length);
      const end=clamp((t-.19)/.81)*(lines.length+Math.min(10,lines.length));
      for(let i=0;i<n;i++){
        const entry=items[i],[ref,x,y,pins]=entry;
        const height=Math.max(10,...pins.map(p=>Math.abs(Y(p[1])-Y(y))+5));
        const width=Math.max(14,Math.min(85,...pins.map(p=>Math.abs(X(p[0])-X(x))*.67)));
        const bw=pcb||!pins.length?17:width;
        ctx.strokeStyle=entry===focus?'#ffb653':'#4de4ce';
        ctx.fillStyle=entry===focus?'#854817':'#123749';
        ctx.lineWidth=entry===focus?5:1.7;
        ctx.fillRect(X(x)-bw,Y(y)-height,2*bw,2*height);
        ctx.strokeRect(X(x)-bw,Y(y)-height,2*bw,2*height);
        for(const [px,py] of pins){
          ctx.beginPath();ctx.moveTo(X(px),Y(py));ctx.lineTo(X(x)+Math.sign(px-x)*bw,Y(py));ctx.stroke();
          dot(px,py,1.9,'#ffbb61');
        }
        ctx.fillStyle='#f1faff';ctx.font='bold '+(entry===focus?24:14)+'px Menlo';
        ctx.fillText(ref,X(x),Y(y)+5);
      }
      for(let i=0;i<Math.min(lines.length,Math.ceil(end));i++){
        const [name,layer,pts]=lines[i], progress=clamp((end-i)/Math.min(10,lines.length));
        ctx.strokeStyle=hit(name)?'#fff08d':net.length?'#264451':layer===1?'#5cded4':layer===2?'#5b93ff':'#e087f4';
        ctx.lineWidth=hit(name)?5:pcb?2.3:2;
        ctx.beginPath();ctx.moveTo(X(pts[0][0]),Y(pts[0][1]));
        const at=progress*(pts.length-1);
        let [x,y]=pts[0];
        for(let j=1;j<pts.length&&j-1<at;j++){
          const f=clamp(at-j+1);
          x+=(pts[j][0]-x)*f;y+=(pts[j][1]-y)*f;ctx.lineTo(X(x),Y(y));
        }
        ctx.stroke();
        if(!pcb&&progress===1&&name&&(focus||items.length<40)&&(!net.length||hit(name))){
          ctx.fillStyle='#b3d7e0';ctx.font='11px Menlo';
          ctx.textAlign=pts[0][0]>x?'right':'left';
          ctx.fillText(name,X(x)+(pts[0][0]>x?-3:3),Y(y)-2,54);
        }
        if(progress<1)dot(x,y,3,'#fff4bb');
      }
      if(pcb)for(const [x,y]of dots.slice(0,Math.floor(t*dots.length)))dot(x,y,2.4,'#ffc36e');
      const info=(pcb?'PCB':'原理图')+' · '+n+' 个元件 · '+Math.min(Math.floor(end),lines.length)+' / '+lines.length+' 段'+
        (query?(focus?' · 已定位 '+focus[0]:net.length?' · 高亮 '+net.length+' 段':' · 未匹配位号或网络'):'');
      el(c===canvas?'drawingStats':'liveInfo').textContent=info;
      if(c===canvas)scrub.value=Math.round(1000*t);
    }
    c.paint=draw;
    function step(now){
      const t=speed?clamp((now-start)/speed):1;draw(t);
      if(t<1)c.raf=requestAnimationFrame(step);
    }
    step(start);
  }
  async function show(filter=''){
    const id=++request,file=files[pick.selectedIndex];
    cancelAnimationFrame(canvas.raf);drawing=null;
    canvas.getContext('2d').clearRect(0,0,canvas.width,canvas.height);
    el('drawingStats').textContent=file?'正在读取源文件…':'当前工程没有可回放的源文件';
    if(!file)return;
    try{
      const response=await fetch('/api/drawing?file='+encodeURIComponent(file.file));
      const data=await response.json();
      if(id!==request)return;
      if(!response.ok)throw Error(data.error);
      drawing=data;animate(canvas,data,filter,filter?0:5500);
    }catch(e){if(id===request)el('drawingStats').textContent=e.message}
  }
  el('redraw').onclick=()=>{el('locate').value='';show()};
  pick.onchange=el('redraw').onclick;
  el('locate').onkeydown=e=>{if(e.key==='Enter'&&drawing)animate(canvas,drawing,e.target.value,0)};
  scrub.oninput=()=>{cancelAnimationFrame(canvas.raf);if(drawing)canvas.paint(+scrub.value/1000)};
  window.Studio={
    live(data){
      el('livePanel').hidden=false;el('devPreviewPanel').hidden=true;
      el('liveLabel').textContent=data.kind==='pcb'?'PCB · 导出源文件回放':'原理图 · 生成源文件回放';
      animate(el('liveCanvas'),data,'',3000);
    },
    open(){if(project)show()},
    load(scan){
      project=scan;request++;drawing=null;el('locate').value='';
      files=[...scan.schematics,...scan.pcbs];
      pick.replaceChildren(...files.map(f=>new Option(f.board_hint+' / '+f.name,f.file)));
      el('drawingMode').textContent=scan.generated?'生成工程回放 · HOLD':'已有源文件回放 · HOLD';
      const {summary=[],erc=[],notice=''}=scan.review||{};
      el('boardFacts').textContent=summary.length?'工程已有记录 · 未重跑原生检查\n'+summary.map(s=>s['板卡']+'   DRC '+s.DRC+'   ERC 对象 '+s['ERC对象']).join('\n')+'\n'+erc.length+' 个 ERC 对象 · 点击定位':
        '源文件简图 · '+scan.schematics.length+' 页原理图 / '+scan.pcbs.length+' 份 PCB\n简化符号与封装，原生 DRC 及实物验证待复核。';
      const warnings=[...(scan.internal?.errors||[]),...(scan.internal?.warnings||[])];
      if(warnings.length)el('boardFacts').textContent+='\n生成器内部 ERC · '+warnings.length+' 项';
      el('holdNote').textContent=notice||'回放只读。请在 EDA 编辑器中复核实际封装、连接和制造限制。';
      el('issues').replaceChildren(...erc.map(r=>{
        const button=document.createElement('button');
        button.textContent=r.board+' / '+r.name+' · '+r.rule;
        button.title=r.page+' · '+r.primitive;
        button.onclick=()=>{
          const idx=files.findIndex(f=>f.meta?.uuid===r.page);
          if(idx<0){el('drawingStats').textContent='未找到对应页 '+r.page;return}
          pick.selectedIndex=idx;
          const ref=r.primitive.split('-')[0];
          el('locate').value=ref;show(ref);
        };
        return button;
      }));
      for(const w of warnings){
        const btn=document.createElement("button");
        btn.textContent=w.code+" · "+w.msg;
        btn.onclick=()=>{pick.selectedIndex=0;el("locate").value=w.net||"";show(w.net||"")};
        el("issues").append(btn);
      }
      if(el('view-schematic').classList.contains('active'))show();
    }
  };
})();
