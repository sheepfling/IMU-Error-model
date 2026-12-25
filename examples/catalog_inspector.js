const countLabel=(n,label)=>n+' '+label+(n===1?'':'s');
function human(s){
 if(!s)return 'Unknown';
 if(/^(adis|hg|icm)\d/.test(s))return s.replace(/^[a-z]+/,m=>m.toUpperCase());
 if(/^cat_\d{7}$/.test(s))return 'Cat '+s.slice(4,7)+'-'+s.slice(7);
 if(s==='sbg_pulse')return 'SBG Pulse';
 return s.charAt(0).toUpperCase()+s.slice(1).replaceAll('_',' ');
}
const assembly=r=>assemblies.find(a=>r.identity.part_numbers.some(p=>p.issuer==='Caterpillar'&&p.number===a.part));
const displayName=r=>record(r).external?r.identity.model_name:r.identity.name.startsWith('cat_')?human(r.identity.name):
 r.identity.name==='human'?'Human vestibular model':r.identity.name==='iphone_like'?'iPhone-like model (legacy)':
 r.identity.name.startsWith('trimble_')?r.identity.aliases[0]:
 r.identity.model_name.startsWith('SBG_')?r.identity.aliases[0]:r.identity.model_name.replaceAll('_',' ');
const rate=r=>r.offering.output_hz>=1000?fmt(r.offering.output_hz/1000)+' kHz':fmt(r.offering.output_hz)+' Hz';
const badge=(box,kind)=>node(box,'span',human(kind),'badge '+kind);
function fields(r){
 const result={...r.parameters};
 const honeywellPage=r.identity.name==='hg9900';
 function add(id,description,value,unit='',url=null,kind='published'){
  result[id]={description,unit,default:value,evidence:value==null?'unknown':kind,sources:url?[{url}]:[]};
 }
 // Axis-dependent inputs have no scalar default. Keep the XYZ ordering in summaries.
 for(const k of ['gyro_noise','accel_noise','arw','vrw']){
  const ids=['x','y','z'].map(axis=>k+'_'+axis);
  const items=ids.map(id=>result[id]);
  if(!items.every(p=>p?.default!=null))continue;
  result[k]={...items[0],description:items[0].description.replace(/ [(]x[)]$/i,''),
   default:items.map(p=>p.default),dependencies:items.flatMap(p=>p.dependencies||[]),
   sources:items.flatMap(p=>p.sources||[])};
  for(const id of ids)delete result[id];
 }
 if(r.identity.name==='iphone_xr'||record(r).external){
  for(const [key,sensor,units] of [['gyro','gyroscope','(rad/s)/√s'],['accel','accelerometer','(m/s²)/√s']]){
   const drive=r.document[sensor].bias_random_walk_density;
   if(drive!=null)add(key+'_walk_drive',human(sensor)+' bias walk K',drive,units,r.document.metadata.sources[0].url,record(r).external?'configured':'reported');
  }
 }
 const a=assembly(r),spec=r.published,url=spec?.source?.url||direct(r).find(c=>c.source.role==='datasheet')?.source.url;
 // Retain the source values independently of configured rates, ranges and noise.
 if(spec){
  for(const [id,title,unit] of [
   ['max_output_hz','Maximum output rate','Hz'],['gyro_sampling_hz','Gyro sampling rate','Hz'],
   ['accel_sampling_hz','Accelerometer sampling rate','Hz'],['gyro_scale_error_ppm','Specified gyro scale error','ppm'],
   ['accel_scale_error_ppm','Specified accel scale error','ppm'],['gyro_nonlinearity_ppm_fs','Specified gyro nonlinearity','ppm FS'],
   ['accel_nonlinearity_ppm_fs','Specified accel nonlinearity','ppm FS'],['misalignment_mrad','Misalignment','mrad'],
   ['orthogonality_mrad','Orthogonality','mrad'],['gyro_density_deg_s_sqrt_hz','Specified gyro density','°/s/√Hz'],
   ['accel_density_ug_sqrt_hz','Specified accel density','µg/√Hz'],['arw_deg_sqrt_h','Source angular random walk','°/√h'],
   ['vrw_m_s_sqrt_h','Source velocity random walk','m/s/√h']
  ]){
   if(spec[id]!=null)add(id,title,spec[id],unit,url,id==='vrw_m_s_sqrt_h'&&(honeywellPage||spec.original?.vrw_unit==='ft/s/√h')?'derived':'published');
  }
  if(spec.gyro_ranges_deg_s.length)add('gyro_modes','Documented gyro ranges',spec.gyro_ranges_deg_s.map(v=>'±'+fmt(v)).join(' or '),'°/s',url);
 }
 add('voltage','Supply voltage',a?.voltage_v?.join('–'),'V',a?.source);
 const pkg=spec?.package;
 add('interface','Interface',a?.interface||pkg?.interface,'',a?.interface?a.source:pkg?.source?.url);
 add('temperature','Operating temperature',a?.operating_c?.join(' to '),'°C',a?.source);
 add('dimensions','Dimensions',(a?.dimensions_mm||pkg?.dimensions_mm)?.map(fmt).join(' × '),'mm',a?.source||pkg?.source?.url);
 const mass=a?.mass_kg!=null?a.mass_kg*1000:pkg?.mass_g;
 add('mass','Mass',mass==null?null:(pkg?.mass_upper_bound?'< ':'')+fmt(mass),'g',a?.source||pkg?.source?.url);
 add('power','Power',pkg?.power_w==null?null:(pkg.power_upper_bound?'< ':'')+fmt(pkg.power_w),'W',pkg?.source?.url);
 add('gyro_repeat','Gyro bias repeatability',spec?.gyro_repeatability_deg_s,'°/s',url,spec?.original||honeywellPage?'derived':'published');
 add('accel_repeat','Accel bias repeatability',spec?.accel_repeatability_mg,'mg',url,honeywellPage?'derived':'published');
 add('gyro_quant','Gyro quantization step',r.document.gyroscope.quantization_step,'rad/s',null,'configured');
 add('accel_quant','Accel quantization step',r.document.accelerometer.quantization_step,'m/s²',null,'configured');
 add('connector','Connector',a?.connector,'',a?.source);
 add('latency','Latency',null,'ms');
 add('gyro_stability','Gyro bias stability',spec?.gyro_stability_deg_h,'°/h',url);
 add('accel_stability','Accel bias stability',spec?.accel_stability_ug,'µg',url,spec?.original?'derived':'published');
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
function pythonUsage(body,r){
 const code=node(body,'details','');node(code,'summary','Use in Python');
 if(record(r).external){
  node(code,'p','Save the profile JSON alongside your script.');
  node(code,'pre','from imu_error_model import ImuModel, load_profile_document\nfrom numpy.random import default_rng\n\nprofile = load_profile_document('+JSON.stringify(r.identity.name+'-'+r.offering.profile+'.json')+')\nmodel = ImuModel(profile.config, rng=default_rng(42))');
  return;
 }
 node(code,'pre','from imu_error_model import catalog\nfrom numpy.random import default_rng\n\nmodel = catalog['+JSON.stringify(r.offering.device)+'].create(\n    '+JSON.stringify(r.offering.profile)+(r.offering.requires_seed?', seed='+r.seed:'')+', rng=default_rng(42)\n)');
}
function stochastic(parent,r){
 node(parent,'p',r.seed==null?'Profile parameters are fixed for this selection.':'Device draw · seed '+r.seed+'. The displayed values match the exported JSON.');
 const controls=Object.entries(r.parameters).filter(([,p])=>p.minimum!=null);
 if(controls.length){
  const table=tableHead(parent,['Parameter','Distribution','Lower','Selected','Upper']);
  for(const [,p] of controls){
   const row=node(table,'tr','');
   node(row,'td',p.description);node(row,'td',p.distribution);
   for(const v of [p.minimum,p.default,p.maximum])node(row,'td',valueText({...p,default:v})).sortKey=v;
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
  node(parent,'h3',human(name)+' noise covariance');
  node(parent,'small','Density covariance · '+(name==='gyroscope'?'(rad/s)²/Hz':'(m/s²)²/Hz'));
  const table=tableHead(parent,['Axis','X','Y','Z'],'covariance');
  for(let i=0;i<3;i++){
   const tr=node(table,'tr','');node(tr,'th','XYZ'[i]).scope='row';
   for(const v of r.covariance[name][i])node(tr,'td',fmt(v)).sortKey=v;
  }
 }
}
function profileLabel(p){
 const {condition,profile}=p.offering;
 if(p.identity.name==='iphone_xr')return profile==='nominal'?'White noise (N)':'Experimental bias walk (N + K)';
 if(condition==='full_temperature'&&p.identity.family==='hg1930')return 'Typical';
 return condition?human(condition)+' table':profile==='nominal'?'Baseline':human(profile);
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
 if(d.external||d.profiles.length<2||r.identity.name==='iphone_xr')return;
 const guide=node(body,'div','','methodGuide');
 if(d.seeds_si.length){
  node(guide,'div','One device estimate. Optimistic and pessimistic use the low and high assumptions. A draw samples parameters once per device. These bounds are engineering choices, not measured percentiles.');
 }else if(r.offering.condition){
  node(guide,'div','The baseline uses the '+human(base.offering.condition).toLowerCase()+' table. Switching tables changes the white noise inputs. The simulator does not reproduce the temperature or aging history.');
 }else{
  const white=base.offering.white_noise_only;
  const effects=[['turn_on_bias_std','startup bias'],['bias_std','in-run bias'],['bias_random_walk_density','wandering bias'],['flicker_bias_std','flicker'],['scale_factor','scale error'],['nonlinear_factor','nonlinearity'],['misalignment_std','misalignment']]
   .filter(([field])=>[base.document.gyroscope,base.document.accelerometer].some(axis=>[axis[field]].flat().some(Boolean))).map(([,label])=>label);
  for(const p of d.profiles){
   const line=node(guide,'div','');
   node(line,'strong',profileLabel(p)+' · ');
   let purpose=p.offering.description;
   if(p===base&&white)purpose='Use the published random walks to set the white noise level.';
   if(p===base&&!white&&effects.length)purpose='Start with white noise plus '+effects.join(', ')+'.';
   if(p.offering.profile==='band_density'&&r.identity.name==='ICM-42688-P')purpose='Keep the same XYZ densities and remove bias and calibration errors.';
   else if(p.offering.profile==='band_density')purpose='Test the published noise densities directly. '+(p.offering.white_noise_only?
     (white?'Both choices omit bias and calibration errors.':'This also removes baseline bias and calibration errors.'):'All other baseline settings stay fixed.');
   if(p.offering.profile==='random_walk')purpose='Isolate white noise from the published random walks. Bias and calibration errors are off.';
   node(line,'span',purpose);
  }
 }
 const details=node(guide,'details','');
 node(details,'summary','How the noise inputs compare');
 const table=tableHead(details,['Profile','Gyro (°/s/√Hz)','Accel (µg/√Hz)']);
 for(const p of d.profiles){
  const row=node(table,'tr','');
  const title=d.seeds_si.length?human(p.offering.profile):profileLabel(p);
  node(row,'td',title+(p.seed!=null?' · seed '+p.seed:''));
  for(const start of [0,3]){
   const values=[0,1,2].map(i=>p.channels[channels[start+i]].density);
   node(row,'td',new Set(values).size===1?fmt(values[0]):values.map(fmt).join(' / ')).sortKey=values;
  }
 }
 node(details,'small','Configured white noise, shown as X / Y / Z or one shared value. The per-sample standard deviation is density × √(sample rate in Hz).');
 if(d.profiles.some(p=>p.offering.white_noise_only&&p.offering.profile!=='band_density'))
  node(details,'p','Divide angle and velocity random walks per √hour by 60 to obtain densities in degrees and m/s units. Divide the acceleration result by 9.80665 × 10⁻⁶ to display µg/√Hz.');
 if(r.identity.name!=='ICM-42688-P'&&d.profiles.some(p=>p.offering.profile==='band_density'))
  node(details,'p','Band density replaces the noise input. It does not add noise or simulate a band-pass filter. Measurement bandwidth and one-sided versus two-sided spectral conventions can change the result. Use this as a sensitivity test.');
 if(d.seeds_si.length)
  node(details,'p','Each adjustable parameter uses a triangular distribution with the nominal value as its mode. The device seed fixes that draw. The plot seed separately controls measurement noise.');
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
  status.textContent='Custom configuration · export to evaluate in Python';
  if(seed>=0){
   const m=d.seed_metrics[seed],pair=v=>fmt(v[0])+' m/s² and '+fmt(v[1])+' °/s';
   status.textContent='Draw '+seed+' · ARW '+fmt(m.arw)+' °/√h · VRW '+fmt(m.vrw)+' m/s/√h';
   node(status,'small','White noise σ per sample · '+pair(m.white_sigma)+' · Startup σ · '+pair(m.startup_sigma)+
    ' · 60 s bias change σ · '+pair(m.change_sigma)+' · +1 g gain error · '+fmt(m.gain_error)+' m/s²');
  }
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
 node(parent,'small','Export custom settings for simulation in Python. The charts and numerical estimates describe the selected saved profile.');
 preview();
}

const main=el('main'),enc=encodeURIComponent;
const family=r=>r.identity.family;
const familyName=r=>family(r)==='icm42688p'?'ICM-42688-P':family(r)==='sbg_pulse'?'Pulse series':family(r)==='trimble_earthworks'?'Earthworks':human(family(r));
const byName=(a,b)=>a.localeCompare(b,'en',{numeric:true});
const catalog=devices.map(baseline).sort((a,b)=>byName(maker(a),maker(b))||byName(displayName(a),displayName(b)));
const hardware=catalog.filter(r=>r.identity.kind==='hardware');
const references=catalog.filter(r=>r.identity.kind!=='hardware');
const isProxy=r=>['accel_range','gyro_range','output_rate'].some(k=>r.parameters[k].evidence==='proxy')||r.offering.noise_evidence==='proxy';
const deviceUrl=r=>'#/device/'+enc(r.identity.name)+(r.offering.profile==='nominal'?'':'/'+enc(r.offering.profile));
const makerUrl=r=>hardware.some(p=>maker(p)===maker(r)&&p!==baseline(record(r)))?'#/catalog/'+enc(maker(r)):deviceUrl(r);
const singleton=r=>hardware.filter(p=>maker(p)===maker(r)&&family(p)===family(r)).length===1;
const familyUrl=r=>singleton(r)?deviceUrl(r):makerUrl(r)+'/'+enc(family(r));
const labelFor=r=>r.offering.requires_seed?'Device draw · seed '+r.seed:record(r).seeds_si.length?human(r.offering.profile):profileLabel(r);
const rangeLabel=value=>String(+value.toPrecision(4));
const quantity=(k,p)=>p?.default==null?'—':/^(gyro|accel)_range$/.test(k)?'±'+rangeLabel(p.default)+' '+p.unit:valueText(p);
const groups=(rows,fn)=>[...new Set(rows.map(fn))].map(key=>rows.filter(r=>fn(r)===key));
const countProfiles=rows=>rows.reduce((n,r)=>n+record(r).profiles.length,0);
function anchor(box,text,url,cls=''){
 const a=node(box,'a',text,cls);a.href=url;return a;
}
function section(box,title){
 const s=node(box,'section','');if(title)node(s,'h2',title);return s;
}
function fold(box,title){
 const d=node(box,'details','');node(d,'summary',title);return d;
}
// Use unrounded data for quantities. Vector ties resolve in X, Y, Z order.
function compareKeys(a,b){
 if(Array.isArray(a)||Array.isArray(b)){
  for(let i=0;i<3;i++){
   const diff=compareKeys(Array.isArray(a)?a[i]:a,Array.isArray(b)?b[i]:b);
   if(diff)return diff;
  }
  return 0;
 }
 if(typeof a==='number'&&typeof b==='number')return a-b;
 if(typeof a==='number'||typeof b==='number')return typeof a==='number'?-1:1;
 return byName(String(a),String(b));
}
function tableHead(box,labels,cls='',sort={}){
 const table=node(node(box,'div','','scroll'),'table','',cls);
 const row=node(node(table,'thead',''),'tr','');
 const body=node(table,'tbody','');
 for(const [index,label] of labels.entries()){
  const th=node(row,'th','');th.scope='col';
  if(typeof label==='object'){th.textContent=label.title;continue}
  const button=node(th,'button',label);
  button.type='button';
  button.onclick=()=>apply(index,th.getAttribute('aria-sort')!=='ascending');
 }
 function apply(index,ascending){
   const th=row.cells[index];
   for(const cell of row.cells)cell.removeAttribute('aria-sort');
   th.setAttribute('aria-sort',ascending?'ascending':'descending');
   sort.index=index;sort.ascending=ascending;
   const rows=Array.from(body.rows,tr=>{
    const cell=tr.cells[index];
    return {tr,key:'sortKey' in cell?cell.sortKey:cell.textContent.trim()};
   });
   rows.sort(({key:a},{key:b})=>{
    if(a==null||b==null)return Number(a==null)-Number(b==null);
    return (ascending?1:-1)*compareKeys(a,b);
   });
   for(const {tr} of rows)body.append(tr);
 }
 if(sort.index!=null)queueMicrotask(()=>apply(sort.index,sort.ascending));
 return body;
}
function statistic(box,title,value,kind){
 const item=node(box,'div','');node(item,'small',title);node(item,'b',value);
 if(kind)badge(item,kind);
}
function crumbs(box,items){
 const line=node(box,'div','','crumb');
 anchor(line,'Catalog','#/catalog');
 for(const [name,url] of items){
  line.append('  /  ');if(url)anchor(line,name,url);else line.append(name);
 }
}
function proxyNote(box,rows){
 if(!rows.some(isProxy))return;
 if(rows.some(r=>record(r).external&&isProxy(r))){
  node(box,'p','Proxy values come from other devices. See the profile sources for applicability.','warn');
  return;
 }
 node(box,'p',rows.length===1?
  'GS520 proxy · This device borrows the GS520 ranges and output rate. Its noise and bias values are engineering assumptions. No measurements establish equivalent performance.':
  'GS520 proxy · Devices marked Proxy borrow ranges and timing. Matching noise assumptions do not establish equivalent hardware.','warn');
}
function directory(box,rows,sort={}){
 const list=tableHead(box,['Device','Manufacturer / vendor','Accel range','Gyro range','Configured rate','Profiles','Model basis'],'list',sort);
 for(const r of rows){
  const tr=node(list,'tr',''),name=node(tr,'td','');
  const a=anchor(name,displayName(r),deviceUrl(r));
  tr.onclick=e=>{if(!e.target.closest('a')&&!window.getSelection().toString())a.click()};
  node(tr,'td',maker(r));
  for(const k of ['accel_range','gyro_range','output_rate']){
   const p=r.parameters[k],td=node(tr,'td',k==='output_rate'?rate(r):quantity(k,p));
   td.sortKey=k==='output_rate'?r.offering.output_hz:p.default;

  }
  const count=record(r).profiles.length;
  node(tr,'td',countLabel(count,'profile')).sortKey=count;
  const basis=[...new Set(['accel_range','gyro_range','output_rate'].map(k=>human(r.parameters[k].evidence)))];
  node(tr,'td',basis.join(' / '),isProxy(r)?'proxy':'');

 }
}
function matchesText(r,value){
   const i=r.identity;
   const terms=[displayName(r),i.model_name,i.name,maker(r),i.vendor,i.family,familyName(r),...i.aliases,...i.part_numbers.flatMap(p=>[p.issuer,p.number]),...r.document.metadata.tags];
 return terms.some(t=>normalize(t||'').includes(normalize(value)));
}
const finder=el('finder'),results=el('suggestions');
finder.oninput=()=>{
 results.replaceChildren();
 if(!finder.value.trim())return;
 const matches=catalog.filter(r=>matchesText(r,finder.value));
 for(const r of matches.slice(0,6))anchor(results,displayName(r)+' · '+maker(r),deviceUrl(r));
 if(matches.length>6)anchor(results,'All '+matches.length+' matches →','#/directory?q='+enc(finder.value));
 if(!matches.length)node(results,'small','No matches');
};
finder.onkeydown=e=>{
 if(e.key==='Escape')results.replaceChildren();
 if(e.key==='ArrowDown'){e.preventDefault();results.querySelector('a')?.focus()}
 if(e.key==='Enter'&&finder.value.trim()){
  const found=catalog.filter(r=>matchesText(r,finder.value));
  location.hash=found.length===1?deviceUrl(found[0]):'#/directory?q='+enc(finder.value);
  results.replaceChildren();finder.blur();
 }
};
results.onkeydown=e=>{
 const links=[...results.querySelectorAll('a')],i=links.indexOf(e.target);
 if(e.key==='Escape'){finder.focus();results.replaceChildren()}
 if(e.key==='ArrowDown'||e.key==='ArrowUp'){
  e.preventDefault();(links[i+(e.key==='ArrowDown'?1:-1)]||finder).focus();
 }
};
finder.onfocus=finder.oninput;
results.onclick=()=>{finder.value='';results.replaceChildren()};
finder.parentNode.onfocusout=e=>{if(!finder.parentNode.contains(e.relatedTarget))results.replaceChildren()};
function searchDirectory(box){
 const sort={};
 const form=node(box,'div','','filters');
 const q=node(form,'input','');q.type='search';q.id='query';q.placeholder='Search devices, aliases or part numbers';q.setAttribute('aria-label',q.placeholder);
 function filter(label,values){
  const s=node(form,'select','');s.setAttribute('aria-label',label);s.add(new Option(label,''));
  for(const v of [...new Set(values)].sort(byName))s.add(new Option(v,v));
  return s;
 }
 const vendor=filter('All manufacturers / vendors',hardware.map(maker));
 const group=filter('All families',hardware.map(familyName));
 const grouped=node(form,'button','Group by manufacturer');
 const tools=node(box,'div','','links');
 const choose=node(tools,'button','Select for comparison'),picked=new Set();
 let selecting=false;
 const compare=anchor(tools,'Compare','#/compare');compare.hidden=true;
 choose.onclick=()=>{selecting=!selecting;picked.clear();show()};
 function refresh(){
  choose.textContent=selecting?'Cancel selection':'Select for comparison';
  compare.hidden=picked.size<2;compare.textContent='Compare '+picked.size+' devices →';
  compare.href='#/compare/'+[...picked].join('/');
  for(const input of out.querySelectorAll('input'))input.disabled=!input.checked&&picked.size>=4;
 }
 const out=node(box,'div','');
 const params=new URLSearchParams(location.hash.split('?')[1]);
 q.value=params.get('q')||'';vendor.value=params.get('vendor')||'';group.value=params.get('family')||'';
 let byMaker=params.has('groups');
 grouped.onclick=()=>{byMaker=!byMaker;form.oninput()};
 function show(){
  grouped.textContent=byMaker?'Show one table':'Group by manufacturer';
  out.replaceChildren();
  const matches=catalog.filter(r=>{
   return (!vendor.value||maker(r)===vendor.value)&&(!group.value||familyName(r)===group.value)&&
    matchesText(r,q.value);
  });
  const physical=matches.filter(r=>hardware.includes(r)),other=matches.filter(r=>references.includes(r));
  const status=node(out,'small',countLabel(physical.length,'physical device')+' · '+countLabel(other.length,'reference model'));
  status.setAttribute('aria-live','polite');
  if(byMaker){
   for(const rows of groups(physical,maker)){
    const vendor=fold(out,maker(rows[0])+' · '+rows.length);
    for(const members of groups(rows,family)){
     const body=members.length===1?vendor:fold(vendor,familyName(members[0])+' · '+members.length);
     directory(body,members);
    }
   }
  }else if(physical.length)directory(out,physical,sort);
  if(other.length){
   const line=node(out,'div','','links');node(line,'strong','Reference models');
   other.sort((a,b)=>Number(a.identity.name==='iphone_like')-Number(b.identity.name==='iphone_like')).forEach(r=>anchor(line,displayName(r),deviceUrl(r)));
  }
  if(selecting)for(const a of out.querySelectorAll('td:first-child a')){
   const name=decodeURIComponent(a.hash.split('/')[2]),id=selectionId(baseline(records.get(name)));
   const input=document.createElement('input');
   input.type='checkbox';input.checked=picked.has(id);input.setAttribute('aria-label','Compare '+a.textContent);
   input.onclick=e=>e.stopPropagation();
   input.onchange=()=>{if(input.checked)picked.add(id);else picked.delete(id);refresh()};
   a.before(input);
  }
  refresh();
  if(!matches.length)node(out,'p','No matches. Try removing a filter or using a shorter part number.');
 }
 form.oninput=()=>{
  const query=new URLSearchParams();
  for(const [k,v] of [['q',q.value],['vendor',vendor.value],['family',group.value]])if(v)query.set(k,v);
  if(byMaker)query.set('groups','1');
  history.replaceState(null,'','#/catalog'+(query.size?'?'+query:''));
  show();
 };
 show();
}
function feature(box){
 const fig=node(box,'div','');
 node(fig,'h3','Why averaging stops helping');
 node(fig,'small','Synthetic gyroscope · Allan deviation. White noise falls, flicker levels off and a wandering bias takes over.');
 experiment(fig,'analysis',true);
 anchor(fig,'Explore the model and its assumptions →','#/methodology/allan');
}
function walkRanges(box,rows,individual){
 const grid=node(box,'div','','grid');
 const sets=individual?rows.map(r=>[r]):groups(rows,family).filter(g=>g.length>1);
 for(const axis of [0,3]){
  const figure=node(grid,'figure','');
  node(figure,'h3',axis?'Velocity random walk · m/s/√h':'Angular random walk · °/√h');
  const values=sets.flatMap(g=>g.map(r=>r.channels[channels[axis]].walk)).filter(v=>v>0);
  if(!values.length)continue;
  const lo=Math.floor(Math.log10(Math.min(...values))),hi=Math.max(lo+1,Math.ceil(Math.log10(Math.max(...values))));
  const percent=v=>100*(Math.log10(v)-lo)/(hi-lo);
  const head=node(figure,'div','','rangeRow');
  node(head,'span',individual?'Device':'Family');
  const ticks=node(head,'div','','ticks');
  for(let j=0;j<=4;j++)node(ticks,'span',Number((10**(lo+(hi-lo)*j/4)).toPrecision(2)).toString()).style.left=j*25+'%';
  node(head,'span',individual?'X axis':'Min – max');
  for(const g of sets){
   const r=g[0],row=node(figure,'div','','rangeRow');
   const name=node(row,'div','');
   anchor(name,individual?displayName(r):familyName(r),individual?deviceUrl(r):familyUrl(r));
   const uncertain=g.some(p=>isProxy(p)||['assumed','estimate','proxy'].includes(p.offering.noise_evidence));
   if(uncertain)badge(name,g.every(isProxy)?'proxy':'assumed').textContent=g.every(isProxy)?' · Proxy':' · Includes estimates';
   const track=node(row,'div','','track');
   const point=r.channels[channels[axis]].walk;
   const [a,b]=individual?[point,point]:familyWalk[family(r)][channels[axis]];
   if(a>0){
    const bar=node(track,'i','');bar.style.left=percent(a)+'%';bar.style.width=(percent(b)-percent(a))+'%';
    bar.style.color=uncertain?'var(--amber)':axis?'var(--blue)':'var(--teal)';
   }
   const short=v=>Number(v.toPrecision(3)).toString();
   node(row,'span',a===b?short(a):short(a)+' – '+short(b));
  }
 }
 node(box,'small','Baseline X axis · logarithmic scales. '+(individual?'Each dot represents one configuration.':'Lines span the lowest and highest configured values in each multi-device family. A single dot means the values coincide.')+' Conditions vary by device.');
}
function home(){
 const hero=node(node(main,'div','','hero'),'div','','wrap'),intro=node(hero,'div','');
 node(intro,'h1','Inertial sensor reference');
 node(intro,'p','Explore IMU specifications, trace noise estimates to their sources and compare how sensor errors evolve over time.','lead');
 const stats=node(intro,'div','','stats');
 statistic(stats,'Physical devices',hardware.length);
 statistic(stats,'Family groups',groups(hardware,family).length);
 statistic(stats,'Error profiles',countProfiles(hardware));
 node(intro,'small','Plus '+countLabel(references.length,'reference model')+' · '+data.length+' profiles in total');
 anchor(intro,'Search the device directory ↓','#/directory','jump');
 feature(hero);
 const box=node(main,'div','','wrap');
 const makers=section(box,'Manufacturers and vendors');
 const grid=node(makers,'div','','directory');
 for(const rows of groups(hardware,maker)){
  const r=rows[0],item=node(grid,'article',''),line=node(item,'div','','row');
  anchor(node(line,'h3',''),maker(r)+' →',makerUrl(r));
  node(line,'small',countLabel(rows.length,'device'));
  const links=node(item,'div','','links');
  if(rows.every(p=>!p.identity.manufacturer))node(links,'small','Individual assemblies · OEMs unconfirmed');
  else for(const g of groups(rows,family))anchor(links,familyName(g[0]),familyUrl(g[0]));
 }
 const search=section(box,'Device directory');search.id='directory';
 searchDirectory(search);
 const ranges=section(box,'Noise across families');
 walkRanges(ranges,hardware,false);
 box.insertBefore(ranges,search);
 if(location.hash.startsWith('#/directory')||location.hash.includes('?')){search.scrollIntoView();el('query').focus({preventScroll:true})}
}

const sourceKey=c=>c.inspection?.sha256||c.source.url;
// Preserve document identity across model choices and manufacturer listings.
function bibliography(box,rows,shared=false){
 const pinned=editions;
 const docs=new Map();
 for(const r of rows){
  for(const c of r.citations){
   const url=c.source.url;
   const key=sourceKey(c);
   if(!docs.has(key))docs.set(key,{c,devices:new Set(),claims:new Set(),editions:new Set(),sources:new Map()});
   const entry=docs.get(key);
   entry.sources.set(url,c);
   entry.devices.add(r.identity.name);
   for(const claim of c.supports)entry.claims.add(claim);
   for(const source of [r.published?.source,r.published?.package?.source]){
    if(source?.url===url&&source.revision)entry.editions.add(source.revision);
   }
  }
 }
 const filtered=[...docs.values()].filter(entry=>!shared||entry.devices.size>1);
 if(!filtered.length)return;
 const refs=section(box,shared?'Shared documents':'References');refs.className='refs';
 if(!shared)sourceNotes(refs,rows[0].identity.name);
 filtered.forEach(({c,devices,claims,editions,sources},index)=>{
  const item=node(refs,'article','');item.id='ref-'+(index+1);
  const u=new URL(c.source.url);
  const pdf=pinned[c.source.url.split('#')[0]];
  const name=pdf?.edition||c.inspection?.edition||[...editions][0]||
   (u.pathname.endsWith('/HG1700-SPAN58.pdf')?'NovAtel UIMU-HG1700-AG58 · D10152 v15, May 2023':null)||
   (u.hostname==='parts.cat.com'?'Cat '+u.pathname.split('/').pop():
    u.pathname.includes('hg9900-inertial-measurement-unit')?'Honeywell HG9900 inertial measurement unit':u.hostname);
  node(item,'strong','['+(index+1)+'] '+role(c)+' · '+name);
  editions.delete(name);
  node(item,'small',[u.hostname===name?null:u.hostname,...editions,'Reviewed '+c.source.date,c.timestamp?(pdf?'Earlier capture · '+c.inspection.edition:'Captured '+c.timestamp.slice(0,10)):pdf?.matching_capture?pdf.match:alternatePages[c.source.url]?'Alternate URL':'No dated capture',shared?countLabel(devices.size,'device'):''].filter(Boolean).join(' · '));
  if(c.inspection?.warning&&c.inspection.edition==='ADIS16575/76/77 Rev 0')
   node(item,'small','The archive contains Rev 0. The ordering variants and random walks also agree with Rev A.');
  const bar=node(item,'div','','links');
  editionLinks(bar,c);historical(bar,c);link(bar,c.source.url,'Live source ↗');
  if(c.history)link(bar,c.history,'Archive history ↗');
  const meta=fold(item,'Citation details');
  node(meta,'small',[...claims].join(' · '));
  if(c.inspection?.warning)node(meta,'small',c.inspection.warning);
  if(c.public_check)node(meta,'small',c.public_check.result+' · '+c.public_check.checked_on);
  for(const other of sources.values()){
   if(other.source.url!==c.source.url){
    const links=node(meta,'div','','links');
    editionLinks(links,other);historical(links,other);link(links,other.source.url,'Alternate source ↗');
   }
   node(meta,'code',other.source.url);
  }
  if(pdf)node(meta,'small',pdf.edition+' · Checked '+pdf.checked_on+' · SHA-256 '+pdf.sha256);
  if(c.inspection)node(meta,'small','Inspected '+c.inspection.inspected_on+' · SHA-256 '+c.inspection.sha256);
 });
}
function matchesPublishedWalk(source,p){
 if(source?.evidence!=='published'||source.default==null||p?.default==null||source.unit!==p.unit)return false;
 const axis=(value,i)=>Array.isArray(value)?value[i]:value;
 return [0,1,2].every(i=>{
  const x=axis(p.default,i),y=axis(source.default,i);
  return Number.isFinite(x)&&Number.isFinite(y)&&Math.abs(x-y)<=1e-12*Math.max(Math.abs(x),Math.abs(y));
 });
}
function evidenceCell(td,r,k,p,numbered){
 td.sortKey=p?.default;
 td.append(k==='output_rate'&&p?.default!=null?rate(r):quantity(k,p));
 if(p?.default==null)return;
 const details=node(td,'details','','evidence');
 const summary=node(details,'summary','');
 const assumptions=['arw','vrw'].includes(k)&&['assumed','estimate'].includes(r.offering.noise_evidence);
 badge(summary,p.evidence).textContent=human(p.evidence)+(assumptions?' from estimate':'');
 if(p.evidence==='proxy')node(details,'small',record(r).external?'Borrowed value. Device value unverified.':'GS520 proxy. Device value unverified.');
 if(p.evidence==='estimate'||p.evidence==='assumed')node(details,'small','Engineering assumption. Sources provide context only.');
 if(k==='arw'||k==='vrw'){
  const source=fields(r)[k==='arw'?'arw_deg_sqrt_h':'vrw_m_s_sqrt_h'];
  if(matchesPublishedWalk(source,p)&&!assumptions&&!isProxy(r)){
   summary.replaceChildren();badge(summary,'published').textContent='Matches source';
  }
  node(details,'small','Derived from configured density × 60 in matching rate units.');
  if(source?.default!=null)node(details,'small','Source value · '+valueText(source)+' · '+human(source.evidence));
 }
 if(p.distribution)node(details,'small',human(p.distribution)+(p.minimum!=null?' · '+fmt(p.minimum)+' – '+fmt(p.maximum)+' '+p.unit:''));
 const deps=p.dependencies||[];
 if(deps.length)node(details,'small','Depends on '+deps.join(', '));
 const urls=new Set((p.sources?.length?p.sources:deps.flatMap(id=>r.parameters[id]?.sources||[])).map(s=>s.url));
 if(isProxy(r)&&p.evidence==='proxy')urls.delete(assembly(r)?.source);
 const citations=record(r).profiles.flatMap(v=>v.citations);
 const docs=[...new Set(citations.map(sourceKey))];
 const links=node(details,'div','','links');
 for(const url of urls){
   const c=citations.find(c=>c.source.url===url);
   if(!numbered){
    if(p.evidence==='published'&&!links.childElementCount){
     summary.textContent='[source]';summary.setAttribute('aria-label','Published source · '+p.description);
    }
    link(links,url,'Source ↗');
    if(c?.capture)link(links,c.capture,'Archive ↗');
    continue;
   }
   const n=c?docs.indexOf(sourceKey(c))+1:0;
   if(n&&p.evidence==='published'&&!links.childElementCount){
    summary.textContent='['+n+']';summary.title='Published · reference '+n;
    summary.setAttribute('aria-label',summary.title);
   }
   if(n)node(links,'button','['+n+']').onclick=()=>{const ref=el('ref-'+n);ref.tabIndex=-1;ref.focus();ref.scrollIntoView()};
   else link(links,url,'Source ↗');
 }
 if(!links.childElementCount)node(links,'small','No specific citation attached.');
}
const core=['arw','vrw','gyro_walk_drive','accel_walk_drive','gyro_noise','accel_noise','gyro_stability','accel_stability','gyro_start','accel_start','gyro_bias','accel_bias','gyro_scale','accel_scale','scale','gyro_quant','accel_quant'];
const mainSpecs=['accel_range','gyro_range','output_rate','interface','temperature','voltage'];
function parameterLabel(cell,key,title){
 const destination={arw:'allan',vrw:'allan',gyro_noise:'analysis',accel_noise:'analysis',gyro_stability:'processes',accel_stability:'processes',gyro_start:'signals',accel_start:'signals',gyro_bias:'signals',accel_bias:'signals',gyro_quant:'electronics',accel_quant:'electronics',gyro_scale:'transfer',accel_scale:'transfer',scale:'transfer'}[key];
 cell.replaceChildren();
 if(destination)guideLink(cell,title,destination);else cell.textContent=title;
}
function matrix(box,rows,keys,group='',differences=false){
 const maps=rows.map(fields),visible=[];
 for(const k of keys){
  const params=maps.map(m=>m[k]),p=params.find(Boolean);
  if(!p)continue;
  if(group&&differences&&rows.length>1){
   const signatures=params.map(v=>v?.default==null?'missing':JSON.stringify([v.default,v.unit,v.evidence,v.distribution,v.minimum,v.maximum]));
   if(new Set(signatures).size===1)continue;
  }
  if(params.some(v=>v?.default!=null))visible.push([k,p.description,params]);
 }
 if(visible.length){
  const table=group?node(box,'tbody',''):tableHead(box,['Parameter','Value','Evidence']);
  if(group){
   const title=node(node(table,'tr',''),'th',group,'groupTitle');
   title.scope='rowgroup';title.colSpan=rows.length+1;
  }
  for(const [k,description,params] of visible){
   const tr=node(table,'tr','');
   const label=node(tr,group?'th':'td','');
   if(group)label.scope='row';
   parameterLabel(label,k,k==='output_rate'?'Configured rate':description.replace('Angle random walk','Angular random walk'));
   params.forEach((p,i)=>{
    const cell=node(tr,'td','');
    evidenceCell(cell,rows[i],k,p,!group);
    if(!group){
     const td=node(tr,'td','');
     td.sortKey=p?.evidence;
     if(cell.lastElementChild)td.append(cell.lastElementChild);
    }
   });
  }
 }

}
function coverageLabel(r){
 if(isProxy(r))return 'Proxy model';
 if(r.offering.white_noise_only)return 'White noise only';
 const axes=[r.document.accelerometer,r.document.gyroscope];
 return axes.some(a=>a.flicker_bias_std||[a.bias_std,a.bias_random_walk_density].flat().some(Boolean))?'Includes modeled bias dynamics':'No modeled bias dynamics';
}
function profileSelect(box,r,action){
 const d=record(r),options=d.profiles;
 if(options.length===1){node(box,'small','Profile · '+labelFor(r));return}
 const label=d.seeds_si.length?'Scenario or draw':'Profile';
 selectControl(box,label,options.map(labelFor),labelFor(r),v=>action(options.find(p=>labelFor(p)===v)));
}
function advanced(box,r){
 const detail=fold(box,'Simulation settings and qualification');
 const cfg=r.document;
 node(detail,'p','Clipping · accelerometer '+(cfg.accelerometer.apply_clipping?'on':'off')+' · gyroscope '+(cfg.gyroscope.apply_clipping?'on':'off'));
 if(r.curves)node(detail,'p',r.curves.samples+' samples · '+fmt(r.curves.duration_s)+' s · measurement seed '+r.curves.seed);
 const report=node(detail,'div','','run');
 if(r.run){
  const run=r.run;
  node(report,'strong','Numerical qualification');
  node(report,'div',run.sample_count.toLocaleString()+' simulated intervals · '+run.cluster_sizes.join(', ')+' samples per cluster');
  node(report,'div','Max Allan deviation error · white '+fmt(100*run.worst_relative_error)+'% · combined '+fmt(100*run.combined_error)+'%');
  if(run.bias)node(report,'div',run.bias.resets.toLocaleString()+' simulated resets · max standard deviation error '+fmt(100*run.bias.worst_std_error)+'%');
  node(report,'small','Checks the simulator against the selected configuration. Physical calibration remains open.');
  node(report,'button','Download run JSON').onclick=()=>download(run,r.offering.device+'-'+r.offering.profile+'-run.json');
 }else node(report,'small','No matching qualification run included.');
 stochastic(fold(detail,'Distributions and covariance'),r);
 node(fold(detail,'Configuration in SI units'),'pre',JSON.stringify(cfg,null,2));
 if(record(r).seeds_si.length)controlsPanel(fold(detail,'Adjust parameters or draw a device'),record(r));
 pythonUsage(detail,r);
}
// Page numbers apply only to the inspected editions. Match the owner too,
// since citations can describe proxy hardware or a different enclosure.
const illustrations=[
 [/^ADIS16470$/,'ADIS16470 Rev C',36],
 [/^ADIS16475-/,'ADIS16475 Rev D',37],
 [/^ADIS16477-/,'ADIS16477 Rev E',41],
 [/^ADIS16500$/,'ADIS16500 Rev A',40],
 [/^ADIS16501$/,'ADIS16501 Rev B',45],
 [/^ADIS16505-/,'ADIS16505 Rev C',41],
 [/^ADIS16507-/,'ADIS16507 Rev A',42],
 [/^ADIS1657[567]-/,'ADIS16575/76/77 Rev 0',46],
 [/^ICM-42688-P$/,'DS-000347 Rev 1.8',55],
 [/^hg1120/,'N61-1524-000-005 Oct 2019',2,'Family photo'],
 [/^hg1125/,'N61-2427-000-001 Mar 2021',1,'Family photo'],
 [/^hg1700/,'N61-1619-000-002 Feb 2022',1,'Family photo'],
 [/^hg1930/,'N61-1637-001-002 Dec 2018',1,'Family photo'],
 [/^hg4930/,'N61-3380-000-000 Dec 2025',1,'Family photo'],
 [/^hg4930/,'N61-2067-000-012 Oct 2019',2,'Family photo'],
 [/^hg5700/,'N61-2474-000-001 Jun 2021',1,'Family photo'],
 [/^hg9900$/,'N61-1638-001-002 Dec 2018',1,'Product photo'],
 [/^sbg_pulse_40$/,'Pulse-40 v1.0 Feb 2022',1,'Product photo'],
 [/^sbg_pulse_80$/,'MK062EN preliminary v1.2 Mar 2025',1,'Product photo'],
 [/^trimble_gs520$/,'GS520 2017',1,'Product photo'],
 [/^trimble_ec520$/,'EC520 2017',1,'Product photo']
];
function visualReferences(bar,r){
 const id=r.identity.name;
 if(id==='ADIS16470')link(bar,'https://mm.digikey.com/Volume0/opasdata/d220001/derivates/6/003/245/875/MFG_505~ML-44-1~ML~44_web%28640x640%29.jpg','Package image · DigiKey ↗');
 const gallery={sbg_pulse_20:'pulse-20',sbg_pulse_40_v2:'pulse-40-oem',sbg_pulse_80_oem:'oem-pulse-80'}[id];
 if(gallery)link(bar,'https://www.sbg-systems.com/imu/'+gallery+'/','Product gallery · SBG ↗');
 for(const [owner,edition,page,label='Package drawing'] of illustrations){
  if(!owner.test(id))continue;
  const c=r.citations.find(c=>c.inspection?.edition===edition);
  if(!c)continue;
  const url=localPdf(c)||c.capture;
  if(url)link(bar,url.split('#')[0]+'#page='+page,label+' · PDF p. '+page+' ↗').title=edition;
  return;
 }
 const part=assembly(r);
 if(part?.source)link(bar,part.source,'Cat parts listing ↗');
}
function modelNotes(box,r){
 if(record(r).external)return;
 const id=r.identity.name,baselineSelected=r.offering.profile==='nominal';
 function note(title,text){
  const p=node(box,'p','');
  node(p,'strong',title+' · ');p.append(text);
 }
 if(id.startsWith('hg1930')){
  note('Walk limits','Honeywell labels both tables as maximum walk coefficients. The typical table covers the full operating temperature range. Both catalog profiles isolate the white contribution.');
  if(!baselineSelected&&id!=='hg1930aa50')note('Pitch and yaw','The printed standard table gives 0.125 °/√h on roll and 0.09 °/√h on pitch and yaw. The raised 5 identifies the pitch and yaw footnote.');
  note('Bias','Repeatability includes thermal and tumble-test residuals. The published instability coefficient alone cannot determine a correlation time or flicker band. Neither bias term is simulated here.');
 }
 if(id==='ICM-42688-P'){
  if(baselineSelected){
   note('Accelerometer noise','At 25 °C and 10 Hz, DS-000347 Rev 1.8 gives 65 µg/√Hz on X and Y and 70 µg/√Hz on Z. Both profiles use these values. The baseline also includes bias and calibration errors.');
   note('Startup and drift','The baseline treats initial tolerances as startup standard deviations and assumes a 300 s bias correlation time.');
  }
  note('Filtering','Neither profile reproduces the internal filter or bandwidth. The simulated output can therefore differ from filtered measurements.');
 }
 if(id==='ADIS16470'&&!r.offering.white_noise_only){
  note('Long-term bias','This profile combines a correlated bias with a 32 s time constant and a flicker model. Both may represent some of the same drift. Choose Random walk to study short-term noise alone.');
 }
 if(id.startsWith('hg1700')&&baselineSelected){
  note('Bias uncertainty','Honeywell combines stability and repeatability in one budget. The baseline assigns half the variance to startup and half to drift. Their independent contributions combine to the listed standard deviation at reset. The split is an assumption.');
 }
 if(id.startsWith('hg5700')&&baselineSelected)
  note('Bias uncertainty','The baseline uses repeatability for startup spread and stability for the standard deviation of a correlated bias. The time constants are modeling choices.');
 if(id==='hg5700ca01')note('Axis approximation','The June 2021 performance table gives 0.006 °/√h. Superscript 2 marks a footnote defining the three-axis RMS. The model assigns that value to each axis because individual values are unavailable.');
 if(id==='hg9900'&&baselineSelected){
  note('Drift during a run','The baseline uses repeatability (0.0041 °/h and 25 µg) for startup. It uses in-run stability (0.0021 °/h and 25 µg) to estimate the standard deviation of correlated drift. The one-hour correlation time is assumed. Matching these inputs does not establish the same Allan stability.');
  note('Scale error','The brochure specifies less than 100 ppm for acceleration and less than 5 ppm for angular rate at one sigma. The baseline tests the positive boundary of each limit. Actual errors may be smaller or negative.');
 }
 if(id==='sbg_pulse_40'&&baselineSelected)
  note('Accelerometer startup','The V1 model assumes a 1.375 mg startup standard deviation. The support table lists multiple repeatability values without establishing which applies to this configuration.');
 if(id==='human')note('Scope','Perceptual thresholds serve as illustrative noise levels for a human vestibular model.');
 if(id==='iphone_like')note('Scope','This example uses iPhone XR axis means from Capuano et al. (2023), tables 4–7. The gyro bias was measured at 10 °/s. The 120 s drift time constant is assumed.');
 if(id==='ideal')note('Scope','This reference profile disables sensor errors for comparison with the input signal.');
 if(id==='trimble_gs520')
  note('Noise and timing','The 100 Hz setting follows the reported output rate. Internal sampling and filter bandwidth remain unknown. The noise and bias scenarios are engineering estimates.');
 if(r.offering.profile==='band_density')
  note('Density convention','The simulation uses the quoted densities directly. The measurement bandwidth and spectral convention can change how these compare with published random walks.');
}
function sourceNotes(box,id){
 const notes={
  ADIS16500:'Rev. A, page 4 gives unfiltered accelerometer noise densities of 880 (X/Y) and 732 (Z) µm/s²/√Hz at 10–40 Hz. Converting the 1σ velocity random walks with the model convention gives 650 and 550 µm/s²/√Hz. The baseline uses the latter pair. The band density profile uses the former. The table does not establish a unique conversion between these measurements.',
  hg9900:'Honeywell’s product page gives angular random walk of 0.0021 °/√h. Both profiles use that figure and the page’s velocity random walk of 0.0025 ft/s/√h (0.000762 m/s/√h). The December 2018 brochure N61-1638-001-002, page 2, specifies angular random walk below 0.002 °/√h. It gives no corresponding velocity random walk. The reason for the angular difference is unresolved.',
  hg1700ag58:'This configuration follows NovAtel D10152 v15, page 2 (±37 g, ±1074 °/s, 100 Hz). The general listing gives ±50 g and ±1000 °/s. The baseline uses the sheet’s velocity random walk of 0.020 m/s/√h. Random walk uses Honeywell’s maximum of 0.065 ft/s/√h (0.019812 m/s/√h).',
  sbg_pulse_20:'The August 2026 performance table gives velocity random walk of 0.03 m/s/√h and gyro and accelerometer bandwidths of 125 and 203 Hz. The preliminary MK072EN v1.1 lists 0.02 m/s/√h and 133 and 390 Hz. The catalog follows the support table.',
  sbg_pulse_40:'For V1, the catalog uses the firmware 3.x support table’s 250 Hz gyro bandwidth. The support table gives 25 ppm full-scale nonlinearity for both sensors. The older leaflet lists 480 Hz and 50 ppm. The model uses the support-table magnitudes as positive radial coefficients, an assumed curve shape. Its live link can redirect to V2, so use the archived leaflet for the original hardware.',
  sbg_pulse_40_v2:'SBG released V2 in June 2026. The August sheet MK012EN v2.1 and the current table both give 0.08 °/√h for all axes. The October revision history says preliminary status was removed, though the table still carries it. The figure has no test date tying it to a particular revision.',
 };
 if(id.startsWith('hg1700'))node(box,'p','Honeywell’s June 2018 table (N61-1619-000-001, p. 2) prints a maximum velocity random walk of 0.65 ft/s/√h. The February 2022 revision (N61-1619-000-002, p. 2) prints 0.065 ft/s/√h. The catalog uses the later value for Honeywell-based walk coefficients. The reason for the change is unresolved.','explain');
 const text=notes[id]||(id.startsWith('sbg_pulse_80')?'The catalog uses 0.010 °/√h angular random walk and 100 Hz bandwidth on both channels from the support tables and MK062EN v2.1. The series overview gives 0.012 °/√h. The family brochure MK062EN v1.2 (March 2025) lists 0.012 °/√h and 0.05 °/h. The selected support table gives 0.010 °/√h and 0.1 °/h. The revisions cannot be combined to infer a drift process.':
  id.startsWith('ADIS16505-')?'The gyro noise density rows on page 4 of Rev C do not align clearly with the ordering suffixes. The catalog therefore uses the published random walks and omits a direct density profile.':'');
 if(text)node(box,'p',text,'explain');
}
function thermalProfiles(panel,id,study){
 const paired=study.trials.length===2;
 node(panel,'h4','Experimental '+study.sensor.toLowerCase()+' gain');
 node(panel,'p','Dashed lines show the exported response from −20 to +60 °C. Each export starts from the nominal profile, applies the mean gain equally to X, Y and Z and leaves other errors unchanged. Without a temperature input the 25 °C gain still applies.');
 if(paired)node(panel,'p','Choose one direction for the entire run. The fitted curves share a slope and differ by '+Math.round(study.sweep_offset_ppm)+' ppm. The figures do not establish how the sensor responds to reversals or holds.');
 const fits=node(panel,'div','','figures');
 for(const trial of study.trials){
  const item=node(fits,'div','','explain');
  const header=node(item,'div','','controls');
  node(header,'strong',trial.label);
  node(item,'div',trial.gain_ppm_at_25.toFixed(1)+' ppm at 25 °C · '+trial.slope_ppm_per_c.toFixed(2)+' ppm/°C');
  node(item,'small','RMS residual '+trial.rms_ppm.toFixed(1)+' ppm');
  const button=node(header,'button','Export JSON');
  button.setAttribute('aria-label','Export experimental gain · '+trial.label);
  button.onclick=()=>download(trial.document,id+'-thermal-'+trial.label.toLowerCase().replaceAll(' ','-')+'.json');
 }
 if(paired)node(panel,'p','At each temperature, the midpoint of the two traces gives the best single prediction for both directions. Even that curve leaves '+study.single_value_floor_ppm.toFixed(1)+' ppm RMS error across the sampled points.');
 const scores=study.blocked_rms_ppm['4'];
 const comparison=paired?'One line '+scores.pooled.toFixed(1)+' ppm · shared slope and two offsets '+scores.parallel.toFixed(1)+' ppm · two independent lines '+scores.separate.toFixed(1)+' ppm.':'Linear fit '+scores.pooled.toFixed(1)+' ppm.';
 const validation=fold(panel,'How the fit was checked');
 node(validation,'p','Prediction RMS with four temperature blocks held out in turn. '+comparison+' This checks interpolation and extrapolation on the same artwork. Independent hardware validation is still needed.');
 node(validation,'p','Fit samples are spaced every 5 °C. Half a printed stroke corresponds to about '+(study.sensor==='Gyroscope'?'43':'17')+' ppm. Extra digits in the JSON preserve reproducibility.');
}
function sourceChart(panel,slot,group,sensor,family,trials){
  const first=group[0];
  const host=node(slot,'div','','chartHost');
  host.setAttribute('role','img');
  const quantity=family||first.unit==='°/s'?ordinate('Allan deviation',first.unit,sensor).label:'Gain error ('+first.unit+')';
  host.setAttribute('aria-label',sensor+' · '+first.edition+' · '+quantity+' versus '+first.x_unit);
  panel.addEventListener('toggle',function render(){
   if(!panel.open)return;
   panel.removeEventListener('toggle',render);
   const series=group.flatMap(t=>Object.entries(t.series).map(([label,data])=>({
    name:t.sweep||label,type:'line',showSymbol:false,data,lineStyle:{width:2}
   })));
   if(trials){
    trials.forEach((trial,i)=>series.push({
     name:trial.label==='Linear'?'Linear fit':trial.label+' fit',type:'line',data:trial.curve,showSymbol:false,color:colors[i],
     lineStyle:{type:trial.quadratic?'dotted':'dashed',width:trial.quadratic?2.5:1.7}
    }));
   }
   const scale=family?'log':'linear';
   chartInstance(host).setOption({animation:false,color:colors,grid:{left:76,right:22,top:35,bottom:52},
    legend:{type:"scroll",show:series.length>1,top:0,bottom:"auto"},series,
    xAxis:axisOptions(family?'Averaging time ('+first.x_unit+')':first.temperature+' (°C)',scale,'x'),
    yAxis:axisOptions(quantity,scale,'y'),tooltip:{trigger:'axis',renderMode:'richText',confine:true,axisPointer:crosshair(),
     formatter:items=>items.map(a=>a.seriesName+' · '+numberLabel(a.value[0])+' '+first.x_unit+' → '+numberLabel(a.value[1])+' '+first.unit).join('\n')}});
  });
}
function figureSource(slot,t){
   const line=node(slot,'p','');
   link(line,t.url,t.edition+' · Fig. '+t.figure+' ↗');
   if(local.includes(t.sha256))link(line,'source-pdfs/'+t.sha256+'.pdf#page='+t.pdf_page,' · Local PDF');
}
function biasTrial(slot,id,t){
 const f=t.fit,doc=t.documents[id],label=t.sweep||'Mean';
 const fmt=v=>Number(v.toPrecision(3)).toString();
 const block=node(slot,'div','','explain');
 const title=node(block,'div','','controls');
 node(title,'strong',label+' · Linear · '+f.status);
 if(doc){
  const button=node(title,'button','Export linear JSON');
  button.setAttribute('aria-label','Export experimental bias · '+t.channel+' · '+label);
  button.onclick=()=>download(doc,[id,'bias',t.channel,label.replaceAll(' ','-')].join('-')+'.json');
 }
 node(block,'div','Trial slope '+fmt(f.slope)+' '+t.unit+'/°C · '+f.domain_c.join(' to ')+' °C');
 node(block,'small','Prediction RMS · constant '+fmt(f.baseline_rms)+' → linear '+fmt(Math.max(...Object.values(f.blocked_rms)))+' '+t.unit);
 const c=t.curvature;
 if(t.quadratic_documents[id]){
  const button=node(block,'button','Export quadratic JSON');
  button.setAttribute('aria-label','Export quadratic bias · '+t.channel+' · '+label);
  button.onclick=()=>download(t.quadratic_documents[id],[id,'bias',t.channel,label.replaceAll(' ','-'),'quadratic'].join('-')+'.json');
  node(block,'p','The quadratic fit improved all six checks. This experimental alternative uses both fitted coefficients together.');
  node(block,'small','Quadratic profile · linear term '+fmt(c.coefficients[0])+' '+t.unit+'/°C · curvature term '+fmt(c.coefficients[1])+' '+t.unit+'/°C²');
 }
 const checks=fold(block,'Fit details');
 node(checks,'p','Quadratic fit · smallest RMS improvement over both constant and linear bias across 5 and 10 °C grids with 3, 4 and 5 blocks each: '+fmt(c.worst_improvement)+' '+t.unit+'. Negative values indicate a worse prediction in at least one check.');
 node(checks,'p','Mean at 25 °C · '+fmt(f.reference_at_25)+' '+t.unit+'. This offset is shown on the chart only.');
 node(checks,'p','RMS with 3, 4 and 5 temperature blocks · '+['3','4','5'].map(k=>fmt(f.blocked_rms[k])).join(' / ')+' '+t.unit+'. Half a printed stroke · '+fmt(t.half_stroke.y)+' '+t.unit+'.');
}
function biasEvidence(box,id){
 const records=biasStudies.filter(t=>t.devices.includes(id));
 if(!records.length)return;
 const panel=fold(box,'Bias error versus temperature');
 node(panel,'p','Solid lines trace the published mean. Dashed lines show a linear approximation anchored at 25 °C. Each export adds only the change from that temperature to the nominal profile, equally on X, Y and Z. The measured offset at 25 °C is excluded.');
 if(records.some(t=>t.quadratic_documents[id]))node(panel,'p','Dotted lines show experimental quadratic fits anchored at the same reference.');
 const figures=node(panel,'div','','figures');
 for(const sensor of ['Gyroscope','Accelerometer']){
  const group=records.filter(t=>t.channel===sensor);
  if(!group.length)continue;
  const slot=node(figures,'div','');
  node(slot,'h4',sensor+' bias error');
  const trials=group.map(t=>({label:t.sweep||'Linear',curve:t.fit.curve}));
  for(const t of group){
   if(t.quadratic_documents[id])trials.push({label:t.sweep?t.sweep+' quadratic':'Quadratic',curve:t.curvature.curve,quadratic:true});
  }
  sourceChart(panel,slot,group,sensor,false,trials);
  const pair=group.find(t=>t.sweep_gap);
  if(pair){
   const gap=pair.sweep_gap;
   node(slot,'p','At 25 °C, cooling minus warming is '+gap.at_25.toPrecision(3)+' '+pair.unit+' in the published means. Referencing each sweep to itself removes this offset. The figures alone cannot distinguish thermal lag from hysteresis.');
  }
  for(const t of group){
   figureSource(slot,t);
   biasTrial(slot,id,t);
  }
 }
 node(panel,'p','A linear fit qualifies for export when it improves on constant bias by more than half a plotted stroke in all three temperature holdout checks. These checks use the same published figure. They cannot establish random drift or startup uncertainty.');
 if(records.some(t=>t.sweep))node(panel,'small','Keep the chosen sweep direction for the entire run. Each curve has its own 25 °C reference.');
 node(panel,'button','Export bias study').onclick=()=>download(records,id+'-bias-study.json');
}
function characterizationEvidence(box,id){
 const records=traces.filter(t=>t.device===id||id.startsWith(t.device+'-')||
  (t.device==='hg1930'&&['hg1930aa50','hg1930ba50','hg1930ca50'].includes(id)));
 if(!records.length)return;
 const family=records[0].device==='hg1930';
 const panel=fold(box,family?'HG1930 family study · power cycles and Allan deviation':'Sensitivity error versus temperature');
 const runs=family?ffiRuns:null,study=thermalStudies[id];
 if(runs){
  node(panel,'p','FFI tested a single HG1930. The report cites an AA90 document and does not establish the tested suffix. These measurements cannot qualify the AA50, BA50 or CA50 profiles.');
  node(panel,'h4','Five power-ons at the same orientation');
  node(panel,'p','The first run followed extended storage. The reported means are vector magnitudes. The XYZ spreads describe samples within each run. Neither identifies gain variation between resets.');
  const body=tableHead(panel,['Run','Mean norm (m/s²)','XYZ σ (m/s²)','Mean norm (°/s)','XYZ σ (°/s)']);
  for(const [name,a,sa,g,sg] of runs.records){
   const tr=node(body,'tr','');
   node(tr,'th',name);
   for(const v of [a,sa,g,sg])node(tr,'td',Array.isArray(v)?v.join(' / '):String(v)).sortKey=v;
  }
  const refs=node(panel,'p','');
  link(refs,runs.publication,'FFI 2014/01970 ↗');
  link(refs,records[0].url.split('#')[0]+'#page='+runs.pdf_pages[0],' · Tables 3.27–3.28 ↗');
  node(panel,'h4','Static test after extended storage');
  node(panel,'p','The vertical axes show root Allan variance (Allan deviation) after one-second pre-summing. Drift during warm-up and few long intervals limit interpretation. Gyro averaging time is in hours and accelerometer averaging time in seconds.');
  node(panel,'p','The report lists Z gyro random walk as 0.60 °/√h while claiming compliance with a 0.09 or 0.125 °/√h limit. Some plotted tails also fall below the quoted minima. The discrepancy is unresolved. These traces are excluded from fitting.');
 }else{
  node(panel,'p','Mean traces digitized from Analog Devices figures. These describe the published population, without individual axis calibrations or repeated starts. Lines end where the printed traces end.');
 }
 const figures=node(panel,'div','','figures');
 for(const sensor of ['Gyroscope','Accelerometer']){
  const group=records.filter(t=>t.channel===sensor);
  if(!group.length)continue;
  const slot=node(figures,'div',''),first=group[0];
  node(slot,'h4',sensor+(family?' Allan deviation':' sensitivity error'));
  sourceChart(panel,slot,group,sensor,family,study?.sensor===sensor?study.trials:null);
  for(const t of group)figureSource(slot,t);
  if(first.unit==='°/s')node(slot,'small','The plot gives rate error without a reference rate. A fractional gain cannot be recovered.');
 }
 if(study){
  thermalProfiles(panel,id,study);

 }
 node(panel,'button','Export characterization data').onclick=()=>download({records,runs,study},id+'-characterization.json');
}
function calibrationEvidence(box,r){
 const id=r.identity.name,profile=r.offering.profile;
 const rows=calibrations[id]?.[profile];
 if(!rows?.length)return;
 const panel=fold(box,'Calibration evidence and sensitivity');
 const active=[];
 for(const [name,a] of [['Gyro',r.document.gyroscope],['Accel',r.document.accelerometer]]){
  for(const [label,key] of [['fixed gain','scale_factor'],['radial gain','nonlinear_factor']]){
   const v=a[key];
   if(v)active.push(name+' '+label+' '+numberLabel(v*1e6)+' ppm');
  }
 }
 node(panel,'p',profileLabel(r)+' · '+(active.length?active.join(' · ')+'. These signed settings are assumptions.':'Fixed and radial gain errors are disabled.')+' Reset rotation is disabled.');
 node(panel,'p','None of these specifications establishes a reset-only gain distribution, three signed axis angles or a signed polynomial response. The following trials are isolated assumptions and leave this profile unchanged.');
 const gainTrials=rows.filter(v=>v.trial_gain_sigma!=null);
 const angles=rows.filter(v=>v.trial_y_per_x!=null);
 if(gainTrials.length){
  node(panel,'h4','If all repeatability came from reset gain');
  node(panel,'p','Assume independent Gaussian gain errors, held constant for a run. The values below are predicted standard deviations across runs at a fixed X input.');
  const body=tableHead(panel,['Channel','Input','Assumed gain σ','Output error σ']);
  for(const v of gainTrials){
   const tr=node(body,'tr','');
   node(tr,'th',v.channel);
   node(tr,'td',v.stimulus);
   node(tr,'td',numberLabel(v.trial_gain_sigma*1e6)+' ppm');
   node(tr,'td',numberLabel(v.trial_x_rate_std_si)+' '+v.error_unit);
  }
 }
 if(angles.length){
  node(panel,'h4','If only the X–Y angle widens');
  node(panel,'p','Use the listed magnitude for one pair and keep both other pairs at 90°. Narrowing the angle reverses the sign.');
  for(const v of angles)node(panel,'p',v.channel+' · '+numberLabel(v.value)+' '+v.unit+' → Y leakage of '+numberLabel(v.trial_y_per_x*1e6)+' ppm of X input.');
 }
 if(id.startsWith('hg4930'))node(panel,'p','The grade table distinguishes gyro scale repeatability from accelerometer scale accuracy. A repeatability figure describes variation across calibrations.');
 if(id.startsWith('sbg_pulse_80'))node(panel,'p','The current SBG performance table takes precedence here. Separate preliminary brochure values remain in Supplementary research.');
 if(id.startsWith('hg1930'))node(panel,'p','These are historical family figures. Confirm the hardware configuration before using them for a specific unit.');
 if(id.startsWith('ADIS1657'))node(panel,'p','These values come from the archived Rev. 0. Half-scale and full-scale errors refer to a fitted straight line. A single radial gain cannot be read directly from either value.');
 const table=tableHead(panel,['Channel','Characteristic','Source value','Conditions','Model interpretation']);
 const refs=new Map();
 for(const row of rows){
  if(!refs.has(row.url))refs.set(row.url,{title:row.source,index:refs.size+1});
  const tr=node(table,'tr','');
  node(tr,'td',row.channel);
  node(tr,'th',row.quantity);
  node(tr,'td',(row.quantity==='Scale limit'?'< ':'')+numberLabel(row.value)+' '+row.unit).sortKey=row.value;
  node(tr,'td',row.condition+' ['+refs.get(row.url).index+']');
  const note=node(tr,'td',row.interpretation);
  if(row.definition_url)link(note,row.definition_url,' Definition ↗');
 }
 for(const [url,ref] of refs)link(node(panel,'p',''),url,'['+ref.index+'] '+ref.title+' ↗');
 const trials=rows.filter(v=>v.stimulus);
 if(trials.length){
  node(panel,'h4','Gain sensitivity');
  node(panel,'p','Each test applies the specified magnitude once with each sign. All other errors are off. The results illustrate sensitivity and do not estimate the calibration of a particular unit.');
  const body=tableHead(panel,['Channel','Positive input','Gain magnitude','Error at negative gain','Error at positive gain']);
  for(const v of trials){
   const tr=node(body,'tr','');
   node(tr,'th',v.channel);
   node(tr,'td',v.stimulus);
   node(tr,'td',numberLabel(v.normalized*1e6)+' ppm');
   for(const error of [v.negative_error,v.positive_error])node(tr,'td',numberLabel(error)+' '+v.error_unit).sortKey=error;
  }
 }
 node(panel,'button','Export calibration checks').onclick=()=>download({device:id,profile,rows},id+'-'+profile+'-calibration.json');
}

function researchNotes(box,id,register=research){
 const records=register.devices[id];
 if(!records)return;
 const panel=fold(box,(register===phones?id:'Supplementary research')+' · '+records.length+' records');
 node(panel,'p','Research of '+(register.date||register.as_of)+' · These source claims and conversions await individual review. They do not override the selected profile. Unknown means this study did not establish a value.');
 const sources=[...new Set(records.map(r=>r.source_id).filter(Boolean))];
 const body=tableHead(panel,['Parameter','Reported value','Conditions and notes','Evidence']);
 for(const r of records){
  const tr=node(body,'tr','');
  const term=r.source_id==='h4930'&&r.parameter==='gyro_scale_accuracy'?'Gyro scale repeatability (corrected label)':human(r.parameter);
  node(tr,'th',term);
  const value=Array.isArray(r.value)?r.value.map(v=>v??'Unknown').join(' / '):r.value;
  const cell=node(tr,'td',value==null?'Unknown':value+' '+r.unit);
  if(r.axis!=='all/unspecified')node(cell,'small',r.axis);
  node(tr,'td',[r.locator,r.condition,r.notes].filter(Boolean).join(' · ')||'—');
  const ref=node(tr,'td',human(r.evidence));
  if(r.source_id)node(ref,'span',' ['+(1+sources.indexOf(r.source_id))+']');
 }
 for(const [j,key] of sources.entries()){
  const s=register.sources[key],p=node(panel,'p','['+(j+1)+'] ');
  link(p,s.url,s.title+' ↗');
  node(p,'span',' · '+[s.revision,s.locator].filter(Boolean).join(' · '));
  if(s.pdf_url)link(p,s.pdf_url,' Indexed PDF ↗');
  if(s.archive_url)link(p,s.archive_url,' Archive index match (replay unverified) ↗');
 }
 node(panel,'button','Export research evidence').onclick=()=>download({
  device:id,as_of:register.date||register.as_of,parameters:records,sources:Object.fromEntries(sources.map(k=>[k,register.sources[k]]))
 },id+'-research.json');
}

function devicePage(box,r){
 const d=record(r),i=d.identity,a=assembly(r),base=baseline(d);
 box.classList.add('reference');
 const intro=section(box);
 crumbs(intro,hardware.includes(base)?[[maker(r),makerUrl(r)===deviceUrl(base)?null:makerUrl(r)],...(singleton(r)?[]:[[familyName(r),familyUrl(r)]])]:[['Reference models']]);
 const grid=node(intro,'div','','identity'),about=node(grid,'div','');
 node(about,'h1',displayName(r));
 if(d.external){
  node(about,'p',r.offering.description);
  for(const note of r.offering.caveats)node(about,'small',note);
 }
 if(a)node(about,'p',a.application===displayName(r)?'Grade-control IMU · '+a.interface+' interface':a.application);
 else if(hardware.includes(base)){
  const tags=base.document.metadata.tags;
  const type=tags.includes('gyro_technology_rlg')?'IMU with ring laser gyroscopes':tags.includes('accel_technology_mems')?'MEMS inertial measurement unit':'Inertial measurement unit';
  node(about,'p',type+' · '+countLabel(d.profiles.length,'error profile'));
 }
 if(a||!hardware.includes(base))node(about,'small',countLabel(d.profiles.length,'error profile'));
 const ids=node(about,'div','','links');
 for(const p of i.part_numbers){
  if(displayName(r)==='Cat '+p.number||displayName(r)===p.number)continue;
  const part=node(ids,'span',p.issuer+' '+p.number+' ');
  if(p.evidence.kind!=='published')badge(part,p.evidence.kind);
 }
 const siblings=hardware.filter(p=>maker(p)===maker(r)&&family(p)===family(r));
 if(siblings.length>1){
  const bar=node(about,'div','','links siblings');
  if(siblings.length<=7){
   for(const p of siblings){
    const a=anchor(bar,displayName(p),deviceUrl(p));
    if(p===base)a.setAttribute('aria-current','page');
   }
  }else selectControl(bar,'Family variant',siblings.map(displayName),displayName(base),v=>location.hash=deviceUrl(siblings.find(p=>displayName(p)===v)));
  anchor(bar,'Compare variants →',familyUrl(r));
 }
 const actions=node(about,'div','','links visuals');
 if(!d.external&&family(r)==='hg5700'){
  const photo=node(grid,'figure','','photo');
  const img=node(photo,'img','');img.src='data:image/jpeg;base64,/*PHOTO*/';img.alt='Honeywell HG5700 family IMU';
  const c=r.citations.find(c=>c.inspection?.edition==='N61-2474-000-001 Jun 2021');
  if(c)link(node(photo,'figcaption',''),localPdf(c)||c.capture,'© Honeywell · Family photo, p. 1 ↗');
 }else visualReferences(actions,base);
 compareLink(actions,r,'Compare →');
 const specs=node(grid,'div','','stats specs'),values=fields(r);
 for(const k of ['accel_range','gyro_range','arw','vrw']){
  const p=values[k];
  if(!p)continue;
  const walk=k==='arw'||k==='vrw';
  const name=walk?(k==='arw'?'Angular random walk':'Velocity random walk'):p.description;
  statistic(specs,name,quantity(k,p),p.default==null?'unknown':walk?null:p.evidence);
  if(walk&&p.default!=null){
   parameterLabel(specs.lastChild.firstChild,k,name);
   const source=values[k==='arw'?'arw_deg_sqrt_h':'vrw_m_s_sqrt_h'];
   const matches=matchesPublishedWalk(source,p)&&!['estimate','assumed'].includes(r.offering.noise_evidence);
   node(specs.lastChild,'small','Configured · '+(isProxy(r)?(d.external?'Proxy':'GS520 proxy'):matches?'matches published value':human(r.offering.noise_evidence).toLowerCase()));
  }
 }
 proxyNote(intro,[r]);
 if(i.name==='iphone_like')anchor(about,'See the axis-specific iPhone XR study →','#/device/iphone_xr');
 if(i.name==='iphone_xr'){
  node(about,'p','Experimental phone output · Four-hour stationary study by Capuano et al. (2023). The installed sensor, operating range and filtering are unknown.');
  node(intro,'small','X / Y / Z follow the study axes. The simulation assumes 100 Hz and independent axes. Clipping is disabled.');
 }
 if(i.name==='human')node(intro,'p','This 100 Hz comparison uses motion detection thresholds as rough noise scales. Its 7 s gyro and 10 s acceleration correlations are assumptions. It omits sensory adaptation and gravity sensing. No averaging interval has been validated for human performance.');
 const model=section(box);model.id='model';
 const row=node(model,'div','','row');
 node(row,'h2','Error characteristics');
 const controls=node(row,'div','','controls');
 node(controls,'small','Configured rate · '+rate(r)+(isProxy(r)?' (proxy)':''));
 profileSelect(controls,r,p=>{location.hash=plotView==='Gyro X'?deviceUrl(p)+'?model':withView(deviceUrl(p)+'?model')});
 if(i.name==='iphone_xr')node(model,'p',r.offering.profile==='bias_walk'?
  'This hypothesis adds each reported K as independent bias diffusion. Only Y has printed curves. Predictions beyond the four-hour study are extrapolations.':
  'This profile isolates the reported white noise N. Select the experimental profile to explore the reported bias walk K.');
 plotPanel(model,[r],controls);
 if(i.name==='iphone_xr'){
  node(model,'h3','Reported Allan coefficients');
  const body=tableHead(model,['Channel','Axis','White N','Instability B','Bias walk K']);
  const evidence=phones.devices['Apple iPhone XR'];
  for(const [sensor,unit] of [['gyro','rad/s'],['accel','m/s²']]){
   for(const axis of 'XYZ'){
    const row=node(body,'tr','');
    node(row,'th',sensor==='gyro'?'Gyroscope':'Accelerometer');node(row,'td',axis);
    for(const [suffix,units] of [['white_noise_density','/√Hz'],['bias_instability_coefficient',''],['rate_random_walk_coefficient','/√s']]){
     const item=evidence.find(v=>v.axis===axis&&v.parameter===sensor+'_'+suffix);
     node(row,'td',item.value+' ('+unit+')'+units);
    }
   }
  }
  node(model,'p','Tables 4 and 5 report fitted coefficients for one phone. B alone does not identify a correlation time or flicker band. The fixed calibration offsets do not establish a startup distribution.');
  anchor(model,'Compare with the legacy mean-axis model →','#/compare/iphone_xr~'+r.offering.profile+'/iphone_like~nominal');
 }
 const study=studies[r.identity.name];
 if(study){
  const evidence=fold(model,'Manufacturer curves and experimental fits');
  node(evidence,'p','These estimates preserve the baseline white noise and fit one additional bias process per sensor. They exclude startup, calibration and output effects. The selected catalog profile remains unchanged.');
  for(const [sensor,t] of Object.entries(study.fits)){
   const f=t.figure;
   const c=r.citations.find(c=>c.inspection?.sha256===f.sha256);
   const line=node(evidence,'div','','links');
   node(line,'strong',sensor==='gyro'?'Gyroscope':'Accelerometer');
   const url=c&&(localPdf(c)||c.capture||c.source.url);
   const label='Rev. '+f.revision+' · p. '+f.page+' · Fig. '+f.figure;
   if(f.image_url)link(line,f.image_url,f.edition+' · original plot ↗');
   else if(url)link(line,url.split('#')[0]+'#page='+f.page,label+' ↗');
   else node(line,'span',label);
   node(evidence,'small',f.condition+' · '+numberLabel(f.tau_s[0])+'–'+numberLabel(f.tau_s.at(-1))+' s · '+(f.values.unspecified?'Axis unspecified':'X, Y and Z fitted jointly')+(f.devices.length>1?' · Shared figure across variants':''));
   if(f.image_url)node(evidence,'small',f.tau_s.length+' sampled times · overlapping traces omitted where the three means could not be separated. '+(t.accepted?'Passed the fit screen.':'Failed the fit screen.'));
   if(f.image_url&&sensor==='gyro'&&r.identity.name==='sbg_pulse_40_v2')node(evidence,'small','At short averaging times the baseline white contribution already exceeds the plotted gyro means, especially on Z. Adding independent bias cannot lower that prediction. The cause remains unresolved.');
   node(evidence,'small',t.process+' · '+(t.correlation_s?'stationary σ ':'Allan target ')+numberLabel(t.sigma_si)+(sensor==='gyro'?' rad/s':' m/s²')+(t.correlation_s?' · correlation time '+numberLabel(t.correlation_s)+' s':' · assumed 16-component band, 1–10,000 s'));
   node(evidence,'small','Held-out RMS error in log₁₀ deviation · baseline '+numberLabel(t.baseline_error)+' · candidate '+numberLabel(t.validation_error)+(t.boundary?' · Time constant reached the search limit.':''));
  }
  node(evidence,'p','Every second digitized point was reserved for comparison. Neighboring points share data. Printed line widths and unknown record statistics limit interpretation. These parameters are nonunique.');
  if(study.document)node(evidence,'button','Export experimental profile JSON').onclick=()=>download(study.document,r.identity.name+'-figure-fit.json');
  else node(evidence,'small','A fit failed the screening criteria. Export withheld.');
  node(evidence,'h3','Long-term comparison');
  node(evidence,'p','The JSON profile above, when available, uses one stationary bias process. The following research fits keep white noise fixed and test whether a second process explains the tail. They do not change the profile.');
  const scores=tableHead(evidence,['Channel','Baseline','Flicker','Flicker + walk','Flicker + drift','Flicker + walk + drift']);
  for(const [sensor,g] of Object.entries(study.growth.fits)){
   const m=g.models,tr=node(scores,'tr','');
   node(tr,'th',sensor==='gyro'?'Gyroscope':'Accelerometer');
   for(const v of [g.baseline_test,m.F.test,m.FR.test,m.FG.test,m.FGR.test])node(tr,'td',numberLabel(v)).sortKey=v;
   const unit=g.unit;
   node(evidence,'p',(sensor==='gyro'?'Gyroscope':'Accelerometer')+' · '+(g.screen?'Walk fit passed the comparison screen.':'Walk fit for diagnosis only.')+
    ' Flicker target '+numberLabel(m.FR.amplitudes.F)+' '+unit+' over an assumed 1–10,000 s bank. Walk strength '+numberLabel(m.FR.amplitudes.R)+' ('+unit+')/√s, or '+numberLabel(m.FR.early_amplitudes.R)+' when fit only through '+numberLabel(g.early_max_s)+' s. Tail error '+numberLabel(m.FR.tail)+' decades.');
  }
  node(evidence,'small','Lower log₁₀ RMS means closer agreement with alternating held-out figure points. Tail error uses the final quarter after fitting the earlier points. Drift denotes Gauss–Markov bias. The table scores analytical predictions. Separate simulations test whether the sampler reproduces them. Adjacent readings share data.');
  node(evidence,'button','Download figure study').onclick=()=>download(study,r.identity.name+'-study.json');
 }
 const related=node(model,'div','','links');
 guideLink(related,'Reading Allan deviation','allan');
 guideLink(related,'Bias and random walk','signals');
 guideLink(related,'Clipping and rounding','electronics');
 guideLink(related,isProxy(r)?'Proxy assumptions':'Profile evidence','evidence');
 const detail=node(model,'div','','row');
 node(detail,'h3','About this profile');
 node(detail,'button','Export profile JSON').onclick=()=>download(r.document,i.name+'-'+r.offering.profile+'.json');
 if(r.offering.white_noise_only&&r.published)node(model,'small','Published gyro stability · '+[...new Set(r.published.gyro_stability_deg_h)].join(' / ')+' °/h. This scalar alone cannot identify a correlation time or a flicker spectrum.');
 if(r.offering.white_noise_only)node(model,'p','This profile isolates white noise. Bias, startup and calibration errors are omitted.');
 modelNotes(model,r);
 methodGuide(model,r);
 node(model,'small','Axis-specific values follow X / Y / Z order. Select an evidence label for its basis.');
 matrix(model,[r],core);
 advanced(model,r);
 const more=section(box,'Detailed specifications');
 rangeVariants(more,r);
 biasEvidence(more,r.identity.name);
 characterizationEvidence(more,r.identity.name);
 calibrationEvidence(more,r);
 if(a){
  const assemblyNotes={
   '333-8538':'The listing specifies CAN. It does not identify the higher-level protocol.',
   '433-6936':'A secondary parts list associates this assembly with the GS420. The exact hardware equivalence remains unverified.',
   '563-0598':'Caterpillar lists PWM output. The available evidence does not confirm CAN communication or signal scaling for this part.',
   '596-7347':'This aluminum assembly appears in kit 642-3881. Its axis count and magnetic outputs are unconfirmed.',
   '670-0535':'The public listing does not establish electrical specifications or a replacement part.',
   '552-6116':'The GS510 has a polyamide housing and a four-pin connector. Its measurement limits remain unverified.',
   '470-4959':'The GS520 has an aluminum housing and a five-pin CAN connector.'
  };
  node(more,'p',assemblyNotes[a.part]||a.note);
 }
 if(/^hg4930[abc]a51$/.test(i.name))node(more,'p','The baseline uses factory-fresh walk coefficients. The ten-year profile uses the full-life table. These are distinct operating conditions. The model does not simulate aging between them.');
 if(!d.external&&i.name.startsWith('hg1930')){
  const grade=i.name.slice(6,7).toUpperCase(),index='ABC'.indexOf(grade);
  node(more,'h3','HG1930 configuration evidence');
  node(more,'p','The 2015 family table lists ±30 g and ±1,000 °/s. Honeywell also offers configuration-dependent ranges. Both profiles leave clipping disabled. The catalog uses 100 Hz guidance output. A 600 Hz control mode is also documented.');
  node(more,'p','Historical 1σ repeatability · gyro '+[1000,800,600][index]+' ppm · accelerometer '+[1000,1000,750][index]+' ppm. Non-orthogonality '+[750,750,500][index]+' µrad on both triads. A fixed gain and a rigid mounting rotation would represent different errors.');
  link(more,'https://insidegnss.com/assets/webinar/201512/Inside-GNSS_Case-Studies-in-GNSS-INS-Integration_20151215.pdf#page=15','Case Studies in GNSS/INS Integration · p. 15 ↗');
  if(grade!=='A')node(more,'p','The December 2018 brochure (N61-1637-001-002, p. 2) gives standard maxima of 0.125 °/√h for roll and 0.09 °/√h for pitch and yaw. Superscripts 4 and 5 identify the axes. The family page lists 0.095 °/√h without resolving the discrepancy.');
  link(more,'https://www.honeywellaerospace.com/us/en/products-and-services/products/navigation-and-sensors/inertial-measurement-units/hg1930-inertial-measurement-unit','Honeywell family listing ↗');
  if(grade==='C'){
   node(more,'p','NovAtel confirms these ranges and 100 Hz raw output for its CA50 integration. The ungraded Honeywell web figures of 0.025 °/h and 0.05 mg differ from the CA50 typical gyro instability of 0.25 °/h and acceleration repeatability of 0.5 mg.');
   link(more,'https://hexagondownloads.blob.core.windows.net/public/Novatel/assets/Documents/Papers/OEM-HG1930/OEM-HG1930.pdf#page=2','OEM-HG1930 · CA50 configuration, p. 2 ↗');
  }
 }
 if(i.name==='hg9900')node(more,'p','The available documentation identifies the HG9900 but does not establish the ordering suffix for this estimate.');
 const audit=fold(more,'Model revision and research notes');
 node(audit,'small',r.document.metadata.revision+' · '+r.offering.profile);
 node(audit,'p',r.offering.description);
 if(a)node(audit,'p',a.note);
 for(const text of r.offering.caveats)node(audit,'p',text);
 for(const p of i.part_numbers)if(p.evidence.rationale)node(more,'p',p.number+' · '+p.evidence.rationale);
 for(const rel of i.relationships)node(audit,'p',human(rel.kind)+' · '+rel.target+' · '+rel.evidence.kind+' '+(rel.evidence.rationale||''));
 const source=r.published?.original;
 if(source){
  node(more,'p',[human(source.condition),source.temperature_bounds_c&&source.temperature_bounds_c.join(' to ')+' °C',
   'Walk ('+source.walk_statistic+') · '+source.arw_deg_sqrt_h+' °/√h and '+source.vrw+' '+source.vrw_unit,
   'Bias · '+source.bias_statistic,source.method].filter(Boolean).join(' · '));
  if(source.vrw_unit==='ft/s/√h')node(more,'small','Velocity random walk converts from ft/s/√h to m/s/√h by multiplying by 0.3048.');
 }
 if(a?.part==='470-4959'){
  node(more,'p','Gyro resolution '+gs520.resolution_deg_s+' °/s. Printed acceleration resolution “'+gs520.resolution_as_printed+'” has ambiguous units. Neither value establishes a digital quantization step.');
 }
 if(a)node(more,'button','Export assembly evidence').onclick=()=>download({assemblies,gs520},'cat_imu_engineering_matrix.json');
 const available=fields(r);
 const rest=Object.keys(available).filter(k=>!core.includes(k)||available[k].default==null);
 matrix(more,[r],rest);
 const unknown=rest.filter(k=>available[k].default==null);
 if(unknown.length)node(fold(more,'Undocumented or omitted parameters ('+unknown.length+')'),'p',unknown.map(k=>available[k].description).join(' · '));
 researchNotes(box,i.name);
 if(i.name==='iphone_xr'){
  node(box,'h3','Phone studies');
  node(box,'p','The 13 Pro thesis has inconsistent printed units. The historical iPhone 4 walk convention needs verification. Both remain evidence only.');
  for(const phone of Object.keys(phones.devices))researchNotes(box,phone,phones);
 }
 bibliography(box,d.profiles);
 if(queryState().has('model'))model.scrollIntoView();
}
function familyComparison(box,rows){
 const gyros=rows.map(r=>r.parameters.gyro_range);
 const peak=Math.max(...gyros.map(p=>p.default??0));
 const varies=peak>0&&gyros.some(p=>p.default!=null&&p.default!==peak);
 const walks=['Gyro X','Accel X'];
 const maxima=walks.map(k=>Math.max(...rows.map(r=>r.channels[k].walk??0)));
 const varying=walks.map(k=>new Set(rows.map(r=>r.channels[k].walk)).size>1);
 const labels=['Device','Accel range','Gyro range','Configured rate'];
 labels.push('ARW · °/√h','VRW · m/s/√h',{title:'Compare'});
 const table=tableHead(box,labels,'variants');
 const viewport=table.closest('.scroll');
 viewport.tabIndex=0;viewport.setAttribute('role','region');viewport.setAttribute('aria-label','Hardware variants and noise coefficients');
 for(const r of rows){
  const tr=node(table,'tr','');
  const name=node(tr,'td','');
  anchor(name,displayName(r),deviceUrl(r));
  if(isProxy(r))badge(name,'proxy');
  for(const k of ['accel_range','gyro_range']){
   const p=r.parameters[k],cell=node(tr,'td',quantity(k,p));
   cell.sortKey=p.default;
   if(p.default!=null&&p.evidence!=='published'&&!isProxy(r))badge(cell,p.evidence);
   if(k==='gyro_range'&&varies&&p.default!=null){
    const scale=node(cell,'span','','rangeScale');
    scale.style.width=100*p.default/peak+'%';
   }
  }
  node(tr,'td',rate(r)).sortKey=r.offering.output_hz;
  walks.forEach((k,i)=>{
   const channel=r.channels[k],cell=node(tr,'td','','walkCell');
   cell.sortKey=channel.walk;
   const line=node(cell,'div','','metric');
   if(varying[i]&&maxima[i]>0&&channel.walk!=null){
    const track=node(line,'span','','track');
    node(track,'span','','bar').style.width=(100*channel.walk/maxima[i])+'%';
    node(line,'b',fmt(channel.walk));
   }else line.textContent=fmt(channel.walk);
   if(channel.published_walk!=null&&fmt(channel.published_walk)!==fmt(channel.walk))
    node(cell,'small','Source '+fmt(channel.published_walk));
   if(!isProxy(r)&&['assumed','estimate'].includes(r.offering.noise_evidence))badge(cell,r.offering.noise_evidence);
  });
  compareLink(node(tr,'td',''),r,'Add');
 }
 const note=node(box,'small','Baseline X axis · ');
 guideLink(note,'Angular and velocity random walk','allan');
 note.append(' are configured values. Source values appear where they differ. Bars use separate linear scales from zero to each column maximum.');

}
function collection(box,rows,isFamily){
 box.classList.add('collection');
 const first=rows[0],intro=section(box);
 crumbs(intro,isFamily?[[maker(first),makerUrl(first)]]:[]);
 node(intro,'h1',isFamily?familyName(first):maker(first));
 node(intro,'p',countLabel(rows.length,'device')+' · '+countLabel(countProfiles(rows),'error profile')+' · '+(isFamily?'Hardware variants and baseline configurations':'Cataloged hardware and baseline configurations'),'lead');
 if(isFamily){
  const ranges=['gyro_range','accel_range'].map(k=>[...new Set(rows.map(r=>r.parameters[k].default).filter(v=>v!=null).sort((a,b)=>a-b).map(rangeLabel))]);
  const differences=[];
  if(ranges[0].length>1)differences.push('gyro ranges of '+ranges[0].map(v=>'±'+v+' °/s').join(', '));
  if(ranges[1].length>1)differences.push('accelerometer ranges of '+ranges[1].map(v=>'±'+v+' g').join(', '));
  if(differences.length)node(intro,'p','The variants include '+differences.join(' and ')+'.');
  if(family(first)==='trimble_earthworks'){
   node(intro,'p','GS520 proxy · Only the GS520 has documented ranges here. The GS510 and EC520 borrow its ranges and output rate with clipping disabled. All three share noise assumptions.','warn');
  }else proxyNote(intro,rows);
  const common=node(intro,'div','','stats');
  for(const k of ['accel_range','gyro_range','output_rate','arw','vrw']){
   const p=fields(first)[k];
   if(p?.default!=null&&rows.every(r=>{
    const other=fields(r)[k];
    return other?.evidence===p.evidence&&JSON.stringify(other.default)===JSON.stringify(p.default);
   })){
    statistic(common,k==='output_rate'?'Configured rate':['arw','vrw'].includes(k)?'Configured '+k.toUpperCase():p.description,k==='output_rate'?rate(first):quantity(k,p),isProxy(first)?'proxy':null);
   }
  }
  node(intro,'h3','Hardware variants and configured noise');
  familyComparison(intro,rows);
  if(family(first)==='hg1930'){
   node(intro,'p','These suffixes identify performance grades. The standard BA50 and CA50 walk limits coincide, while their published bias limits differ. The two white-noise profiles cannot reproduce that bias difference.');
   anchor(intro,'Compare standard limits →','#/compare/'+rows.map(r=>record(r).profiles.find(p=>p.offering.profile==='standard')).map(selectionId).join('/'));
  }
  const modeled=rows.filter(r=>r.preview_y.some(y=>y>0));
  if(modeled.length>1){
   node(intro,'h3','Gyroscope Allan deviation');
   node(intro,'small','X axis · baseline models. Shared predictions use identical analytical contributions. '+(rows.some(isProxy)?'Includes proxy values.':''));
   if(new Set(modeled.map(coverageLabel)).size>1)node(intro,'small','Model coverage varies. A lower curve can reflect omitted bias dynamics.');
   else node(intro,'small',coverageLabel(modeled[0]));
   previewChart(node(intro,'figure',''),modeled);
  }

 }else{
  const limits=node(intro,'div','','stats specs');
  for(const k of ['gyro_range','accel_range','output_rate']){
   const params=rows.map(r=>r.parameters[k]).filter(p=>p.default!=null);
   if(!params.length)continue;
   const values=params.map(p=>p.default);
   const lo=Math.min(...values),hi=Math.max(...values);
   const sign=k==='output_rate'?'':'±';
   const evidence=[...new Set(params.map(p=>human(p.evidence)))].join(' / ');
   statistic(limits,(k==='output_rate'?'Configured rate':params[0].description)+' · '+evidence,
    sign+rangeLabel(lo)+(lo===hi?'':' to '+sign+rangeLabel(hi))+' '+params[0].unit);
  }
  const links=node(intro,'div','','links');
  for(const g of groups(rows,family))anchor(links,familyName(g[0])+' ('+g.length+')',familyUrl(g[0]));
  proxyNote(intro,rows);
  directory(intro,rows);
 }
 if(!isFamily&&!rows.every(isProxy)&&rows.some(r=>['Gyro X','Accel X'].some(k=>r.channels[k].walk!==first.channels[k].walk)))walkRanges(section(box,'Configured noise'),rows,true);
 bibliography(box,rows.flatMap(r=>record(r).profiles),rows.length>1);
}
const queryState=()=>new URLSearchParams(location.hash.split('?')[1]);
function withView(url,diff=false){
 const [base,query]=url.split('?');
 const args=new URLSearchParams(query);
 if(diff)args.set('diff','1');
 if(plotView!=='Gyro X')args.set('view',plotView);
 return base+(args.size?'?'+args:'');
}
const selectionId=r=>enc(r.identity.name)+'~'+enc(r.offering.profile);
let comparisonRows=[],lastComparison='#/compare';
function compareLink(box,r,label){
 const existing=comparisonRows.includes(r);
 const next=existing?comparisonRows:[...comparisonRows.slice(0,3),r];
 const full=!existing&&comparisonRows.length===4;
 const a=anchor(box,full?'Replace fourth':existing?'In comparison':label,'#/compare/'+next.map(selectionId).join('/'));
 a.onclick=()=>{a.href=withView(a.hash.split('?')[0])};
 a.setAttribute('aria-label',a.textContent+' · '+displayName(r)+' · '+labelFor(r));
}
function chooseDevice(box,rows,index,update){
 const dialog=node(box,'dialog','','chooser');
 dialog.setAttribute('aria-label','Choose a sensor profile');
 const head=node(dialog,'div','','row');
 node(head,'h2',index===rows.length?'Add to comparison':'Change device');
 node(head,'button','Close').onclick=()=>dialog.close();
 const field=node(dialog,'input','');
 field.type='search';field.placeholder='Device, part number, family or manufacturer';
 field.setAttribute('aria-label','Search comparison devices');
 const list=node(dialog,'div','','matches');
 function search(){
  list.replaceChildren();
  const used=rows.filter((r,i)=>i!==index);
  for(const r of catalog.filter(r=>matchesText(r,field.value))){
   const available=record(r).profiles.filter(p=>!used.includes(p));
   if(!available.length)continue;
   const choice=available.includes(r)?r:available[0];
   const button=node(list,'button','');
   node(button,'strong',displayName(r)+' · '+labelFor(choice));
   node(button,'small',[maker(r),...r.identity.part_numbers.map(p=>p.number)].join(' · '));
   button.onclick=()=>{
    const next=rows.slice();next[index]=choice;
    dialog.close();update(next);
   };
  }
  if(!list.childElementCount)node(list,'p','No matching profiles available.');
 }
 field.oninput=search;
 field.onkeydown=e=>{
  if(e.key==='Enter'){e.preventDefault();list.querySelector('button')?.click()}
  if(e.key==='ArrowDown'){e.preventDefault();list.querySelector('button')?.focus()}
 };
 dialog.onclose=()=>dialog.remove();
 search();dialog.showModal();field.focus();
}
function comparison(box,ids){
 box.classList.add('comparison');
 const rows=[...new Set(ids.map(id=>{
  const [name,profile='nominal']=id.split('~');
  return records.get(name)?.profiles.find(p=>p.offering.profile===profile);
 }).filter(Boolean))].slice(0,4);
 if(!rows.length)rows.push(...(comparisonRows.length?comparisonRows:hardware.slice(0,2)));
 comparisonRows=rows;
 const intro=section(box),heading=node(intro,'div','','row');
 node(heading,'h1','Compare sensors');
 const tools=node(heading,'div','','controls');
 node(tools,'small',rows.length+' of 4 profiles');
 const check=node(node(tools,'label','Show differences only'),'input','');
 check.type='checkbox';check.checked=queryState().has('diff');
 function update(next,replace=false){
  const url=withView('#/compare/'+next.map(selectionId).join('/'),check.checked);
  lastComparison=url;
  if(replace)history.replaceState(null,'',url);else location.hash=url;
 }
 update(rows,true);
 if(rows.length<4)node(tools,'button','Add device').onclick=()=>chooseDevice(box,rows,rows.length,update);
 node(intro,'small','A dash means unavailable. Differences include evidence and unrounded values. Estimates and proxy inputs cannot establish hardware rankings.');
 proxyNote(intro,rows);
 const scroll=node(intro,'div','','compareScroll');
 scroll.tabIndex=0;scroll.setAttribute('role','region');scroll.setAttribute('aria-label','Comparison by profile');
 const table=node(scroll,'table','','compareTable');
 table.setAttribute('aria-label','Selected devices and error profiles');
 table.style.minWidth=(178+rows.length*205)+'px';
 const head=node(node(table,'thead',''),'tr','');
 node(head,'th','Parameter').scope='col';
 rows.forEach((r,i)=>{
  const th=node(head,'th','');th.scope='col';
  node(th,'small',maker(r));
  const pick=node(th,'button',displayName(r)+' ▾','choose');
  pick.setAttribute('aria-label','Change device '+(i+1)+' · '+displayName(r));
  pick.onclick=()=>chooseDevice(box,rows,i,update);
  const options=record(r).profiles.filter(p=>p===r||!rows.includes(p));
  if(options.length>1){
   const select=selectControl(th,'Profile',options.map(labelFor),labelFor(r),v=>{
    const next=rows.slice();next[i]=options.find(p=>labelFor(p)===v);update(next);
   });
   select.setAttribute('aria-label','Profile '+(i+1)+' · '+displayName(r));
  }else node(th,'small',labelFor(r));
  const links=node(th,'div','','links');
  const view=anchor(links,'View device ↗',deviceUrl(r));
  view.onclick=()=>{view.href=withView(deviceUrl(r))};
  if(rows.length>1){
   const remove=node(links,'button','Remove');
   remove.setAttribute('aria-label','Remove '+displayName(r)+' · '+labelFor(r));
   remove.onclick=()=>update(rows.filter((p,j)=>j!==i));
  }
 });
 const extra=[...new Set(rows.flatMap(r=>Object.keys(fields(r))))].filter(k=>!mainSpecs.includes(k)&&!core.includes(k));
 const sections=[['Hardware and configured rate',mainSpecs],['Configured error characteristics',core.slice(0,4)],['Detailed parameters',[...core.slice(4),...extra]]];
 const empty=node(intro,'p','No differences in the displayed specifications or evidence.');
 function fill(){
  table.querySelectorAll('tbody').forEach(b=>b.remove());
  for(const [title,keys] of sections)matrix(table,rows,keys,title,check.checked);
  empty.hidden=!!table.tBodies.length;
 }
 check.disabled=rows.length===1;
 check.onchange=()=>{update(rows,true);fill()};
 fill();
 const response=section(box,'Model response');
 const {owner}=plotIdentity(rows,plotView);
 for(const group of groups(rows,coverageLabel)){
  const names=group.length===rows.length?'':group.map(owner).join(', ');
  node(response,'small',joinLabel(names,coverageLabel(group[0])));
 }
 plotPanel(response,rows);
}
function methodology(box,target){
 const {actions,paper,evidence}=readingGuide(box);
 box=paper;
 box.classList.add('prose');
 node(box,'p','Selected passages from IMU Error Model. Equation numbers refer to the full paper, which includes the derivations, diagrams and verification criteria.','lead');
 const pdf=el('paper-pdf').textContent.trim();
 if(pdf){
  const a=anchor(actions,'Read the specification · PDF','data:application/pdf;base64,'+pdf,'button');
  a.download='imu_error_model.pdf';
 }else{
  link(box,'https://github.com/sheepfling/IMU-Error-model/blob/main/docs/imu_error_model.tex','Paper source · LaTeX ↗');
 }
 const toc=node(box,'ol','','paper-index');
 const article=node(box,'article','');
 article.append(el('paper').content.cloneNode(true));
 for(const math of article.querySelectorAll('math[display=block]')){
  const wrap=document.createElement('span');
  wrap.className='formula';math.replaceWith(wrap);wrap.append(math);
 }
 const refs=article.querySelector('#bibliography');
 if(refs){
  const heading=document.createElement('h2');
  heading.id=refs.id;heading.textContent=refs.textContent;refs.replaceWith(heading);
 }
 for(const h of article.querySelectorAll('h2')){
  anchor(node(toc,'li',''),h.textContent,'#/methodology/'+h.id);
  const eq=h.dataset.equations;
  if(eq)node(h,'small',(eq.includes('–')?'Equations ':'Equation ')+eq);
  if(h.id==='estimator-used-by-the-analysis-examples'){
   const note=node(article,'p','The paper uses non-overlapping blocks. The catalog plots use the overlapping option, advancing the starting point by one sample for each pair of adjacent averages. The two estimates can differ on a finite record.','explain');
   h.after(note);
  }
 }

 // Present the same generated MathML at the point of use, without a second equation source.
 const reading={frames:'rotation-convention',transfer:'scale-factor-and-radial-nonlinearity',
  thermal:'thermal-state',signals:'white-rate-noise-and-sample-time-scaling',electronics:'saturation-and-quantization',
  analysis:'addition-of-independent-allan-variances',growth:'constant-bias-approximations'};
 for(const [id,source] of Object.entries(reading)){
  const figure=el(id),heading=article.querySelector('#'+source);
  if(!figure||!heading)continue;
  const block=fold(figure.parentNode,'Paper equations · '+heading.firstChild.textContent);
  for(let item=heading.nextElementSibling;item&&item.tagName!=='H2';item=item.nextElementSibling){
   if(item.matches('p,.formula'))block.append(item.cloneNode(true));
  }
  if(block.querySelector('math'))figure.before(block);else block.remove();
 }
 box=evidence;
 const table=tableHead(box,['Evidence','Meaning']);
 for(const [kind,text] of Object.entries({published:'Stated in manufacturer documentation.',reported:'Recorded in supporting documentation.',derived:'Calculated from inputs. Check their provenance.',inferred:'Supported indirectly.',proxy:'Borrowed from another device.',assumed:'Engineering assumption.',estimate:'Model estimate with limited evidence.',unknown:'Insufficient evidence.',conflict:'Sources disagree.'})){
  const tr=node(table,'tr','');badge(node(tr,'td',''),kind);node(tr,'td',text);
 }
 if(target)scrollGuide(target);
}
function scrollGuide(id){
 const target=el(id);
 if(!target||!main.contains(target))return;
 if(!matchMedia('(min-width: 960px)').matches)main.querySelector('.contents').open=false;
 target.tabIndex=-1;target.focus({preventScroll:true});target.scrollIntoView();
}
let lastRoute;
function render(){
 const [route,...parts]=(location.hash||'#'+document.documentElement.dataset.start).split('?')[0].replace(/^#\/?/,'').split('/').map(decodeURIComponent);
 if(route==='methodology'&&lastRoute===route){
  if(parts[0])scrollGuide(parts[0]);else window.scrollTo(0,0);
  return;
 }
 if(lastRoute==='compare'&&route!=='compare'&&comparisonRows.length){
  document.querySelector('nav a[href^="#/compare"]').href=lastComparison;
 }
 disposePlots();
 const view=queryState().get('view');
 plotView=/^(Gyro|Accel) (X|Y|Z|XYZ)$/.test(view)?view:'Gyro X';
 lastRoute=route;
 const active=['compare','methodology'].includes(route)?route:'catalog';
 for(const a of document.querySelectorAll('nav a')){
  if(a.hash.split('/')[1]===active)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
 }
 main.replaceChildren();main.focus({preventScroll:true});window.scrollTo(0,0);
 const box=node(main,'div','','wrap');
 if(route==='compare')comparison(box,parts);
 else if(route==='methodology')methodology(box,parts[0]);
 else if(route==='device'&&records.has(parts[0])){
  const d=records.get(parts[0]);devicePage(box,d.profiles.find(r=>r.offering.profile===parts[1])||baseline(d));
 }else if(route==='catalog'&&parts.length){
  const rows=hardware.filter(r=>maker(r)===parts[0]&&(!parts[1]||family(r)===parts[1]));
  if(rows.length===1){
   history.replaceState(null,'',deviceUrl(rows[0]));
   devicePage(box,rows[0]);
  }else if(rows.length)collection(box,rows,parts.length>1);else home();
 }else home();
 document.title=main.querySelector('h1').textContent+' · IMU Error Model Catalog';
}
window.addEventListener('hashchange',render);
render();
