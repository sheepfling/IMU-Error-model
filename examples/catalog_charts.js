// The browser consumes display-unit values from catalog_data.py. Zoom and visibility
// only affect rendering. Downloads always use the original numerical series.
const channels=['Gyro X','Gyro Y','Gyro Z','Accel X','Accel Y','Accel Z'];
const colors=['#006958','#974819','#2659b0','#893b86','#7a6011','#256a85'];
let plotView='Gyro X';
function selectControl(parent,label,items,current,onChange,{compact=false}={}){
 const select=node(compact?parent:node(parent,'label',label),'select','');
 for(const item of items)select.add(new Option(item,item));
 select.setAttribute('aria-label',label);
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
function powerOfTen(exponent){
 return '10'+String(exponent).split('').map(c=>c==='-'?'⁻':'⁰¹²³⁴⁵⁶⁷⁸⁹'[Number(c)]).join('');
}
function numberLabel(value){
 if(!Number.isFinite(value))return '—';
 if(value===0)return '0';
 if(Math.abs(value)>=.001&&Math.abs(value)<10000)return String(+value.toPrecision(4));
 const [mantissa,exponent]=value.toExponential(2).split('e');
 return (Number(mantissa)===1?'':Number(mantissa)+' × ')+powerOfTen(Number(exponent));
}
function tickLabel(value){
 const exponent=Math.log10(value);
 if(Number.isFinite(exponent)&&Math.abs(exponent-Math.round(exponent))<1e-8){
  return Math.abs(exponent)<.5?'1':powerOfTen(Math.round(exponent));
 }
 return numberLabel(value);
}
function linearTick(value){
 return Math.abs(value)>=.00001&&Math.abs(value)<1000000?String(+value.toPrecision(6)):numberLabel(value);
}
const chartTitle=(title,view)=>title==='Rate error'&&view.startsWith('Accel')?'Acceleration error':title;
const joinLabel=(...parts)=>parts.filter(Boolean).join(' · ');
function channelName(view){
 return view.replace('Gyro ','Gyroscope ').replace('Accel ','Accelerometer ').replace('XYZ','X/Y/Z');
}
// Display conversions never change source arrays, CSV columns or model units.
function ordinate(title,raw,sensor){
 const gyro=sensor.startsWith('Gyro');
 let quantity=gyro?'Angular rate':'Acceleration',unit=raw,factor=1;
 if(title==='Integrated drift')quantity=gyro?'Angle':'Velocity';
 if(title==='Allan variance')quantity+=' variance';
 if(title==='Full-scale residual')quantity='Residual';
 if(title==='Amplitude spectral density'){
  if(raw==='m/s²/√Hz'){unit='µg/√Hz';factor=1e6/9.80665}
  else unit=raw.replace(/^(.+)\/√Hz$/,'($1)/√Hz');
 }
 return {unit,factor,label:quantity+' ('+unit+')'};
}
function plotIdentity(rows,view){
 const sameDevice=rows.every(r=>r.identity.name===rows[0].identity.name);
 const sameProfile=rows.every(r=>labelFor(r)===labelFor(rows[0]));
 const context=joinLabel(sameDevice&&displayName(rows[0]),sameProfile&&labelFor(rows[0]),channelName(view));
 const owner=r=>joinLabel(!sameDevice&&displayName(r),!sameProfile&&labelFor(r));
 const label=(r,channel)=>joinLabel(owner(r),view.endsWith('XYZ')&&channel.at(-1));
 return {context,owner,label};
}
function crosshair(){
 return {type:'cross',label:{formatter:p=>numberLabel(Number(p.value))}};
}
function axisOptions(name,type,side){
 return {name,type:type==='linear'?'value':type,nameLocation:'middle',nameGap:side==='x'?29:60,
  nameTextStyle:{fontSize:12,color:'#354e60'},axisLabel:{fontSize:11,color:'#425969',formatter:type==='log'?tickLabel:linearTick,hideOverlap:true},
  splitNumber:type==='log'?12:4,logBase:10,scale:true,axisLine:{show:false},axisTick:{show:false},
  splitLine:{show:true,lineStyle:{color:'#dae5e9'}},minorTick:{show:type==='log'}};
}
function chartInstance(host){
 const instance=echarts.init(host,null,{renderer:'svg'});
 const resize=new ResizeObserver(()=>{if(host.clientWidth&&host.clientHeight)instance.resize()});
 resize.observe(host);
 activeCharts.set(host,()=>{resize.disconnect();instance.dispose()});
 return instance;
}
function expandControl(parent,box,title){
 const button=node(parent,'button','⤢');
 button.setAttribute('aria-label','Expand '+title);
 button.onclick=()=>{
  if(box.classList.contains('big')){box.parentNode.close();return}
  const marker=document.createComment('chart');
  box.before(marker);
  const dialog=node(main,'dialog','','largeFigure');
  dialog.setAttribute('aria-label',title);
  dialog.append(box);box.classList.add('big');
  button.textContent='⤡';button.setAttribute('aria-label','Restore '+title);
  dialog.onclose=()=>{
   marker.replaceWith(box);box.classList.remove('big');dialog.remove();
   button.textContent='⤢';button.setAttribute('aria-label','Expand '+title);
   if(box.isConnected)button.focus();
  };
  dialog.showModal();button.focus();
 };
}
function previewChart(fig,rows,featuredChannel){
 const channel=featuredChannel||'Gyro X',gyro=channel==='Gyro X';
 const unit=gyro?'°/s':'m/s²',title=(gyro?'Gyroscope':'Accelerometer')+' Allan deviation';
 const host=node(fig,'div','','previewChart');
 host.setAttribute('role','img');host.setAttribute('aria-label',channelName(channel)+' Allan deviation ('+unit+') versus averaging time in seconds');
 const chart=chartInstance(host);
 const kinds=[['preview','Analytical prediction']];
 if(!featuredChannel)kinds.push(['native','Native simulation'],['median','Simulation median']);
 const sets=featuredChannel?rows.map(r=>[r]):groups(rows,r=>JSON.stringify([r.preview_signature,r.preview_x,r.preview_y]));
 const series=[],lines=[];
 const legend=node(fig,'figcaption','','axes previewLegend');
 const hidden=new Set();
 const controls=node(fig,'div','','links previewActions');
 expandControl(controls,fig,title);
 const menu=fold(controls,'Figure data');
 if(featuredChannel){
  anchor(controls,'Compare these sensors →',withView('#/compare/'+rows.map(selectionId).join('/')));
  node(menu,'small','Each baseline combines independent white noise and stationary drift. ADIS16470 also includes finite-band flicker. The intervals below are model evaluation ranges. No measured or simulated samples are plotted.');
 }
 const tools=node(menu,'div','','links');
 sets.forEach((members,i)=>{
  const color=colors[i]||'hsl('+((i*137)%360)+',65%,33%)';
  const names=members.map(displayName).join(', ');
  const title=members.length===1?names:members.length+' devices · '+fmt(members[0].channels['Gyro X'].walk)+' °/√h';
  const button=node(legend,'button','┄ '+title);
  button.style.color=color;
  button.title=names;button.setAttribute('aria-label','Toggle '+names);button.setAttribute('aria-pressed','true');
  button.onclick=()=>{
   const hide=button.getAttribute('aria-pressed')==='true';
   button.setAttribute('aria-pressed',String(!hide));
   for(const r of members)if(hide)hidden.add(displayName(r));else hidden.delete(displayName(r));
   chart.setOption({series:series.filter(t=>!hidden.has(t.owner))},{replaceMerge:['series']});
  };
  for(const r of members){
   const owner=displayName(r);
   const entry=node(tools,'div','');
   anchor(entry,owner+' · '+labelFor(r),featuredChannel?withView(deviceUrl(r)):deviceUrl(r));
   node(entry,'small',coverageLabel(r)+' · '+human(r.offering.noise_evidence)+' noise inputs');
   for(const [kind,label] of kinds){
    const x=r[kind+'_x'],y=gyro?r[kind+'_y']:r.featured_accel_y;
    if(!y.length)continue;
    lines.push({label:owner,profile:key(r),channel,color,name:label,x,y});
    node(entry,'small',label+' · '+numberLabel(x[0])+'–'+numberLabel(x.at(-1))+' s');
    if(kind==='preview'&&r!==members[0])continue;
    const data=y.map((v,j)=>[x[j],v]).filter(([t,v])=>t>0&&v>0);
    const name=featuredChannel?owner+' · '+labelFor(r)+'\n'+label+' · '+human(r.offering.noise_evidence).toLowerCase()+' noise':
     (kind==='preview'?names:owner)+' · '+label;
    series.push({owner,name,type:kind==='median'?'scatter':'line',color,
     symbolSize:3,showSymbol:false,lineStyle:{type:kind==='preview'?'dashed':'solid',width:1.6},data});
   }
  }
 });
 chart.setOption({animation:false,grid:{left:70,right:24,top:16,bottom:50},
  tooltip:{trigger:'axis',confine:true,renderMode:'richText',textStyle:{fontSize:12},
   formatter:items=>items.map(p=>featuredChannel?
    p.seriesName+'\n'+p.value[0]+' s\n'+p.value[1]+' '+unit:
    p.seriesName+' · '+numberLabel(p.value[0])+' s · '+numberLabel(p.value[1])+' °/s').join('\n'),
   axisPointer:crosshair()},
  xAxis:axisOptions('Averaging time (s)','log','x'),yAxis:axisOptions(featuredChannel?'Allan deviation ('+unit+')':ordinate('Allan deviation',unit,channel).label,'log','y'),series});
 const detail=node(fig,'small',featuredChannel?'Analytical predictions · Baseline models use assumed bias time scales.':rows.some(r=>r.median_y.length)?
  'Dashed · analytical prediction. Solid · native simulation. Dots · median of 21 simulated runs per scale, before clipping and rounding.':
  'Dashed · analytical prediction only.');
 controls.before(detail);
 saveChart(node(menu,'div','','links'),chart,{chart:'Allan deviation',channel,context:'Baseline · '+channelName(channel),xlabel:'Averaging time (s)',ylabel:unit,lines},hidden);
}
function tracesFor(rows,datasets,title,view,extended){
 const identity=plotIdentity(rows,view);
 const selected=view.endsWith('XYZ')?channels.filter(c=>c.startsWith(view.split(' ')[0])):[view];
 const lines=[];
 const sources=[];
 let figure;
 datasets.forEach(({figures,multiscale,...metadata},i)=>{
  const r=rows[i],f=figures.find(g=>g.title===title);
  if(!f)return;
  figure=f;
  sources.push({...metadata,owner:identity.owner(r),selection:key(r),...(f.prediction?{multiscale,landmarks:f.prediction.landmarks,
   parameters:r.document,profileLabel:labelFor(r),nativeTau:f.x,nativeEstimator:'Overlapping · stride one native sample · single realization'}:{}),revision:r.document.metadata.revision,condition:r.offering.condition,
   assumptions:r.offering.description,caveats:r.offering.caveats,sources:r.citations.map(c=>c.source.url),
   controls:record(r).controls,draws:r.draws});
  selected.forEach((channel,j)=>{
   const index=rows.length===1?channels.indexOf(channel)%3:i*selected.length+j;
   const color=colors[index]||'hsl('+((index*137)%360)+',65%,35%)';
   const label=identity.label(r,channel);
   for(const trace of f.traces){
    const optional=Boolean(f.prediction&&trace.name!=='Simulated');
    if(optional&&(!extended||trace.name==='White model'))continue;
    const y=trace.values[channel];
    if(!y)continue;
    const dash=trace.name==='From published walk'?'dotted':trace.name==='White model'||trace.name.endsWith('assumption')?'dashed':'solid';
    lines.push({profile:key(r),channel,label,color,dash,name:f.prediction&&trace.name==='Simulated'?'Native simulation':trace.name,basis:trace.basis,x:f.x,y,optional});
   }
   const prediction=f.prediction;
   if(!extended||!prediction?.values[channel])return;
   const common={profile:key(r),channel,label,color};
   const analytic={...common,color:rows.length===1&&selected.length===1?'#344250':color,dash:'dashed',x:prediction.tau,
    basis:'Continuous independent additive processes before clipping and rounding · paper §6.2–6.3.'};
   const processes=Object.keys(prediction.components[channel]).filter(name=>!name.startsWith('Flicker ·'));
   lines.push({...analytic,name:'Analytical prediction',y:prediction.values[channel],processes});
   const study=studies[r.identity.name];
   if(study&&rows.length===1){
    const fit=study.fits[channel.startsWith('Gyro')?'gyro':'accel'];
    const f=fit.figure;
    const basis=f.image_url?f.edition+' · '+f.condition+' · digitized from the original image. Fits use baseline white noise.':'Analog Devices Rev. '+f.revision+' · Fig. '+f.figure+' · '+f.condition+' · digitized from PDF paths, approximate. Fits use baseline white noise.';
    for(const [name,series] of Object.entries(fit.overlays)){
     const simulated=name==='Fit simulation median',published=name==='Digitized figure';
     if(simulated&&!multiscale)continue;
     const axis=series.unspecified?'unspecified':channel.at(-1);
     lines.push({...common,name:axis==='unspecified'?name+' · axis unspecified':name,optional:!published,overlay:true,published,
      color:published?'#a34e16':'#71359b',markers:published||simulated,dash:published||simulated?'solid':'dashed',
      x:simulated?fit.simulation_tau_s:f.tau_s,y:series[axis][Number(title==='Allan variance')],basis});
    }
    const trial=study.growth.fits[channel.startsWith('Gyro')?'gyro':'accel'];
    const preferred=trial.screen&&r.offering.profile==='nominal';
    const squared=Number(title==='Allan variance');
    const palette=['#a82879','#a82879','#2c7058','#6b7280','#6757b0','#b45309'];
    for(const [i,[name,curves]] of Object.entries(fit.growth_curves).entries()){
     const median=i===1;
     if(median&&!multiscale)continue;
     const values=curves[squared];
     lines.push({...common,name,optional:i>1||!preferred,growth:true,
      color:palette[i],markers:median,dash:median?'solid':i>2?'dotted':'dashed',
      x:median?trial.simulation_tau_s:f.tau_s,y:values[values.length===1?0:'XYZ'.indexOf(channel.at(-1))],
      basis:basis+' Experimental comparison within sampled support. '+(median?study.growth.runs+' runs per scale.':'Independent variance sum.')});
    }
    sources.at(-1).growth={...trial,preferred,seed:study.growth.seed,runs:study.growth.runs,estimator:study.growth.estimator};
    sources.at(-1).figureStudy={figure:f,boundary:fit.boundary,seed:study.seed,runs:study.runs,process:fit.process,sigma_si:fit.sigma_si,correlation_s:fit.correlation_s};
   }
   const samples=multiscale?.[title==='Allan variance'?'variance':'deviation'][channel];
   if(samples){
    for(const [idx,name] of [[1,'Simulation median · '+multiscale.runs+' runs'],[0,'Simulation P10'],[2,'Simulation P90']]){
     lines.push({...common,name,color:rows.length===1&&selected.length===1?(idx===1?'#245abb':'#925111'):color,dash:'dotted',markers:true,optional:idx!==1,x:multiscale.tau,y:samples[idx],basis:multiscale.scope});
    }
   }
   const terms=Object.entries(prediction.components[channel]);
   if(terms.length>1)terms.forEach(([name,y],t)=>{
    lines.push({...analytic,name,y,dash:'dotted',component:true,optional:true,color:rows.length===1&&selected.length===1?colors[(t+2)%colors.length]:color});
   });
  });
 });
 const {xlabel,xunit,scale,units,note}=figure;
 return {chart:chartTitle(title,view),context:identity.context,channel:view,xlabel:xlabel+' ('+xunit+')',xunit,ylabel:units[view.split(' ')[0]],scale,note,sources,lines};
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
  const captions=[joinLabel(title,model.context),...new Set(lines.filter(l=>!hidden.has(l.label)&&!hidden.has(l.name)).map(l=>joinLabel(l.label,l.name)))];
  const width=Math.max(chart.getWidth(),600,...captions.map(c=>c.length*8+24)),height=chart.getHeight()+captions.length*18+18;
  svg.setAttribute('viewBox','0 0 '+width+' '+height);
  svg.setAttribute('width',width*2);svg.setAttribute('height',height*2);
  captions.forEach((text,i)=>{
   const t=document.createElementNS(svg.namespaceURI,'text');
   t.setAttribute('x','12');t.setAttribute('y',chart.getHeight()+18*(i+1));t.setAttribute('font-size',12);
   t.setAttribute('font-family','sans-serif');
   t.setAttribute('fill',lines.find(l=>text===joinLabel(l.label,l.name))?.color||'#172e3b');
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
function renderFigure(box,model,visibility){
 const {lines,xlabel,ylabel,xunit,scale,chart:title}=model;
 const yDisplay=ordinate(title,ylabel,model.channel);
 if(yDisplay.factor!==1)model.display=yDisplay;
 const row=node(box,'div','','row');node(row,'h3',title);
 const actions=node(row,'div','','links');
 expandControl(actions,box,title);
 const menu=fold(actions,'•••');menu.className='menu';
 menu.firstChild.setAttribute('aria-label',title+' options and downloads');
 const tools=node(menu,'div','','links');
 const host=node(box,'div','','chartHost');
 host.setAttribute('role','img');host.setAttribute('aria-label',joinLabel(title,model.context,yDisplay.label)+' versus '+xlabel+' · '+scale+' axes');
 const chart=chartInstance(host),hidden=new Set(['Low assumption','High assumption']);
 const allan=title.startsWith('Allan');
 const keys=new Set(lines.map(l=>l.label));
 const shared=lines.filter(l=>l.dash==='dashed'&&l.name==='Analytical prediction');
 const identical=shared.some((l,i)=>shared.slice(i+1).some(r=>sameReference(l,r)));
 function sameReference(a,b){
  return a.profile===b.profile&&a.name===b.name&&a.y.length===b.y.length&&a.y.every((y,i)=>y===b.y[i]);
 }
 for(const l of lines)if(l.optional)hidden.add(l.name);
 const points=lines.map(l=>l.x.map((x,i)=>[x,l.y[i]==null?null:l.y[i]*yDisplay.factor]));
 const log=scale==='log';
 const positive=([x,y])=>Number.isFinite(x)&&Number.isFinite(y)&&(!log||x>0&&y>0);
 const valid=points.map(values=>values.map(p=>positive(p)?p:null));
 const xs=valid.flatMap(values=>values.filter(Boolean).map(p=>p[0]));
 const empty=node(box,'small','');
 const xmin=xs.reduce((a,b)=>Math.min(a,b),Infinity),xmax=xs.reduce((a,b)=>Math.max(a,b),-Infinity);
 let zoom=[0,100];
 const styles={solid:'━━',dashed:'– –',dotted:'···'};
 function series(){
  const seen=[];
  const visible=lines.map((l,i)=>{
   if(hidden.has(l.name)||hidden.has(l.label)||l.name==='Simulation P10')return [];
   let label=l.label;
   if(allan&&(!l.markers||l.name.endsWith('axis unspecified'))&&l.name!=='Native simulation'&&model.channel.endsWith('XYZ')){
    if(seen.some(r=>sameReference(l,r)))return [];
    seen.push(l);
    const axes=lines.filter(r=>!hidden.has(r.label)&&sameReference(l,r)).map(r=>r.channel.at(-1));
    label=label.slice(0,-1)+axes.join('/');
   }
   // Draw intervals at the sampled τ only. Adjacent scales are independent.
   if(l.name==='Simulation P90'){
    const low=lines.find(r=>r.label===l.label&&r.name==='Simulation P10');
    return [{name:joinLabel(label,'Simulation P10–P90'),type:'custom',color:l.color,
     encode:{x:0,y:[1,2]},clip:true,
     data:l.x.flatMap((x,j)=>low.y[j]>0?[[x,low.y[j],l.y[j]]]:[]),
     renderItem:(_,api)=>{
      const [x,bottom]=api.coord([api.value(0),api.value(1)]);
      const top=api.coord([api.value(0),api.value(2)])[1];
      return {type:'rect',shape:{x:x-3,y:top,width:6,height:bottom-top},style:{fill:l.color,opacity:0.35}};
     }}];
   }
   const extent=zoom.map(z=>xmin+(xmax-xmin)*z/100);
   const data=!log&&l.name==='Simulated'?displayPoints(points[i],extent,host.clientWidth):valid[i];
   return [{name:joinLabel(label,l.name),type:l.markers?'scatter':'line',symbol:l.published?'diamond':'circle',symbolSize:l.published?7:4,showSymbol:false,connectNulls:false,
    color:l.color,lineStyle:{type:l.dash,width:l.component?1.4:l.dash==='solid'?1.6:2.2},data}];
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
  const x=axisOptions(xlabel,scale,'x'),y=axisOptions(yDisplay.label,scale,'y');
  x.min=xmin;x.max=xmax;
  const tooltip={trigger:'axis',confine:true,renderMode:'richText',axisPointer:crosshair(),
   formatter:items=>items.filter(p=>p.value&&p.value.length>=2).map(p=>p.seriesName+'\n'+
    numberLabel(p.value[0])+' '+xunit+'  ·  '+numberLabel(p.value[1])+(p.value.length===3?'–'+numberLabel(p.value[2]):'')+' '+yDisplay.unit).join('\n'),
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
 const toggles=new Map();
 function toggle(key,show){
  if(show)hidden.delete(key);else hidden.add(key);
  toggles.get(key)?.setAttribute('aria-pressed',String(show));
 }
 for(const field of ['label','name']){
  const entries=[...new Set(lines.map(l=>l[field]))];
  if(entries.length<2)continue;
  const legend=node(box,'div','','legend axes');
  const optional=field==='name'&&lines.some(l=>l.optional);
  const references=optional?fold(box,'Error contributions and reference data'):null;
  const more=optional?node(references,'div','','legend axes'):null;
  if(optional&&lines.some(l=>l.overlay)){
   const compare=node(more,'button','Toggle experimental fit');
   compare.onclick=()=>{
    const overlays=lines.filter(l=>l.overlay&&!l.published);
    const show=overlays.some(l=>hidden.has(l.name));
    for(const l of overlays)toggle(l.name,show);
    paint();
   };
  }
  const mainTerms=lines.filter(l=>l.component&&!l.name.startsWith('Flicker ·'));
  if(optional&&mainTerms.length){
   const button=node(more,'button','Toggle all contributions');
   button.onclick=()=>{
    const show=mainTerms.some(l=>hidden.has(l.name));
    for(const l of mainTerms)toggle(l.name,show);
    paint();
   };
  }
  const bank=optional&&lines.some(l=>l.component&&l.name.startsWith('Flicker ·'))?
   node(fold(references,'Individual flicker time scales'),'div','','legend axes'):null;
  for(const key of entries){
   if(key==='Simulation P10')continue;
   const line=lines.find(l=>l[field]===key);
   const dest=more&&line.optional?(key.startsWith('Flicker ·')?bank:more):legend;
   const symbol=field==='label'?'━':line.published?'◆':key==='Simulation P90'?'▥':line.markers?'•':styles[line.dash];
   const button=node(dest,'button',symbol+' '+(key==='White model'?'White noise':key==='Simulation P90'?'Simulation P10–P90':key));
   button.style.color=field==='label'||keys.size===1?line.color:'#344250';
   toggles.set(key,button);
   toggle(key,!hidden.has(key));
   button.onclick=()=>{
    const show=hidden.has(key);
    if(key==='Simulation P90')toggle('Simulation P10',show);
    if(field==='label')visibility.listeners.forEach(fn=>fn(key,show));
    else {toggle(key,show);paint()}
   };
  }
 }
 visibility.listeners.push((key,show)=>{
  if(show)visibility.hidden.delete(key);else visibility.hidden.add(key);
  toggle(key,show);paint();
 });
 for(const key of visibility.hidden)toggle(key,false);
 if(allan){
  if(shared.length&&shared.every(l=>l.processes.length===1&&l.processes[0]==='White model'))
   node(box,'small','Selected profile · white noise only. The falling prediction omits time-varying bias and cannot establish long-term accuracy.');
  if(lines.some(l=>l.published))node(box,'small','Digitized points are approximate. '+(model.sources[0].figureStudy.figure.values.unspecified?'The manufacturer did not label a specific axis.':'The figure reports separate axes.')+(model.sources[0].figureStudy.boundary?' The experimental fit reached a time-constant bound and is for diagnosis only.':''));
  const growth=model.sources[0]?.growth;
  if(growth){
   const times=growth.tau_s;
   node(box,'small',(growth.preferred?'Magenta · flicker + bias walk and its simulation median. ':'Optional flicker + walk comparison. ')+
    'Figure support '+numberLabel(times[0])+'–'+numberLabel(times.at(-1))+' s. No manufacturer readings beyond this interval. A rising curve alone cannot identify random walk.');
  }
  if(identical)node(box,'small','Axes with identical predictions share a dashed line. Each axis retains its own simulation.');
  if(lines.some(l=>l.markers))node(box,'small','Dots summarize independent simulations at each scale before clipping and rounding.');
  const labels=new Set();
  for(const s of model.sources){
   for(const [key,marks] of Object.entries(s.landmarks)){
    const prediction=lines.find(l=>l.profile===s.selection&&l.channel===key&&l.name==='Analytical prediction');
    if(!prediction)continue;
    const label=marks.map(m=>m.label.replace('White model','White noise')+' ≈ '+numberLabel(m.seconds)+' s').join(' · ');
    const common=shared.some(l=>l!==prediction&&sameReference(l,prediction));
    const owner=common?s.owner:prediction.label;
    if(label)labels.add(joinLabel(owner,label));
   }
  }
  for(const text of labels)node(box,'small',text);
 }
 const notes=fold(box,allan?'Simulation details':'Values and assumptions');
 if(allan)node(notes,'small',title==='Allan variance'?'Variance uses squared rate units. White noise has slope −1 and rate random walk +1.':'Deviation is the square root of variance. White noise has slope −½ and rate random walk +½.');
 if(allan)for(const s of model.sources){
  const m=s.multiscale;
  node(notes,'small',s.device+' · '+s.profileLabel+' · '+s.frequency_hz+' Hz · '+(s.proxy?'Proxy · ':'')+human(s.evidence)+' noise. '+s.assumptions);
  if(s.figureStudy)node(notes,'small','Diamonds show digitized values. Purple dots show candidate simulation medians. The candidate uses baseline white noise and '+s.figureStudy.process+' · '+s.figureStudy.runs+' runs per scale · seed '+s.figureStudy.seed+'. See Manufacturer curves and experimental fits below.');
  if(s.growth)node(notes,'small','Walk fit · '+s.growth.runs+' runs per scale · seed '+s.growth.seed+'. Separate fits keep the baseline white noise fixed. GM drift uses a stationary Gauss–Markov process. The fit components belong to the flicker + walk candidate.');
  if(s.samples)node(notes,'small','Native simulation · '+s.samples+' samples over '+s.duration_s+' s · seed '+s.seed+' · overlapping Allan estimator, stride one sample · τ '+s.nativeTau[0]+'–'+s.nativeTau.at(-1)+' s.');
  const predictions=lines.filter(l=>l.profile===s.selection&&l.name==='Analytical prediction');
  if(!predictions.length)continue;
  const terms=new Set(predictions.flatMap(l=>l.processes));
  if(terms.has('Flicker')||terms.has('Gauss–Markov'))node(notes,'small','Bias time scales are model inputs. A simulated turnover does not establish hardware bias stability.');
  const tau=predictions[0].x;
  node(notes,'small','Analytical prediction · τ '+tau[0]+'–'+tau.at(-1)+' s · '+[...terms].join(', ').replace('White model','White noise')+'. Independent variances add. This domain describes the configured model, without a manufacturer validity claim.');
  if(!m)continue;
  node(notes,'small',m.runs+' independent runs per scale · '+m.blocks+' blocks per run · '+m.block_size[0]+'–'+m.block_size.at(-1)+' native samples per block · longest record '+m.duration_s.at(-1)+' s · τ '+m.tau[0]+'–'+m.tau.at(-1)+' s. Overlapping estimates advance one block. P10 and P90 describe run spread. Differences are dependent.');
  node(notes,'small','Each scale preserves the native additive state and block average covariance. Constant startup bias cancels. Peaks and minima are grid estimates. Arrows mark changes in the largest modeled contribution.');
 }
 node(notes,'small',model.note);
 if(model.display)node(notes,'small','CSV and arrays retain '+ylabel+'. Display uses 1 g = 9.80665 m/s².');
 if(log)node(notes,'small','Nonpositive coordinates are omitted from the log plot and retained in numerical exports.');
 node(notes,'small','Ctrl + wheel or pinch to zoom. Drag to pan. CSV and arrays include all points for the selected channels.');
 for(const basis of new Set(lines.map(l=>l.basis)))node(notes,'small',basis);
 if(title.includes('spectral'))for(const s of model.sources)node(notes,'small','Welch segment · '+s.segment+' samples');
 paint();
 saveChart(tools,chart,model,hidden);
}
// Compare the selected profile and the published triplets separately. A
// different simulated draw or digitized observation is not a specification.
function axisSummary(r,sensor){
 const gyro=sensor==='Gyro',config=r.document[gyro?'gyroscope':'accelerometer'];
 const varies=v=>Array.isArray(v)&&v.length===3&&new Set(v).size>1;
 const configured=Object.values(config).some(v=>Array.isArray(v)&&
  (Array.isArray(v[0])?varies(v.map((row,i)=>row[i])):varies(v)));
 const fields=gyro?{
  arw_deg_sqrt_h:'angular random walk',gyro_stability_deg_h:'bias stability',
  gyro_density_deg_s_sqrt_hz:'noise density',gyro_repeatability_deg_s:'bias repeatability',
  gyro_temp_error_deg_s:'temperature error',gyro_bandwidth_hz:'bandwidth'
 }:{vrw_m_s_sqrt_h:'velocity random walk',accel_stability_ug:'bias stability',accel_density_ug_sqrt_hz:'noise density'};
 const different=Object.keys(fields).filter(k=>varies(r.published?.[k])).map(k=>fields[k]);
 return {configured,different};
}
function plotPanel(parent,rows,controls=node(parent,'div','','controls')){
 const simulated=rows.every(r=>r.curves);
 const coverage=new Set(rows.map(coverageLabel));
 if(coverage.size>1)node(parent,'p','These profiles include different error processes. A lower curve can reflect omitted bias terms.');
 if(rows.length===1&&studies[rows[0].identity.name])node(parent,'small','Diamonds trace the printed manufacturer figure. Open Error contributions and reference data to overlay a separate experimental fit.');
 const choices=['Allan deviation','Full-scale residual'];
 if(simulated)choices.splice(1,0,'Amplitude spectral density','Rate error','Integrated drift','Power spectral density','FFT amplitude');
 let visibility;
 const grid=node(parent,'div','','plots');
 const additional=fold(parent,'More plots · power spectrum, FFT and full-scale residual');
 additional.hidden=!simulated;
 const extra=node(additional,'div','','plots');
 let datasets,extended=true;
 const [sensor,axis]=plotView.split(' ');
 selectControl(controls,'Sensor',['Gyroscope','Accelerometer'],sensor==='Gyro'?'Gyroscope':'Accelerometer',v=>{
  plotView=(v==='Gyroscope'?'Gyro':'Accel')+' '+plotView.split(' ')[1];redraw();
 });
 const axisSelect=selectControl(controls,'Axis',['X','Y','Z','All axes'],axis==='XYZ'?'All axes':axis,v=>{
  plotView=plotView.split(' ')[0]+' '+(v==='All axes'?'XYZ':v);redraw();
 });
 const options=fold(controls,'Chart options');
 const axisNote=node(parent,'small','','axisNote');
 grid.before(axisNote);
 function describeAxes(){
  const [sensor,axis]=plotView.split(' ');
  const summaries=rows.map(r=>axisSummary(r,sensor));
  const shared=summaries.every(s=>!s.configured&&!s.different.length);
  const label=axisSelect.parentElement;
  if(shared)options.querySelector('summary').after(label);
  else controls.insertBefore(label,options);
  axisNote.replaceChildren();
  if(rows.length>1)node(axisNote,'strong',plotIdentity(rows,plotView).context+' — ');
  summaries.forEach(({configured,different},i)=>{
   if(shared&&i)return;
   const prefix=rows.length>1&&!shared?displayName(rows[i])+' · ':'';
   const spec=different.length?'Published values vary by axis for '+different.join(', ')+'. ':'';
   const model=configured?'The selected model uses axis-specific parameters.':shared&&rows.length>1?'Each model uses the same parameters across its axes.':'The model uses the same parameters for X, Y and Z.';
   node(axisNote,'span',prefix+spec+model+' ');
  });
  if(shared)node(axisNote,'span',axis==='XYZ'?'Separate simulation draws can differ.':(rows.length===1?'Showing '+axis+' as a representative axis. ':'')+'See Chart options for other axes.');
  const figure=rows.length===1&&studies[rows[0].identity.name]?.fits[sensor==='Gyro'?'gyro':'accel']?.figure;
  if(figure&&!figure.values.unspecified)node(axisNote,'span',' Diamonds show the manufacturer’s observations for each selected axis.');
 }

 function option(label,callback){
  const input=node(node(options,'label',label),'input','');
  input.type='checkbox';
  input.onchange=()=>{callback(input.checked);redraw()};
 }
 option('Allan variance',checked=>{choices[0]=checked?'Allan variance':'Allan deviation'});
 if(simulated)option('Native-rate simulation only',checked=>{extended=!checked});
 const observer=new IntersectionObserver(entries=>{
  for(const entry of entries){
   if(!entry.isIntersecting||!entry.target.isConnected)continue;
   const box=entry.target;
   observer.unobserve(box);
   datasets??=Promise.all(rows.map(unpack));
   datasets.then(values=>{
    if(!box.isConnected)return;
    box.replaceChildren();renderFigure(box,tracesFor(rows,values,box.dataset.title,plotView,extended),visibility);
   }).catch(error=>{box.textContent='Chart data unavailable. Keep the matching catalog-data folder beside the HTML file.';console.error(error)});
  }
 },{rootMargin:'160px'});
 function redraw(){
  const url=location.hash.split('?')[0],params=queryState();
  if(plotView==='Gyro X')params.delete('view');else params.set('view',plotView);
  const query=params.toString().replace(/^model=(?=&|$)/,'model');
  const next=url+(query?'?'+query:'');
  if(url.startsWith('#/compare/'))lastComparison=next;
  history.replaceState(null,'',next);
  describeAxes();
  disposePlots();
  activeCharts.set(grid,()=>observer.disconnect());
  visibility={hidden:new Set(),listeners:[]};
  grid.replaceChildren();extra.replaceChildren();
  choices.forEach((title,i)=>{
   const box=node(i<4?grid:extra,'div','','plot');
   box.dataset.title=title;if(!i)box.classList.add('principal');
   node(box,'h3',chartTitle(title,plotView));observer.observe(box);
  });
 }

 redraw();
}
