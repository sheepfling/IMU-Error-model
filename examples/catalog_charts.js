// Scope these controls to the embedded catalog. All rates in the payload are SI.
const channels=['Gyro X','Gyro Y','Gyro Z','Accel X','Accel Y','Accel Z'];
const colors=['#006958','#974819','#2659b0','#893b86','#7a6011','#256a85'];

const views=['Gyro XYZ',...channels.slice(0,3),'Accel XYZ',...channels.slice(3)];
let plotView=views[0];
function plotTraces(rows){
 const axes=plotView==='Gyro XYZ'?[0,1,2]:plotView==='Accel XYZ'?[3,4,5]:[channels.indexOf(plotView)];
 return rows.flatMap((r,i)=>axes.map((channel,j)=>{
  const index=rows.length===1?channel%3:i*axes.length+j;
  const color=colors[index]||'hsl('+((index*137)%360)+',65%,35%)';
  return {r,channel,color,label:displayName(r)+' · '+labelFor(r)+' · '+channels[channel]};
 }));
}
const spectral=chart=>chart==='Amplitude spectral density'||chart==='Power spectral density';
const squared=chart=>chart==='Power spectral density'||chart==='Allan variance';
function selectControl(parent,label,items,current,onChange){
 const select=node(node(parent,'label',label),'select','');
 for(const item of items)select.add(new Option(item,item));
 select.value=current;
 select.onchange=()=>onChange(select.value);
 return select;
}
function walk(r,index){
 const gyro=index<3,axis=index%3;
 const cfg=gyro?r.document.gyroscope:r.document.accelerometer;
 const density=cfg.noise_covariance?Math.sqrt(cfg.noise_covariance[axis][axis]):cfg.white_noise_density;
 const spec=r.published;
 return {configured:density*60*(gyro?180/Math.PI:1),
  published:(gyro?spec?.arw_deg_sqrt_h:spec?.vrw_m_s_sqrt_h)?.[axis],
  unit:gyro?'ARW (°/√h)':'VRW (m/s/√h)'};
}
function reference(parent,r){
 const spec=r.published;
 if(!spec)return;
 const original=spec.original;
 const note=[original?.condition||r.offering.condition,original?.temperature_bounds_c&&original.temperature_bounds_c.join(' to ')+' °C',
  original?.walk_statistic,spec.source?.preliminary?'preliminary':''].filter(Boolean);
 if(note.length)node(parent,'small',' · '+note.join(' · ').replaceAll('_',' '));
}
function series(r,chart,channel){
 const gyro=channel<3,axis=channel%3,k=gyro?axis+3:axis;
 const cfg=gyro?r.document.gyroscope:r.document.accelerometer;
 const c=r.curves,w=walk(r,channel),factor=gyro?180/Math.PI:1;
 const unit=gyro?'°/s':'m/s²',dt=r.document.sample_period_s;
 const lines=[];
 const ideal=r.offering.device==='ideal';
 function add(name,x,y,dash=''){
  lines.push({name,x,y:squared(chart)?y.map(v=>v*v):y,dash});
 }
 if(c&&['Rate error','Integrated drift','FFT amplitude'].includes(chart)){
  const drift=chart==='Integrated drift',fft=chart==='FFT amplitude';
  const values=(drift?c.drift:c.residual).map(row=>ideal?0:row[k]*factor);
  if(fft){
   const n=values.length,mean=values.reduce((a,b)=>a+b)/n;
   const bins=Array.from({length:n/2},(_,i)=>i+1);
   const amplitudes=bins.map(j=>{
    let re=0,im=0;
    values.forEach((v,i)=>{const phase=2*Math.PI*i*j/n;re+=(v-mean)*Math.cos(phase);im+=(v-mean)*Math.sin(phase)});
    return Math.hypot(re,im)*(j===n/2?1:2)/n;
   });
   add('Simulated',bins.map(j=>j/(n*dt)),amplitudes);
   return {lines,xlabel:'Frequency (Hz)',ylabel:unit,log:false};
  }
  add('Simulated',values.map((_,i)=>(i+1)*dt*(drift?c.samples/values.length:1)),values);
  return {lines,xlabel:'Time (s)',ylabel:drift?(gyro?'°':'m/s'):unit,log:false};
 }
 if(chart==='Full-scale residual'){
  if(cfg.measurement_range!=null){
   const x=Array.from({length:81},(_,j)=>(j-40)*2.5);
   add('Model',x,x.map(v=>cfg.nonlinear_factor*v*(v/100)**2));
  }
  return {lines,xlabel:'Input (% FS)',ylabel:'Nonlinearity (% FS)',log:false};
 }
 if(spectral(chart)){
  if(c){
   if(!ideal)add('Simulated',c.frequency,c.asd.map(a=>a[k]*factor));
   add('White model',c.frequency,c.frequency.map(()=>Math.SQRT2*w.configured/60),'6 4');
  }
  return {lines,xlabel:'Frequency (Hz)',ylabel:squared(chart)?'('+unit+')²/Hz':unit+'/√Hz',log:true};
 }
 const tau=c?.tau||Array.from({length:22},(_,i)=>dt*2**(i/3));
 if(c&&!ideal)add('Simulated',tau,c.deviation.map(a=>a[k]*factor));
 add('White model',tau,tau.map(t=>w.configured/(60*Math.sqrt(t))),'6 4');
 if(w.published!=null)add('From published walk',tau,tau.map(t=>w.published/(60*Math.sqrt(t))),'1 5');
 return {lines,xlabel:'Averaging time (s)',ylabel:squared(chart)?'('+unit+')²':unit,log:true};
}
function drawPlot(box,rows,chart,refresh,guides){
 const traces=plotTraces(rows);
 const sets=traces.map(({r,channel})=>series(r,chart,channel));
 const {log,xlabel,ylabel}=sets[0];
 const lines=sets.flatMap((s,i)=>{
  const {r,channel,color}=traces[i];
  return s.lines.map(l=>({...l,profile:key(r),channel:channels[channel],color}));
 });
 const x=lines.flatMap(l=>l.x),y=lines.flatMap(l=>l.y).filter(v=>!log||v>0);
 if(!y.length){node(box,'p',log?'No positive values on this logarithmic scale.':'Full scale is unspecified.');return}
 function scale(vals,a,b){
  const f=log?Math.log10:v=>v;
  let lo=f(Math.min(...vals)),hi=f(Math.max(...vals));
  if(lo===hi){lo-=1;hi+=1}
  return {at:v=>a+(f(v)-lo)*(b-a)/(hi-lo),tick:i=>log?10**(lo+i*(hi-lo)/4):lo+i*(hi-lo)/4};
 }
 const X=scale(x,82,468),Y=scale(y,207,28);
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('viewBox','0 0 504 262');svg.setAttribute('role','img');
 svg.setAttribute('aria-label',chart+' · '+plotView+' · '+ylabel);
 box.append(svg);
 function shape(tag,attrs,text){
  const n=document.createElementNS(svg.namespaceURI,tag);
  for(const [a,v] of Object.entries(attrs))n.setAttribute(a,v);
  if(text!=null)n.textContent=text;
  svg.append(n);return n;
 }
 function label(x,y,text,anchor='middle'){
  shape('text',{x,y,'text-anchor':anchor,fill:'#304e61','font-size':12},text);
 }
 label(82,17,ylabel,'start');label(275,253,xlabel);
 const tick=v=>v!==0&&Math.abs(v)<0.001?Number(v.toPrecision(2)).toExponential():Number(v.toPrecision(3)).toString();
 for(let i=0;i<=4;i++){
  const a=X.tick(i),b=Y.tick(i);
  shape('path',{d:'M'+X.at(a)+' 28V207M82 '+Y.at(b)+'H468',stroke:'#d2e1e7',fill:'none'});
  label(X.at(a),228,tick(a));label(74,Y.at(b)+5,tick(b),'end');
 }
 if(guides&&log&&!spectral(chart)){
  for(const slope of [-.5,0,.5]){
   const start=X.tick(1),end=X.tick(3),power=squared(chart)?slope*2:slope;
   const left=Y.at(Y.tick(2)*(start/X.tick(2))**power),right=Y.at(Y.tick(2)*(end/X.tick(2))**power);
   if(Math.min(left,right)>=28&&Math.max(left,right)<=207){
    shape('path',{d:'M'+X.at(start)+' '+left+'L'+X.at(end)+' '+right,stroke:'#8899a2','stroke-dasharray':'3 3'});
    label(X.at(end)+8,right,power,'start');
   }
  }
 }
 // Keep coincident references in exports, but draw shared curves only once.
 const visible=lines.filter((l,i)=>l.name==='Simulated'||!lines.slice(0,i).some(other=>
  other.profile===l.profile&&other.name===l.name&&other.y.every((v,j)=>v===l.y[j])));
 for(const l of visible){
  let path='',move=true;
  for(let i=0;i<l.x.length;i++){
   if(log&&l.y[i]<=0){move=true;continue}
   path+=(move?'M':'L')+X.at(l.x[i])+' '+Y.at(l.y[i]);move=false;
  }
  const line=shape('path',{d:path,stroke:l.color,'stroke-width':l.dash?2.6:2,'stroke-dasharray':l.dash||'none','stroke-linecap':'round',fill:'none'});
  const title=document.createElementNS(svg.namespaceURI,'title');title.textContent=l.profile+' · '+l.channel+' · '+l.name;line.append(title);
 }
 const cursor=shape('path',{stroke:'#627b8b','stroke-width':1,visibility:'hidden'});
 const readout=node(box,'small','');
 svg.onpointermove=e=>{
  const point=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  const px=Math.max(82,Math.min(468,point.x));
  cursor.setAttribute('visibility','visible');cursor.setAttribute('d','M'+px+' 28V207');
  readout.textContent=lines.filter(l=>!l.dash||!rows[0].curves).map(l=>{
   if(px<X.at(l.x[0])||px>X.at(l.x.at(-1)))return '';
   const i=l.x.reduce((best,v,j)=>Math.abs(X.at(v)-px)<Math.abs(X.at(l.x[best])-px)?j:best,0);
   return (rows.length>1?l.profile+' · ':'')+l.channel+' · '+fmt(l.x[i])+' → '+fmt(l.y[i]);
  }).filter(Boolean).join('  /  ');
 };
 svg.onpointerleave=()=>{cursor.setAttribute('visibility','hidden');readout.textContent=''};
 const actions=node(box.firstChild,'div','','links');
 const expand=node(actions,'button',box.classList.contains('big')?'Restore':'Expand');
 const menu=fold(actions,'•••');menu.className='menu';
 menu.firstChild.setAttribute('aria-label',chart+' options and downloads');
 const tools=node(menu,'div','','links');
 const filename=chart.toLowerCase().replaceAll(' ','-')+'-'+plotView.replace(' ','-');
 function save(blob,ext){
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=filename+'.'+ext;
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
 }
 function vector(){
  const clone=svg.cloneNode(true);clone.lastChild.remove();
  clone.querySelectorAll('text').forEach(t=>t.setAttribute('font-size',14));
  const height=312+traces.length*16;
  clone.setAttribute('viewBox','0 -25 504 '+height);
  clone.setAttribute('width',1008);clone.setAttribute('height',2*height);
  function caption(y,text,color){
   const line=document.createElementNS(svg.namespaceURI,'text');
   line.setAttribute('x',12);line.setAttribute('y',y);line.setAttribute('fill',color);
   line.setAttribute('font-size',11);line.setAttribute('font-family','sans-serif');line.textContent=text;clone.append(line);
  }
  caption(-8,chart+' · '+plotView,'#172d39');
  caption(275,[...new Set(lines.map(l=>(l.dash==='1 5'?'··· ':l.dash?'– – ':'━━ ')+l.name))].join('   '),'#172d39');
  traces.forEach(({r,label,color},i)=>caption(291+i*16,label+' · '+rate(r)+(r.curves?' · seed '+r.curves.seed:''),color));
  return new Blob([new XMLSerializer().serializeToString(clone)],{type:'image/svg+xml'});
 }
 node(tools,'button','SVG').onclick=()=>save(vector(),'svg');
 node(tools,'button','PNG').onclick=async()=>{
  const image=new Image();image.src=URL.createObjectURL(vector());
  await image.decode();URL.revokeObjectURL(image.src);
  const canvas=document.createElement('canvas');canvas.width=image.width*1.5;canvas.height=image.height*1.5;
  const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(image,0,0,canvas.width,canvas.height);
  canvas.toBlob(b=>save(b,'png'));
 };
 node(tools,'button','CSV').onclick=()=>{
  const csv=[['Profile','Channel','Series',xlabel,ylabel],...lines.flatMap(l=>l.x.map((v,i)=>[l.profile,l.channel,l.name,v,l.y[i]]))];
  save(new Blob([csv.map(row=>row.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\n')],{type:'text/csv'}),'csv');
 };
 node(tools,'button','Arrays').onclick=()=>download({chart,channel:plotView,xlabel,ylabel,lines},filename+'.json');
 if(log&&!spectral(chart))node(tools,'button',guides?'Hide slopes':'Slope guides').onclick=()=>refresh(!guides);

 expand.onclick=()=>{
  expand.textContent=box.classList.toggle('big')?'Restore':'Expand';
  svg.querySelectorAll('text').forEach(t=>t.setAttribute('font-size',box.classList.contains('big')?10:12));
  box.scrollIntoView({block:'center'});
 };
 if(traces.length>1){
  const names=node(box,'small','','legend axes');
  for(const {label,color,channel} of traces){
   node(names,'span','━━ '+(rows.length===1?channels[channel]:label)).style.color=color;
  }
  if(visible.length<lines.length)node(names,'span','Shared curves overlap');
 }
 node(box,'small',[...new Set(lines.map(l=>(l.dash==='1 5'?'··· ':l.dash?'– – ':'━━ ')+l.name))].join('     '),'legend');
}
function plotPanel(parent,rows){
 const controls=node(parent,'div','','controls');
 node(controls,'small',rows.every(r=>r.curves)?'Stationary simulation · Allan and spectral plots use log scales':'Analytical preview · no simulation samples');
 const choices=['Allan deviation','Full-scale residual','Allan variance'];
 if(rows.every(r=>r.curves)){
  choices.splice(1,0,'Amplitude spectral density','Rate error','Integrated drift','Power spectral density','FFT amplitude');
 }
 const grid=node(parent,'div','','plots');
 const additional=fold(parent,'More plots · power spectrum, FFT, full-scale residual and Allan variance');
 additional.hidden=choices.length<=4;
 const extra=node(additional,'div','','plots');
 const redraw=()=>{
  grid.replaceChildren();
  extra.replaceChildren();
  for(const [index,chart] of choices.entries()){
   const box=node(index<4?grid:extra,'div','','plot');
   function update(guides=false){
    box.replaceChildren();node(node(box,'div','','row'),'h3',chart);
    drawPlot(box,rows,chart,update,guides);
    const notes=node(box,'details','');
    node(notes,'summary','Values and assumptions');
    plotNotes(notes,rows,chart);
   }
   update();
  }
 };
 selectControl(controls,'Channel',views,plotView,v=>{plotView=v;redraw()});
 redraw();
}
function plotNotes(box,rows,chart){
  plotTraces(rows).forEach(({r,channel,label,color})=>{
   const w=walk(r,channel),c=r.curves,info=node(box,'div','','trace');
   info.style.borderColor=color;
   node(info,'b',label).style.color=color;
   if(chart==='Full-scale residual'){
    const cfg=channel<3?r.document.gyroscope:r.document.accelerometer;
    const ppm=channel<3?r.published?.gyro_nonlinearity_ppm_fs:r.published?.accel_nonlinearity_ppm_fs;
    node(info,'div',cfg.measurement_range==null?'No full scale':'Model coefficient '+fmt(cfg.nonlinear_factor*1e6)+' ppm FS · published '+fmt(ppm));
    if(ppm!=null)reference(info,r);
   }else if(['Rate error','FFT amplitude','Integrated drift'].includes(chart)){
    node(info,'small','Stationary input · '+fmt(r.offering.output_hz)+' Hz');
   }else if(spectral(chart)){
    const cfg=channel<3?r.document.gyroscope:r.document.accelerometer;
    const a=channel%3;
    const density=cfg.noise_covariance?Math.sqrt(cfg.noise_covariance[a][a]):cfg.white_noise_density;
    const sourceDensity=(channel<3?r.published?.gyro_density_deg_s_sqrt_hz:r.published?.accel_density_ug_sqrt_hz)?.[a];
    const native=channel<3?'°/s/√Hz':'µg/√Hz';
    node(info,'div',native+' · configured '+fmt(density*(channel<3?180/Math.PI:1e6/9.80665))+' · published '+fmt(sourceDensity));
    reference(info,r);
   }else{
    node(info,'div',w.unit+' · model '+fmt(w.configured)+' · published '+fmt(w.published));
    reference(info,r);
   }
   if(r.offering.device==='ideal')node(info,'small','Ideal zero noise. Floating-point roundoff omitted.');
   else if(c&&chart!=='Full-scale residual')node(info,'small',c.samples+' samples · '+fmt(c.samples*r.document.sample_period_s)+' s · seed '+c.seed+(spectral(chart)?' · Welch '+c.segment:''));
  });
  const notes={'Rate error':'First 64 rate residuals after subtracting stationary truth.','FFT amplitude':'One-sided Fourier amplitudes of the first 64 centered residuals, rectangular window.','Integrated drift':'Cumulative rate error × sample period. Displayed at 64 endpoints without attitude propagation.'};
  node(box,'small',notes[chart]||(chart==='Full-scale residual'?'Single-axis cubic term before clipping. Other distortions excluded.':
   spectral(chart)?'One-sided Welch estimate, selected bins. White PSD is twice the squared configured density.':
   'White Allan deviation uses walk / (60 √τ). The published reference assumes white noise.'+
   (rows[0].curves?' Stationary simulation, overlapping clusters. Short records cannot establish long-term stability.':' Analytical preview.')));
}
