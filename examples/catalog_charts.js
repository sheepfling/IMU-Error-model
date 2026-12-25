// The browser consumes display-unit values from catalog_data.py. Zoom and visibility
// only affect rendering. Downloads always use the original numerical series.
const channels=['Gyro X','Gyro Y','Gyro Z','Accel X','Accel Y','Accel Z'];
const colors=['#006958','#974819','#2659b0','#893b86','#7a6011','#256a85'];
const views=['Gyro XYZ',...channels.slice(0,3),'Accel XYZ',...channels.slice(3)];
let plotView=views[0];
function selectControl(parent,label,items,current,onChange){
 const select=node(node(parent,'label',label),'select','');
 for(const item of items)select.add(new Option(item,item));
 select.value=current;
 select.onchange=()=>onChange(select.value);
 return select;
}
function loadChunk(index){
 if(!datasetDir)return el('dataset-'+index).textContent;
 return new Promise((resolve,reject)=>{
  const tag=document.createElement('script');
  tag.src=datasetDir+'/'+index+'.js';
  tag.onload=()=>{resolve(tag.dataset.payload);tag.remove()};
  tag.onerror=()=>{tag.remove();reject(new Error('Missing profile data '+index))};
  document.head.append(tag);
 });
}
async function unpack(r){
 const encoded=await loadChunk(r.chart_index);
 const bytes=Uint8Array.from(atob(encoded),s=>s.charCodeAt(0));
 const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
 const data=await new Response(stream).json();
 if(data.device!==r.identity.name||data.profile!==r.offering.profile||data.samples!==(r.curves?.samples||0))
  throw new Error('Profile dataset mismatch');
 return data;
}
const activeCharts=new Map();
function disposePlots(){
 for(const cleanup of activeCharts.values())cleanup();
 activeCharts.clear();
}
function numberLabel(value){
 if(!Number.isFinite(value))return '—';
 return value!==0&&(Math.abs(value)<.001||Math.abs(value)>=10000)?value.toExponential(2):String(+value.toPrecision(4));
}
function crosshair(){
 return {type:'cross',label:{formatter:p=>numberLabel(Number(p.value))}};
}
function axisOptions(name,type,side){
 return {name,type:type==='linear'?'value':type,nameLocation:'middle',nameGap:side==='x'?29:60,
  nameTextStyle:{fontSize:12,color:'#354e60'},axisLabel:{fontSize:11,color:'#425969',formatter:numberLabel,hideOverlap:true},
  splitNumber:4,scale:true,axisLine:{show:false},axisTick:{show:false},
  splitLine:{show:true,lineStyle:{color:'#dae5e9'}},minorTick:{show:type==='log'}};
}
function chartInstance(host){
 const instance=echarts.init(host,null,{renderer:'svg'});
 const resize=new ResizeObserver(()=>{if(host.clientWidth&&host.clientHeight)instance.resize()});
 resize.observe(host);
 activeCharts.set(host,()=>{resize.disconnect();instance.dispose()});
 return instance;
}
function previewChart(fig,rows){
 const host=node(fig,'div','','previewChart');
 host.setAttribute('role','img');host.setAttribute('aria-label','Gyro X Allan deviation in degrees per second versus averaging time in seconds');
 const chart=chartInstance(host);
 chart.setOption({animation:false,grid:{left:70,right:24,top:16,bottom:50},
  tooltip:{trigger:'axis',confine:true,renderMode:'richText',
   formatter:items=>items.map(p=>p.seriesName+' · '+numberLabel(p.value[0])+' s · '+numberLabel(p.value[1])+' °/s').join('\n'),
   axisPointer:crosshair()},
  xAxis:axisOptions('Averaging time (s)','log','x'),yAxis:axisOptions('°/s','log','y'),
  series:rows.map((r,i)=>({name:displayName(r),type:'line',color:colors[i],showSymbol:false,
   data:r.preview_x.map((x,j)=>[x,r.preview_y[j]]).filter(([x,y])=>x>0&&y>0)}))});
 const legend=node(fig,'figcaption','','links');
 rows.forEach((r,i)=>anchor(legend,'━ '+displayName(r),deviceUrl(r)).style.color=colors[i]);
}
function tracesFor(rows,datasets,title,view,extended){
 const selected=view.endsWith('XYZ')?channels.filter(c=>c.startsWith(view.split(' ')[0])):[view];
 const lines=[];
 const sources=[];
 let figure;
 datasets.forEach(({figures,...metadata},i)=>{
  const r=rows[i],f=figures.find(g=>g.title===title);
  if(!f)return;
  figure=f;
  sources.push({...metadata,revision:r.document.metadata.revision,condition:r.offering.condition,
   assumptions:r.offering.description,caveats:r.offering.caveats,sources:r.citations.map(c=>c.source.url),
   controls:record(r).controls,draws:r.draws});
  selected.forEach((channel,j)=>{
   const index=rows.length===1?channels.indexOf(channel)%3:i*selected.length+j;
   const color=colors[index]||'hsl('+((index*137)%360)+',65%,35%)';
   const label=(rows.length===1?'':displayName(r)+' · '+labelFor(r)+' · ')+channel;
   if(extended&&f.prediction?.values[channel]){
    lines.push({profile:key(r),channel,label,color,dash:'dashed',name:'Additive prediction',
     basis:'Continuous independent white, drift and finite-band flicker terms before clipping and quantization. Paper §6.2–6.3.',
     x:f.prediction.tau,y:f.prediction.values[channel]});
   }
   for(const trace of f.traces){
    if(extended&&f.prediction?.values[channel]&&trace.name!=='Simulated')continue;
    const y=trace.values[channel];
    if(!y)continue;
    const dash=trace.name==='From published walk'?'dotted':trace.name==='White model'||trace.name.endsWith('assumption')?'dashed':'solid';
    lines.push({profile:key(r),channel,label,color,dash,name:trace.name,basis:trace.basis,x:f.x,y});
   }
  });
 });
 const {xlabel,xunit,scale,units,note}=figure;
 return {chart:title,channel:view,xlabel:xlabel+' ('+xunit+')',xunit,ylabel:units[view.split(' ')[0]],scale,note,sources,lines};
}
function saveChart(menu,chart,model,hidden){
 const {chart:title,channel,xlabel,ylabel,lines}=model;
 const filename=(title+'-'+channel).toLowerCase().replaceAll(' ','-');
 function save(blob,ext){
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=filename+'.'+ext;
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
 }
 function vector(){
  const svg=new DOMParser().parseFromString(chart.renderToSVGString(),'image/svg+xml').documentElement;
  const captions=[title+' · '+channel,...new Set(lines.filter(l=>!hidden.has(l.label)&&!hidden.has(l.name)).map(l=>l.label+' · '+l.name))];
  const width=Math.max(chart.getWidth(),600),height=chart.getHeight()+captions.length*18+18;
  svg.setAttribute('viewBox','0 0 '+width+' '+height);
  svg.setAttribute('width',width*2);svg.setAttribute('height',height*2);
  captions.forEach((text,i)=>{
   const t=document.createElementNS(svg.namespaceURI,'text');
   t.setAttribute('x','12');t.setAttribute('y',chart.getHeight()+18*(i+1));t.setAttribute('font-size',12);
   t.setAttribute('font-family','sans-serif');
   t.setAttribute('fill',lines.find(l=>text===l.label+' · '+l.name)?.color||'#172e3b');
   t.textContent=text;svg.append(t);
  });
  return new Blob([new XMLSerializer().serializeToString(svg)],{type:'image/svg+xml'});
 }
 node(menu,'button','SVG').onclick=()=>save(vector(),'svg');
 node(menu,'button','PNG').onclick=async()=>{
  const image=new Image();image.src=URL.createObjectURL(vector());
  try{
   await image.decode();
   const canvas=document.createElement('canvas');canvas.width=image.width;canvas.height=image.height;
   const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(image,0,0);
   canvas.toBlob(blob=>save(blob,'png'));
  }finally{URL.revokeObjectURL(image.src)}
 };
 node(menu,'button','CSV').onclick=()=>{
  const csv=[['Profile','Channel','Series',xlabel,ylabel],...lines.flatMap(l=>l.x.map((v,i)=>[l.profile,l.channel,l.name,v,l.y[i]]))];
  save(new Blob([csv.map(row=>row.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\n')],{type:'text/csv'}),'csv');
 };
 node(menu,'button','Arrays').onclick=()=>download(model,filename+'.json');
}
// A display-only min/max envelope. Rebuild buckets in the current viewport to
// recover every point on zoom. The input is ordered and remains untouched.
function displayPoints(points,extent,width){
 if(points.length<=width*2)return points;
 const start=Math.max(0,points.findIndex(p=>p[0]>=extent[0])-1);
 const end=points.findIndex(p=>p[0]>extent[1]);
 const window=points.slice(start,end<0?points.length:end+1);
 const step=Math.ceil(window.length/Math.max(1,width));
 if(step<=2)return window;
 const result=[window[0]];
 for(let i=1;i<window.length-1;i+=step){
  let low=i,high=i;
  for(let j=i+1;j<Math.min(i+step,window.length-1);j++){
   if(window[j][1]<window[low][1])low=j;
   if(window[j][1]>window[high][1])high=j;
  }
  result.push(window[Math.min(low,high)]);
  if(low!==high)result.push(window[Math.max(low,high)]);
 }
 result.push(window.at(-1));
 return result;
}
function renderFigure(box,model,shared){
 const {lines,xlabel,ylabel,xunit,scale,chart:title}=model;
 const row=node(box,'div','','row');node(row,'h3',title);
 const actions=node(row,'div','','links');
 const expand=node(actions,'button','⤢');expand.setAttribute('aria-label','Expand '+title);
 const menu=fold(actions,'•••');menu.className='menu';
 menu.firstChild.setAttribute('aria-label',title+' options and downloads');
 const tools=node(menu,'div','','links');
 const host=node(box,'div','','chartHost');
 host.setAttribute('role','img');host.setAttribute('aria-label',title+' · '+model.channel+' · '+ylabel+' versus '+xlabel+' · '+scale+' axes');
 const chart=chartInstance(host),hidden=new Set(['Low assumption','High assumption']);
 if(shared){
  shared.listeners.push((key,visible)=>{
   if(visible)hidden.delete(key);else hidden.add(key);
   paint();
  });
  for(const key of shared.hidden)hidden.add(key);
 }
 const points=lines.map(l=>l.x.map((x,i)=>[x,l.y[i]]));
 const log=scale==='log';
 const positive=([x,y])=>Number.isFinite(x)&&Number.isFinite(y)&&(!log||x>0&&y>0);
 const valid=points.map(values=>values.map(p=>positive(p)?p:null));
 const xs=valid.flatMap(values=>values.filter(Boolean).map(p=>p[0]));
 const empty=node(box,'small','');
 const xmin=xs.reduce((a,b)=>Math.min(a,b),Infinity),xmax=xs.reduce((a,b)=>Math.max(a,b),-Infinity);
 let zoom=[0,100];
 const styles={solid:'━━',dashed:'– –',dotted:'···'};
 function series(){
  const visible=lines.map((l,i)=>{
   if(hidden.has(l.name)||hidden.has(l.label))return [];
   const extent=zoom.map(z=>xmin+(xmax-xmin)*z/100);
   const data=!log&&l.name==='Simulated'?displayPoints(points[i],extent,host.clientWidth):valid[i];
   return [{name:l.label+' · '+l.name,type:'line',showSymbol:false,connectNulls:false,
    color:l.color,lineStyle:{type:l.dash,width:l.dash==='solid'?1.6:2.2},data}];
  }).flat();
  return visible;
 }
 const reset=node(tools,'button','Reset zoom');
 function paint(){
  const traces=series();
  const available=traces.some(t=>t.data.some(Boolean));
  host.hidden=!available;
  empty.textContent=available?'':!lines.length?'No full-scale range configured.':!traces.length?'Select a legend entry to show a series.':'No positive values on logarithmic axes.';
  if(!available){chart.clear();return}
  chart.resize();
  const x=axisOptions(xlabel,scale,'x'),y=axisOptions(ylabel,scale,'y');
  x.min=xmin;x.max=xmax;
  const tooltip={trigger:'axis',confine:true,renderMode:'richText',axisPointer:crosshair(),
   formatter:items=>items.filter(p=>p.value&&p.value.length===2).map(p=>p.seriesName+'\n'+
    numberLabel(p.value[0])+' '+xunit+'  ·  '+numberLabel(p.value[1])+' '+ylabel).join('\n'),
   textStyle:{fontSize:11}};
  chart.setOption({animation:false,grid:{left:75,right:20,top:18,bottom:51},
   tooltip,xAxis:x,yAxis:y,series:traces,
   dataZoom:[{type:'inside',xAxisIndex:0,zoomOnMouseWheel:'ctrl',moveOnMouseMove:true,
    preventDefaultMouseMove:false,filterMode:'none',start:zoom[0],end:zoom[1]}]},true);
 }
 chart.on('datazoom',event=>{
  const change=event.batch?.[0]||event;
  zoom=[change.start,change.end];
  if(!log&&points.some(p=>p.length>host.clientWidth*2))chart.setOption({series:series()});
 });
 function setZoom(start,end){
  chart.dispatchAction({type:'dataZoom',start,end});
 }
 reset.onclick=()=>setZoom(0,100);
 node(tools,'button','Zoom in').onclick=()=>{const d=(zoom[1]-zoom[0])/4;setZoom(zoom[0]+d,zoom[1]-d)};
 expand.onclick=()=>{
  expand.textContent=box.classList.toggle('big')?'⤡':'⤢';expand.setAttribute('aria-label',(box.classList.contains('big')?'Restore ':'Expand ')+title);
  box.scrollIntoView({block:'center'});
 };
 for(const field of ['label','name']){
  const keys=[...new Set(lines.map(l=>l[field]))];
  if(keys.length<2)continue;
  if(shared&&field==='name'){
   for(const key of keys){
    if(shared.names.has(key))continue;
    shared.names.add(key);
    const example=lines.find(l=>l.name===key);
    if(hidden.has(key))shared.hidden.add(key);
    const toggle=node(shared.box,'button',styles[example.dash]+' '+key);
    toggle.setAttribute('aria-pressed',String(!hidden.has(key)));
    toggle.onclick=()=>{
     const show=shared.hidden.has(key);
     if(show)shared.hidden.delete(key);else shared.hidden.add(key);
     toggle.setAttribute('aria-pressed',String(show));
     shared.listeners.forEach(fn=>fn(key,show));
    };
   }
   continue;
  }
  const legend=node(box,'div','','legend axes');
  for(const key of keys){
   const line=lines.find(l=>l[field]===key);
   const button=node(legend,'button',(field==='name'?styles[line.dash]:'━')+' '+key);
   if(field==='label')button.style.color=line.color;
   button.setAttribute('aria-pressed',String(!hidden.has(key)));
   button.onclick=()=>{
    if(hidden.has(key))hidden.delete(key);else hidden.add(key);
    button.setAttribute('aria-pressed',String(!hidden.has(key)));paint();
   };
  }
 }

 const notes=fold(box,'Values and assumptions');
 node(notes,'small',model.note);
 if(log)node(notes,'small','Nonpositive coordinates are omitted from the log plot and retained in numerical exports.');
 node(notes,'small','Ctrl + wheel or pinch to zoom. Drag to pan. CSV and arrays include all points for the selected channels.');
 for(const basis of new Set(lines.map(l=>l.basis)))node(notes,'small',basis);
 if(title.includes('spectral'))for(const s of model.sources)node(notes,'small','Welch segment · '+s.segment+' samples');
 paint();
 saveChart(tools,chart,model,hidden);
}
function plotPanel(parent,rows,controls=node(parent,'div','','controls')){
 const simulated=rows.every(r=>r.curves);
 node(parent,'small',simulated?'Stationary simulation · Short records cannot establish long-term stability.':'Analytical preview');
 const metadata=fold(parent,simulated?'Simulation and evidence':'Model evidence');
 for(const r of rows)node(metadata,'small',displayName(r)+' · '+labelFor(r)+' · '+(isProxy(r)?'GS520 proxy · ':'')+human(r.offering.noise_evidence)+' noise · '+rate(r)+
  (r.curves?' · '+r.curves.samples+' samples · '+fmt(r.curves.duration_s)+' s · seed '+r.curves.seed:''));
 const choices=['Allan deviation','Full-scale residual','Allan variance'];
 if(simulated)choices.splice(1,0,'Amplitude spectral density','Rate error','Integrated drift','Power spectral density','FFT amplitude');
 const legend=node(parent,'div','','legend axes');
 legend.setAttribute('aria-label','Allan deviation and amplitude spectral density');
 let shared;
 const grid=node(parent,'div','','plots');
 const additional=fold(parent,'More plots · power spectrum, FFT, full-scale residual and Allan variance');
 additional.hidden=!simulated;
 const extra=node(additional,'div','','plots');
 let datasets,extended=false;
 const horizon=node(controls,'button','1 h prediction');
 horizon.hidden=!simulated||rows.every(r=>r.identity.name==='ideal');
 horizon.setAttribute('aria-pressed','false');
 horizon.onclick=()=>{
  extended=!extended;
  horizon.setAttribute('aria-pressed',String(extended));
  explanation.hidden=!extended;redraw();
 };
 const explanation=node(parent,'small','Dashed Allan prediction to 1 h · Independent additive noise and drift before clipping or quantization. Only the solid curve uses simulated samples.');
 parent.insertBefore(explanation,grid);explanation.hidden=true;
 const observer=new IntersectionObserver(entries=>{
  for(const entry of entries){
   if(!entry.isIntersecting||!entry.target.isConnected)continue;
   const box=entry.target;
   observer.unobserve(box);
   datasets??=Promise.all(rows.map(unpack));
   datasets.then(values=>{
    if(!box.isConnected)return;
    box.replaceChildren();renderFigure(box,tracesFor(rows,values,box.dataset.title,plotView,extended),choices.slice(0,2).includes(box.dataset.title)&&simulated?shared:null);
   }).catch(error=>{box.textContent='Chart data unavailable. Keep the matching catalog-data folder beside the HTML file.';console.error(error)});
  }
 },{rootMargin:'160px'});
 function redraw(){
  disposePlots();
  activeCharts.set(grid,()=>observer.disconnect());
  legend.replaceChildren();
  shared={box:legend,hidden:new Set(),names:new Set(),listeners:[]};
  grid.replaceChildren();extra.replaceChildren();
  choices.forEach((title,i)=>{
   const box=node(i<4?grid:extra,'div','','plot');
   box.dataset.title=title;
   node(box,'h3',title);observer.observe(box);
  });
 }
 selectControl(controls,'Channel',views,plotView,v=>{plotView=v;redraw()});
 redraw();
}
