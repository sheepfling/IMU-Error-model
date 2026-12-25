const pins=new Set();
const countLabel=(n,label)=>n+' '+label+(n===1?'':'s');
let tab='Hardware',comparison='Hardware',differences=false;
function human(s){
 if(!s)return 'Unknown';
 if(/^(adis|hg|icm)\d/.test(s))return s.replace(/^[a-z]+/,m=>m.toUpperCase());
 if(/^cat_\d{7}$/.test(s))return 'Cat '+s.slice(4,7)+'-'+s.slice(7);
 if(s==='sbg_pulse')return 'SBG Pulse';
 return s.charAt(0).toUpperCase()+s.slice(1).replaceAll('_',' ');
}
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
 const old=[...pins].find(p=>record(p)===record(r));
 if(old)pins.delete(old);else pins.add(r);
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
  historical(item,c);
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
function showRollup(name){
 rollup=name;comparing=false;
 if(location.hash==='#compare')history.replaceState(null,'','#catalog');
 el('catalog').setAttribute('aria-pressed','true');el('compare').setAttribute('aria-pressed','false');
 detail();
 if(innerWidth<=920)el('detail').scrollIntoView();
}
function ranges(parent,groups){
 const all=[...groups.values()].flat();
 if(!all.length)return;
 const gyro=channel<3;
 const stats=rows=>{
  const v=rows.map(r=>walk(r,channel).configured);
  return [Math.min(...v),Math.max(...v)];
 };
 const positive=all.map(r=>walk(r,channel).configured).filter(v=>v>0);
 const min=Math.min(...positive),max=Math.max(...positive);
 const position=v=>v===0?0:min===max?50:5+93*Math.log(v/min)/Math.log(max/min);
 node(parent,'small',' Log scale for positive values. Zero at left.');
 const head=node(parent,'div','','rollup');
 node(head,'strong',countLabel(groups.size,'group'));node(head,'strong',gyro?'ARW · °/√h':'VRW · m/s/√h');node(head,'strong','Min – max');
 for(const [name,rows] of groups){
  const div=node(parent,'div','','rollup'),label=node(div,'div','');
  node(label,'button',human(name)).onclick=()=>showRollup(name);
  node(label,'small',countLabel(rows.length,'device')+' · '+countLabel(rows.reduce((n,r)=>n+record(r).profiles.length,0),'profile'));
  const [low,high]=stats(rows),track=node(div,'div','','track');
  const interval=node(track,'div','','interval');
  interval.style.left=position(low)+'%';
  interval.style.width=(position(high)-position(low))+'%';
  node(div,'div',low===high?fmt(low):fmt(low)+' – '+fmt(high));
 }
}
function rollupBody(body){
 const rows=grouped.get(rollup);
 node(body,'h2',rows?human(rollup):el('groupBy').value+' rollups');
 const controls=node(body,'div','','controls');
 selectControl(controls,'Channel',channels,channels[channel],v=>{channel=channels.indexOf(v);detail()});
 node(body,'small','One nominal configuration per device. Ranges describe the models in the filtered catalog.');
 if(!rows){ranges(body,grouped);return}
 node(controls,'button','All groups').onclick=()=>showRollup('*');
 const max=Math.max(...rows.flatMap(r=>{const w=walk(r,channel);return [w.configured,w.published||0]}))||1;
 node(body,'h3',walk(rows[0],channel).unit);
 node(body,'small','Green · configured     Orange · published');
 for(const r of rows){
  const w=walk(r,channel),row=node(body,'div','','groupRow');
  node(row,'button',displayName(r)).onclick=()=>choose(r);
  const track=node(row,'div','','track');
  node(track,'div','','bar').style.width=100*w.configured/max+'%';
  if(w.published!=null)node(track,'div','','marker').style.left=100*w.published/max+'%';
  const info=node(row,'div',fmt(w.configured)+' / '+fmt(w.published));
  reference(info,r);
 }
}
function comparisonPanel(parent,r){
 const controls=node(parent,'div','','controls');
 selectControl(controls,'Comparison',['Hardware','Device profiles','Pinned profiles'],comparison,v=>{comparison=v;detail()});
 const toggle=node(node(controls,'label','Differences only','inline'),'input','');
 toggle.type='checkbox';toggle.checked=differences;toggle.onchange=()=>{differences=toggle.checked;detail()};
 const rows=[r];
 if(comparison==='Device profiles')rows.push(...record(r).profiles.filter(s=>s!==r));
 else for(const item of pins){
  if(record(item)===record(r)&&comparison==='Hardware')continue;
  const match=comparison==='Hardware'?record(item).profiles.find(s=>s.offering.profile===r.offering.profile):item;
  if(!match)node(parent,'p',displayName(item)+' has no '+r.offering.profile+' profile.');
  else if(!rows.includes(match))rows.push(match);
 }
 if(rows.length===1){
  node(parent,'p',comparison==='Device profiles'?'Only one profile is available.':'Check another device in the list, or choose Device profiles.');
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
 node(body,'small','Baseline configuration · '+countLabel(record(r).profiles.length,'profile')+' · '+r.document.metadata.revision);
 rangeVariants(body,r);
 const info=node(body,'div','','links');sourceLinks(info,r);
 node(info,'button','Sources · '+r.citations.length).onclick=()=>openTab('Sources');
 if(r.citations.length)node(body,'small','Dated captures · '+r.citations.filter(c=>c.capture).length+' / '+r.citations.length+' references');
 const ids=r.identity.part_numbers;
 if(ids.length)node(body,'p',ids.map(p=>p.issuer+' '+p.number).join(' · '),'tag');
 assemblyFacts(body,r);
 const familyBox=node(body,'div','');
 node(body,'h3','Communication');
 matrix(body,[r],['voltage','interface','connector','protocol','latency']);
 node(body,'small','No verified device-specific pinout, PGNs, SPNs or payload scaling recorded.');
 const family=visible.filter(item=>item.identity.family===r.identity.family);
 if(family.length){
  node(familyBox,'h3',human(r.identity.family)+' · '+countLabel(family.length,'device'));
  const links=node(familyBox,'div','','links');
  const v=family.map(s=>walk(s,channel).configured);
  node(links,'small','Nominal '+channels[channel]+' · '+walk(r,channel).unit+' · '+fmt(Math.min(...v))+' – '+fmt(Math.max(...v)));
  node(links,'button','View family').onclick=()=>{el('groupBy').value='Family';render();showRollup(r.identity.family)};
  node(links,'button','All family rollups').onclick=()=>{el('groupBy').value='Family';render();showRollup('*')};
 }
}
function pythonUsage(body,r){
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
function profileLabel(p){
 const {condition,profile}=p.offering;
 return condition?human(condition):profile==='nominal'?'Baseline':human(profile);
}
function rangeVariants(body,r){
 // Group ordering suffixes only when the catalog also records the base model alias.
 const root=r.identity.name.replace(/-\d+$/,'');
 const siblings=devices.filter(d=>d.identity.aliases.includes(root)&&d.identity.name.startsWith(root+'-')).map(baseline);
 if(siblings.length<2)return;
 const ranges=siblings.map(p=>p.identity.name.slice(root.length)+' → ±'+valueText(p.parameters.gyro_range));
 node(body,'small',root+' gyro ranges by hardware suffix · '+ranges.join('   ·   ')+'. Changing the noise model keeps the selected range.');
}
function methodGuide(body,r){
 const d=record(r),base=baseline(d);
 if(d.profiles.length<2)return;
 const guide=node(body,'div','','methodGuide');
 if(d.seeds_si.length){
  node(guide,'div','One device estimate. Optimistic and pessimistic use the low and high assumptions. A draw samples parameters once per device. These bounds are engineering choices, not measured percentiles.');
 }else if(r.offering.condition){
  node(guide,'div','The baseline uses the '+human(base.offering.condition).toLowerCase()+' table. Switching tables changes the white noise inputs. The simulator does not reproduce the temperature or aging history.');
 }else{
  const white=base.offering.white_noise_only;
  const effects=[['turn_on_bias_std','startup bias'],['bias_std','correlated bias'],['flicker_bias_std','flicker'],['scale_factor','scale error'],['nonlinear_factor','nonlinearity'],['misalignment_std','misalignment']]
   .filter(([field])=>[base.document.gyroscope,base.document.accelerometer].some(axis=>axis[field])).map(([,label])=>label);
  for(const p of d.profiles){
   const line=node(guide,'div','');
   node(line,'strong',profileLabel(p)+(p===base?' (nominal)':'')+' · ');
   let purpose=p.offering.description;
   if(p===base&&white)purpose='Use published random walks to set white noise only.';
   if(p===base&&!white&&effects.length)purpose='Start with white noise plus '+effects.join(', ')+'.';
   if(p.offering.profile==='band_density')purpose='Test the published noise densities directly. '+(p.offering.white_noise_only?
     (white?'Both choices omit bias and calibration errors.':'This also removes baseline bias and calibration errors.'):'All other baseline settings stay fixed.');
   if(p.offering.profile==='random_walk')purpose='Isolate white noise from the published random walks. Bias and calibration errors are off.';
   node(line,'span',purpose);
  }
 }
 const details=node(guide,'details','');
 node(details,'summary','How the noise inputs compare');
 const table=node(details,'table','');
 const head=node(table,'tr','');
 for(const label of ['Profile','Gyro (°/s/√Hz)','Accel (µg/√Hz)'])node(head,'th',label);
 for(const p of d.profiles){
  const row=node(table,'tr','');
  const title=d.seeds_si.length?human(p.offering.profile):profileLabel(p);
  node(row,'td',title+(p.seed!=null?' · seed '+p.seed:''));
  for(const start of [0,3]){
   const values=[0,1,2].map(i=>fmt(walk(p,start+i).configured/60*(start?1e6/9.80665:1)));
   node(row,'td',new Set(values).size===1?values[0]:values.join(' / '));
  }
 }
 node(details,'small','Configured white noise, shown as X / Y / Z or one shared value. The per-sample standard deviation is density × √(sample rate in Hz).');
 if(d.profiles.some(p=>p.offering.white_noise_only&&p.offering.profile!=='band_density'))
  node(details,'p','Divide angle and velocity random walks per √hour by 60 to obtain densities in degrees and m/s units. Divide the acceleration result by 9.80665 × 10⁻⁶ to display µg/√Hz.');
 if(d.profiles.some(p=>p.offering.profile==='band_density'))
  node(details,'p','Band density replaces the noise input. It does not add noise or simulate a band-pass filter. Measurement bandwidth and one-sided versus two-sided spectral conventions can change the result. Use this as a sensitivity test.');
 if(d.seeds_si.length)
  node(details,'p','Each adjustable parameter uses a triangular distribution with the nominal value as its mode. The device seed fixes that draw. The plot seed separately controls measurement noise.');
}
function profileChoice(body,r){
 const device=record(r),profiles=device.profiles;
 const methods=profiles.filter(p=>!p.offering.requires_seed&&!['optimistic','pessimistic'].includes(p.offering.profile));
 const options=node(body,'div','','controls');
 const labels=methods.map(profileLabel);
 if(methods.length>1){
  selectControl(options,methods.some(p=>p.offering.condition)?'Measurement condition':'Parameterization',labels,
   labels[methods.indexOf(r)],v=>choose(methods[labels.indexOf(v)]));
 }else node(options,'small','Parameterization · '+labels[0]);
 methodGuide(body,r);
 if(!device.seeds_si.length)return;
 const scenarios=node(body,'div','','links');
 node(scenarios,'strong','Scenario');
 for(const item of profiles.filter(p=>!p.offering.requires_seed)){
  const btn=node(scenarios,'button',human(item.offering.profile));
  btn.disabled=r===item;btn.onclick=()=>choose(item);
 }
 const sample=profiles.find(p=>p.offering.requires_seed);
 const draw=node(scenarios,'button',r===sample?'Selected · seed '+r.seed:'Use draw · seed '+sample.seed);
 draw.disabled=r===sample;draw.onclick=()=>choose(sample);
 const custom=node(body,'details','');node(custom,'summary','Adjust parameters or draw a device');
 controlsPanel(custom,device);
}
function controlsPanel(parent,d){
 const base=baseline(d),controls=Object.entries(d.controls);
 const tools=node(parent,'div','','links'),box=node(parent,'div','','sliders');
 const sliders=[],outputs=[];
 let seed=-1,doc;
 const status=node(parent,'p','');
 function preview(){
  doc=structuredClone(base.document);
  doc.metadata.revision+='-scenario-'+(seed<0?'custom':'sample-'+seed);
  controls.forEach(([id,s],i)=>{
   const value=seed<0?Number(sliders[i].value):d.seeds_si[seed][i]/s.si_factor;
   outputs[i].textContent=fmt(value)+' '+s.unit;
   const [sensor,k]=s.field.split('.');
   for(const name of sensor==='both'?['accelerometer','gyroscope']:[sensor])doc[name][k]=seed<0?value*s.si_factor:d.seeds_si[seed][i];
  });
  const a=doc.accelerometer.white_noise_density,g=doc.gyroscope.white_noise_density*180/Math.PI;
  status.textContent=(seed<0?'Custom':'Draw '+seed)+' · ARW '+fmt(60*g)+' °/√h · VRW '+fmt(60*a)+' m/s/√h';
 }
 for(const [,s] of controls){
  const label=node(box,'label',s.description+' · ');
  outputs.push(node(label,'output',''));
  const input=node(label,'input','');input.type='range';input.min=s.anchors[0];input.max=s.anchors[2];input.step='any';input.value=s.anchors[1];
  input.oninput=()=>{seed=-1;preview()};sliders.push(input);
 }
 node(tools,'button','Draw device').onclick=()=>{
  seed=(seed+1)%d.seeds_si.length;sliders.forEach((s,i)=>s.value=d.seeds_si[seed][i]/controls[i][1].si_factor);preview();
 };
 node(tools,'button','Download adjusted JSON').onclick=()=>download(doc,d.identity.name+'-'+doc.metadata.revision+'.json');
 node(parent,'small','This adjustment previews white noise and exports a separate configuration. The plots below use the selected saved scenario.');
 preview();
}
function detail(){
 const box=el('detail'),r=selected;
 box.replaceChildren();box.scrollTop=0;
 el('pinInfo').textContent=pins.size?'Compare · '+pins.size:'';
 el('pinInfo').hidden=!pins.size;el('pinInfo').onclick=()=>{location.hash='compare';navigate()};
 if(!r){node(box,'p','No matches. Clear a filter or reset the catalog.','content');return}
 if(rollup&&!comparing){rollupBody(node(box,'div','','content'));return}
 const title=node(box,'div','','identity'),d=record(r);
 node(title,'small',[maker(r),human(r.identity.family)].join(' / '));
 const row=node(title,'div','','row'),name=node(row,'div','');
 node(name,'h2',displayName(r));
 const copy=node(name,'button',r.identity.name+' ⧉','textBtn');copy.title='Copy device ID';
 copy.onclick=async()=>{try{await navigator.clipboard.writeText(r.identity.name);copy.textContent='Copied'}catch{window.prompt('Copy device ID',r.identity.name)}};
 const actions=node(row,'div','','actions');
 node(actions,'button',[...pins].some(p=>record(p)===d)?'Unpin':'Pin').onclick=()=>togglePin(r);
 if(tab==='Error model'||comparing){
  const save=node(actions,'button','Export '+human(r.offering.profile)+' JSON');save.id='save';
  save.onclick=()=>download(r.document,r.identity.name+'-'+r.offering.profile+'.json');
 }
 if(!comparing){
  const tabs=node(title,'div','','tabs');
  for(const t of ['Hardware','Error model','Sources']){
   const b=node(tabs,'button',t);b.setAttribute('aria-pressed',String(t===tab));b.onclick=()=>openTab(t);
  }
 }
 const body=node(box,'div','','content');
 if(comparing){profileChoice(body,r);comparisonPanel(body,r);return}
 if(tab==='Hardware'){overview(body,baseline(d));return}
 const warnings=[...new Set([...r.offering.caveats,...r.citations.map(c=>c.inspection?.warning).filter(Boolean)])];
 if(warnings.length){
  const note=node(body,'details','','warn');
  node(note,'summary',warnings.length===1?'Model note':'Review '+warnings.length+' source and model notes');
  warnings.forEach(w=>node(note,'p',w));
  note.open=tab==='Sources';
 }
 if(tab==='Sources'){
  if(d.profiles.length>1){
   const choices=node(body,'div','','controls');
   selectControl(choices,'Sources for',d.profiles.map(p=>p.offering.profile),r.offering.profile,v=>choose(d.profiles.find(p=>p.offering.profile===v)));
  }
  evidence(body,r);return;
 }
 rangeVariants(body,r);
 profileChoice(body,r);
 node(body,'p',r.offering.description);
 const cfg=r.document,info=node(body,'div','','links');
 badge(info,r.offering.noise_evidence);node(info,'small','Noise · '+rate(r)+' · clipping A/G '+[cfg.accelerometer,cfg.gyroscope].map(a=>a.apply_clipping?'on':'off').join('/')+(r.curves?' · '+r.curves.samples+' samples · '+fmt(r.curves.samples*cfg.sample_period_s)+' s · seed '+r.curves.seed:''));
 plotPanel(body,[r]);
 for(const label of ['Parameters and provenance','Distributions and covariance','Simulation settings · SI']){
  const panel=node(body,'details','');node(panel,'summary',label);
  if(label.startsWith('Parameters'))matrix(panel,[r]);
  else if(label.startsWith('Distributions'))stochastic(panel,r);
  else node(panel,'pre',JSON.stringify({accelerometer:cfg.accelerometer,gyroscope:cfg.gyroscope},null,2));
 }
 pythonUsage(body,r);
}
