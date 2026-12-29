// The browser consumes display-unit values from catalog_data.py. Zoom and visibility
// only affect rendering. Downloads always use the original numerical series.
const channels=['Gyro X','Gyro Y','Gyro Z','Accel X','Accel Y','Accel Z'];
const sampleLabel='Native-rate simulation';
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
 return scientificLabel(value,3);
}
function scientificLabel(value,digits){
 const [mantissa,exponent]=value.toExponential(digits-1).split('e');
 return (Number(mantissa)===1?'':Number(mantissa)+' × ')+powerOfTen(Number(exponent));
}
function tickLabel(value){
 const exponent=Math.log10(value);
 if(Number.isFinite(exponent)&&Math.abs(exponent-Math.round(exponent))<1e-8){
  const n=Math.round(exponent);
  return n>=-4&&n<=3?String(+value.toPrecision(4)):powerOfTen(n);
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
  nameTextStyle:{fontSize:12,color:'#354e60'},axisLabel:{fontSize:type==='log'?13:12,color:'#425969',formatter:type==='log'?tickLabel:linearTick,hideOverlap:true},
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
 button.dataset.expand=title;
 function restore(){
  button.textContent='⤡';button.setAttribute('aria-label','Restore '+title);
 }
 if(box.classList.contains('big')){
  box.parentNode.setAttribute('aria-label',title);
  restore();
 }else button.setAttribute('aria-label','Expand '+title);
 button.onclick=()=>{
  if(box.classList.contains('big')){box.parentNode.close();return}
  const marker=document.createComment('chart');
  box.before(marker);
  const dialog=node(main,'dialog','','largeFigure');
  dialog.setAttribute('aria-label',title);
  dialog.append(box);box.classList.add('big');
  restore();
  dialog.onclose=()=>{
   marker.replaceWith(box);box.classList.remove('big');dialog.remove();
   const current=box.querySelector('[data-expand]')||button;
   current.textContent='⤢';current.setAttribute('aria-label','Expand '+current.dataset.expand);
   if(box.isConnected)current.focus();
  };
  dialog.showModal();button.focus();
 };
 return button;
}
function previewChart(fig,rows,featuredChannel){
 const channel=featuredChannel||'Gyro X',gyro=channel==='Gyro X';
 const unit=gyro?'°/s':'m/s²',title=(gyro?'Gyroscope':'Accelerometer')+' Allan deviation';
 const host=node(fig,'div','','previewChart');
 host.setAttribute('role','img');host.setAttribute('aria-label',(featuredChannel?title+' · digitized manufacturer readings':channelName(channel)+' Allan deviation')+' ('+unit+') versus averaging time in seconds');
 const chart=chartInstance(host);
 const kinds=featuredChannel?[]:[['preview','Analytical prediction']];
 if(!featuredChannel)kinds.push(['native',sampleLabel],['median','Simulation median']);
 const sets=featuredChannel?rows.map(r=>[r]):groups(rows,r=>JSON.stringify([r.preview_signature,r.preview_x,r.preview_y]));
 const series=[],lines=[];
 const legend=node(fig,'figcaption','','axes previewLegend');
 const hidden=new Set();
 const visible=()=>series.filter(t=>!hidden.has(t.owner)&&!hidden.has(t.kind));
 const refresh=()=>chart.setOption({series:visible()},{replaceMerge:['series']});
 const controls=node(fig,'div','','links previewActions');
 expandControl(controls,fig,title);
 const menu=fold(controls,featuredChannel?'Figure data and sources':'Figure data');
 if(featuredChannel){
  anchor(controls,'Compare these sensors →',withView('#/compare/'+rows.map(selectionId).join('/')));
  node(menu,'small','Approximate readings from manufacturer figures. Breaks mark gaps larger than half a decade. The comparison opens the catalog models alongside the readings.');
 }else if(rows.some(r=>r.native_y.length||r.median_y.length)){
  const label=node(menu,'label','');
  const checks=node(label,'input','');checks.type='checkbox';
  label.append(' Show simulated checks');
  const optional=kinds.slice(1).map(k=>k[1]);
  optional.forEach(k=>hidden.add(k));
  checks.onchange=()=>{optional.forEach(k=>checks.checked?hidden.delete(k):hidden.add(k));refresh()};
  node(menu,'small','Solid lines show one run at the configured rate. Dots show the simulated median per scale before clipping and quantization. These check the model equations only.');
 }
 const tools=node(menu,'div','','links');
 sets.forEach((members,i)=>{
  const color=colors[i]||'hsl('+((i*137)%360)+',65%,33%)';
  const names=members.map(displayName).join(', ');
  const basis=noiseBasis(members[0],'gyro');
  const shared=members.every(r=>noiseBasis(r,'gyro')===basis)&&isProxy(members[0]);
  const title=members.length===1?names:(shared?basis:members.length+' devices')+' · '+fmt(members[0].channels['Gyro X'].walk)+' °/√h';
  const button=node(legend,'button',(featuredChannel?'◆ ':'┄ ')+title);
  button.style.color=color;
  button.title=names;button.setAttribute('aria-label','Toggle '+names);button.setAttribute('aria-pressed','true');
  button.onclick=()=>{
   const hide=button.getAttribute('aria-pressed')==='true';
   button.setAttribute('aria-pressed',String(!hide));
   for(const r of members)if(hide)hidden.add(displayName(r));else hidden.delete(displayName(r));
   refresh();
  };
  for(const r of members){
   const owner=displayName(r);
   const entry=node(tools,'div','');
   anchor(entry,owner+' · '+labelFor(r),featuredChannel?withView(deviceUrl(r)):deviceUrl(r));
   if(featuredChannel){
    const fit=studies[r.identity.name].fits[gyro?'gyro':'accel'],f=fit.figure;
    const axis=f.values.unspecified?'unspecified':'X';
    const source=f.edition||'Analog Devices Rev. '+f.revision+' · Fig. '+f.figure;
    const reading=r.horizon.comparison[gyro?'gyro':'accel'];
    const trace=reading.traces[axis];
    const x=trace.tau_s,y=trace.deviation;
    const label='Digitized figure · '+(axis==='X'?'X axis':'axis unspecified');
    node(entry,'small',label+' · '+numberLabel(x[0])+'–'+numberLabel(x.at(-1))+' s');
    timeSource(node(entry,'small',''),reading);
    lines.push({label:owner,profile:'',device:r.identity.name,channel:gyro?'Gyroscope':'Accelerometer',axis,published:true,
     color,name:label,x,y,source,source_sha256:f.sha256,condition:f.condition,devices:f.devices});
    series.push({owner,name:owner+' · '+label+'\n'+source,type:'line',color,symbol:'diamond',symbolSize:5,
     lineStyle:{width:1.4},connectNulls:false,data:y.flatMap((v,j)=>trace.gap_indices.includes(j)?[null,[x[j],v]]:[[x[j],v]])});
    continue;
   }
   node(entry,'small',joinLabel(classNameFor('scope',scopeCode(r,channel)),noiseBasis(r,'gyro')));
   node(entry,'small','Allan samples · '+timeEvidence(r,channel).evidence);
   for(const [kind,label] of kinds){
    const x=r[kind+'_x'],y=r[kind+'_y'];
    if(!y.length)continue;
    const printed=traceFor(sourceFor(r,'gyro','X'),'X');
    const figureRange=fitInterval(r,'gyro')||(printed?[printed.tau_s[0],printed.tau_s.at(-1)]:null);
    lines.push({label:owner,device:r.identity.name,profile:key(r),channel,color,name:label,x,y,figureRange,partial:!printed&&scopeCode(r,channel)==='white',markers:kind==='median',
     gaps:printed?.gap_indices.map(j=>[printed.tau_s[j-1],printed.tau_s[j]]),basis:noiseBasis(r,'gyro')});
    node(entry,'small',label+' · '+numberLabel(x[0])+'–'+numberLabel(x.at(-1))+' s');
    if(kind==='preview'&&r!==members[0])continue;
    const data=y.map((v,j)=>[x[j],v]).filter(([t,v])=>t>0&&v>0&&(!r.horizon.recommendation||t<=figureRange[1]));
    const name=(kind==='preview'?names:owner)+' · '+label;
    series.push({owner,name,kind:label,type:kind==='median'?'scatter':'line',color,
     symbolSize:3,showSymbol:false,lineStyle:{type:kind==='preview'?'dashed':'solid',width:1.8},data});
   }
  }
 });
 chart.setOption({animation:false,grid:{left:70,right:24,top:16,bottom:50},
  tooltip:{trigger:'axis',confine:true,renderMode:'richText',textStyle:{fontSize:12},
   formatter:items=>items.map(p=>featuredChannel?
    p.seriesName+'\n'+p.value[0]+' s\n'+p.value[1]+' '+unit:
    p.seriesName+' · '+numberLabel(p.value[0])+' s · '+numberLabel(p.value[1])+' °/s').join('\n'),
   axisPointer:crosshair()},
  xAxis:axisOptions('Averaging time (s)','log','x'),yAxis:axisOptions(featuredChannel?'Allan deviation ('+unit+')':ordinate('Allan deviation',unit,channel).label,'log','y'),series:visible()});
 const detail=node(fig,'small',featuredChannel?'Diamonds trace published curves. ADIS16470 leaves the axis unspecified. Test conditions differ.':
  rows.some(r=>timeEvidence(r,channel).times.length)?
  'Dashed lines show configured predictions. Averaging beyond the source readings is extrapolation. No run duration is validated.':
  'Dashed lines show model predictions. No matching physical curve establishes how these devices behave at long averaging times.');
 controls.before(detail);
 saveChart(node(menu,'div','','links'),chart,{chart:'Allan deviation',channel:featuredChannel?title.split(' ')[0]:channel,context:featuredChannel?'Digitized manufacturer figures · '+title.split(' ')[0]:'Configured profiles · '+channelName(channel),xlabel:'Averaging time (s)',ylabel:unit,lines},hidden);
}
function addStressLines(lines,h,common,squared,project){
 const curve=h.stress_curve,s=h.stress_case,c=common.channel;
 const fit=s.traces.find(t=>t.sensor===(c.startsWith('Gyro')?'gyro':'accel')&&t.axis===c.at(-1));
 const span=fit?[fit.first_s,fit.last_s]:null;
 const extra={...common,stress:true,stressKind:s.kind,color:'#934263',figureRange:span,
  displayStart:fit&&!project?span[0]:null,displayEnd:fit&&!project?span[1]:null,
  source:fit?.url,source_sha256:fit?.source_sha256};
 const note=s.source+'. '+s.warning;
 lines.push({...extra,x:curve.tau,y:curve.values[squared][c],dash:'dashed',
  name:s.label+(fit&&!project?'':' · extrapolation'),basis:note});
 lines.push({...extra,x:curve.times,y:curve.estimates[c][squared],markers:true,dash:'solid',
  name:'Stress simulation · '+curve.runs+' runs',
  basis:'Mean Allan variance or its square root. '+curve.windows+' adjacent blocks per run, before clipping and rounding. '+note});
 const reading=curve.readings?.[c];
 if(reading&&fit)lines.push({...common,published:true,markers:true,overlay:true,dash:'solid',color:'#2f678c',
  name:fit?'Kos et al. · digitized':'Oxford · separate study',source:reading.url,source_sha256:reading.sha256,
  x:reading.tau,y:reading.values[squared],basis:reading.title+'. '+reading.condition});
}
function tracesFor(rows,datasets,title,view,project,showProxy=false,showShort=false,showStress=false,showGrowth=false,showWalk=false,showReplay=false,showPath=false){
 const identity=plotIdentity(rows,view);
 const selected=view.endsWith('XYZ')?channels.filter(c=>c.startsWith(view.split(' ')[0])):[view];
 const lines=[];
 const sources=[];
 let figure;
 datasets.forEach(({figures,multiscale,...metadata},i)=>{
  const r=rows[i],f=figures.find(g=>g.title===title);
  if(!f)return;
  figure=f;
  sources.push({...metadata,classification:profileSummary(r,view),owner:identity.owner(r),displayName:displayName(r),profileLabel:labelFor(r),selection:key(r),...(f.prediction?{multiscale,landmarks:f.prediction.landmarks,
   parameters:r.document,nativeTau:f.x,nativeEstimator:'Overlapping · stride one native sample · single realization'}:{}),revision:r.document.metadata.revision,condition:r.offering.condition,
   assumptions:r.offering.description,caveats:r.offering.caveats,sources:r.citations.map(c=>c.source.url),
   controls:record(r).controls,draws:r.draws});
  const source=r.horizon.comparison[view.startsWith('Gyro')?'gyro':'accel'];
  const first=lines.length;
  selected.forEach((channel,j)=>{
   const index=rows.length===1?channels.indexOf(channel)%3:i*selected.length+j;
   const color=colors[index]||'hsl('+((index*137)%360)+',65%,35%)';
   const label=identity.label(r,channel);
   for(const trace of f.traces){
    const optional=Boolean(f.prediction);
    if(f.prediction&&trace.name==='White model')continue;
    const y=trace.values[channel];
    if(!y)continue;
    const dash=trace.name==='From published walk'?'dotted':trace.name==='White model'||trace.name.endsWith('assumption')?'dashed':'solid';
    lines.push({profile:key(r),channel,label,color,dash,name:f.prediction&&trace.name==='Simulated'?sampleLabel:trace.name,basis:trace.basis,x:f.x,y,optional});
   }
   const prediction=f.prediction;
   if(!prediction?.values[channel])return;
   const common={profile:key(r),channel,label,color};
   const analytic={...common,color:rows.length===1&&selected.length===1?'#344250':color,dash:'dashed',x:prediction.tau,
    basis:'Continuous independent additive processes before clipping and rounding · paper §6.2–6.3.'};
   const processes=Object.keys(prediction.components[channel]).filter(name=>!name.startsWith('Flicker ·'));
   const axis=channel.at(-1),sensor=channel.startsWith('Gyro')?'gyro':'accel';
   const reading=traceFor(source,axis),squared=title==='Allan variance';
   const ordinate=v=>squared?v*v:v;
   const board=rows.length===1&&r.horizon.board_fit;
   const tail=reading?.agreement?reading.tau_s.findIndex(t=>t>analytic.x.at(-1)):-1;
   const configured={...analytic,name:'Analytical prediction',y:prediction.values[channel],processes};
   if(tail>=0){
    configured.x=analytic.x.concat(reading.tau_s.slice(tail));
    configured.y=configured.y.concat(reading.agreement.configured_deviation.slice(tail).map(ordinate));
   }
   lines.push(configured);
   if(showPath&&r.horizon.path_curve){
    const curve=r.horizon.path_curve[sensor];
    lines.push({...common,name:'25 °C figure fit',pathFit:true,dash:'dotted',color:rows.length===1&&selected.length===1?'#773a99':color,
     x:curve.tau,y:curve.values[Number(squared)][channel],source:source.url,source_sha256:source.source_sha256,
     basis:source.title+' · Experimental fit to the same figure. No elapsed-time qualification.'});
   }
   if(showPath&&(r.horizon.sparse_curves||r.horizon.board_curves)){
    const fit=(r.horizon.sparse_curves||r.horizon.board_curves)[channel];
    lines.push({...common,name:r.horizon.board_curves?'Peak error fit · 100 Hz board':'Pulse figure comparison',pathFit:true,sparse:true,dash:'dotted',
     color:rows.length===1&&selected.length===1?'#773a99':color,x:fit.tau,y:squared?fit.variance:fit.deviation,
     source:source.url,source_sha256:source.source_sha256,
     basis:source.title+' · Retrospective comparison at readable samples only. No elapsed-time qualification.'});
   }
   if(board&&reading?.board_deviation){
    const fit=board.panels[sensor][axis];
    lines.push({...common,name:'Board fit · 100 Hz',dash:'dashed',color:selected.length===1?'#773a99':color,
     x:reading.tau_s,y:reading.board_deviation.map(ordinate),fitRange:[0.1,fit.calibration_s[1]],
     source:source.url,source_sha256:source.source_sha256,basis:board.method+' '+board.status});
   }
   if(showReplay&&reading){
    for(const [role,sim] of Object.entries(r.horizon.replay?.[sensor]||{})){
     const fitted=role==='board';
     if(fitted&&!board)continue;
     lines.push({...common,markers:true,dash:'solid',color:selected.length===1?(fitted?'#773a99':'#344250'):color,
      name:(fitted?'Board':'Selected')+' simulation · '+sim.runs+' runs',x:sim.tau_s,
      y:sim.simulated.map(v=>ordinate(v['XYZ'.indexOf(axis)])),basis:sim.method+' '+sim.windows+' blocks per path. Seed '+sim.seed+'.',
      fitRange:fitted?[0.1,board.panels[sensor][axis].calibration_s[1]]:null});
    }
   }
   if(showShort&&r.horizon.short_curves){
    const short=r.horizon.short_case,curve=r.horizon.short_curves[channel];
    lines.push({...common,name:short.document.metadata.tags.includes('board_study')?'100 Hz board fit':'Short-time figure fit',x:curve.tau,y:title==='Allan variance'?curve.variance:curve.deviation,
     dash:'dashed',color:'#674596',source:short.document.metadata.sources[0].url,source_sha256:short.source_sha256,
     basis:short.source+'. '+short.warning});
   }
   if(showStress&&r.horizon.stress_curve&&!(r.horizon.stress_case.kind==='family_stress'&&channel.startsWith('Gyro')))
    addStressLines(lines,r.horizon,common,Number(title==='Allan variance'),project);
   if(showWalk&&walkApplies(r.horizon,channel.startsWith('Gyro')?'gyro':'accel',channel.at(-1))){
    const {walk_case:s,walk_curve:curve}=r.horizon;
    lines.push({...common,stress:true,name:s.label+' · hypothetical',x:curve.tau,
     y:curve.values[Number(title==='Allan variance')][channel],dash:'dashed',color:'#815393',
     basis:s.source+' '+s.warning});
   }
   if(showGrowth&&r.horizon.growth_curve){
    const {growth_case:s,growth_curve:curve}=r.horizon;
    if(s.kind!=='family_stress'||!channel.startsWith('Gyro')){
     lines.push({...common,stress:true,name:s.label+' · hypothetical',x:curve.tau,
      y:curve.values[Number(title==='Allan variance')][channel],dash:'dashed',color:'#815393',
      basis:s.source+' '+s.warning});
    }
   }
   if(showProxy&&r.horizon.proxy_curve){
    const curve=r.horizon.proxy_curve,scenario=r.horizon.scenario;
    const panel=r.horizon.axis_review?.panels[channel.startsWith('Gyro')?'gyro':'accel'];
    const axis=channel.at(-1),review=panel?.axes[axis],squared=Number(title==='Allan variance');
    const span=scenario.kind==='replay'?review.replay:review;
    const intervals=scenario.allan_window_s?[scenario.allan_window_s]:span&&!project?[[span.first_s,span.last_s]]:undefined;
    const suffix=scenario.allan_window_s?'':review?(project?' · includes extrapolation':''):scenario.kind==='stress'?' · assumed':' · extrapolation';
    lines.push({...common,name:scenario.label+suffix,x:curve.tau,intervals,
     y:curve.values[squared][channel],dash:'dashed',color:review?'#7041a1':'#a34e16',
     basis:scenario.source+'. '+scenario.warning});
    if(panel?.simulation){
     const sim=panel.simulation;
     lines.push({...common,name:'Axis fit simulation · '+sim.runs,markers:true,dash:'solid',color:'#7041a1',intervals,
      x:sim.estimates.map(v=>v.tau_s),y:sim.values[squared]['XYZ'.indexOf(axis)],
      basis:'Square root of mean Allan variance for deviation, mean variance for variance. '+sim.windows+' adjacent blocks per run. Seed '+sim.seed+'.'});
    }
   }
   const study=source&&!r.horizon.recommendation&&studies[r.identity.name];
   const observed=sourceFor(r,view.startsWith('Gyro')?'gyro':'accel',channel.at(-1));
   const printed=traceFor(observed,channel.at(-1));
   if(printed&&(!observed.traces.unspecified||j===0)){
    const unnamed=Boolean(observed.traces.unspecified);
    const name=(observed.separate?'Separate study':'Digitized figure')+(unnamed?' · axis unspecified':'')+(observed.provisional?' · provisional':'');
    lines.push({...common,name,published:true,overlay:rows.length===1,provisional:observed.provisional,
     sourceAxis:unnamed?'unspecified':channel.at(-1),separate:observed.separate,gap_indices:printed.gap_indices,
     label:unnamed?identity.owner(r):label,color:rows.length===1&&selected.length===1?'#a34e16':color,
     markers:true,dash:'solid',x:printed.tau_s,y:title==='Allan variance'?printed.variance:printed.deviation,
     source:observed.url,source_sha256:observed.source_sha256,basis:observed.title+' · '+observed.condition});
   }
   if(study&&rows.length===1&&!r.horizon.recommendation){
    const fit=study.fits[channel.startsWith('Gyro')?'gyro':'accel'];
    const f=fit.figure;
    const basis=f.image_url?f.edition+' · '+f.condition+' · digitized from the original image. Fits use baseline white noise.':'Analog Devices Rev. '+f.revision+' · Fig. '+f.figure+' · '+f.condition+' · digitized from PDF paths, approximate. Fits use baseline white noise.';
    for(const [name,series] of Object.entries(fit.overlays)){
     const simulated=name==='Fit simulation median';
     if(name==='Digitized figure'||simulated&&!multiscale)continue;
     const axis=series.unspecified?'unspecified':channel.at(-1);
     if(axis==='unspecified'&&j>0)continue;
     lines.push({...common,name:axis==='unspecified'?name+' · axis unspecified':name,optional:true,overlay:true,
      source_sha256:f.sha256,color:'#71359b',markers:simulated,dash:simulated?'solid':'dashed',
      x:simulated?fit.simulation_tau_s:f.tau_s,y:series[axis][Number(title==='Allan variance')],basis});
    }
    const trial=study.growth.fits[channel.startsWith('Gyro')?'gyro':'accel'];
    const alternative=metadata.horizon_report?.long_fit;
    const long=alternative?.document&&alternative.scores[channel.startsWith('Gyro')?'gyro':'accel'];
    const preferred=!alternative&&trial.screen&&r.offering.profile==='nominal';
    const squared=Number(title==='Allan variance');
    const intervals=r.horizon.alternative_intervals_s[channel.startsWith('Gyro')?'gyro':'accel'];
    if(long&&intervals?.length){
     const axis='XYZ'.indexOf(channel.at(-1));
     const method=long.code==='FR'?'Flicker + bias walk':'Finite-band flicker';
     lines.push({...common,intervals,optional:true,name:'Long-duration fit',color:'#a82879',dash:'dashed',
      x:long.curve.tau,y:long.curve.values[squared][axis],
      basis:method+' · experimental prediction within figure support. '+basis});
     if(long.simulation.tau.some(t=>intervals.some(([a,b])=>a<=t&&t<=b)))lines.push({...common,intervals,optional:true,name:'Fit simulation · '+alternative.runs+' runs',
      color:'#a82879',markers:true,dash:'solid',x:long.simulation.tau,y:long.simulation.values[squared][axis],
      basis:method+' · '+(squared?'Mean Allan variance':'Square root of mean Allan variance')+
       ' · '+alternative.blocks+' adjacent windows per run before clipping and rounding.'});
     sources.at(-1).longMethod=method;
    }else if(long) sources.at(-1).fitWithheld=true;
    const palette=['#a82879','#a82879','#2c7058','#6b7280','#6757b0','#b45309'];
    for(const [i,[name,curves]] of Object.entries(fit.growth_curves).entries()){
     if(long?.code==='FR'&&i===0)continue;
     const median=i===1;
     if(median&&!multiscale)continue;
     const values=curves[squared];
     lines.push({...common,name,optional:true,growth:true,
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
     lines.push({...common,name,color:rows.length===1&&selected.length===1?(idx===1?'#245abb':'#925111'):color,dash:'dotted',markers:true,optional:true,x:multiscale.tau,y:samples[idx],basis:multiscale.scope});
    }
   }
   const terms=Object.entries(prediction.components[channel]);
   if(terms.length>1)terms.forEach(([name,y],t)=>{
    lines.push({...analytic,name,y,dash:'dotted',component:true,optional:true,color:rows.length===1&&selected.length===1?colors[(t+2)%colors.length]:color});
   });
  });
  if(f.prediction){
   sources.at(-1).horizon=r.horizon;
   for(const line of lines.slice(first)){
    line.device=r.identity.name;
    if(line.stress)continue;
    const axis=line.channel.at(-1);
    const trace=traceFor(sourceFor(r,view.startsWith('Gyro')?'gyro':'accel',axis),axis);
    if(trace?.gap_indices.length)line.gaps=trace.gap_indices.map(j=>[trace.tau_s[j-1],trace.tau_s[j]]);
    const span=trace?[trace.tau_s[0],trace.tau_s.at(-1)]:null;
    const fitted=fitInterval(r,view.startsWith('Gyro')?'gyro':'accel');
    line.figureRange=line.published?span:fitted||span;
    if(!span&&scopeCode(r,line.channel)==='white')line.partial=true;
    // Path fits already stop at their own checked vector coordinates. A rounded
    // digitization endpoint (3599.977 s) would discard the 3600 s fit sample.
    if(!line.published&&!line.pathFit&&line.figureRange&&!project)line.displayEnd=line.figureRange[1];
   }
  }
 });
 const {xlabel,xunit,scale,units,note}=figure;
 return {chart:chartTitle(title,view),vocabulary,context:identity.context,channel:view,xlabel:xlabel+' ('+xunit+')',xunit,ylabel:units[view.split(' ')[0]],scale,note,sources,lines};
}
function csvText(rows){
 return rows.map(row=>row.map(v=>'"'+String(v??'').replaceAll('"','""')+'"').join(',')).join('\n');
}
function saveCSV(rows,filename){
 saveCSVText(csvText(rows),filename);
}
function saveCSVText(content,filename){
 const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([content],{type:'text/csv;charset=utf-8'}));a.download=filename;
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
function timeStatus(line,t){
 if(line.pathFit)return 'Experimental · fitted to the displayed figure';
 if(line.fitRange)return t>=line.fitRange[0]&&t<=line.fitRange[1]?'Board calibration span':'Board extrapolation';
 if(line.published)return line.provisional?'Provisional digitization':line.separate?'Separate study':'Digitized observation';
 if(line.stress)return line.figureRange&&t>=line.figureRange[0]&&t<=line.figureRange[1]?'Stress only · inside sample span':'Unqualified extrapolation';
 if(line.intervals)return line.intervals.some(([lo,hi])=>lo<=t&&t<=hi)?'Within experimental screen':'Outside experimental screen';
 if(line.figureRange){
  if(t<line.figureRange[0]||t>line.figureRange[1])return 'Extrapolation';
  return line.gaps?.some(([lo,hi])=>lo<t&&t<hi)?'Gap in source readings':'Figure span only';
 }
 if(line.partial)return 'Partial model · white noise only';
 return line.figureRange===null?'Model only · no matching curve':'';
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
  function role(l){
   if(l.published)return 'Source reading';
   if(l.stress)return l.markers?'Sensitivity simulation':'Sensitivity test';
   if(l.component)return 'Analytical component';
   if(l.markers||l.name===sampleLabel||l.name==='Simulated')return 'Simulation';
   if(l.intervals||l.growth||l.overlay)return 'Experimental fit';
   if(l.name.endsWith('assumption'))return 'Sensitivity test';
   return 'Model prediction';
  }
  const profiles=new Map((model.sources||[]).map(s=>[s.selection,s.classification]));
  const csv=[['Profile','Channel','Series',xlabel,ylabel,'Device','Source','Source SHA-256','Time evidence','Source axis','Role','Basis','Selected model scope','Physical duration validated'],...lines.flatMap(l=>l.x.map((v,i)=>
   [l.profile,l.channel,l.name,v,l.y[i],l.device,l.source,l.source_sha256,timeStatus(l,v),l.sourceAxis||l.axis,role(l),l.basis,
    profiles.has(l.profile)?classNameFor('scope',profiles.get(l.profile).scope):'',
    profiles.has(l.profile)?classNameFor('validation',profiles.get(l.profile).validation):'']
  ))];
  saveCSV(csv,filename+'.csv');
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
function chartSubheading(notes,title){
 const part=node(notes,'div','');
 node(part,'h4',title);
 return part;
}
function chartDetails(notes,model,allan,log){
 const {lines,chart:title,ylabel}=model;
 const spectral=title.includes('spectral'),fft=title==='FFT amplitude';
 const duration=t=>t>=172800?fmt(t/86400)+' days':t>=3600?fmt(t/3600)+' h':t<1?fmt(t*1000)+' ms':fmt(t)+' s';
 const interval=x=>duration(x[0])+' – '+duration(x.at(-1));
 function group(label){
  node(notes,'h4',label);
  return node(notes,'dl','','chartFacts');
 }
 function fact(list,key,value,topic,code){
  const item=metricRow(list,key,value);
  if(topic)classHelp(item.previousElementSibling,topic,[code],panel=>{
   const link=guideLink(panel,topic==='window'?'Explore spectral analysis →':'Explore Allan deviation →',topic==='window'?'analysis':'allan');
   link.onclick=()=>panel.close();
  });
  return item;
 }
 if(spectral||fft){
  const method=group(spectral?'Welch spectrum':'FFT amplitude');
  fact(method,'Window',spectral?'Periodic Hann':'Rectangular','window',spectral?'hann':'rectangular');
  if(spectral){
   if(new Set(model.sources.map(s=>s.segment)).size===1)fact(method,'Segment length',model.sources[0].segment+' samples');
   fact(method,'Overlap','50% between adjacent segments');
   fact(method,'Preprocessing','Subtract each segment mean');
  }else fact(method,'Input','First 64 samples with the mean removed');
 }
 for(const s of model.sources){
  const list=group(joinLabel(s.displayName,s.profileLabel));
  fact(list,'Sample rate',fmt(s.frequency_hz)+' Hz');
  if(spectral&&model.sources.some(other=>other.segment!==s.segment))fact(list,'Segment length',s.segment+' samples');
  if(s.samples){
   fact(list,'Simulated record',s.samples.toLocaleString('en-US')+' samples · '+duration(s.duration_s));
   if(allan)fact(list,'Native τ',interval(s.nativeTau)+' · one-sample stride','averaging','native');
  }
  if(!allan)continue;
  const predictions=lines.filter(l=>l.profile===s.selection&&l.name==='Analytical prediction');
  if(predictions.length){
   const terms=[...new Set(predictions.flatMap(l=>l.processes))];
   fact(list,'Model terms',terms.join(', ').replace('White model','White noise'));
   fact(list,'Analytical τ',interval(predictions[0].x)+' · full model domain');
   if(terms.some(k=>['Flicker','Gauss–Markov'].includes(k)))node(notes,'small','Bias time scales are inputs. A simulated turnover cannot establish hardware stability.');
  }
  const m=s.multiscale;
  if(m){
   const runs=group('Multiscale simulation');
   fact(runs,'Averaging time τ',interval(m.tau),'averaging','blocks');
   fact(runs,'Runs per scale',m.runs+' independent runs');
   fact(runs,'Blocks per run',m.blocks.toLocaleString('en-US'));
   fact(runs,'Samples per block',[m.block_size[0],m.block_size.at(-1)].map(v=>v.toLocaleString('en-US')).join(' – '));
   fact(runs,'Longest record',duration(m.duration_s.at(-1)));
   node(notes,'small','P10–P90 shows spread across simulated runs. Overlapping differences within a run are dependent.');
  }
  const inputs=chartSubheading(notes,'Assumptions and reproducibility');
  if(s.samples)node(inputs,'small','Measurement seed · '+s.seed);
  const origin=node(inputs,'small',s.assumptions);
  if(vocabulary.evidence.values[s.evidence])classHelp(origin,'evidence',[s.evidence],p=>node(p,'p',s.assumptions));
  if(m)node(inputs,'small','Each scale preserves the native additive state and block average covariance. Estimates advance one block. Constant startup bias cancels.');
  if(s.fitWithheld)node(inputs,'small','The long-duration fit has no interval passing both figure and independent checks.');
  const intervals=s.horizon.alternative_intervals_s[model.channel.startsWith('Gyro')?'gyro':'accel'];
  if(intervals?.length)node(inputs,'small','Separate experimental fit · '+intervals.map(([a,b])=>timeLabel(a)+' – '+timeLabel(b)).join(', ')+' of averaging time only.');
  if(s.figureStudy)node(inputs,'small','Diamonds show digitized values. Purple dots show candidate simulation medians. The candidate uses baseline white noise and '+s.figureStudy.process+' · '+s.figureStudy.runs+' runs per scale · seed '+s.figureStudy.seed+'. See Manufacturer curves and experimental fits below.');
  if(s.growth)node(inputs,'small','Walk fit · '+s.growth.runs+' runs per scale · seed '+s.growth.seed+'. Separate fits keep the baseline white noise fixed. GM drift uses a stationary Gauss–Markov process. The fit components belong to the flicker + walk candidate.');
 }
 const method=chartSubheading(notes,'Series definitions and chart controls');
 if(!spectral&&!fft)node(method,'small',model.note);
 for(const basis of new Set(lines.map(l=>l.basis).filter(Boolean)))node(method,'small',basis);
 if(model.display)node(method,'small','CSV and arrays retain '+ylabel+'. Display uses 1 g = 9.80665 m/s².');
 if(log)node(method,'small','Nonpositive coordinates are omitted from the log plot and retained in numerical exports.');
 node(method,'small','Ctrl + wheel or pinch to zoom. Drag to pan. CSV and arrays include all points for the selected channels.');
}
// Explain the series actually supplied for this selection. Never infer a hardware
// accuracy interval from a simulation or from a plotted averaging time.
function allanReading(panel,model){
 const {lines,sources}=model;
 node(panel,'p','At 1 s on the horizontal axis, compare the average reading in one second with the average in the next. Lower values mean less variation between neighboring averages. A constant offset cancels, so even a low curve can hide a large startup error.');
 const list=node(panel,'dl','');
 function entry(name,text){
  const item=node(list,'div','');
  node(item,'dt',name);node(item,'dd',text);
 }
 entry('Allan deviation','Shows the size of these changes in the sensor’s units. It is the square root of Allan variance.');
 entry('Allan variance','Half the average squared difference between neighboring averages. Switching views squares the deviation values and their units.');
 if(lines.some(l=>l.name==='Analytical prediction'))entry('Dashed prediction','Calculated from the configured noise and bias processes. A falling line alone cannot establish long-term sensor accuracy.');
 if(lines.some(l=>l.name===sampleLabel))entry('Solid simulation','One synthetic recording at the configured sample rate. Its length limits the averaging times you can check. Random variation and output processing can shift it away from the prediction.');
 if(lines.some(l=>l.published))entry('Diamonds','Approximate readings taken from a published figure. Check the source conditions before comparing them with the model.');
 for(const s of sources){
  if(s.samples)node(panel,'small',joinLabel(s.owner||s.displayName,fmt(s.frequency_hz)+' Hz',s.samples.toLocaleString('en-US')+' simulated samples',timeLabel(s.duration_s)));
 }
}
const contributionMeanings={
 'White model':'Uncorrelated noise tends to cancel as you average more samples. Its curve falls to the right.',
 'Gauss–Markov':'Bias drifts but tends to return toward its mean. Its contribution can rise and then fall.',
 'Rate random walk':'Random changes to the bias build up over time. Longer averages can differ more, so the curve rises.',
 'Flicker':'Several drifting biases combine to give a nearly flat region over a limited range of averaging times.'
};
function contributionReading(panel,lines){
 node(panel,'p','Each dotted contribution shows what one error process would produce on its own. Hiding it leaves the model and the total prediction unchanged.');
 const list=node(panel,'dl','');
 for(const [name,meaning] of Object.entries(contributionMeanings)){
  if(!lines.some(l=>l.component&&l.name===name))continue;
  const row=node(list,'div','');
  node(row,'dt',name==='White model'?'White noise':name);node(row,'dd',meaning);
 }
 node(panel,'p','Independent variances add. For deviation, square each contribution, add the squares, then take the square root.');
 if(lines.some(l=>l.name.startsWith('Flicker ·')))node(panel,'small','The flicker total already includes its individual time scales.');
}
function simulationReading(panel,model,unit){
 const sources=model.sources.filter(s=>s.multiscale);
 node(panel,'p','The simulator repeats the same model with different random draws. At each averaging time, it sorts the results from lowest to highest.');
 if(sources.every(s=>s.multiscale.runs===21)){
  node(panel,'p','With 21 runs, the median dot is the 11th result. Each vertical bar starts at the 3rd result (P10) and ends at the 19th (P90). The run count is a simulation setting.');
 }else node(panel,'p','Dots show the middle result. Bars show the 10th and 90th percentiles of the simulated runs.');
 node(panel,'p','A taller bar means more variation between simulated runs. These bars cannot tell you how close the model is to a real sensor.');
 // Use the nearest available plotted sample, without interpolating a one-second value.
 const metric=model.chart==='Allan variance'?'variance':'deviation';
 for(const s of sources){
  const m=s.multiscale;
  const line=model.lines.find(l=>l.profile===s.selection&&l.name==='Simulation P90');
  if(!line)continue;
  const [low,middle,high]=m[metric][line.channel];
  let best=-1;
  m.tau.forEach((t,i)=>{
   if(low[i]>0&&t>0&&(line.displayEnd==null||t<=line.displayEnd)&&
      (best<0||Math.abs(Math.log(t))<Math.abs(Math.log(m.tau[best]))))best=i;
  });
  if(best<0)continue;
  node(panel,'strong',joinLabel(s.owner||s.displayName,channelName(line.channel),timeLabel(m.tau[best])+' averaging time'));
  node(panel,'p','Median '+numberLabel(middle[best])+' '+unit+' · P10–P90 '+numberLabel(low[best])+' to '+numberLabel(high[best])+' '+unit);
 }
}
// Read the landmarks calculated by Python. A stationary process can have a
// peak without producing a minimum in the combined curve.
function shapeNote(model,line,reading){
 const source=model.sources[0],h=source.horizon;
 if(!h||!line)return '';
 const channel=line.channel,sensor=channel.startsWith('Gyro')?'gyro':'accel';
 const start=Math.max(line.displayStart??0,line.x[0]);
 const end=Math.min(line.displayEnd??Infinity,line.x.at(-1)),terms=line.processes;
 const minimum=source.landmarks[channel].find(m=>m.label==='Local minimum'&&m.seconds<end&&m.seconds>start);
 const parts=[];
 if(h.source_record_s)parts.push(source.profileLabel+' ·');
 if(minimum){
  const simpleWalk=terms.length===2&&terms.includes('White model')&&terms.includes('Rate random walk');
  const reason=simpleWalk?'White noise and bias walk give a modeled':'The model has a local';
  parts.push(reason+' minimum near '+timeLabel(minimum.seconds)+'.');
 }else if(terms.length===1&&terms[0]==='White model'){
  const quantity=sensor==='gyro'?'angle':'velocity';
  parts.push('White noise alone keeps averaging down. Uncertainty in accumulated '+quantity+' still grows.');
 }else if(!terms.includes('Rate random walk')){
  const tau=source.parameters[sensor==='gyro'?'gyroscope':'accelerometer'].bias_correlation_time;
  const why=tau&&terms.includes('Gauss–Markov')?'Modeled bias returns toward its mean on a '+timeLabel(tau)+' time scale.':'Stationary bias eventually averages down.';
  parts.push(why+' The selected model has no interior minimum through '+timeLabel(end)+'.');
 }else parts.push('No modeled minimum in the displayed averaging interval.');
 // Compare like axes on the primary recording only. Never borrow the
 // recording length or the prediction from an overlaid second study.
 const panel=h.comparison[sensor],trace=panel?.traces[channel.at(-1)];
 if(reading&&trace?.agreement&&reading.source_sha256===panel.source_sha256){
  const {tau_s:times,deviation:values,agreement}=trace;
  const ratios=agreement.predicted_over_reading;
  const eligible=agreement.usable_indices.filter(i=>times[i]>=start&&times[i]<=end);
  if(!eligible.length)return parts.join(' ');
  const worst=eligible.reduce((a,b)=>Math.abs(Math.log(ratios[a]))>=Math.abs(Math.log(ratios[b]))?a:b);
  const at=times[worst],under=ratios[worst]<1,factor=under?1/ratios[worst]:ratios[worst];
  const index=values.indexOf(Math.min(...values));
  if(index>0&&index<values.length-1&&eligible.includes(index))parts.push('The lowest digitized reading is at '+timeLabel(times[index])+'.');
  const multiple=numberLabel(model.chart==='Allan variance'?factor*factor:factor)+'×';
  parts.push('Largest gap at '+timeLabel(at)+'. '+(under?'The figure is '+multiple+' the prediction.':'The prediction is '+multiple+' the reading.'));
  const count=Math.floor(h.source_record_s/at);
  if(h.source_record_s&&count<10)parts.push('Only '+count+' whole windows fit in the '+timeLabel(h.source_record_s)+' recording at that scale.');
  if(h.source_record_s&&2*times.at(-1)>h.source_record_s)
   parts.push('The comparison excludes readings beyond half the reported recording length.');
 }
 return parts.join(' ');
}
function renderFigure(box,model,visibility){
 const body=box.querySelector('.figureBody')||box;
 const footer=box.querySelector('.figureNotes')||box;
 const seriesOptions=box.querySelector('.seriesOptions');
 body.replaceChildren();
 seriesOptions?.replaceChildren();
 if(footer!==body)footer.replaceChildren();
 const {lines,xlabel,ylabel,xunit,scale,chart:title}=model;
 const yDisplay=ordinate(title,ylabel,model.channel);
 if(yDisplay.factor!==1)model.display=yDisplay;
 const row=node(body,'div','','row');node(row,'h3',title);
 const actions=node(row,'div','','links');
 const expand=expandControl(actions,box,title);
 if(box.id)figureLink(actions,box.id);
 node(body,'small',model.context,'figureContext');
 const menu=fold(actions,'•••');menu.className='menu';
 menu.firstChild.setAttribute('aria-label',title+' options and downloads');
 const tools=node(menu,'div','','links');
 const host=node(body,'div','','chartHost');
 host.setAttribute('role','img');host.setAttribute('aria-label',joinLabel(title,model.context,yDisplay.label)+' versus '+xlabel+' · '+scale+' axes');
 const chart=chartInstance(host),hidden=new Set(['Low assumption','High assumption']);
 const allan=title.startsWith('Allan');
 const keys=new Set(lines.map(l=>l.label));
 const shared=lines.filter(l=>l.dash==='dashed'&&l.name==='Analytical prediction');
 const identical=shared.some((l,i)=>shared.slice(i+1).some(r=>sameReference(l,r)));
 function sameReference(a,b){
  return a.profile===b.profile&&a.name===b.name&&
   ['figureRange','gaps','intervals'].every(k=>JSON.stringify(a[k])===JSON.stringify(b[k]))&&a.displayStart===b.displayStart&&a.displayEnd===b.displayEnd&&a.x.length===b.x.length&&a.x.every((t,i)=>t===b.x[i])&&a.y.length===b.y.length&&a.y.every((y,i)=>y===b.y[i]);
 }
 for(const l of lines)if(l.optional)hidden.add(l.name);
 const initialHidden=new Set(hidden),seriesKey='series-'+box.id;
 for(const name of queryState().getAll(seriesKey)){
  if(initialHidden.has(name))hidden.delete(name);else hidden.add(name);
 }
 for(const label of queryState().getAll('hide'))visibility.hidden.add(label);
 function rememberSeries(){
  const params=queryState();
  params.delete('hide');params.delete(seriesKey);
  for(const key of visibility.hidden)params.append('hide',key);
  for(const name of new Set(lines.map(l=>l.name))){
   if(initialHidden.has(name)!==hidden.has(name))params.append(seriesKey,name);
  }
  saveAnalysis(params);
 }
 // Keep full source precision and projection grids in the numerical exports.
 const points=lines.map(l=>l.x.map((x,i)=>{
  const outside=l.intervals&&!l.intervals.some(([lo,hi])=>lo<=x&&x<=hi);
  return [x,l.y[i]==null||outside?null:l.y[i]*yDisplay.factor];
 })
  .filter(p=>(l.displayStart==null||p[0]>=l.displayStart)&&(l.displayEnd==null||p[0]<=l.displayEnd)));
 const log=scale==='log';
 const positive=([x,y])=>Number.isFinite(x)&&Number.isFinite(y)&&(!log||x>0&&y>0);
 const valid=points.map(values=>values.map(p=>positive(p)?p:null));
 const xs=valid.flatMap(values=>values.filter(Boolean).map(p=>p[0]));
 const empty=node(body,'small','');
 const xmin=xs.reduce((a,b)=>Math.min(a,b),Infinity),xmax=xs.reduce((a,b)=>Math.max(a,b),-Infinity);
 let zoom=[0,100];
 const styles={solid:'━━',dashed:'– –',dotted:'···'};
 function series(){
  const seen=[];
  const visible=lines.map((l,i)=>{
   if(hidden.has(l.name)||hidden.has(l.label)||l.name==='Simulation P10')return [];
   let label=l.label;
   if(allan&&!l.published&&(!l.markers||l.name.endsWith('axis unspecified'))&&l.name!==sampleLabel&&model.channel.endsWith('XYZ')){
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
     data:l.x.flatMap((x,j)=>(l.displayEnd==null||x<=l.displayEnd)&&low.y[j]>0?[[x,low.y[j],l.y[j]]]:[]),
     renderItem:(_,api)=>{
      const [x,bottom]=api.coord([api.value(0),api.value(1)]);
      const top=api.coord([api.value(0),api.value(2)])[1];
      return {type:'rect',shape:{x:x-3,y:top,width:6,height:bottom-top},style:{fill:l.color,opacity:0.35}};
     }}];
   }
   const extent=zoom.map(z=>xmin+(xmax-xmin)*z/100);
   const data=!log&&l.name==='Simulated'?displayPoints(points[i],extent,host.clientWidth):valid[i];
   const base={name:joinLabel(label,l.name),type:l.markers?'scatter':'line',symbol:l.published?'diamond':'circle',symbolSize:l.published?7:4,showSymbol:false,connectNulls:false,
    color:l.color,lineStyle:{type:l.dash,width:l.component?1.4:l.dash==='solid'?1.6:2.2},data};
   if(l.sparse&&l.gaps)return [{...base,data:data.flatMap(p=>p&&l.gaps.some(([,end])=>p[0]===end)?[null,p]:[p])}];
   if(!l.figureRange||l.name!=='Analytical prediction'&&!l.fitRange||l.markers)return [base];
   // Split at actual model points. Never add a measured sample at a boundary.
   const parts=[];
   let prev=null;
   for(const p of data){
    if(!p){prev=null;continue}
    const unsupported=timeStatus(l,p[0])!==(l.fitRange?'Board calibration span':'Figure span only');
    if(!prev||parts.at(-1).outside!==unsupported){
     parts.push({...base,outside:unsupported,data:prev?[prev]:[],
      name:joinLabel(base.name,unsupported&&(l.fitRange?'extrapolation':'outside source coverage')),
      lineStyle:{...base.lineStyle,opacity:unsupported ? .46 : 1}});
    }
    parts.at(-1).data.push(p);
    prev=p;
   }
   return parts;
  }).flat();
  return visible;
 }
 const reset=node(tools,'button','Reset zoom');
 let readingKey;
 function paint(){
  const traces=series();
  if(readingKey){
   const shown=l=>!hidden.has(l.name)&&!hidden.has(l.label);
   const native=lines.some(l=>l.name===sampleLabel&&shown(l));
   const predictions=shared.filter(shown);
   const single=model.sources.length===1&&predictions.length===1;
   const primary=single&&lines.find(l=>l.published&&!l.provisional&&!l.separate&&l.channel===predictions[0].channel&&
    l.sourceAxis===l.channel.at(-1)&&shown(l));
   const behavior=single?shapeNote(model,predictions[0],primary):'';
   readingKey.textContent=[
    native&&'The solid line shows one simulated recording.',
    predictions.length>0&&(behavior||'The dashed prediction comes from the model equations.')
   ].filter(Boolean).join(' ')||'Each averaging time compares neighboring windows of sensor readings.';
  }
  const available=traces.some(t=>t.data.some(Boolean));
  host.hidden=!available;
  expand.hidden=!available&&!box.classList.contains('big');
  for(const button of tools.querySelectorAll('button'))if(!['CSV','Arrays'].includes(button.textContent))button.hidden=!available;
  empty.textContent=available?'':allan&&model.sources.length&&model.sources.every(s=>s.horizon.usage.noise_input==='zero')?'The ideal reference has zero Allan error. Zero has no position on a logarithmic axis.':!lines.length?'No full-scale range configured.':!traces.length?'Select a legend entry to show a series.':'No positive values on logarithmic axes.';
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
  const legend=node(body,'div','','legend axes');
  const optional=field==='name'&&lines.some(l=>l.optional);
  const groups=new Map();
  function seriesGroup(name){
   if(!seriesOptions)return legend;
   if(!groups.has(name)){
    const controls=optionGroup(seriesOptions,name,'legend axes');
    groups.set(name,controls);
    const header=controls.previousElementSibling;
    if(name==='Contributions'||name==='Flicker time scales'){
     helpButton(header,'Error contributions','Explain '+name.toLowerCase(),p=>contributionReading(p,lines));
     if(name==='Contributions'){
      const both=['White model','Rate random walk'].every(key=>lines.some(l=>l.component&&l.name===key));
      node(controls,'small',both?'Longer averages reduce white noise but give bias more time to wander. The dotted lines isolate these effects.':'Dotted lines show each error on its own. Hiding one leaves the total prediction unchanged.');
     }
    }
    if(name==='Simulation'){
     helpButton(header,'Simulation results','Explain the median and P10–P90',p=>simulationReading(p,model,yDisplay.unit));
     node(controls,'small','Dots mark the middle result. Bars show the middle 80% of simulated results at each averaging time. They do not measure hardware accuracy.');
    }
   }
   return groups.get(name);
  }
  if(optional&&lines.some(l=>l.overlay&&!l.published)){
   const compare=node(seriesGroup('Figure fits'),'button','Toggle experimental fit');
   compare.onclick=()=>{
    const overlays=lines.filter(l=>l.overlay&&!l.published);
    const show=overlays.some(l=>hidden.has(l.name));
    for(const l of overlays)toggle(l.name,show);
    rememberSeries();
    paint();
   };
  }
  const mainTerms=lines.filter(l=>l.component&&!l.name.startsWith('Flicker ·'));
  if(optional&&mainTerms.length){
   const button=node(seriesGroup('Contributions'),'button','Toggle all contributions');
   button.onclick=()=>{
    const show=mainTerms.some(l=>hidden.has(l.name));
    for(const l of mainTerms)toggle(l.name,show);
    rememberSeries();
    paint();
   };
  }
  for(const key of entries){
   if(!key||key==='Simulation P10')continue;
   const line=lines.find(l=>l[field]===key);
   let dest=legend;
   if(optional&&line.optional&&key!==sampleLabel){
    dest=seriesGroup(key.startsWith('Flicker ·')?'Flicker time scales':line.component?'Contributions':
     line.growth?'Drift scenarios':line.overlay||!key.startsWith('Simulation ')?'Figure fits':'Simulation');
   }
   const symbol=field==='label'?'━':line.published?'◆':key==='Simulation P90'?'▥':line.markers?'•':styles[line.dash];
   const button=node(dest,'button',symbol+' '+(key==='White model'?'White noise':key==='Simulation P90'?'Simulation P10–P90':key));
   button.style.color=field==='label'||keys.size===1?line.color:'#344250';
   button.setAttribute('aria-label',button.textContent);
   toggles.set(key,button);
   toggle(key,!hidden.has(key));
   button.onclick=()=>{
    const show=hidden.has(key);
    if(key==='Simulation P90')toggle('Simulation P10',show);
    if(field==='label')visibility.listeners.forEach(fn=>fn(key,show));
    else {toggle(key,show);paint()}
    rememberSeries();
   };
  }
 }
 if(allan){
  const reading=node(body,'div','','readingKey');
  if(!model.trial)helpButton(reading,'Reading the Allan chart','How to read the Allan chart',p=>allanReading(p,model));
  readingKey=node(reading,'small','');
 }
 visibility.listeners.push((key,show)=>{
  if(show)visibility.hidden.delete(key);else visibility.hidden.add(key);
  toggle(key,show);paint();
 });
 for(const key of visibility.hidden)toggle(key,false);
 const notes=fold(footer,allan?'Simulation details':'Values and assumptions');
 if(model.trial){
  const {samples,sample_period_s:dt,seed}=model.trial;
  node(notes,'p',samples+' stationary intervals at '+numberLabel(1/dt)+' Hz · '+numberLabel(samples*dt)+' s · PCG64 seed '+seed+'.');
  node(notes,'p','Overlapping Allan deviation uses averaging times up to one tenth of this simulated record. The JSON includes contributing pair counts. A constant offset cancels within the run.');
  saveChart(tools,chart,model,hidden);
  paint();
  return;
 }
 if(allan){
  const main=node(footer,'small','','chartCaption');notes.before(main);
  const printed=lines.filter(l=>l.published);
  if(printed.length){
   const spans=lines.filter(l=>l.name==='Analytical prediction'&&l.figureRange);
   const earlier=spans.some(l=>l.x[0]<l.figureRange[0]);
   const later=spans.some(l=>l.displayEnd==null&&l.x.at(-1)>l.figureRange[1]);
   const clipped=spans.some(l=>l.displayEnd!=null&&l.x.at(-1)>l.displayEnd);
   const messages=['Diamonds are approximate readings.'];
   if(lines.some(l=>l.fitRange))messages.push('Faint segments extend beyond the source or board calibration range.');
   else if(earlier||later||spans.some(l=>l.gaps))messages.push('Faint segments lack matching readings.');
   if(clipped)messages.push('For matched curves, later projections are hidden.');
   main.textContent=messages.join(' ');
  }else if(shared.length){
   main.textContent=model.sources.every(s=>s.horizon?.basis==='reference')?
    'This reference illustrates the configured model.':
    'The catalog has no published Allan curve for this selection, so there’s no direct comparison with hardware measurements.';
  }else if(lines.some(l=>l.name===sampleLabel)&&valid.some(points=>points.some(Boolean)))main.textContent='One simulated record at the configured output rate.';
  if(identical)node(main,'span',' Identical axis predictions share one line.');
  if(lines.some(l=>l.stress))node(main,'span',' The stress test is hypothetical.');
  if(lines.some(l=>l.name==='Bounded figure fit'))node(main,'span',' The fit uses the 25 °C figure through 7,200 s of averaging.');
  if(lines.some(l=>l.name.startsWith('Figure reproduction')))node(main,'span',' The retrospective fit failed forward prediction.');
  if(lines.some(l=>l.name==='Short-time figure fit'||l.name==='100 Hz board fit'))node(main,'span',' The short fit uses only 0.1–1 s readings.');
  main.append(' ');
  guideLink(main,'How this model is checked','characterization-guide');
  if(lines.some(l=>l.stressKind==='drift_stress')){
   main.append(' · ');
   guideLink(main,'Why the drift curves separate','drift-test');
  }
  if(lines.some(l=>l.stressKind&&l.markers)){
   main.append(' · ');
   guideLink(main,'How the stress dots are calculated','stress-check');
  }
  node(notes,'small','Simulation checks the implementation. Physical accuracy requires independent measurements.');
  const landmarks=chartSubheading(notes,'Reading the curve');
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
  node(landmarks,'small',title==='Allan variance'?'Variance uses squared rate units. White noise has slope −1 and rate random walk +1.':'Deviation is the square root of variance. White noise has slope −½ and rate random walk +½.');
  for(const text of labels)node(landmarks,'small',text);
  if(labels.size)node(landmarks,'small','Minima use the white noise and bias walk crossover or local log interpolation. Peaks use the model grid. Arrows mark changes in the largest variance contribution.');
 }
 chartDetails(notes,model,allan,log);
 saveChart(tools,chart,model,hidden);
 paint();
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
function horizonDetails(box,rows,datasets,view){
 const gyro=view.startsWith('Gyro'),sensor=gyro?'gyro':'accel',unit=gyro?'°/s':'m/s²';
 const factor=gyro?180/Math.PI:1,axes=view.split(' ')[1];
 const reports=datasets.map(d=>d.horizon_report);
 if(!reports.some(Boolean))return;
 const panel=fold(box,'Numerical checks and projection tables · '+channelName(view));
 panel.className='horizon';
 const scope=node(panel,'div','','horizonScope');
 node(scope,'strong','Physical run duration unverified');
 node(scope,'small','Allan deviation describes changes between adjacent averages. Even a 24 h run cannot supply two adjacent 24 h averages.');
 rows.forEach((r,i)=>{
  const src=reports[i]?.support?.[sensor];
  const name=rows.length>1?displayName(r)+' · '+labelFor(r)+' — ':'';
  if(!src){
   if(r.identity.name==='xsens_mti_630'){
    const data=lidar.study[gyro?'gyroscope':'accelerometer'];
    node(scope,'small',name+'IILABS stationary study · all three axes span '+numberLabel(data.first_s)+'–'+numberLabel(data.last_s)+' s. White noise alone understates late deviations. Two hours is outside the figure.');
   }else if(r.horizon.comparison[sensor]){
    node(scope,'small',name+r.horizon.comparison[sensor].condition);
   }else if(r.offering.profile==='m3dgr_experimental'){
    node(scope,'small',name+'M3DGR assembly fit · the study reports white noise and bias diffusion coefficients without a record length or verified averaging interval. The long-term rise is a model prediction.');
   }else if(r.offering.noise_evidence==='proxy'){
    node(scope,'small',name+'Proxy noise does not establish the behavior of this assembly.');
   }else node(scope,'small',name+r.horizon.note+(reports[i]?'':' No current numerical report.'));
   return;
  }
  const issues=reports[i].long_fit?.two_hour_issues?.[sensor];
  if(issues)node(scope,'small',name+(issues.length?'Experimental fit outside two-hour limits · '+issues.join('. '):'Experimental fit agrees within 0.15 decades at both readings around two hours on all reported axes.'));
  const readings=Object.entries(src.axes).filter(([a,v])=>(a==='unspecified'||axes.includes(a))&&v.figure_over_prediction>0);
  for(const [axis,v] of readings){
   if(v.figure_ratio>1&&v.model_ratio<1&&v.figure_over_prediction>10**0.15){
    const pct=k=>Math.round(100*Math.abs(k-1))+'%';
    const alt=reports[i].long_fit?.document&&reports[i].long_fit.scores[sensor].late.axes[axis];
    const change=alt?' The separate experimental fit '+(alt.model_ratio>1?'rises ':'falls ')+pct(alt.model_ratio)+'.':'';
    node(scope,'small',name+(axis==='unspecified'?'Axis unspecified':axis)+' · From '+numberLabel(src.first_s)+' to '+numberLabel(src.last_s)+' s, the source rises '+pct(v.figure_ratio)+' while the selected profile falls '+pct(v.model_ratio)+'.'+change,'warn');
   }
  }
  const ratios=readings.map(([a,v])=>(a==='unspecified'?'Unspecified axis':a)+' ×'+numberLabel(v.figure_over_prediction));
  if(ratios.length)node(scope,'small',name+'Digitized deviation ÷ selected prediction at '+numberLabel(src.last_s)+' s · '+ratios.join(', ')+'.');
 });
 node(panel,'small','Zero input, thermal effects off. The simulation at the configured output rate lasts two hours. Separate additive simulations use 16 consecutive windows per path, equivalent to 16 days for a 24-hour average. Accumulated errors cover one window.');
 rows.forEach((r,i)=>{
  const report=reports[i];
  node(panel,'h3',displayName(r)+' · '+labelFor(r));
  if(!report){node(panel,'p','No matching two-hour run.');return}
  const series=report.windows[sensor],last=series.at(-1),source=report.support[sensor];
  const terms=Object.keys(last.variance).filter(k=>last.variance[k][0].some(v=>v>0));
  const labels={white:'white noise',drift:'stationary drift',flicker:'finite-band flicker',walk:'bias random walk'};
  const detail=terms.length===1&&terms[0]==='white'?'Only white noise contributes. The decline cannot establish long-term hardware accuracy.':
   terms.length?'Allan contributions include '+terms.map(k=>labels[k]).join(', ')+'.':'No varying additive errors are configured.';
  node(panel,'small',report.qualification+' · Physical accuracy unverified.');
  node(panel,'p',detail+' '+(isProxy(r)?'Proxy assumptions apply. ':'')+'Noise inputs · '+human(report.noise_basis)+'.');
  const matched=r.horizon.comparison[sensor];
  if(matched){
   timeSource(panel,matched);
   const ends=selectedTraces(matched,axes).map(a=>matched.traces[a]?.tau_s.at(-1));
   node(panel,'small',ends.every(Boolean)?'Last common reading · '+numberLabel(Math.min(...ends))+' s. Trace coverage alone cannot validate this profile.':'The source omits at least one selected axis.');
  }else if(timeEvidence(r,view).times.length){
   node(panel,'small','The available curve comes from a separate study. See Model assumptions for its conditions.');
  }else if(studyPanels(r,sensor,axes).length){
   node(panel,'small','The published traces have no named axis. Open Allan evidence to compare their spread.');
  }else node(panel,'small','No matched Allan trace. Long-term hardware performance remains unverified.');
  function projections(target,windows){
   const body=tableHead(target,['Axis','Interval','Predicted σₐ ('+unit+')','Simulated σₐ ('+unit+')',gyro?'Mean rate σ ('+unit+')':'Mean acceleration σ ('+unit+')',gyro?'Angle σ (°)':'Velocity σ (m/s)',...(gyro?[]:['Position σ (m)'])]);
   for(const axis of axes){
    const j='XYZ'.indexOf(axis);
    for(const w of windows){
     const tr=node(body,'tr','');
     node(tr,'td',axis);
     const cell=node(tr,'td',w.requested_s>=3600?w.requested_s/3600+' h':w.requested_s+' s');
     cell.sortKey=w.tau_s;cell.title=w.tau_s+' s · '+w.native_samples+' sample intervals';
     const values=[w.sigma[0][j]*factor,w.rms[0][j]*factor,w.sigma[1][j]*factor/w.tau_s,w.sigma[1][j]*factor];
     if(!gyro)values.push(w.sigma[2][j]);
     for(const v of values)node(tr,'td',numberLabel(v)).sortKey=v;
    }
   }
  }
  projections(panel,series.filter(w=>w.requested_s>=7200));
  projections(fold(panel,'Shorter intervals · 1 s to 1 h'),series.filter(w=>w.requested_s<7200));
  const stress=report.walk_sensitivity?.[sensor];
  if(stress){
   const experiment=fold(panel,'Sensitivity to an omitted bias walk');
   node(experiment,'small','Illustrative stress test · An independent bias walk contributes the same Allan variance as the configured model at two hours. This choice tests sensitivity. It gives no physical bound or probability.');
   const table=tableHead(experiment,['Axis','Interval','Configured σₐ ('+unit+')','With walk σₐ ('+unit+')',gyro?'Angle σ with walk (°)':'Velocity σ with walk (m/s)']);
   for(const axis of axes){
    const j='XYZ'.indexOf(axis);
    for(const w of stress.windows){
     const tr=node(table,'tr',''),base=series.find(v=>v.requested_s===w.requested_s);
     node(tr,'td',axis);
     node(tr,'td',w.requested_s/3600+' h').sortKey=w.tau_s;
     for(const value of [base.sigma[0][j],w.sigma[0][j],w.sigma[1][j]])node(tr,'td',numberLabel(value*factor)).sortKey=value;
    }
   }
  }
  if(source){
   const candidate=report.candidate?.[sensor];
   for(const [axis,v] of Object.entries(source.axes)){
    if(axis!=='unspecified'&&!axes.includes(axis))continue;
    const alt=candidate?.support?.axes[axis];
    const j=axis==='unspecified'?0:'XYZ'.indexOf(axis);
    const altText=alt?' At two hours the stationary fit prediction is '+numberLabel(candidate.two_hour.sigma[0][j]*factor)+' '+unit+'.':'';
    node(panel,'p',(axis==='unspecified'?'Unspecified axis':axis+' axis')+' · From '+numberLabel(source.first_s)+' to '+numberLabel(source.last_s)+' s the printed deviation changes by a factor of '+fmt(v.figure_ratio)+'. This profile predicts '+fmt(v.model_ratio)+(alt?' and the earlier stationary fit predicts '+fmt(alt.model_ratio):'')+'.'+altText);
   }
   node(panel,'small',source.points+' digitized times from 300 to 7,200 s · '+source.condition+(source.devices.length>1?' · Shared across variants.':''));
  }
  const research=report.long_fit;
  if(research){
   const score=research.scores[sensor];
   node(panel,'h4','Long-duration fit · '+displayName(r));
   if(!research.document){
    const failed=Object.entries(research.scores).filter(([,s])=>s.failures.length)
     .map(([k,s])=>(k==='gyro'?'Gyroscope':'Accelerometer')+' — '+s.failures.join(', '));
    node(panel,'p','Profile withheld. Both sensors must improve on the baseline and meet the 0.15-decade log RMS limit. Failed checks · '+failed.join('. ')+'.');
   }else{
    const end=score.windows.find(w=>w.requested_s===7200);
    node(panel,'p',(score.code==='FR'?'Finite-band flicker and bias random walk':'Finite-band flicker')+
     ' replace the baseline bias dynamics. The time scales are assumed. The figure cannot uniquely identify the processes.');
    const passesTwoHours=r.horizon.alternative_intervals_s[sensor]?.some(([lo,hi])=>lo<=7200&&7200<=hi);
    if(r.horizon.coordinate_fit_intervals_s[sensor]?.length&&!r.horizon.alternative_intervals_s[sensor]?.length)
     node(panel,'p','The fit reproduces the original figure, but independent runs and units disagree. No interval passes both checks.','warn');
    node(panel,'small','Log RMS in decades · alternating readings '+fmt(score.baseline_test)+' → '+fmt(score.validation)+
     ' · final quarter predicted from earlier readings '+fmt(score.tail)+'.');
    for(const [axis,v] of Object.entries(score.late.axes)){
     if(axis!=='unspecified'&&!axes.includes(axis))continue;
     const j=axis==='unspecified'?0:'XYZ'.indexOf(axis);
     node(panel,'p',(axis==='unspecified'?'Unspecified axis':axis+' axis')+' · Printed change ×'+fmt(v.figure_ratio)+
      ', fitted ×'+fmt(v.model_ratio)+' over '+numberLabel(score.late.first_s)+'–'+numberLabel(score.late.last_s)+' s. Late log RMS '+fmt(score.baseline.axes[axis].log_rms)+' → '+fmt(v.log_rms)+
      '. At 7,200 s '+(score.late.max_s<7200?'(extrapolated) ':passesTwoHours?'(local screen only) ':'(outside screened support) ')+'the fitted prediction is '+numberLabel(end.sigma[0][j]*factor)+
      ' and the simulated deviation is '+numberLabel(end.rms[0][j]*factor)+' '+unit+'.');
    }
    projections(fold(panel,'Experimental fit projections · 2–24 h'),score.windows.filter(w=>w.requested_s>=7200));
    fileAction(panel,'Download experimental long-duration profile',()=>[research.document,report.device+'-long-fit.json']);
   }
  }
  if(gyro&&last.variance.startup[1].some(v=>v>0))node(panel,'small','Angle is an unwrapped integral. An uncompensated startup offset persists for the entire run.');
  const n=report.native;
  node(panel,'small',n.samples.toLocaleString('en-US')+' simulated sample intervals · seed '+n.seed+' · '+report.runs+' independent runs per averaging time, '+report.blocks+' adjacent windows each. Simulated σₐ is the square root of mean Allan variance.');
  fileAction(panel,'Download horizon results · '+displayName(r),()=>[report,report.device+'-'+report.profile+'-horizon.json']);
 });
 node(panel,'small','Accumulated errors are per-axis standard deviations before clipping and quantization. Startup bias contributes to accumulation but cancels in Allan differences. Position assumes fixed axes and no navigation corrections. Simulation agreement does not qualify physical hardware.');
}
// Run length is an integration interval, independent of the chart's averaging time.
// One numerical reading can belong to a single axis or to an unnamed trace.
// Comparisons and brackets come from the Python evidence index.
let averagingSeconds=7200,runSeconds=7200;
// A native sample count times its period may differ from an integer by a few ulps.
// Leave genuinely different sample times and every exported value untouched.
const displayedSeconds=t=>Math.abs(t-Math.round(t))<=4*Number.EPSILON*Math.abs(t)?Math.round(t):t;
function timeLabel(seconds){
 const t=displayedSeconds(seconds);
 return t>=3600&&t%3600===0?numberLabel(t/3600)+' h':t>=60&&t%60===0?numberLabel(t/60)+' min':numberLabel(t)+' s';
}
const timesFor=rows=>[...new Set(rows.flatMap(r=>[...Object.values(r.horizon.comparison),...r.horizon.repeats].flatMap(s=>Object.keys(s.cases).map(Number))))].sort((a,b)=>a-b);
function comparisonLabel(r){
 return r.edge_sensitive?'Near plot limit · '+readingLabels[r.status]:readingLabels[r.status];
}
function timeButtons(parent,label,times,current,change){
 const controls=node(parent,'div','','links');
 controls.setAttribute('role','group');controls.setAttribute('aria-label',label);
 const buttons=times.map(t=>{
  const button=node(controls,'button',timeLabel(t));
  button.type='button';
  button.onclick=()=>change(t);
  return {button,t};
 });
 return ()=>{for(const {button,t} of buttons)button.setAttribute('aria-pressed',String(t===current()))};
}
const readingLabels={outside:'Outside the trace',gap:'Gap in the trace',incomparable:'No comparable axis',
 underpredicts:'Model low',overpredicts:'Model high',mixed:'Mixed differences',close:'Close at sampled points',
 borderline:'Sensitive to plot reading',absent:'Axis unavailable'};
function traceFor(source,axis){
 return source?.traces[axis]||source?.traces.unspecified;
}
function selectedTraces(source,axes){
 if(!source)return [];
 return source.traces.unspecified?['unspecified']:[...axes];
}
function readingText(source,axis,seconds){
 const r=source.cases[seconds]?.[axis];
 if(!r)return readingLabels.absent;
 const ratios=r.observed_over_model.map(x=>numberLabel(x)+'×');
 return joinLabel(comparisonLabel(r),...ratios);
}
function sourceLimits(cell,match){
 if(!match?.source_bounds_over_model?.length)return;
 const limits=match.source_bounds_over_model.map(pair=>pair.map(numberLabel).join('–')+'×');
 node(cell,'small','Study 95% limits ÷ prediction · '+limits.join(' / '));
}
function recordLength(target,horizon,seconds){
 const count=horizon.source_whole_windows?.[seconds];
 if(count==null)return;
 const limit=count<2?' This record cannot supply one pair of adjacent averages.':' This count does not measure statistical confidence.';
 node(target,'small','The '+timeLabel(horizon.source_record_s)+' source record can fit '+count.toLocaleString('en-US')+' whole windows of '+timeLabel(seconds)+'.'+limit);
}
function timeSource(target,source){
 anchor(target,source.title+' ↗',source.url);
 const capture=reviewedSource(source.url,source.source_sha256);
 if(capture)anchor(target,' · '+capture.label+' ↗',capture.url+(source.url.match(/#page=\d+$/)?.[0]||''));
 node(target,'small',source.condition+(source.shared_devices?.length>1?' Shared by '+source.shared_devices.length+' variants.':''));
}
function studyPanels(row,key,axes='XYZ'){
 return row.horizon.repeats.filter(s=>s.sensor===key&&(s.axis==='unspecified'||axes.includes(s.axis)));
}
function showPanels(target,panels,t,prefix=''){
 if(!panels.length)return;
 const seen=new Set();
 for(const source of panels){
  const v=source.cases[t];
  if(!seen.has(source.title)){
   const block=node(target,'div','','readingSources');
   if(prefix)node(block,'strong',prefix+' · ');
   timeSource(block,source);
   seen.add(source.title);
  }
  const label=source.label;
  const labelRange=range=>range.map(numberLabel).join('–');
  if(!v.available){
   node(target,'small',label+' · No comparable readings here. Plot span '+labelRange(source.extent_s)+' s.');
   continue;
  }
  node(target,'small',label+' · '+labelRange(v.times_s)+' s · Reading ÷ prediction '+labelRange(v.observed_over_model)+'× · '+
    v.close+' of '+v.available+' traces close'+(v.available<v.total?' ('+(v.total-v.available)+' unavailable)':'')+'.');
 }
}
function alternateReadings(parent,h,source,axes,t){
 if(!source||source.provisional)return;
 const titles={short:'Short-time fit',comparison:h.scenario?.label,stress:h.stress_case?.label};
 const rows=[];
 for(const axis of selectedTraces(source,axes)){
  const choices=source.traces[axis]?.alternatives;
  for(const [role,title] of Object.entries(titles)){
   const match=choices?.[role]?.[t];
   if(title&&match)rows.push({axis,title,match});
  }
 }
 if(!rows.length)return;
 const box=node(parent,'div','','caseReadings');
 node(box,'strong','Optional models at the same readings');
 const list=node(box,'dl','');
 for(const {axis,title,match} of rows){
  const group=node(list,'div','');
  node(group,'dt',axes.length>1&&axis!=='unspecified'?axis+' · '+title:title);
  if(match.status==='case_limit'){
   node(group,'dd','A source point falls outside the fit window.');
   continue;
  }
  const ratios=match.observed_over_model.map(x=>numberLabel(x)+'×');
  const field=node(group,'dd',joinLabel(comparisonLabel(match),...ratios));
  const trend=match.trend;
  if(!trend)continue;
  const rise=trend.observed_direction==='up';
  const follows=x=>rise?x>0:x<0;
  if(follows(trend.case_change_decades)&&follows(trend.configured_change_decades))continue;
  const span=numberLabel(trend.from_s)+' to '+numberLabel(trend.to_s)+' s';
  const direction=rise?'rise':'fall';
  const message=follows(trend.case_change_decades)?
   'This alternative follows the '+direction+' in the figure':
   'This alternative misses the '+direction+' in the figure';
  node(field,'small',message+' from '+span+'.');
 }
 node(box,'small','Ratios use Allan deviation. These checks reuse the source figure, including points used for fitting.');
}
function averagingReview(parent,rows,view){
 const times=timesFor(rows);
 if(!times.length)return ()=>{};
 const panel=fold(parent,'');
 panel.className='averagingReview';
 const summary=panel.querySelector('summary');
 const buttons=timeButtons(panel,'Allan averaging time',times,()=>averagingSeconds,t=>{averagingSeconds=t;draw()});
 const target=node(panel,'div','');
 target.setAttribute('aria-live','polite');
 function draw(){
  const [sensor,axes]=view().split(' '),key=sensor==='Gyro'?'gyro':'accel';
  const sources=rows.map(r=>r.horizon.comparison[key]);
  const t=averagingSeconds;
  const panels=rows.map(r=>studyPanels(r,key,axes));
  const first=sources[0];
  const comparable=rows.length===1?panels[0].filter(p=>p.cases[t].available):[];
  const singleAxis=first&&axes.length===1?selectedTraces(first,axes)[0]:null;
  let status=rows.length===1&&singleAxis?readingText(first,singleAxis,t).split(' · ')[0]:'';
  if(comparable.length&&(!first||status===readingLabels.outside)){
   status=first||comparable.some(p=>p.axis!=='unspecified')?'Separate study only':'Unassigned study traces';
  }
  summary.textContent=joinLabel('Allan evidence at '+timeLabel(t),status,first?.provisional&&rows.length===1?'Provisional':'');
  panel.hidden=!sources.some(Boolean)&&!panels.some(p=>p.length);
  if(!panel.open||panel.hidden)return;
  buttons();
  target.replaceChildren();
  node(target,'small',channelName(view())+' · Each ratio uses a printed point at its own time. Above 1 means the model predicts less deviation.');
  const single=rows.length===1&&first&&selectedTraces(first,axes).length===1;
  const body=single?node(target,'dl','','oneReading'):sources.some(Boolean)?tableHead(target,[...(rows.length>1?['Device and profile']:[]),'Axis','Source times (s)','Reading ÷ prediction','Matching intervals (s)']):null;
  rows.forEach((r,i)=>{
   if(!body)return;
   const source=sources[i];
   const crossing=r.horizon.white_below_minimum_s[key];
   if(crossing&&[...axes].some(a=>t>crossing['XYZ'.indexOf(a)]))node(target,'small',
    displayName(r)+' · The white-noise prediction is below the typical Allan minimum at this averaging time. Bias dynamics are omitted.');
   for(const axis of source?selectedTraces(source,axes):['—']){
    const row=single?body:node(body,'tr','');
    const field=(label,text)=>{
     if(single){
      const group=node(row,'div','');
      node(group,'dt',label);
      return node(group,'dd',text);
     }
     return node(row,'td',text);
    };
    if(rows.length>1)anchor(node(row,'td',''),displayName(r)+' · '+labelFor(r),withView(deviceUrl(r)));
    if(!single)node(row,'td',axis==='unspecified'?'Unspecified':axis);
    const match=source?.cases[t]?.[axis];
    field(axis==='unspecified'?'Unnamed axis · Source times (s)':'Source times (s)',match?.times_s.length?match.times_s.map(numberLabel).join(' / '):'—');
    const cell=field('Reading ÷ prediction',source?readingText(source,axis,t):'No figure');
    if(source?.provisional)node(cell,'small','Provisional reading');
    sourceLimits(cell,match);
    const trace=source?.traces[axis];
    const limit=trace?.additive_limits;
    if(limit?.conflict&&!source.provisional){
     const note=limit.conflict==='additive_shape'?
      'Across '+limit.shape_pair_s.map(numberLabel).join('–')+' s the plotted change is too steep for this additive model. A refit would still miss at least one reading by a factor of '+numberLabel(10**limit.shape_error_decades)+' or more.':
      'At '+numberLabel(limit.white_time_s)+' s the selected white noise alone exceeds the reading. Adding independent bias cannot lower that prediction.';
     node(cell,'small','Whole trace · '+note+(!trace.reading_allowance_decades?' This uses the digitized coordinates. Pixel shifts can affect the result.':''));
    }
    field('Matching intervals (s)',trace?.matching_brackets_s.map(pair=>pair.map(numberLabel).join('–')).join(', ')||'—');
   }
  });
  if(rows.length===1)alternateReadings(target,rows[0].horizon,first,axes,t);
  const notes=node(target,'div','','readingSources');
  const seen=new Set();
  for(const [i,source] of sources.entries()){
   if(!source)continue;
   if(!seen.has(source.url+source.title)){
    timeSource(notes,source);
    recordLength(notes,rows[i].horizon,t);
    seen.add(source.url+source.title);
   }
   const alt=rows[i].horizon.alternative_intervals_s[key];
   if(alt?.some(([lo,hi])=>lo<=t&&t<=hi))
    node(notes,'small',displayName(rows[i])+' · The separate experimental fit passes the local figure screen for this sensor at '+timeLabel(t)+'.');
   else if(rows[i].horizon.coordinate_fit_intervals_s[key]?.some(([lo,hi])=>lo<=t&&t<=hi))
    node(notes,'small',displayName(rows[i])+' · The experimental fit matches the original figure here, but fails the independent comparison.');
   else if(rows[i].horizon.primary_fit_intervals_s[key]?.some(([lo,hi])=>lo<=t&&t<=hi))
    node(notes,'small',displayName(rows[i])+' · The experimental fit is sensitive to the reading precision of the plotted coordinates here.');
  }
  if(panels.some(p=>p.length)){
   node(notes,'strong','Independent comparisons');
   node(notes,'small','Ranges show the spread of readings across the available traces. They are not confidence intervals.');
   panels.forEach((p,i)=>showPanels(notes,p,t,rows.length>1?joinLabel(displayName(rows[i]),labelFor(rows[i])):''));
  }
  if(sources.some(s=>Object.values(s?.cases[t]||{}).some(r=>r.edge_sensitive)))
   node(notes,'small','Near plot limit means a one-point horizontal shift in the PDF could put the requested time outside the printed line.');
  if(sources.some(s=>s?.coordinate_check))node(notes,'small',[...new Set(sources.map(s=>s?.coordinate_check).filter(Boolean))].join(' '));
  node(notes,'small','Close means within 0.15 log₁₀ units (about 1.41×), including any reading allowance. Ranges connect adjacent close points at most half a decade apart. Agreement here does not qualify an elapsed run.');
 }
 panel.ontoggle=draw;
 return draw;
}

// A startup specification, an in-run test and a duration are separate clocks.
function timeReferences(parent,rows,key,elapsed){
 const sections=new Map();
 for(const r of rows){
  for(const item of r.horizon.conditions){
   if(key&&item.sensor!=='both'&&item.sensor!==key)continue;
   const id=(item.source_sha256||item.url)+'-'+item.page;
   if(!sections.has(id))sections.set(id,{item,names:new Set(),notes:new Map()});
   const section=sections.get(id);
   section.names.add(displayName(r));
   section.notes.set(item.text,item);
  }
 }
 if(!sections.size)return;
 const area=node(parent,'div','','readingSources');
 node(area,'strong','Operating and test conditions');
 for(const {item,names,notes} of sections.values()){
  const line=node(area,'small','');
  if(rows.length>1)node(line,'span',[...names].join(', ')+' · ');
  anchor(line,item.title+' · p. '+item.page+' ↗',item.url.split('#')[0]+'#page='+item.page);
  const capture=reviewedSource(item.url,item.source_sha256);
  if(capture)anchor(line,' · '+capture.label+' ↗',capture.url+'#page='+item.page);
  if(!item.source_sha256)node(line,'span',' · Indexed text only');
  for(const note of notes.values()){
   const initial=elapsed&&note.kind==='bias_window'&&elapsed>=note.seconds?'Outside this test window. ':'';
   const line=node(area,'small','');
   if(initial)node(line,'strong',initial);
   node(line,'span',note.text);
  }
 }
}
function walkTiming(node,readings,axes,gyro){
 if(!readings?.length)return;
 const times=[...axes].map(axis=>readings.find(x=>x.axis===axis));
 const fmt=t=>t==null?'beyond 24 h':(t<.001?numberLabel(t):String(+t.toFixed(3)))+' s';
 const list=field=>{
  const labels=times.map(x=>x?fmt(x[field]):'—');
  return new Set(labels).size===1?labels[0]:labels.map((s,i)=>axes[i]+' '+s).join(' / ');
 };
 node.textContent='In the study model, bias walk first contributes at least half the Allan variance at '+list('allan_s')+
  ' of averaging, and half the accumulated '+(gyro?'angle':'velocity')+' variance after '+list('integral_s')+
  '. Times follow the configured sample grid. Continued growth is assumed.';
}
function timingTable(target,c,axes,gyro,model){
 if(!c?.timing)return;
 const ids=[...axes].map(a=>'XYZ'.indexOf(a));
 if(!ids.some(i=>c.timing[1].stationary_rms_si[i]>0))return;
 const area=node(target,'div','','timingStudy');
 node(area,'strong','Sensitivity to bias timing');
 node(area,'small','Both tests replace stationary drift and flicker with one correlated bias of equal RMS. The 1 h and 12 h times are illustrative. White noise, startup bias and any bias walk stay fixed.');
 const t=timeLabel(runSeconds);
 const configured=model.terms.includes('flicker')?null:model.drift_correlation_s;
 const table=tableHead(area,['Bias timing','Allan deviation at '+t+' ('+(gyro?'°/s':'m/s²')+')',
                             (gyro?'Angle':'Velocity')+' SD after '+t+' ('+(gyro?'°':'m/s')+')']);
 for(const sample of c.timing){
  const row=node(table,'tr','');
  const label=node(row,'td',sample.correlation_s?timeLabel(sample.correlation_s)+' test':'Configured');
  label.sortKey=sample.correlation_s??configured;
  if(!sample.correlation_s&&configured)node(label,'span',' '+numberLabel(configured)+' s','factor');
  for(const key of ['allan','integral']){
   const values=ids.map(i=>sample[key+'_si'][i]*(gyro?180/Math.PI:1));
   const cell=node(row,'td','');
   cell.sortKey=values.length===1?values[0]:values;
   const ratios=ids.map(i=>sample[key+'_ratio']?.[i]);
   const shared=new Set(values).size===1&&new Set(ratios).size===1;
   values.forEach((v,i)=>{
    if(shared&&i)return;
    const item=node(cell,'span',(shared?'':axes[i]+' ')+numberLabel(v),'reading');
    if(ratios[i]!=null)node(item,'span',' ('+numberLabel(ratios[i])+'×)','factor');
   });
  }
 }
 node(area,'small','Multipliers are relative to the configured profile. Allan deviation compares adjacent averages. SD measures the spread of accumulated error since startup. Both use the configured sampling grid before clipping and quantization.');
}
function intervalReview(parent,rows,view){
 if(rows.every(r=>r.horizon.usage.noise_input==='zero'))return ()=>{};
 const times=[...new Set(rows.flatMap(r=>Object.keys(r.horizon.interval_review?.gyro.cases||{}).map(Number)))].sort((a,b)=>a-b);
 if(!times.length)return ()=>{};
 const panel=fold(parent,'Run duration and bias sensitivity · '+timeLabel(times[0])+(times.length>1?' to '+timeLabel(times.at(-1)):''));
 panel.className='intervalReview';
 if(!times.includes(runSeconds))runSeconds=times[0];
 const buttons=timeButtons(panel,'Time between corrections',times,()=>runSeconds,t=>{runSeconds=t;draw()});
 const target=node(panel,'div','');
 function draw(){
  if(!panel.open)return;
  buttons();
  target.replaceChildren();
  const [channel,axes]=view().split(' '),gyro=channel==='Gyro',key=gyro?'gyro':'accel';
  const drift=rows.some(r=>r.horizon.interval_review?.[key].drift_correlation_s);
  node(target,'p',channelName(view())+' · Analytical sensitivity without corrections. '+
   (rows.every(r=>r.horizon.basis==='reference')?'Illustrative reference only.':'No physical run duration is verified.'));
  node(target,'small','Equivalent offset is the constant bias that accumulates as much '+(gyro?'angle':'velocity')+' error as one standard deviation of white noise alone. Smaller values make residual bias more important. These are sensitivity checks, not hardware limits.');
  if(drift)node(target,'small','The drift multiplier compares a bias that persists throughout the interval with drift that loses correlation as configured. It excludes startup and other errors.');
  const offset='Equivalent offset ('+(gyro?'°/h':'µg')+')';
  const body=rows.length>1?tableHead(target,['Device and profile','Review first',offset,...(drift?['Drift multiplier']:[])]):null;
  for(const r of rows){
   const m=r.horizon.interval_review?.[key],c=m?.cases[runSeconds];
   const tr=body?node(body,'tr',''):null;
   if(tr)anchor(node(tr,'td',''),displayName(r)+' · '+labelFor(r),deviceUrl(r));
   const tc=m?.drift_correlation_s;
   let priority='No projection at this time';
   if(c){
    const terms=activeTerms(r,view());
    if(!terms.length)priority=r.horizon.usage.noise_input==='zero'?'Zero-error reference':'No additive noise on this axis';
    else if(terms.includes('walk'))priority='Check bias walk persistence · no restoring term';
    else if(terms.join()==='white')priority='Startup and time-varying bias omitted';
    else if(tc&&terms.includes('drift'))priority=(runSeconds>=tc?'Check drift persistence':'Check startup calibration')+' · '+numberLabel(tc)+' s correlation';
    else priority='Check slow errors against recordings';
    if(isProxy(r))priority='Proxy · '+priority;
   }
   if(tr)node(tr,'td',priority);
   else node(target,'p',priority);
   function values(label,data,factor,suffix){
    const cell=tr?node(tr,'td','—'):node(node(target,'div',label+' · '),'strong','—');
    if(!data)return;
    const v=[...axes].map(a=>data['XYZ'.indexOf(a)]);
    const fmt=x=>x==null?'—':numberLabel(x*factor)+suffix;
    cell.textContent=v.every(x=>x===v[0])?fmt(v[0]):v.map((x,i)=>axes[i]+' '+fmt(x)).join(' · ');
    cell.sortKey=v[0];
   }
   values(offset,c?.white_equivalent_offset_si,gyro?180/Math.PI*3600:1e6/9.80665,'');
   if(drift)values('Drift multiplier',c?.persistent_to_stationary_drift,1,'×');
   if(!body){
    timingTable(target,c,axes,gyro,m);
    const walks=r.horizon.usage[key].walk_crossings;
    if(walks?.length)walkTiming(node(target,'small','','walkTiming'),walks,axes,gyro);
   }
  }
  const references=rows.filter(r=>r.horizon.usage[key].stability);
  if(references.length){
   const subject=references.length>1?fold(target,'Residual bias sensitivity by device'):target;
   node(subject,'small','For scale, consider a constant residual the size of the reported stability value. The times below show when it would accumulate as much error as white noise. These are hypothetical comparisons. A stability statistic supplies neither the residual nor its duration.');
   for(const r of references){
    const ref=r.horizon.usage[key].stability,period=r.horizon.usage.sample_period_s;
    const ids=[...axes].map(a=>'XYZ'.indexOf(a));
    const examples=ids.map(j=>numberLabel(ref.xyz[j])+' '+ref.unit+' → '+(ref.white_equal_s[j]<period?'less than one sample':timeLabel(ref.white_equal_s[j])));
    const line=node(subject,'small','');
    if(rows.length>1)anchor(line,displayName(r)+' · '+labelFor(r)+' · ',withView(deviceUrl(r)));
    node(line,'strong',new Set(examples).size===1?examples[0]:examples.map((s,i)=>axes[i]+' '+s).join(' · '));
    node(line,'span',' · '+ref.source);
   }
  }
  timeReferences(target,rows,key,runSeconds);
 }
 panel.ontoggle=draw;
 return draw;
}

function axisFitReview(parent,r){
 const review=r.horizon.axis_review;
 if(!review)return;
 const box=fold(parent,'Axis-by-axis fit review · '+(review.passes?'sensitivity only':review.replay_passes?'reproduction only':review.window_passes?'bounded fit only':'withheld'));
 box.className='scenario';
 node(box,'p','The earlier shared fit was withheld. This check keeps each white input fixed and fits slow bias separately on each axis. The final quarter tests prediction from earlier readings.');
 for(const [sensor,panel] of Object.entries(review.panels)){
  const name=sensor==='gyro'?'Gyroscope':'Accelerometer';
  const source=node(box,'small',name+' · ');
  link(source,panel.source,panel.title+' ↗');
  source.append(' · '+panel.condition);
  const body=tableHead(node(box,'div',''),['Axis','Slow terms','Alternate','Last quarter','Late','Failed checks']);
  for(const [axis,a] of Object.entries(panel.axes)){
   const tr=node(body,'tr',''),model=a.models[a.model];
   node(tr,'th',axis).scope='row';
   node(tr,'td',a.model==='FR'?'Flicker + walk':'Flicker');
   for(const score of [model.alternating,model.last_quarter,model.late])node(tr,'td',score.toFixed(3));
   node(tr,'td',a.failures.join(', ')||'None');
  }
  const points=Object.values(panel.axes);
  node(box,'small','Common original grid · '+numberLabel(Math.max(...points.map(a=>a.first_s)))+'–'+numberLabel(Math.min(...points.map(a=>a.last_s)))+' s. '+(panel.shared_devices.length>1?'This figure covers '+panel.shared_devices.length+' variants.':''));
 }
 node(box,'small','RMS log₁₀ deviation error in decades. Late uses the available 300–7,200 s readings, including training data. Extra readings and late direction are checked separately.');
 node(box,'small','All six axes at alternative upper correlation times · '+Object.entries(review.band_checks).map(([s,v])=>numberLabel(+s)+' s '+(v.passes?'pass':'fail')).join(' · ')+'. The selected 10,000 s limit is an assumption.');
 if(review.replay_passes!==undefined){
  node(box,'strong','Full figure reproduction · '+(review.replay_passes?'available':'withheld'));
  node(box,'small','A separate check uses the whole figure to choose the slow terms. Each half of the original grid is used to estimate their strengths and check the other half. Extra readings never set amplitudes. This does not test prediction beyond the data.');
  const body=tableHead(node(box,'div',''),['Axis','Slow terms','Largest error¹','Failed checks']);
  for(const [sensor,panel] of Object.entries(review.panels))for(const [axis,a] of Object.entries(panel.axes)){
   const tr=node(body,'tr',''),fit=a.replay;
   node(tr,'th',(sensor==='gyro'?'Gyro ':'Accel ')+axis).scope='row';
   node(tr,'td',fit.model==='FR'?'Flicker + walk':'Flicker');
   node(tr,'td',fit.max_error.toFixed(3));
   node(tr,'td',fit.failures.map(v=>v==='inner_change direction'?'300–7,200 s trend':v==='change direction'?'Trend to final point':v).join(', ')||(fit.sensitive?'Sensitive to reading uncertainty':'None'));
  }
  tableNote(body,'¹ Maximum absolute log₁₀ deviation error in decades across both checks and the final fit. Limit 0.15. A fitted walk describes a rise without identifying its physical cause.');
 }
 if(review.window_passes!==undefined){
  node(box,'strong','0.1–7,200 s comparison · '+(review.window_passes?'sensitivity only':'withheld'));
  node(box,'small','This separate test uses the short-time noise estimates at 25 °C. The 2 h point comes from the plotted line and was excluded from fitting. A shared acceleration figure counts once.');
  const body=tableHead(node(box,'div',''),['Axis','Slow terms','At 2 h · figure','Fit ÷ figure','Max error¹','Result']);
  for(const [sensor,panel] of Object.entries(review.panels))for(const [axis,a] of Object.entries(panel.axes)){
   const tr=node(body,'tr',''),w=a.window,fit=w.models[w.model];
   node(tr,'th',(sensor==='gyro'?'Gyro ':'Accel ')+axis).scope='row';
   node(tr,'td',w.model==='FR'?'Flicker + walk':'Flicker');
   node(tr,'td',numberLabel(w.at_limit)+' '+w.unit);
   node(tr,'td',fit.endpoint_ratio.toFixed(3));
   node(tr,'td',fit.max_error.toFixed(3));
   node(tr,'td',w.failures.join(', ')||(w.sensitive?'Reading-sensitive':'Within tolerance'));
  }
  tableNote(body,'¹ Largest absolute log₁₀ deviation error across the sampled path in this range. Limit 0.15 decades. Results outside this window remain unresolved.');
 }
 fileAction(box,'Download axis review',()=>[review,r.identity.name+'-axis-review.json']);
}
function runSupport(parent,options,r,change,changeShort,changeStress,changeGrowth,changeWalk){
 const h=r.horizon,s=h.scenario;
 if(r.identity.kind!=='hardware'){
  node(parent,'small',h.usage.restriction);
  return ()=>{};
 }
 const info=fold(parent,'Profile evidence and limitations');
 info.className='runSupport';
 node(info,'p',h.usage.purpose+'. '+h.usage.restriction);
 node(info,'small',h.note);
 if(assets(r).coefficient_study)node(info,'small','Independent axes at 100 Hz. Clipping is disabled. The configured phone ranges are unknown.');
 for(const part of ['intro','context','plot_intro'])readerNotes(info,r,part);
 if(h.coverage){
  const c=h.coverage;
  node(info,'small','Both sensors at 1 s of averaging · '+c.short_check+'.');
  if(h.close_xyz_s.length)node(info,'small','All axes match at sampled times of '+h.close_xyz_s.map(timeLabel).join(', ')+'.');
 }
 const limits=h.conditions.filter(c=>c.kind==='bias_window'&&c.seconds!=null);
 for(const c of limits)info.append('Published '+(c.sensor==='both'?'bias':c.sensor+' bias')+' condition < '+timeLabel(c.seconds)+'. ');
 if(h.short_case){
  const short=h.short_case;
  const board=short.document.metadata.tags.includes('board_study');
  const section=fold(parent,'Short averaging times · '+(board?'100 Hz board study':'Manufacturer figure fit'));
  section.className='scenario';
  node(section,'p',short.warning);
  node(section,'small',short.condition);
  link(section,short.document.metadata.sources[0].url,short.source+' ↗');
  const rows=tableHead(node(section,'div',''),['Channel','Averaging times sampled','Largest held-out discrepancy¹']);
  for(const [axis,times] of Object.entries(short.readings_s)){
   const row=node(rows,'tr','');
   node(row,'th',axis).scope='row';
   node(row,'td',numberLabel(times[0])+'–'+numberLabel(times.at(-1))+' s · '+times.length+' points');
   node(row,'td',numberLabel(short.held_out_error_with_allowance[axis])+' decades');
  }
  tableNote(rows,'¹ Absolute log₁₀ deviation error including reading allowance. '+(board?'Alternate points':'Each point in turn')+' held out on the same figure. Limit 0.15 decades.');
  const buttons=node(section,'div','','links');
  const toggle=node(options,'label','');
  const shortToggle=node(toggle,'input','');shortToggle.type='checkbox';
  toggle.append(' Overlay short fit on Allan chart');
  shortToggle.dataset.option='short';
  shortToggle.onchange=()=>changeShort(shortToggle.checked);
  fileAction(buttons,board?'Download board profile':'Download short-time profile',()=>[short.document,short.device+(board?'-board-100hz':'-short-figure')+'.json']);
  fileAction(buttons,'Download short-time review',()=>[short,short.device+'-board-review.json']);
 }
 axisFitReview(parent,r);
 if(s||h.stress_case||h.walk_case||h.growth_case)node(parent,'h3','Extended models · sensitivity scenarios');
 const panels=[];
 if(s)panels.push(runPanel(parent,options,r,s,change,false));
 if(h.stress_case)panels.push(runPanel(parent,options,r,h.stress_case,changeStress,true));

 if(h.walk_case)panels.push(runPanel(parent,options,r,h.walk_case,changeWalk,false));
 if(h.growth_case)panels.push(runPanel(parent,options,r,h.growth_case,changeGrowth,false));
 return ()=>{for(const refresh of panels)refresh()};
}
function stressTraceTable(panel,s){
 const codes={W:'None',F:'Flicker',R:'Bias walk',FR:'Flicker + walk',FG:'Flicker + Gauss–Markov'};
 const group=fold(panel,'Figure readings and fit errors');
 const body=tableHead(node(group,'div',''),['Axis','Added to white noise','Sample span (s)','Peak error','Tail RMS']);
 for(const t of s.traces){
  const tr=node(body,'tr','');
  const cell=node(tr,'th','');cell.scope='row';
  link(cell,t.url,(t.sensor==='gyro'?'Gyro ':'Accel ')+t.axis+' ↗');
  node(tr,'td',codes[t.model]);
  const span=node(tr,'td',t.first_s.toLocaleString('en-US',{maximumSignificantDigits:3})+'–'+t.last_s.toLocaleString('en-US',{maximumSignificantDigits:5}));
  span.title=t.first_s+'–'+t.last_s+' s';
  span.sortKey=[t.first_s,t.last_s];
  node(tr,'td',t.peak_decades.toFixed(3));
  node(tr,'td',t.tail_rms_decades.toFixed(3));
 }
 node(group,'small','Errors are in decades of Allan deviation. A 0.30 error is about a factor of two. Peak includes ADIS vector paths where available. Tail RMS uses the final quarter after refitting the earlier samples. The whole figure informed model choice. No validity interval is implied.');
}
function runPanel(parent,options,r,s,change,stress){
 const h=r.horizon;
 const panel=fold(parent,(stress?'Extrapolation · ':'Longer runs · ')+s.label);
 panel.className='scenario';
 node(panel,'p',s.warning,'scenarioWarning');
 const src=node(panel,'small',s.source);
 if(stress){
  if(s.traces.length)stressTraceTable(panel,s);
  else if(s.donor_device&&s.donor_device!==r.identity.name){
   anchor(src,' · '+s.donor_device.replaceAll('_',' ').toUpperCase()+' →','#/device/'+s.donor_device);
  }
 }
 if(s.changes_white_input)node(panel,'small','This comparison changes the short-term noise inputs as well as the bias model.');
 if(s.kind==='family'||s.kind==='component'){
  const n=r.identity.family==='hg1930'?2:1;
  s.document.metadata.sources.slice(-n).forEach(item=>{
   link(src,item.url,' · p. '+item.url.split('#page=')[1]+' ↗');
  });
 }
 if(s.kind==='reported')link(src,s.document.metadata.sources[0].url,' · Study ↗');
 const walk=s.kind==='reported'&&h.study_walk?node(panel,'small','','walkTiming'):null;
 if(s.kind==='experimental'){
  const spans=['gyro','accel'].map(k=>{
   const windows=h.alternative_intervals_s[k]||[];
   return k+' '+(windows.map(([a,b])=>timeLabel(a)+'–'+timeLabel(b)).join(', ')||'none');
  });
  node(panel,'small','Experimental Allan intervals · '+spans.join(' · '));
 }
 const note=node(panel,'small','');
 const table=node(panel,'div','');
 node(panel,'small','One standard deviation per axis, starting at initialization with no corrections. Includes configured random startup and additive errors only. Excludes clipping, rounding, motion, temperature changes and navigation feedback. These projections are neither accuracy guarantees nor upper bounds.');
 const actions=node(panel,'div','','links');
 let accelOnly,walkOnly,describeOverlay;
 const growth=s===h.growth_case||s===h.walk_case;
 if(growth||stress||h.proxy_curve){
  const label=node(options,'label','');
  const overlay=node(label,'input','');overlay.type='checkbox';
  const title=node(label,'span','');
  const explanation=node(label,'small','');
  overlay.dataset.option=s===h.walk_case?'walk':s===h.growth_case?'growth':stress?'stress':'proxy';
  overlay.onchange=()=>change(overlay.checked);
  explanation.id='overlay-'+overlay.dataset.option;
  overlay.setAttribute('aria-describedby',explanation.id);
  describeOverlay=(sensor,axes)=>{
   const info=scenarioDescription(s,h,sensor,axes);
   const simulated=stress||['axis_fit','replay','window_fit'].includes(s.kind);
   title.textContent=info.title;
   overlay.setAttribute('aria-label',title.textContent);
   explanation.textContent=(stress||growth||s.kind==='stress'?'Hypothetical. ':'')+info.note+(simulated?' Dots show simulated results.':'');
  };
  if(s===h.walk_case)walkOnly=label;
  if(s.kind==='family_stress')accelOnly=label;
 }
 const filename=r.identity.name+'-'+r.offering.profile+'-'+(s===h.growth_case?'growth':s.kind)+'-unqualified';
 fileAction(actions,'Download scenario profile · '+s.label,()=>[s.document,filename+'.json']);
 fileAction(actions,'Download assumptions and results · '+s.label,()=>[s,filename+'-review.json']);
 function refresh(){
  const [sensor,axes]=plotView.split(' '),gyro=sensor==='Gyro';
  describeOverlay?.(gyro?'gyro':'accel',axes);
  if(walkOnly)walkOnly.hidden=!walkApplies(h,gyro?'gyro':'accel',axes);
  if(accelOnly)accelOnly.hidden=gyro;
  if(walk)walkTiming(walk,h.study_walk[gyro?'gyro':'accel'],axes,gyro);
  const k=gyro?'gyro_rad':'accel_m_s',factor=gyro?180/Math.PI:1;
  note.textContent=(gyro?'Accumulated angle (°)':'Accumulated velocity (m/s)')+' · '+(axes==='XYZ'?'X / Y / Z':axes+' axis')+' · nominal elapsed time';
  table.replaceChildren();
  const body=tableHead(table,['Elapsed','Selected profile',s.label]);
  for(const x of s.examples){
   const tr=node(body,'tr','');
   const stamp=node(tr,'th',timeLabel(Math.round(x.seconds)));stamp.scope='row';stamp.sortKey=x.seconds;
   stamp.title='Native grid · '+x.seconds+' s';
   for(const field of [k,'scenario_'+k]){
    const vals=[...axes].map(a=>x[field]['XYZ'.indexOf(a)]*factor);
    const td=node(tr,'td',axisValues(x[field].map(v=>v*factor),[...axes].map(a=>'XYZ'.indexOf(a))));td.sortKey=vals.length===1?vals[0]:vals;
   }
  }
 }
 return refresh;
}
function figureOrigin(box,r,view,showReplay,statistic){
 box.replaceChildren();
 const sensor=view.startsWith('Gyro')?'gyro':'accel',axes=view.split(' ')[1];
 const h=r.horizon,source=h.comparison[sensor],board=h.board_fit,sim=h.replay?.[sensor];
 if(!source)return;
 const links=node(box,'div','','controls');
 link(links,source.url,source.title+' ↗');
 if(h.board_trial?.document)fileAction(links,'100 Hz board study · JSON',
  ()=>[h.board_trial.document,r.identity.name+'-board-peak-fit.json']);
 if(h.sparse_fit?.document)fileAction(links,'Pulse figure comparison · JSON',
  ()=>[h.sparse_fit.document,r.identity.name+'-figure-comparison.json']);
 if(h.path_fit?.document)fileAction(links,'Experimental 25 °C figure fit · JSON',
  ()=>[h.path_fit.document,r.identity.name+'-25C-fit.json']);
 const readings=box.closest('.deviceArticle')?.querySelectorAll('.digitizedReadings');
 if(readings?.length)node(links,'button','View digitized readings').onclick=()=>{
  for(const detail of readings)detail.open=true;
  readings[0].querySelector('summary').focus({preventScroll:true});
  readings[0].scrollIntoView({block:'center'});
 };
 if(box.closest('.comparisonArticle'))fileAction(links,'Digitized readings · CSV',()=>[characterizationCSV(r),r.identity.name+'-readings.csv']);
 if(board||sim?.selected)fileAction(links,'Model comparison · JSON',()=>[{
  device:r.identity.name,profile:r.offering.profile,selected:r.document,comparison:h.comparison,
  board_fit:board,simulation:h.replay,units:'Deviation in °/s or m/s². Component variances in squared units. Simulation columns X, Y, Z.'
 },r.identity.name+'-comparison.json']);
 if(board){
  node(box,'small','The 200 Hz chip model averages down indefinitely with white noise alone. The experimental 100 Hz board fit adds flicker and bias random walk. Accumulated error still uses the chip model.');
  for(const axis of axes){
   const t=source.traces[axis],fit=board.panels[sensor][axis],last=h.guide?.agreement[sensor].selected[axis]?.last_s;
   const end=fit.calibration_s[1],k=t.tau_s.indexOf(end),j=t.tau_s.indexOf(last);
   if(j<0)continue;
   node(box,'small',axis+' · At the end of the fit ('+numberLabel(end/3600)+' h), the reading is '+numberLabel(t.deviation[k]/t.board_deviation[k])+
    '× the board fit. At '+numberLabel(last/3600)+' h it is '+numberLabel(t.deviation[j]/t.agreement.configured_deviation[j])+
    '× the chip prediction and '+numberLabel(t.deviation[j]/t.board_deviation[j])+'× the board extrapolation. Only '+
    Math.floor(board.record_s/last)+' whole windows fit in the 66 h record at that scale.');
  }
  const scores=fold(box,'Board fit and withheld readings');
  node(scores,'small',board.method+' '+source.condition);
  node(scores,'small','RMS log₁₀ error in Allan deviation. Refitting on earlier points and testing the final decade gives errors above 0.15 on every axis. The rise is poorly constrained.');
  const table=tableHead(scores,['Axis','Chip','Board fit','Board · withheld']);
  for(const axis of axes){
   const fit=board.panels[sensor][axis],candidate=fit.candidates.FR;
   const row=node(table,'tr','');
   for(const v of [axis,fit.chip.log10_rms,candidate.calibration.log10_rms,candidate.withheld.log10_rms])
    node(row,'td',typeof v==='number'?numberLabel(v):v);
  }
 }
 if(showReplay&&sim?.selected)node(box,'small',sim.selected.runs+' runs per scale · '+sim.selected.windows+
  ' adjacent windows each. Dots show '+(statistic==='Allan variance'?'mean Allan variance':'the square root of mean Allan variance')+
  ' before clipping and rounding. Each scale uses a separate ensemble.');
}
function fitInterval(r,sensor){
 const fit=r.horizon.recommendation;
 return fit?.panels[sensor].interval_s||fit?.interval_s;
}
function pathComparison(box,rows,view,visible){
 box.replaceChildren();
 const sensor=view.startsWith('Gyro')?'gyro':'accel',axes=view.split(' ')[1];
 for(const r of rows){
  if(rows.length===1&&r.horizon.family_checks){
   const detail=fold(box,'Family readings · tested grade unknown');
   node(detail,'small','The tested grade and mounting are unknown. Each ratio is the model divided by the last screened reading. A value below 1 means the model predicts less error. These comparisons cannot qualify this variant.');
   for(const [label,panels] of Object.entries(r.horizon.family_checks)){
    const p=panels[sensor];
    link(detail,p.url,label+' ↗');
    const table=tableHead(detail,['Model',...['X','Y','Z'].map(a=>a+' · '+timeLabel(p.last[a]))]);
    for(const [name,scores] of Object.entries(p.scores)){
     const tr=node(table,'tr','');
     node(tr,'td',name==='nominal'?'Baseline':name);
     for(const a of 'XYZ')node(tr,'td',numberLabel(scores[a].endpoint_ratio)+'×');
    }
   }
  }
  if(visible&&r.horizon.sparse_fit){
   const study=r.horizon.sparse_fit,panel=study.panels[sensor];
   const selected=[...axes].map(a=>panel.axes[a]);
   const worst=Math.max(...selected.map(x=>x.comparison.max_error));
   const forecast=selected.some(x=>x.withheld_rms>0.15);
   const previous=panel.choice==='previous';
   const caveat=sensor==='gyro'&&panel.axes.Y.interval_s[0]>=10?' Short Y/Z readings below 10 s remain unexplained.':'';
   node(box,'small',displayName(r)+' · '+(previous?'Existing alternative':'Revised bias terms')+
     ' · Max mismatch '+numberLabel(10**worst)+'× at checked points.'+caveat+
     (forecast?' Earlier readings poorly predict the tail in the refit test.':''));
   const detail=fold(box,'Sampled intervals and fit checks');
   if(r.offering.profile==='band_density')node(detail,'small','The figure model has its own white-noise input. The reference column uses the nominal profile.');
   node(detail,'small','White noise and finite-band flicker are included. Late RMS compares log₁₀ deviation from 300 s. The last column tests a separate fit trained only through '+timeLabel(panel.cutoff_s)+'.');
   const body=tableHead(detail,['Axis','Sampled τ','Additional bias','Late RMS · nominal','Late RMS · overlay','Refit · withheld RMS']);
   for(const a of axes){
    const x=panel.axes[a],tr=node(body,'tr',''),code=x.output_code;
    const extra=[code.includes('G')?'Gauss–Markov · '+timeLabel(panel.selected_correlation_s):'',code.includes('R')?'Random walk':''].filter(Boolean);
    for(const v of [a,x.interval_s.map(timeLabel).join(' – '),extra.join(' + ')||'None',x.baseline.late_rms,x.comparison.late_rms,x.withheld_rms])
     node(tr,'td',typeof v==='number'?numberLabel(v):v);
   }
   if(study.previous_kind==='figure_stress')node(detail,'small','V2 uses effective white coefficients fitted to short samples. Gyro X has no readings from 0.1 to 1 s.');
   if(panel.selected_correlation_s===1)node(detail,'small','The 1 s drift time is at the search boundary. Its separation from white noise is uncertain.');
   node(detail,'small','These are readings from axis means. Gaps indicate overlapping or unreadable lines. Test conditions and record duration remain unverified.');
  }
  const diagnostic=r.horizon.long_diagnostic?.[sensor];
  if(diagnostic&&rows.length===1){
   const revised=r.horizon.board_trial?.panels[sensor];
   if(revised){
    const span=revised.interval_s.map(timeLabel).join(' – ');
    const peak=Math.max(...[...axes].map(a=>revised.axes[a].max_error));
    node(box,'small','100 Hz board study · '+span+' of averaging. '+(visible?'Peak mismatch '+numberLabel(10**peak)+'×. The 200 Hz chip model is unchanged.':'Compare the separate board fit in Allan chart options.'));
   }
   const detail=fold(box,'Long-duration fit review · 100 Hz board');
   node(detail,'small','The original fit failed the six-axis check. Only the first tenth of the recording duration was eligible as an averaging time. The last eligible reading is at '+timeLabel(diagnostic.interval_s[1])+'.');
   const body=tableHead(detail,['Axis','Peak mismatch','Reason for withholding']);
   for(const a of 'XYZ'){
    const result=diagnostic.axes[a],tr=node(body,'tr','');
    const why=result.failures.map(f=>f==='late direction'?'Incorrect late trend':'Excess residual').join(', ');
    for(const v of [a,numberLabel(10**result.max_error)+'×',why||'Within screen'])node(tr,'td',v);
   }
   if(revised){
    node(detail,'small','The revised fit minimizes the largest multiplicative error. The last column tests a new fit trained through '+timeLabel(revised.cutoff_s)+'.');
    const table=tableHead(detail,['Axis','Revised peak mismatch','Two-hour check','Withheld RMS · log₁₀']);
    for(const a of 'XYZ'){
     const x=revised.axes[a],tr=node(table,'tr','');
     for(const v of [a,numberLabel(10**x.max_error)+'×',x.two_hour==='case_limit'?'Outside fit':x.two_hour,numberLabel(x.withheld_rms)])node(tr,'td',v);
    }
    node(detail,'small','The result describes this board recording. Its sample rate and filtering can differ from the chip profile. It does not validate an elapsed run.');
   }
   node(detail,'small','Longer readings remain visible for comparison. Too few complete averaging windows remain to qualify the model there.');
  }
  const study=r.horizon.recommendation||r.horizon.path_fit;
  if(!study)continue;
  if(!study.path_passes){
   const failed=Object.entries(study.panels).flatMap(([s,p])=>Object.entries(p.axes).filter(([,x])=>x.failures.length).map(([a])=>s+' '+a));
   node(box,'small',displayName(r)+' · 25 °C fit withheld. Outside tolerance on '+failed.join(', ')+'.');
   continue;
  }
  if(r.horizon.earlier_path_failure){
   node(box,'small','The short-window fit missed the gyro X bend. The separate fit from 1 s uses nominal white noise. Gyro X and Y are borderline near two hours.'+
    (visible?'':' Compare the restricted fit in Allan chart options.'));
  }
  if(!visible&&!r.horizon.recommendation){
   if(record(r).recommended){
    const hint=node(box,'small',displayName(r)+' · Original specification profile. ');
    anchor(hint,'Use the recommended figure fit',rows.length===1?withView(deviceUrl(record(r).recommended)+'?model'):
     withView('#/compare/'+rows.map(p=>selectionId(p===r?record(r).recommended:p)).join('/')));
   }
   continue;
  }
  const panel=study.panels[sensor],unnamed=panel.axes.unspecified;
  const selected=unnamed?['unspecified']:[...axes];
  const max=key=>Math.max(...selected.map(a=>panel.axes[a][key]));
  const interval=panel.interval_s||study.interval_s;
  const end=timeLabel(interval[1]);
  const source=unnamed?'Axis unspecified · ':'';
  const limits=Object.keys(study.independent).length&&sensor==='gyro'?'Independent gyro recordings disagree. ':
   max('withheld_rms')>0.15?'Earlier data poorly predict the final interval. ':'';
  node(box,'small',displayName(r)+' · '+timeLabel(interval[0])+' – '+end+' · '+source+
   (r.horizon.recommendation?'25 °C fit · ':'')+'Max mismatch '+numberLabel(10**max('max_error'))+'×. '+limits+
   (selected.some(a=>panel.axes[a].sensitive)?' Sensitive to digitization uncertainty.':''));
  if(panel.interval_s){
   const earlier=selected.filter(a=>panel.axes[a].prefix_two_hour!=='close');
   node(box,'small',interval[1]<7200?'This figure ends before two hours of averaging.':
    earlier.length?'The earlier fit missed or was borderline at two hours on '+earlier.join(', ')+'. The full fit uses later readings.':
    'The earlier fit also matches the readings around two hours. Both fits use the same figure.');
  }
  if(rows.length===1){
   const details=fold(box,'Fitted terms and validation');
   const nominal=record(r).profiles.find(p=>p.offering.profile==='nominal').horizon.usage[sensor].density_si;
   const changed=selected.some(a=>Math.abs(panel.axes[a].white_si/nominal[Math.max(0,'XYZ'.indexOf(a))]-1)>1e-10);
   const noise=changed?'The white coefficient comes from the short-time part of the same figure.':'The fit retains the nominal white coefficient.';
   node(details,'small',noise+' The last column tests a refit through '+timeLabel(panel.cutoff_s||interval[1]/4)+'. RMS errors use log₁₀ deviation.');
   if(r.offering.profile==='band_density')node(details,'small','The nominal comparison uses the baseline profile. The density profile remains selected.');
   const body=tableHead(details,['Axis','Additional bias','Late RMS · nominal','Late RMS · fit','Withheld RMS']);
   for(const a of selected){
    const x=panel.axes[a],row=node(body,'tr','');
    const term=[x.amplitudes_si.F>0&&'Flicker',x.amplitudes_si.G>0&&'Gauss–Markov · '+timeLabel(panel.correlation_s),x.amplitudes_si.R>0&&'Random walk'].filter(Boolean).join(' + ')||'None';
    for(const value of [a,term,x.nominal_late_rms,x.late_rms,x.withheld_rms])node(row,'td',typeof value==='number'?numberLabel(value):value);
   }
   node(details,'small','Late RMS covers 300 s through '+end+'. The fitted coefficients describe the figure only. The exported model retains unrelated baseline settings.');
  }
 }
 if(visible)node(box,'small','Dotted overlays do not change the selected simulation profiles.');
}
function optionGroup(parent,title,cls=''){
 const group=node(parent,'div','','optionGroup');
 group.setAttribute('role','group');group.setAttribute('aria-label',title);
 node(group,'strong',title);
 return node(group,'div','',cls);
}
// Reuse the selected profile's existing comparison and its URL state.
// Switching profiles also changes the sampler. Overlaying a scenario never does.
function alternativeAction(parent,r,view,settings){
 parent.replaceChildren();
 const study=comparisonStudy(record(r));
 if(study?.offering?.profile==='huang_experimental'){
  const chip=baseline(record(r)),other=r===study?chip:study;
  const label=r===study?'View 200 Hz chip noise only':'View the 100 Hz board model';
  anchor(parent,label+' →',withView(deviceUrl(other)+'?section=allan'));
  return;
 }
 const {sensor,axes}=selectedChannel(view),h=r.horizon;
 const fit=h.sparse_curves||h.board_curves;
 const role=fit?'fit':growthRole(h,sensor,axes);
 if(!role)return;
 const name={scenario:'proxy',walk_case:'walk',stress_case:'stress',growth_case:'growth',fit:'fit'}[role];
 const option=settings.find(input=>input.dataset.option===name),scenario=h[role];
 if(!option||option.parentElement.hidden||(!fit&&!scenario))return;
 const label=fit?'figure fit':scenario.kind==='family'?'family proxy':scenario.kind==='reported'?'study model':'drift scenario';
 const button=node(parent,'button',(option.checked?'Hide ':'Compare ')+label);
 button.setAttribute('aria-pressed',String(option.checked));
 button.onclick=()=>{
  option.click();
  parent.querySelector('button')?.focus({preventScroll:true});
 };
 if(!option.checked)return;
 if(fit){
  node(parent,'small','The dotted fit uses the same digitized readings. The selected model and accumulated error are unchanged.');
  return;
 }
 const info=scenarioDescription(scenario,h,sensor,axes);
 const minimum=h[name+'_curve']?.minima_s?.[view]?.[0];
 const when=minimum&&['family','drift_stress','slow_walk','reported'].includes(scenario.kind)?
  ' This scenario has a minimum near '+timeLabel(minimum)+'.':'';
 node(parent,'small',info.note+when+' The selected profile is unchanged.');
}
function plotPanel(parent,rows,controls=node(parent,'div','','controls'),intro=null){
 const simulated=rows.every(r=>r.curves);
 const single=rows.length===1;
 const coverageBox=node(intro||parent,'div','','modelCoverage');
 const response=node(parent,'div','','responseGrid');
 const area=node(response,'div','','allanArea');
 const origin=node(area,'div','','figureOrigin');
 const pathNote=node(area,'div','','pathComparison');
 const grid=node(area,'div','','primarySlot');
 // Keep the controls mounted while the chart redraws, including in the expanded view.
 const primary=node(grid,'div','','plot principal');
 const figure=node(primary,'div','','figureBody');
 const alternative=single?node(primary,'div','','curveAlternative'):null;
 const options=fold(primary,'Allan chart options');options.className='allanOptions';
 const display=optionGroup(options,'Display');
 node(options,'div','','seriesOptions');
 const fits=optionGroup(options,'Comparisons','overlayOptions');
 node(primary,'div','','figureNotes');
 let showPath=false;
 const hasPulse=rows.some(r=>r.horizon.sparse_curves);
 const hasAdis=rows.some(r=>r.horizon.path_curve);
 const hasBoard=rows.some(r=>r.horizon.board_curves);
 if(hasPulse||hasAdis||hasBoard){
  const toggle=node(fits,'label','');
  const input=node(toggle,'input','');
  input.type='checkbox';
  toggle.append([hasPulse,hasAdis,hasBoard].filter(Boolean).length>1?' Compare experimental figure fits':
   hasBoard?' Compare 100 Hz board fit':hasPulse?' Compare Pulse figure fits':' Compare experimental 25 °C figure fits');
  input.dataset.option='fit';
  input.onchange=()=>{showPath=input.checked;redraw()};
 }
 const elapsed=node(response,'div','','accumulation');
 const additional=intro?node(response,'div',''):fold(parent,simulated?'More plots · spectra, time series and full-scale residual':'Full-scale residual');
 additional.className='additionalPlots';
 const extra=node(additional,'div','','plots');
 const assumptions=node(parent,'div','','assumptions detailGroup');
 if(intro){
  chapter(response,'characterization','Characterization');
  response.prepend(node(response,'h2','Characterization'));
  chapter(elapsed,'accumulation','Error accumulation');
  response.after(elapsed);
  if(parent.matches('.comparisonArticle')){
   response.firstChild.after(intro);
   elapsed.after(additional);
   const title=simulated?'Spectra and time series':'Response to input';
   chapter(additional,'signals',title);
   additional.prepend(node(additional,'h2',title));
  }
  chapter(assumptions,'validation','Validation and limitations');
  node(assumptions,'h2','Validation and limitations');
 }else node(assumptions,'h2','Model assumptions and checks');
 const conclusion=node(assumptions,'div','','conclusion');
 const axisNote=node(assumptions,'small','','axisNote');
 const choices=['Allan deviation','Full-scale residual'];
 if(simulated)choices.splice(1,0,'Amplitude spectral density','Rate error','Integrated drift','Power spectral density','FFT amplitude');
 let visibility;
 let showProxy=false,showShort=false,showStress=false,showGrowth=false,showWalk=false;
 const averaging=averagingReview(assumptions,rows,()=>plotView);
 const review=intervalReview(assumptions,rows,()=>plotView);
 const reports=node(assumptions,'div','','reportSlot');
 let datasets,project=false;
 const [sensor,axis]=plotView.split(' ');
 selectControl(controls,'Sensor',['Gyroscope','Accelerometer'],sensor==='Gyro'?'Gyroscope':'Accelerometer',v=>{
  plotView=(v==='Gyroscope'?'Gyro':'Accel')+' '+plotView.split(' ')[1];redraw();
 });
 selectControl(controls,'Axis',['X','Y','Z','All axes'],axis==='XYZ'?'All axes':axis,v=>{
  plotView=plotView.split(' ')[0]+' '+(v==='All axes'?'XYZ':v);redraw();
 });
 function describeAxes(){
  const [sensor,axis]=plotView.split(' ');
  axisNote.replaceChildren();
  const summaries=rows.map(r=>axisSummary(r,sensor));
  const shared=summaries.every(s=>!s.configured&&!s.different.length);
  if(shared){
   node(axisNote,'span','X, Y and Z use the same parameters. '+(axis==='XYZ'?'Simulated samples can differ across axes. ':''));
  }else summaries.forEach(({configured,different},i)=>{
   if(!configured&&!different.length)return;
   const who=single?'':displayName(rows[i])+' · ';
   node(axisNote,'span',who+(different.length?'Published '+different.join(' and ')+' varies by axis. ':'')+
    (configured?'The model uses axis-specific parameters. ':'The model uses shared parameters. '));
  });
  if(showShort||showProxy||showStress||showGrowth||showWalk)node(axisNote,'span','Overlays leave the selected configuration unchanged.');
  if(single){
   const h=rows[0].horizon,info=timeEvidence(rows[0],plotView);
   const source=info.primary||info.sources[0];
   if(source)timeSource(axisNote,source);
   if(info.gaps)node(axisNote,'small','Missing readings remain blank. A model line across a gap is a prediction only.');
   const stability=h.usage[sensor==='Gyro'?'gyro':'accel'].stability;
   if(stability){
    const readings=[...axis].map(a=>stability.xyz['XYZ'.indexOf(a)]);
    const values=new Set(readings).size===1?numberLabel(readings[0]):readings.map((v,i)=>axis[i]+' '+numberLabel(v)).join(' / ');
    const label=stability.is_allan_minimum?'Reported Allan minimum':'Reported bias stability';
    node(axisNote,'small',label+' · '+values+' '+stability.unit+'. This value alone cannot determine how bias evolves in time.');
   }
  }
 }

 function option(key,label,callback){
  const input=node(node(display,'label',label),'input','');
  input.type='checkbox';
  input.dataset.option=key;
  input.onchange=()=>{callback(input.checked);redraw()};
 }
 for(const title of ['Allan deviation','Allan variance']){
  const radio=node(node(display,'label',title),'input','');
  radio.type='radio';radio.name='allan-measure';
  if(title==='Allan variance')radio.dataset.option='variance';else radio.checked=true;
  radio.onchange=()=>{choices[0]=title;redraw()};
 }
 node(display,'small','Deviation uses the sensor’s units. Variance is deviation squared.');
 let showReplay=false;
 if(single&&Object.values(rows[0].horizon.replay||{}).some(p=>p.selected))
  option('replay','Show long simulations · independent runs per scale',checked=>{showReplay=checked});
 if(rows.some(r=>Object.keys(r.horizon.figure_ranges_s).length||r.horizon.repeats.some(s=>s.points)))
  option('project','Show projections beyond source figures',checked=>{project=checked});
 const support=single?runSupport(assumptions,fits,rows[0],v=>{showProxy=v;redraw()},v=>{showShort=v;redraw()},v=>{showStress=v;redraw()},v=>{showGrowth=v;redraw()},v=>{showWalk=v;redraw()}):()=>{};
 if(fits.children.length)node(fits,'small','Overlays change only this chart. The selected profile and accumulated error stay the same.');
 function loadFigure(box){
  datasets??=Promise.all(rows.map(unpack));
  datasets.then(values=>{
   if(!box.isConnected)return;
   renderFigure(box,tracesFor(rows,values,box.dataset.title,plotView,project,showProxy,showShort,showStress,showGrowth,showWalk,showReplay,showPath),visibility);
   if(!intro&&box.classList.contains('principal'))horizonDetails(reports,rows,values,plotView);
  }).catch(error=>{box.textContent='Chart data unavailable. Keep the matching catalog-data folder beside the HTML file.';console.error(error)});
 }
 const observer=new IntersectionObserver(entries=>{
  for(const entry of entries){
   if(!entry.isIntersecting||!entry.target.isConnected)continue;
   observer.unobserve(entry.target);loadFigure(entry.target);
  }
 },{rootMargin:'160px'});
 // Only restore controls available on the selected profile.
 const settings=Array.from(area.querySelectorAll('input[data-option]'));
 let restoring=true;
 for(const input of settings){
  if(!queryState().has(input.dataset.option))continue;
  input.checked=true;input.onchange();
  if(options.contains(input))options.open=true;
 }
 restoring=false;
 function redraw(){
  if(restoring)return;
  const params=queryState();
  if((params.get('view')||'Gyro X')!==plotView){
   for(const key of [...params.keys()])if(key==='hide'||key.startsWith('series-'))params.delete(key);
  }
  if(plotView==='Gyro X')params.delete('view');else params.set('view',plotView);
  for(const input of settings){
   if(input.checked)params.set(input.dataset.option,'1');else params.delete(input.dataset.option);
  }
  saveAnalysis(params);
  modelCoverage(coverageBox,rows,plotView,intro?conclusion:null);
  if(single)figureOrigin(origin,rows[0],plotView,showReplay,choices[0]);
  pathComparison(pathNote,rows,plotView,showPath);
  accumulationPanel(elapsed,rows,plotView);
  reports.replaceChildren();
  if(intro){
   datasets??=Promise.all(rows.map(unpack));
   const view=plotView;
   parent.closest('article').datasetReady=datasets.then(values=>{
    if(parent.isConnected&&plotView===view){
     reports.replaceChildren();
     horizonDetails(reports,rows,values,view);
    }
    return parent.matches('.comparisonArticle')?values:values[0];
   });
   parent.closest('article').datasetReady.catch(()=>{reports.textContent='Chart data unavailable.'});
  }
  describeAxes();
  review();averaging();support();
  if(alternative)alternativeAction(alternative,rows[0],plotView,settings);
  disposePlots();
  activeCharts.set(grid,()=>observer.disconnect());
  visibility={hidden:new Set(),listeners:[]};
  extra.replaceChildren();
  choices.forEach((title,i)=>{
   const box=i?node(extra,'div','','plot'):primary;
   box.dataset.title=title;if(!i)box.classList.add('principal');
   if(intro)chapter(box,['allan','spectrum','time-series','integrated','power-spectrum','fft','full-scale'][simulated?i:i?6:0],
    ['Allan deviation','Noise spectrum','Rate error','Integrated drift','Power spectrum','FFT amplitude','Full-scale residual'][simulated?i:i?6:0]);
   if(i||!figure.childNodes.length)node(i?box:figure,'h3',chartTitle(title,plotView));
   // A change in the assumptions below the chart also refreshes the report.
   if(!i&&datasets)loadFigure(box);else observer.observe(box);
  });
 }

 redraw();
}
