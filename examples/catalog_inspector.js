const pins=new Set();
let tab='Overview',comparison='Hardware',differences=false;
const human=s=>s? s.charAt(0).toUpperCase()+s.slice(1).replaceAll('_',' '):'Unknown';
const assembly=r=>assemblies.find(a=>r.identity.part_numbers.some(p=>p.issuer==='Caterpillar'&&p.number===a.part));
const displayName=r=>r.identity.name.startsWith('cat_')?'Cat '+assembly(r)?.part:
 r.identity.model_name.startsWith('SBG_')?r.identity.aliases[0]:r.identity.model_name.replaceAll('_',' ');
const rate=r=>r.offering.output_hz>=1000?fmt(r.offering.output_hz/1000)+' kHz':fmt(r.offering.output_hz)+' Hz';
const badge=(box,kind)=>node(box,'span',human(kind),'badge '+kind);
function resize(percent){
 const width=Math.max(25,Math.min(55,percent));
 el('layout').style.setProperty('--left',width+'%');
 el('divider').setAttribute('aria-valuenow',String(Math.round(width)));
}
const divider=el('divider');
divider.onpointerdown=e=>{divider.setPointerCapture(e.pointerId);e.preventDefault()};
divider.onpointermove=e=>{
 if(!divider.hasPointerCapture(e.pointerId))return;
 const rect=el('layout').getBoundingClientRect();
 resize(100*(e.clientX-rect.left)/rect.width);
};
divider.ondblclick=()=>resize(35);
divider.onkeydown=e=>{
 if(['ArrowLeft','ArrowRight'].includes(e.key)){
  e.preventDefault();resize(Number(divider.getAttribute('aria-valuenow'))+(e.key==='ArrowLeft'?-2:2));
 }
};
function openTab(name){
 tab=name;detail();
 if(innerWidth<=920)el('detail').scrollIntoView();
}
function togglePin(r){
 if(pins.has(r))pins.delete(r);else pins.add(r);
 const top=el('results').scrollTop;render();el('results').scrollTop=top;
}
function fields(r){
 const result={...r.parameters};
 function add(id,description,value,unit='',url=null,kind='published'){
  result[id]={description,unit,default:value,evidence:value==null?'unknown':kind,sources:url?[{url}]:[]};
 }
 const a=assembly(r),spec=r.published,url=spec?.source?.url||direct(r).find(c=>c.source.role==='datasheet')?.source.url;
 add('voltage','Supply voltage',a?.voltage_v?.join('–'),'V',a?.source);
 add('interface','Interface',a?.interface,'',a?.source);
 add('connector','Connector',a?.connector,'',a?.source);
 add('latency','Latency',null,'ms');
 add('gyro_stability','Gyro bias stability',spec?.gyro_stability_deg_h,'°/h',url);
 add('accel_stability','Accel bias stability',spec?.accel_stability_ug,'µg',url);
 add('gyro_band','Gyro bandwidth',spec?.gyro_bandwidth_hz,'Hz',url);
 add('accel_band','Accel bandwidth',spec?.accel_bandwidth_hz,'Hz',url);
 add('gyro_temperature','Gyro temperature error',spec?.gyro_temp_error_deg_s,'°/s',url);
 add('accel_temperature','Accel temperature error',spec?.accel_temp_error_mg,'mg',url);
 add('protocol','Protocol',a?.part==='470-4959'?'SAE J1939':null,'',gs520.sheet);
 if(a)result.output_rate={...result.output_rate,sources:[{url:gs520.rate_source}]};
 return result;
}
function valueText(p){
 const v=p?.default;
 if(v==null)return '—';
 const value=Array.isArray(v)?[...new Set(v)].length===1?fmt(v[0]):v.map(fmt).join(' / '):typeof v==='number'?fmt(v):v;
 return value+' '+p.unit;
}
function proof(box,r,k,p){
 const d=node(box,'details',''),summary=node(d,'summary','');
 badge(summary,p.default==null?'unknown':p.evidence);
 const deps=p.dependencies||[];
 if(deps.length)node(d,'small','Depends on '+deps.join(', '));
 if(/^arw|^vrw/.test(k))node(d,'p','White noise density × 60 in matching rate units.');
 if(p.evidence==='proxy')node(d,'p','Borrowed GS520 setting. Device performance unverified.');
 if(p.distribution)node(d,'div',human(p.distribution)+(p.minimum!=null?' · '+fmt(p.minimum)+'–'+fmt(p.maximum)+' '+p.unit:''));
 if(p.evidence==='assumed'||p.evidence==='estimate')node(d,'small','Engineering estimate. References provide context only.');
 const original=r.published?.original;
 if(original&&['arw','vrw','accel_noise','gyro_noise'].includes(k)){
  node(d,'p','Published walk · '+(k==='arw'||k==='gyro_noise'?original.arw_deg_sqrt_h+' °/√h':original.vrw+' '+original.vrw_unit)+' · '+original.walk_statistic);
 }
 const sources=p.sources?.length?p.sources:deps.flatMap(name=>r.parameters[name]?.sources||[]);
 const urls=new Set(sources.map(s=>s.url).filter(url=>!url.includes('github.com/sheepfling/')));
 if(p.evidence==='proxy')urls.delete(assembly(r)?.source);
 if(p.default==null)urls.clear();
 if(!urls.size)node(d,'small',p.default==null?'No value established.':'No parameter-specific citation recorded.');
 for(const url of urls){
  const c=r.citations.find(c=>c.source.url===url);
  const item=node(d,'div','','links');
  const page=new URL(url).hash.replace('#page=','p. ');
  link(item,url,new URL(url).hostname+' '+page+' ↗');
  if(c?.capture)link(item,c.capture,c.timestamp.slice(0,10)+' ↗');
  if(c?.inspection?.warning)node(d,'small',c.inspection.warning);
  if(url===r.published?.source?.url)node(d,'small',r.published.source.revision);
 }
 if(urls.size)node(d,'small','Profile '+r.document.metadata.revision+' · '+r.offering.description);
}
function matrix(parent,rows,only){
 const maps=rows.map(fields),table=node(node(parent,'div','','scroll'),'table','');
 const head=node(table,'tr','');node(head,'th','Parameter');
 rows.forEach(r=>node(head,'th',rows.length===1?'Value and evidence':displayName(r)+' · '+human(r.offering.profile)));
 let count=0;
 for(const k of new Set(maps.flatMap(m=>Object.keys(m)))){
  if(only&&!only.includes(k))continue;
  const params=maps.map(m=>m[k]),changed=new Set(params.map(valueText)).size>1;
  if(rows.length>1&&differences&&!changed)continue;
  const tr=node(table,'tr','',changed?'changed':'');
  node(tr,'td',params.find(Boolean).description);
  params.forEach((p,j)=>{
   const td=node(tr,'td',valueText(p));
   if(p)proof(td,rows[j],k,p);
  });count++;
 }
 if(!count)node(parent,'p','No differences in the displayed parameters.');
}
function comparisonPanel(parent,r){
 const controls=node(parent,'div','','controls');
 selectControl(controls,'Comparison',['Hardware','Scenarios','Pinned profiles'],comparison,v=>{comparison=v;detail()});
 const toggle=node(node(controls,'label','Differences only','inline'),'input','');
 toggle.type='checkbox';toggle.checked=differences;toggle.onchange=()=>{differences=toggle.checked;detail()};
 const rows=[r];
 if(comparison==='Scenarios')rows.push(...data.filter(s=>s.identity.name===r.identity.name&&s!==r));
 else for(const item of pins){
  const match=comparison==='Hardware'?data.find(s=>s.identity.name===item.identity.name&&s.offering.profile===r.offering.profile):item;
  if(!match)node(parent,'small',displayName(item)+' has no '+r.offering.profile+' profile. ');
  else if(!rows.includes(match))rows.push(match);
 }
 if(rows.length===1){
  node(parent,'p',comparison==='Scenarios'?'Only one scenario is available.':'Pin another device in the list. Hardware comparison uses the selected scenario.');
  return;
 }
 plotPanel(parent,rows);matrix(parent,rows);
}
function overview(body,r){
 const tiles=node(body,'div','','tiles');
 for(const [label,value,kind] of [['Output rate',rate(r),r.parameters.output_rate.evidence],
  ['Accelerometer',valueText(r.parameters.accel_range),r.parameters.accel_range.evidence],
  ['Gyroscope',valueText(r.parameters.gyro_range),r.parameters.gyro_range.evidence]]){
  const tile=node(tiles,'div','','tile');node(tile,'small',label);node(tile,'b',value);badge(tile,kind);
 }
 node(body,'p',r.offering.description);
 const info=node(body,'div','','links');sourceLinks(info,r);
 node(info,'button','Evidence · '+r.citations.length).onclick=()=>openTab('Evidence');
 if(r.citations.length)node(body,'small','Dated captures · '+r.citations.filter(c=>c.capture).length+' / '+r.citations.length+' references');
 const ids=r.identity.part_numbers;
 if(ids.length)node(body,'p',ids.map(p=>p.issuer+' '+p.number).join(' · '),'tag');
 assemblyFacts(body,r);
 node(body,'h3','Simulation profile');
 const options=node(body,'div','','links');
 for(const item of data.filter(x=>x.identity.name===r.identity.name)){
  const b=node(options,'button',human(item.offering.profile));
  b.disabled=item===r;
  b.onclick=()=>{selected=item;el('profile').value='';el('mode').value='';render();document.querySelector('#list .selected')?.scrollIntoView({block:'nearest'})};
 }
 node(body,'small','Revision '+r.document.metadata.revision+' · '+(r.offering.active?'Active':'Inactive')+' · '+(r.offering.condition||'Conditions unspecified'));
 const code=node(body,'details','');node(code,'summary','Use in Python');
 node(code,'pre','from imu_error_model import catalog\nfrom numpy.random import default_rng\n\nmodel = catalog['+JSON.stringify(r.offering.device)+'].create(\n    '+JSON.stringify(r.offering.profile)+(r.offering.requires_seed?', seed='+r.seed:'')+', rng=default_rng(42)\n)');
}
function stochastic(parent,r){
 node(parent,'p',r.seed==null?'Profile parameters are fixed for this selection.':'Device draw · seed '+r.seed+'. The displayed values match the exported JSON.');
 const controls=Object.entries(r.parameters).filter(([,p])=>p.minimum!=null);
 if(controls.length){
  const table=node(node(parent,'div','','scroll'),'table',''),head=node(table,'tr','');
  for(const label of ['Parameter','Distribution','Lower','Selected','Upper'])node(head,'th',label);
  for(const [,p] of controls){
   const row=node(table,'tr','');
   for(const v of [p.description,p.distribution,fmt(p.minimum),valueText(p),fmt(p.maximum)])node(row,'td',v);
  }
  const sample=data.find(x=>x.identity.name===r.identity.name&&x.seed!=null);
  if(sample&&Object.keys(sample.draws).length){
   const summary=node(parent,'details','');
   node(summary,'summary','Monte Carlo · approximate 95% intervals for the simulated mean');
   node(summary,'p','256 independent device draws, seeds 0–255. Mean ± 1.96 standard errors describes sampling uncertainty under the assumed distribution only.');
   for(const [id,draw] of Object.entries(sample.draws)){
    const p=sample.parameters[id];
    node(summary,'div',p.description+' · '+fmt(draw.mean)+' ± '+fmt(draw.half_width)+' '+p.unit);
   }
  }
  node(parent,'button','Open sensitivity sliders').onclick=()=>{location.hash='study'};
 }
 for(const name of ['accelerometer','gyroscope']){
  const axis=r.document[name];
  node(parent,'h3',human(name)+' noise covariance');
  node(parent,'small','Density covariance · '+(name==='gyroscope'?'(rad/s)²/Hz':'(m/s²)²/Hz'));
  const table=node(parent,'table','');
  for(let i=0;i<3;i++){
   const tr=node(table,'tr','');node(tr,'th','XYZ'[i]);
   for(let j=0;j<3;j++)node(tr,'td',fmt(axis.noise_covariance?.[i][j]??(i===j?axis.white_noise_density**2:0)));
  }
 }
}
function detail(){
 const box=el('detail'),r=selected;
 box.replaceChildren();box.scrollTop=0;box.classList.remove('wide');
 el('pinInfo').textContent=pins.size?'Compare · '+pins.size+' pinned':'';
 el('pinInfo').hidden=!pins.size;el('pinInfo').onclick=()=>openTab('Compare');
 if(!r){node(box,'p','No matches. Clear a filter or reset the catalog.','content');return}
 const title=node(box,'div','','identity');
 node(title,'small',[maker(r),human(r.identity.family),human(r.offering.profile)].join(' / '));
 const row=node(title,'div','','row'),name=node(row,'div','');
 node(name,'h2',displayName(r));node(name,'code',r.identity.name+' · '+r.offering.profile);
 const actions=node(row,'div','','actions');
 badge(actions,r.offering.noise_evidence).title='Noise evidence';
 node(actions,'button',pins.has(r)?'Unpin':'Pin').onclick=()=>togglePin(r);
 const copy=node(actions,'button','Copy ID');
 copy.onclick=async()=>{try{await navigator.clipboard.writeText(r.identity.name);copy.textContent='Copied'}catch{window.prompt('Copy device ID',r.identity.name)}};
 const save=node(actions,'button','JSON');save.id='save';save.title='Download profile JSON';
 save.onclick=()=>download(r.document,r.identity.name+'-'+r.offering.profile+'.json');
 const tabs=node(title,'div','','tabs');
 for(const t of ['Overview','Parameters','Plots','Stochastic','Communication','Evidence','Compare']){
  const b=node(tabs,'button',t);b.setAttribute('aria-pressed',String(t===tab));b.onclick=()=>openTab(t);
 }
 const body=node(box,'div','','content');
 const warnings=[...new Set([...r.offering.caveats,...r.citations.map(c=>c.inspection?.warning).filter(Boolean)])];
 if(warnings.length){
  const d=node(body,'details','','warn');
  const summary=node(d,'summary',warnings.length+' source or model notes · '+warnings[0].split('.')[0]+' ');
  if(r.citations.some(c=>c.inspection?.warning))badge(summary,'edition warning');
  warnings.forEach(w=>node(d,'p',w));
 }
 if(tab==='Overview')overview(body,r);
 if(tab==='Parameters'){
  node(body,'small','Expand a badge for the supporting references. Dashes indicate missing data.');
  matrix(body,[r]);
  const raw=node(body,'details','');node(raw,'summary','Complete simulation settings · SI');
  node(raw,'pre',JSON.stringify({accelerometer:r.document.accelerometer,gyroscope:r.document.gyroscope},null,2));
 }
 if(tab==='Plots')plotPanel(body,[r,...[...pins].filter(x=>x!==r)]);
 if(tab==='Stochastic')stochastic(body,r);
 if(tab==='Communication'){
  matrix(body,[r],['voltage','interface','connector','protocol','latency']);
  node(body,'p','No verified device-specific pinout, PGNs, SPNs or payload scaling in this catalog.');
 }
 if(tab==='Evidence')evidence(body,r);
 if(tab==='Compare')comparisonPanel(body,r);
}
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&el('detail').classList.contains('wide'))detail();
});
