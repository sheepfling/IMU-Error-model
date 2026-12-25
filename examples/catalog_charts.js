// Scope these controls to the embedded catalog. All rates in the payload are SI.
const channels=['Gyro X','Gyro Y','Gyro Z','Accel X','Accel Y','Accel Z'];
const colors=['#006958','#974819'];
let channel=0,chart='Allan deviation';
const spectral=()=>chart==='Amplitude spectral density'||chart==='Power spectral density';
const squared=()=>chart==='Power spectral density'||chart==='Allan variance';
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
 const sheet=spec.source||direct(r).find(c=>c.source.role==='datasheet')?.source;
 if(sheet)link(parent,sheet.url,(sheet.revision||'Datasheet')+' ↗');
 const note=[original?.condition||r.offering.condition,original?.temperature_bounds_c&&original.temperature_bounds_c.join(' to ')+' °C',
  original?.walk_statistic,spec.source?.preliminary?'preliminary':''].filter(Boolean);
 if(note.length)node(parent,'small',' · '+note.join(' · ').replaceAll('_',' '));
}
function series(r){
 const gyro=channel<3,axis=channel%3,k=gyro?axis+3:axis;
 const cfg=gyro?r.document.gyroscope:r.document.accelerometer;
 const c=r.curves,w=walk(r,channel),factor=gyro?180/Math.PI:1;
 const unit=gyro?'°/s':'m/s²',dt=r.document.sample_period_s;
 const lines=[];
 const ideal=r.offering.device==='ideal';
 function add(name,x,y,dash=''){
  lines.push({name,x,y:squared()?y.map(v=>v*v):y,dash});
 }
 if(chart==='Full-scale residual'){
  if(cfg.measurement_range!=null){
   const x=Array.from({length:81},(_,j)=>(j-40)*2.5);
   add('Model',x,x.map(v=>cfg.nonlinear_factor*v*(v/100)**2));
  }
  return {lines,xlabel:'Input (% FS)',ylabel:'Nonlinearity (% FS)',log:false};
 }
 if(spectral()){
  if(c){
   if(!ideal)add('Simulated',c.frequency,c.asd.map(a=>a[k]*factor));
   add('White model',c.frequency,c.frequency.map(()=>Math.SQRT2*w.configured/60),'6 4');
  }
  return {lines,xlabel:'Frequency (Hz)',ylabel:squared()?'('+unit+')²/Hz':unit+'/√Hz',log:true};
 }
 const tau=c?.tau||Array.from({length:22},(_,i)=>dt*2**(i/3));
 if(c&&!ideal)add('Simulated',tau,c.deviation.map(a=>a[k]*factor));
 add('White model',tau,tau.map(t=>w.configured/(60*Math.sqrt(t))),'6 4');
 if(w.published!=null)add('From published walk',tau,tau.map(t=>w.published/(60*Math.sqrt(t))),'1 5');
 return {lines,xlabel:'Averaging time (s)',ylabel:squared()?'('+unit+')²':unit,log:true};
}
function drawPlot(box,rows){
 const sets=rows.map(series),{log,xlabel,ylabel}=sets[0];
 const lines=sets.flatMap((s,i)=>s.lines.map(l=>({...l,color:rows.length===1&&l.dash?(l.dash==='1 5'?'#974819':'#476588'):colors[i]})));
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
 svg.setAttribute('aria-label',chart+' · '+channels[channel]+' · '+ylabel);
 box.append(svg);
 function shape(tag,attrs,text){
  const n=document.createElementNS(svg.namespaceURI,tag);
  for(const [a,v] of Object.entries(attrs))n.setAttribute(a,v);
  if(text!=null)n.textContent=text;
  svg.append(n);return n;
 }
 function label(x,y,text,anchor='middle'){
  shape('text',{x,y,'text-anchor':anchor,fill:'#304e61','font-size':14},text);
 }
 label(82,17,ylabel,'start');label(275,253,xlabel);
 const tick=v=>Number(v.toPrecision(2)).toString();
 for(let i=0;i<=4;i++){
  const a=X.tick(i),b=Y.tick(i);
  shape('path',{d:'M'+X.at(a)+' 28V207M82 '+Y.at(b)+'H468',stroke:'#d2e1e7',fill:'none'});
  label(X.at(a),228,tick(a));label(74,Y.at(b)+5,tick(b),'end');
 }
 for(const l of lines){
  let path='',move=true;
  for(let i=0;i<l.x.length;i++){
   if(log&&l.y[i]<=0){move=true;continue}
   path+=(move?'M':'L')+X.at(l.x[i])+' '+Y.at(l.y[i]);move=false;
  }
  const line=shape('path',{d:path,stroke:l.color,'stroke-width':l.dash?2.6:2,'stroke-dasharray':l.dash||'none','stroke-linecap':'round',fill:'none'});
  const title=document.createElementNS(svg.namespaceURI,'title');title.textContent=l.name;line.append(title);
 }
 node(box,'small',[...new Set(lines.map(l=>(l.dash==='1 5'?'··· ':l.dash?'– – ':'━━ ')+l.name))].join('     '),'legend');
}
function plotPanel(parent,rows){
 const box=node(parent,'div','','plot');
 function update(){
  box.replaceChildren();
  const controls=node(box,'div','','controls');
  const choices=['Allan deviation','Allan variance','Full-scale residual'];
  if(rows[0].curves)choices.splice(2,0,'Amplitude spectral density','Power spectral density');
  selectControl(controls,'Plot',choices,chart,v=>{chart=v;update()});
  selectControl(controls,'Channel',channels,channels[channel],v=>{channel=channels.indexOf(v);update()});
  drawPlot(box,rows);
  rows.forEach((r,i)=>{
   const w=walk(r,channel),c=r.curves,info=node(box,'div','','trace');
   info.style.borderColor=colors[i];
   node(info,'b',key(r)).style.color=colors[i];
   if(chart==='Full-scale residual'){
    const cfg=channel<3?r.document.gyroscope:r.document.accelerometer;
    const ppm=channel<3?r.published?.gyro_nonlinearity_ppm_fs:r.published?.accel_nonlinearity_ppm_fs;
    node(info,'div',cfg.measurement_range==null?'No full scale':'Model coefficient '+fmt(cfg.nonlinear_factor*1e6)+' ppm FS · published '+fmt(ppm));
    if(ppm!=null)reference(info,r);
   }else if(spectral()){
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
   else if(c&&chart!=='Full-scale residual')node(info,'small',c.samples+' samples · '+fmt(c.samples*r.document.sample_period_s)+' s · seed '+c.seed+(spectral()?' · Welch '+c.segment:''));
  });
  node(box,'small',chart==='Full-scale residual'?'Single-axis cubic term before clipping. Other distortions excluded.':
   spectral()?'One-sided Welch estimate, selected bins. White PSD is twice the squared configured density.':
   'White Allan deviation uses walk / (60 √τ). The published reference assumes white noise.'+
   (rows[0].curves?' Stationary simulation, overlapping clusters. Short records cannot establish long-term stability.':' Analytical preview.'));
 }
 update();
}

const groupFields={
 Family:r=>[r.identity.family],
 Manufacturer:r=>[maker(r)],
 'Part issuer':r=>r.identity.part_numbers.map(p=>p.issuer),
 Grade:r=>[r.document.metadata.grade],
 Technology:r=>r.identity.technologies,
 'Profile type':r=>[r.offering.profile],
 Tag:r=>r.document.metadata.tags,
 'Noise evidence':r=>[r.offering.noise_evidence]
};
let grouping='Family',group='',groupChannel=0,nominal=true;
function groups(){
 const box=el('groups');box.replaceChildren();
 const controls=node(box,'div','','controls');
 const members=r=>groupFields[grouping](r).filter(Boolean);
 const names=[...new Set(data.flatMap(members))].sort();
 if(!names.includes(group))group=names[0];
 selectControl(controls,'Group by',Object.keys(groupFields),grouping,v=>{grouping=v;group='';groups()});
 selectControl(controls,'Collection',names,group,v=>{group=v;groups()});
 selectControl(controls,'Channel',channels,channels[groupChannel],v=>{groupChannel=channels.indexOf(v);groups()});
 if(grouping!=='Profile type')selectControl(controls,'Estimates',['Nominal','All profiles'],nominal?'Nominal':'All profiles',v=>{nominal=v==='Nominal';groups()});
 const rows=data.filter(r=>members(r).includes(group)&&(!nominal||grouping==='Profile type'||r.offering.profile==='nominal'));
 if(!rows.length){
  node(box,'p','No nominal profile in this group. Choose All profiles to inspect the estimates.');
  return;
 }
 const values=rows.map(r=>walk(r,groupChannel));
 node(box,'h2',group+' · '+new Set(rows.map(r=>r.identity.name)).size+' devices');
 node(box,'p',values[0]?.unit+' · '+channels[groupChannel]+' · '+rows.length+' profiles');
 node(box,'small','Green bars show configured white noise converted to random walk. Orange markers show published figures. Check conditions and limits before comparing. Select a row to inspect it.');
 const max=Math.max(...values.flatMap(v=>[v.configured,v.published||0]))||1;
 for(const [i,r] of rows.entries()){
  const w=values[i],row=node(box,'div','','groupRow');
  const name=node(row,'div','');
  node(name,'button',key(r)).onclick=()=>{
   document.querySelectorAll('#filters select,#filters input').forEach(x=>x.value='');selected=r;el('query').value=r.identity.name;el('profile').value=r.offering.profile;
   channel=groupChannel;render();location.hash='compare';window.scrollTo(0,0);
  };
  node(name,'small',r.offering.noise_evidence+' · '+r.document.metadata.revision);
  const track=node(row,'div','','track');
  node(track,'div','','bar').style.width=100*w.configured/max+'%';
  if(w.published!=null)node(track,'div','','marker').style.left=100*w.published/max+'%';
  const stats=node(row,'div','');
  node(stats,'div','Model '+fmt(w.configured)+' · published '+fmt(w.published));
  reference(stats,r);
 }
}
