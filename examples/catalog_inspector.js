const countLabel=(n,label)=>n+' '+label+(n===1?'':'s');
function human(s){
 if(!s)return 'Unknown';
 if(/^(adis|hg|icm)\d/.test(s))return s.replace(/^[a-z]+/,m=>m.toUpperCase());
 if(/^cat_\d{7}$/.test(s))return 'Cat '+s.slice(4,7)+'-'+s.slice(7);
 if(s==='sbg_pulse')return 'SBG Pulse';
 return s.charAt(0).toUpperCase()+s.slice(1).replaceAll('_',' ');
}
const assembly=r=>assemblies.find(a=>r.identity.part_numbers.some(p=>p.issuer==='Caterpillar'&&p.number===a.part));
const displayName=r=>r.identity.name.startsWith('cat_')?human(r.identity.name):
 r.identity.name==='human'?'Human vestibular model':r.identity.name==='iphone_like'?'iPhone-like model':
 r.identity.name.startsWith('trimble_')?r.identity.aliases[0]:
 r.identity.model_name.startsWith('SBG_')?r.identity.aliases[0]:r.identity.model_name.replaceAll('_',' ');
const rate=r=>r.offering.output_hz>=1000?fmt(r.offering.output_hz/1000)+' kHz':fmt(r.offering.output_hz)+' Hz';
const badge=(box,kind)=>node(box,'span',human(kind),'badge '+kind);
function fields(r){
 const result={...r.parameters};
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
   if(spec[id]!=null)add(id,title,spec[id],unit,url,id==='vrw_m_s_sqrt_h'&&spec.original?.vrw_unit==='ft/s/√h'?'derived':'published');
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
 add('gyro_repeat','Gyro bias repeatability',spec?.gyro_repeatability_deg_s,'°/s',url,spec?.original?'derived':'published');
 add('accel_repeat','Accel bias repeatability',spec?.accel_repeatability_mg,'mg',url);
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
function controlsPanel(parent,d){
 const base=baseline(d),controls=Object.entries(d.controls);
 const tools=node(parent,'div','','links'),box=node(parent,'div','','sliders');
 const sliders=[],outputs=[];
 let seed=-1,doc;
 const status=node(parent,'p',''),summary=node(parent,'small','');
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
  const accel=doc.accelerometer,gyro=doc.gyroscope,gravity=9.80665;
  const change=axis=>axis.bias_std*Math.sqrt(-2*Math.expm1(-60/axis.bias_correlation_time));
  const gain=(1+accel.scale_factor)*(1+accel.nonlinear_factor*(gravity/accel.measurement_range)**2);
  const pair=(x,y)=>fmt(x)+' m/s² and '+fmt(y*180/Math.PI)+' °/s';
  const factor=1/Math.sqrt(doc.sample_period_s);
  summary.textContent='White noise σ per sample · '+pair(a*factor,gyro.white_noise_density*factor)+
   ' · Startup σ · '+pair(accel.turn_on_bias_std,gyro.turn_on_bias_std)+
   ' · 60 s bias change σ · '+pair(change(accel),change(gyro))+' · +1 g gain error · '+fmt(gravity*(gain-1))+' m/s²';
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
 node(parent,'small','This adjustment previews white noise and exports a separate configuration. The plots above use the selected saved scenario.');
 preview();
}

const main=el('main'),enc=encodeURIComponent;
const family=r=>r.identity.family;
const familyName=r=>family(r)==='icm42688p'?'ICM-42688-P':family(r)==='sbg_pulse'?'Pulse series':family(r)==='trimble_earthworks'?'Earthworks':human(family(r));
const byName=(a,b)=>a.localeCompare(b,'en',{numeric:true});
const catalog=devices.map(baseline).sort((a,b)=>byName(maker(a),maker(b))||byName(displayName(a),displayName(b)));
const hardware=catalog.filter(r=>r.identity.kind==='hardware');
const references=catalog.filter(r=>r.identity.kind!=='hardware');
const isProxy=r=>r.parameters.accel_range.evidence==='proxy'||r.parameters.output_rate.evidence==='proxy';
const deviceUrl=r=>'#/device/'+enc(r.identity.name)+(r.offering.profile==='nominal'?'':'/'+enc(r.offering.profile));
const makerUrl=r=>'#/catalog/'+enc(maker(r));
const familyUrl=r=>makerUrl(r)+'/'+enc(family(r));
const labelFor=r=>r.offering.requires_seed?'Device draw · seed '+r.seed:record(r).seeds_si.length?human(r.offering.profile):profileLabel(r);
const quantity=(k,p)=>p?.default==null?'—':(/^(gyro|accel)_range$/.test(k)?'±':'')+valueText(p);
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
function tableHead(box,labels,cls=''){
 const table=node(node(box,'div','','scroll'),'table','',cls);
 const row=node(node(table,'thead',''),'tr','');
 for(const label of labels)node(row,'th',label).scope='col';
 return node(table,'tbody','');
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
 node(box,'p','GS520 proxy · Device-specific ranges and timing are unverified for rows marked Proxy. The shared noise assumptions do not represent independent measurements.','warn');
}
function directory(box,rows){
 const list=tableHead(box,['Device','Manufacturer / vendor','Accel range','Gyro range','Configured rate','Profiles'],'list');
 for(const r of rows){
  const tr=node(list,'tr',''),name=node(tr,'td','');
  const a=anchor(name,displayName(r),deviceUrl(r));
  tr.onclick=e=>{if(!e.target.closest('a')&&!window.getSelection().toString())a.click()};
  node(tr,'td',maker(r));
  for(const k of ['accel_range','gyro_range','output_rate']){
   const p=r.parameters[k],td=node(tr,'td',k==='output_rate'?rate(r):quantity(k,p));
   if(!['published','derived'].includes(p.evidence)&&p.default!=null)badge(td,p.evidence).style.display='block';
  }
  node(tr,'td',countLabel(record(r).profiles.length,'profile'));
 }
}
function searchDirectory(box){
 const form=node(box,'div','','filters');
 const q=node(form,'input','');q.type='search';q.id='query';q.placeholder='Search devices, aliases or part numbers';q.setAttribute('aria-label',q.placeholder);
 function filter(label,values){
  const s=node(form,'select','');s.setAttribute('aria-label',label);s.add(new Option(label,''));
  for(const v of [...new Set(values)].sort(byName))s.add(new Option(v,v));
  return s;
 }
 const vendor=filter('All manufacturers / vendors',hardware.map(maker));
 const group=filter('All families',hardware.map(familyName));
 const out=node(box,'div','');
 const params=new URLSearchParams(location.hash.split('?')[1]);
 q.value=params.get('q')||'';vendor.value=params.get('vendor')||'';group.value=params.get('family')||'';
 function show(){
  out.replaceChildren();
  const matches=catalog.filter(r=>{
   const i=r.identity;
   const terms=[displayName(r),i.model_name,i.name,maker(r),i.vendor,i.family,familyName(r),...i.aliases,...i.part_numbers.flatMap(p=>[p.issuer,p.number]),...r.document.metadata.tags];
   return (!vendor.value||maker(r)===vendor.value)&&(!group.value||familyName(r)===group.value)&&
    terms.some(t=>normalize(t||'').includes(normalize(q.value)));
  });
  const physical=matches.filter(r=>hardware.includes(r)),other=matches.filter(r=>references.includes(r));
  const status=node(out,'small',countLabel(physical.length,'physical device')+' · '+countLabel(other.length,'reference model'));
  status.setAttribute('aria-live','polite');
  if(physical.length)directory(out,physical);
  if(other.length){
   const line=node(out,'div','','links');node(line,'strong','Reference models');
   other.forEach(r=>anchor(line,displayName(r),deviceUrl(r)));
  }
  if(!matches.length)node(out,'p','No matches. Try removing a filter or using a shorter part number.');
 }
 form.oninput=()=>{
  const query=new URLSearchParams();
  for(const [k,v] of [['q',q.value],['vendor',vendor.value],['family',group.value]])if(v)query.set(k,v);
  history.replaceState(null,'','#/catalog'+(query.size?'?'+query:''));
  show();
 };
 show();
}
function feature(box){
 const rows=['ADIS16470','ADIS16475-1','sbg_pulse_80'].map(id=>records.get(id)).filter(Boolean).map(baseline);
 if(!rows.length)return;
 const fig=node(box,'figure','');
 node(fig,'h3','Gyroscope Allan deviation');
 node(fig,'small',(rows[0].curves?'Stationary simulation':'Analytical white noise')+' · X axis · log scales');
 const curves=rows.map(r=>series(r,'Allan deviation',0).lines[0]);
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('viewBox','0 0 510 238');svg.setAttribute('role','img');
 svg.setAttribute('aria-label','Baseline gyro X deviation in degrees per second versus averaging time in seconds');
 fig.append(svg);
 function shape(tag,attrs,text=''){
  const e=document.createElementNS(svg.namespaceURI,tag);
  for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
  e.textContent=text;svg.append(e);
 }
 function axis(key,from,to){
  const values=curves.flatMap(l=>l[key]).map(Math.log10);
  const lo=Math.min(...values),hi=Math.max(...values);
  const pos=v=>from+(to-from)*(Math.log10(v)-lo)/(hi-lo);
  for(let n=Math.ceil(lo);n<=hi;n++){
   const v=10**n,x=key==='x'?pos(v):55,y=key==='y'?pos(v):210;
   shape('path',{d:key==='x'?'M'+x+' 20V195':'M62 '+y+'H482',stroke:'#cdddda'});
   shape('text',{x,y:y+4,'text-anchor':key==='x'?'middle':'end','font-size':13,fill:'#486170'},fmt(v));
  }
  return pos;
 }
 const x=axis('x',62,482),y=axis('y',195,20);
 shape('text',{x:12,y:15,'font-size':13,fill:'#486170'},'°/s');
 shape('text',{x:214,y:234,'font-size':13,fill:'#486170'},'Averaging time (s)');
 const legend=node(fig,'figcaption','','links');
 curves.forEach((l,i)=>{
  const points=l.x.map((v,j)=>[x(v),y(l.y[j])]);
  shape('polyline',{points:points.join(' '),stroke:colors[i],fill:'none','stroke-width':2.4});
  for(const [cx,cy] of points)shape('circle',{cx,cy,r:2.8,fill:colors[i]});
  anchor(legend,'━ '+displayName(rows[i]),deviceUrl(rows[i])).style.color=colors[i];
 });
}
function walkRanges(box,rows,individual){
 const grid=node(box,'div','','grid');
 const sets=individual?rows.map(r=>[r]):groups(rows,family).filter(g=>g.length>1);
 for(const axis of [0,3]){
  const figure=node(grid,'figure','');
  node(figure,'h3',axis?'Velocity random walk · m/s/√h':'Angular random walk · °/√h');
  const values=sets.flatMap(g=>g.map(r=>walk(r,axis).configured)).filter(v=>v>0);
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
   const numbers=g.map(p=>walk(p,axis).configured);
   const a=Math.min(...numbers),b=Math.max(...numbers);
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

// Preserve document identity across model choices and manufacturer listings.
function bibliography(box,rows,shared=false){
 const docs=new Map();
 for(const r of rows){
  for(const c of r.citations){
   const url=c.source.url;
   if(!docs.has(url))docs.set(url,{c,devices:new Set(),claims:new Set(),editions:new Set()});
   const entry=docs.get(url);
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
 filtered.forEach(({c,devices,claims,editions},index)=>{
  const item=node(refs,'article','');item.id='ref-'+(index+1);
  const u=new URL(c.source.url),name=decodeURIComponent(u.pathname.split('/').filter(Boolean).pop()||u.hostname);
  node(item,'strong','['+(index+1)+'] '+role(c)+' · '+name);
  if(c.inspection?.edition)editions.add(c.inspection.edition);
  node(item,'small',[u.hostname,...editions,'Reviewed '+c.source.date,c.timestamp?'Captured '+c.timestamp.slice(0,10):'No dated capture',shared?countLabel(devices.size,'device'):''].filter(Boolean).join(' · '));
  if(c.inspection?.warning)node(item,'p',c.inspection.warning,'warn');
  const bar=node(item,'div','','links');
  historical(bar,c);link(bar,c.source.url,'Live source ↗');
  if(c.history)link(bar,c.history,'Archive history ↗');
  const meta=fold(item,'Citation details');
  node(meta,'small',[...claims].join(' · '));
  if(c.public_check)node(meta,'small',c.public_check.result+' · '+c.public_check.checked_on);
  node(meta,'code',c.source.url);
  if(c.inspection)node(meta,'small','Inspected '+c.inspection.inspected_on+' · SHA-256 '+c.inspection.sha256);
 });
}
function evidenceCell(td,r,k,p,numbered){
 td.append(quantity(k,p));
 if(p?.default==null)return;
 const details=node(td,'details','');
 const summary=node(details,'summary','');
 const assumptions=['arw','vrw'].includes(k)&&['assumed','estimate'].includes(r.offering.noise_evidence);
 badge(summary,p.evidence).textContent=human(p.evidence)+(assumptions?' from estimate':'');
 if(p.evidence==='proxy')node(details,'small','GS520 proxy. Device value unverified.');
 if(p.evidence==='estimate'||p.evidence==='assumed')node(details,'small','Engineering assumption. Sources provide context only.');
 if(k==='arw'||k==='vrw')node(details,'small','Configured density × 60 in matching rate units.');
 if(p.distribution)node(details,'small',human(p.distribution)+(p.minimum!=null?' · '+fmt(p.minimum)+' – '+fmt(p.maximum)+' '+p.unit:''));
 const deps=p.dependencies||[];
 if(deps.length)node(details,'small','Depends on '+deps.join(', '));
 const urls=new Set((p.sources?.length?p.sources:deps.flatMap(id=>r.parameters[id]?.sources||[])).map(s=>s.url));
 if(isProxy(r)&&p.evidence==='proxy')urls.delete(assembly(r)?.source);
 const docs=[...new Set(record(r).profiles.flatMap(v=>v.citations.map(c=>c.source.url)))];
 const links=node(details,'div','','links');
 if(numbered){
  for(const url of urls){
   const n=docs.indexOf(url)+1;
   if(n)node(links,'button','['+n+']').onclick=()=>{const ref=el('ref-'+n);ref.tabIndex=-1;ref.focus();ref.scrollIntoView()};
  }
 }
 if(!links.childElementCount)node(links,'small',numbered?'No specific citation attached.':'See the device references.');
}
const core=['arw','vrw','gyro_noise','accel_noise','gyro_stability','accel_stability','gyro_start','accel_start','gyro_bias','accel_bias','gyro_scale','accel_scale','scale','gyro_quant','accel_quant'];
const mainSpecs=['accel_range','gyro_range','output_rate','interface','temperature','voltage'];
function matrix(box,rows,keys){
 const maps=rows.map(fields),visible=[];
 for(const k of keys){
  const params=maps.map(m=>m[k]),p=params.find(Boolean);
  if(!p)continue;
  if(params.some(v=>v?.default!=null))visible.push([k,p.description,params]);
 }
 if(visible.length){
  const table=tableHead(box,rows.length===1?['Parameter','Value','Evidence']:['Parameter',...rows.map(r=>displayName(r)+' · '+labelFor(r))]);
  for(const [k,description,params] of visible){
   const tr=node(table,'tr','');
   node(tr,'td',k==='output_rate'?'Configured rate':description);
   params.forEach((p,i)=>{
    const cell=node(tr,'td','');
    evidenceCell(cell,rows[i],k,p,rows.length===1);
    if(rows.length===1){
     const td=node(tr,'td','');
     if(cell.lastElementChild)td.append(cell.lastElementChild);
    }
   });
  }
 }

}
function profileSelect(box,r,action){
 const d=record(r),options=d.profiles;
 if(options.length===1){node(box,'strong',labelFor(r));return}
 const label=d.seeds_si.length?'Scenario or draw':r.offering.condition?'Measurement condition':'Noise model';
 selectControl(box,label,options.map(labelFor),labelFor(r),v=>action(options.find(p=>labelFor(p)===v)));
}
function advanced(box,r){
 const detail=fold(box,'Simulation settings and qualification');
 const cfg=r.document;
 node(detail,'p','Clipping · accelerometer '+(cfg.accelerometer.apply_clipping?'on':'off')+' · gyroscope '+(cfg.gyroscope.apply_clipping?'on':'off'));
 if(r.curves)node(detail,'p',r.curves.samples+' samples · '+fmt(r.curves.samples*cfg.sample_period_s)+' s · measurement seed '+r.curves.seed);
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
function devicePage(box,r){
 const d=record(r),i=d.identity,a=assembly(r),base=baseline(d);
 const intro=section(box);
 crumbs(intro,hardware.includes(base)?[[maker(r),makerUrl(r)],...(familyName(r)===displayName(r)?[]:[[familyName(r),familyUrl(r)]])]:[['Reference models']]);
 const row=node(intro,'div','','row');
 node(row,'h1',displayName(r));
 anchor(row,'Compare →','#/compare/'+selectionId(r),'button');
 if(a&&a.application!==displayName(r))node(intro,'p',a.application,'lead');
 if(i.part_numbers.length){
  const ids=node(intro,'div','','links');
  for(const p of i.part_numbers){
   if(displayName(r)==='Cat '+p.number)continue;
   const part=node(ids,'span',p.issuer+' '+p.number+' ');
   badge(part,p.evidence.kind);
  }
 }
 rangeVariants(intro,r);
 proxyNote(intro,[r]);
 const warnings=new Set(r.offering.caveats.length?r.offering.caveats:r.citations.map(c=>c.inspection?.warning).filter(Boolean));
 if(warnings.size)node(intro,'p',[...warnings].join(' '),'warn');
 const specs=node(intro,'div','','stats specs'),values=fields(base);
 for(const k of mainSpecs){
  const p=values[k];
  if(p.default==null){if(k.endsWith('_range'))statistic(specs,p.description,'Undocumented');continue}
  statistic(specs,k==='output_rate'?'Configured rate':p.description,k==='output_rate'?rate(base):quantity(k,p),p.evidence);
 }
 if(a)node(intro,'small',a.note);
 const model=section(box,'Error characterization');model.id='model';
 const controls=node(model,'div','','controls');
 profileSelect(controls,r,p=>{location.hash=deviceUrl(p)+'?model'});
 node(controls,'button','Export profile JSON','primary').onclick=()=>download(r.document,i.name+'-'+r.offering.profile+'.json');
 if(!d.seeds_si.length)node(model,'p',r.offering.description.replaceAll('_',' '));
 methodGuide(model,r);
 if(r.offering.white_noise_only)node(model,'small','White noise only. Published stability values are context for this profile. Drift and startup errors are omitted.');
 node(model,'small','Axis-specific values follow X / Y / Z order. Select an evidence label for its basis.');
 matrix(model,[r],core);
 const plots=section(box,'Model response');
 plotPanel(plots,[r]);advanced(plots,r);
 const more=section(box,'Detailed specifications');
 node(more,'small','Model revision · '+r.document.metadata.revision+' · '+r.offering.profile);
 for(const p of i.part_numbers)if(p.evidence.rationale)node(more,'p',p.number+' · '+p.evidence.rationale);
 for(const rel of i.relationships)node(more,'p',human(rel.kind)+' · '+rel.target+' · '+rel.evidence.kind+' '+(rel.evidence.rationale||''));
 const source=r.published?.original;
 if(source){
  node(more,'p',[human(source.condition),source.temperature_bounds_c&&source.temperature_bounds_c.join(' to ')+' °C',
   'Walk ('+source.walk_statistic+') · '+source.arw_deg_sqrt_h+' °/√h and '+source.vrw+' '+source.vrw_unit,
   'Bias · '+source.bias_statistic,source.method,source.calibration].filter(Boolean).join(' · '));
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
 bibliography(box,d.profiles);
 if(location.hash.endsWith('?model'))model.scrollIntoView();
}
function collection(box,rows,isFamily){
 const first=rows[0],intro=section(box);
 crumbs(intro,isFamily?[[maker(first),makerUrl(first)]]:[]);
 node(intro,'h1',isFamily?familyName(first):maker(first));
 node(intro,'p',countLabel(rows.length,'device')+' · '+countLabel(countProfiles(rows),'error profile')+' · '+(isFamily?'Hardware variants and baseline configurations':'Cataloged hardware and baseline configurations'),'lead');
 const limits=node(intro,'div','','stats specs');
 for(const k of ['gyro_range','accel_range','output_rate']){
  const params=rows.map(r=>r.parameters[k]).filter(p=>p.default!=null);
  if(!params.length)continue;
  const values=params.map(p=>p.default);
  const lo=Math.min(...values),hi=Math.max(...values);
  const sign=k==='output_rate'?'':'±';
  const evidence=[...new Set(params.map(p=>human(p.evidence)))].join(' / ');
  statistic(limits,(k==='output_rate'?'Configured rate':params[0].description)+' · '+evidence,
   sign+fmt(lo)+(lo===hi?'':' to '+sign+fmt(hi))+' '+params[0].unit);
 }
 if(!isFamily){
  const links=node(intro,'div','','links');
  for(const g of groups(rows,family))anchor(links,familyName(g[0])+' ('+g.length+')',familyUrl(g[0]));
 }
 proxyNote(intro,rows);
 directory(intro,rows);
 if(rows.length>1)walkRanges(section(box,'Configured noise'),rows,true);
 bibliography(box,rows.flatMap(r=>record(r).profiles),rows.length>1);
}
const selectionId=r=>enc(r.identity.name)+'~'+enc(r.offering.profile);
function comparison(box,ids){
 const rows=ids.slice(0,4).map(id=>{
  const [name,profile]=id.split('~');
  return records.get(name)?.profiles.find(p=>p.offering.profile===profile);
 }).filter(Boolean);
 if(!rows.length)rows.push(hardware[0]);
 if(rows.length===1)rows.push(hardware.find(r=>family(r)===family(rows[0])&&r!==baseline(record(rows[0])))||hardware.find(r=>r!==baseline(record(rows[0]))));
 const intro=section(box,'');
 node(intro,'h1','Compare sensors');
 node(intro,'p','Choose up to four devices or compare several profiles of one device. Values describe the selected configurations. A dash marks missing data.');
 function update(next){location.hash='#/compare/'+next.map(selectionId).join('/')}
 rows.forEach((r,i)=>{
  const line=node(intro,'div','','pick');
  const names=catalog.map(p=>maker(p)+' · '+displayName(p));
  function replace(next){const copy=rows.slice();copy[i]=next;update(copy)}
  selectControl(line,'Device '+(i+1),names,names[catalog.indexOf(baseline(record(r)))],v=>replace(catalog[names.indexOf(v)]));
  profileSelect(line,r,replace);
  if(rows.length>2)node(line,'button','Remove').onclick=()=>update(rows.filter((p,j)=>j!==i));
 });
 if(rows.length<4)node(intro,'button','Add device').onclick=()=>update([...rows,hardware.find(r=>!rows.some(p=>record(r)===record(p)))]);
 proxyNote(intro,rows);
 const links=node(intro,'div','','links');
 for(const r of rows)anchor(links,displayName(r)+' · '+labelFor(r)+' ↗',deviceUrl(r));
 const details=section(box,'Hardware and model values');
 node(details,'small','Values marked Assumed or Proxy cannot establish a hardware performance ranking. Select a device above for its references.');
 matrix(details,rows,[...mainSpecs,...core]);
 plotPanel(section(box,'Model response'),rows);
 const extra=[...new Set(rows.flatMap(r=>Object.keys(fields(r))))].filter(k=>!mainSpecs.includes(k)&&!core.includes(k));
 matrix(section(box,'Detailed comparison'),rows,extra);
}
function methodology(box){
 box.classList.add('prose');
 node(box,'h1','Methodology');
 node(box,'p','Each device combines an identity, source documents and one or more simulation configurations. The baseline preserves the packaged estimate. A different noise model changes how the simulation uses the evidence.','lead');
 function topic(title,text,equation){
  node(box,'h2',title);node(box,'p',text);if(equation)node(box,'p',equation,'equation');
 }
 topic('Acceleration and angular rate','The simulator converts input increments to rates. It applies scale, temperature and radial nonlinearity before axis misalignment, then adds bias and measurement noise. For input vector x, the nonlinear multiplier uses the configured full scale R and dimensionless coefficient k.','1 + k ‖x / R‖²');
 topic('White noise and random walk','For density N and sample interval Δt in seconds, the white rate error has standard deviation σ. Converting the gyro density to degrees per second per √Hz and multiplying by 60 gives angular random walk in °/√h. Multiplying acceleration density in m/s²/√Hz by 60 gives velocity random walk in m/s/√h.','σ = N / √Δt');
 topic('Choosing a parameterization','Random walk isolates white noise from published walk coefficients. Band density substitutes quoted density values directly as a sensitivity test. Bandwidth and spectral conventions matter. On ADIS16470 this preserves the other baseline errors. Other devices may omit them. Check the individual profile notes.');
 anchor(box,'See the ADIS16470 example →','#/device/ADIS16470');
 topic('Bias and temperature','Startup bias varies between starts. During a run, a correlated bias can evolve with a configured correlation time. A finite group of correlated processes can approximate flicker noise. Published bias instability, long-term repeatability and a simulated bias standard deviation describe different quantities. Optional thermal coefficients adjust bias, scale and noise relative to a reference temperature. Missing coefficients leave thermal behavior uncharacterized.');
 topic('Clipping and quantization','When enabled, clipping limits each component symmetrically to its configured measurement range. Quantization then rounds the rate to the nearest configured step. A published resolution alone does not establish that step. Output encoding is a separate setting.');
 topic('Allan deviation','The overlapping estimator compares neighboring averages over time τ. Allan deviation is the square root of half the mean squared difference. The analytical white-noise line falls with slope −½ on logarithmic axes. Short stationary simulations cannot establish long-term bias stability.','σₐ(τ) = √(½ ⟨(x̄ᵢ₊ₘ − x̄ᵢ)²⟩),   τ = m Δt');
 topic('Spectral density and drift','The simulated spectrum uses a one-sided Welch estimate. The white power spectral density reference is 2N² and amplitude spectral density is its square root. Integrated drift accumulates rate errors over time without propagating attitude. The displayed time and frequency samples are subsets of the simulation.');
 topic('Scenarios and device draws','Engineering bounds provide sensitivity tests. A device seed selects a repeatable parameter draw from the configured distributions. A separate measurement seed controls sample noise. The catalog embeds precomputed runs. Numerical qualification checks the simulator against its configuration, without validating a physical sensor.');
 topic('Evidence and proxies','Some Cat assemblies borrow GS520 timing and limits and share assumed error parameters. Matching curves do not establish equivalent hardware. Check part numbers, source editions, conditions and axis order before comparing profiles.');
 const table=tableHead(box,['Evidence','Meaning']);
 for(const [kind,text] of Object.entries({published:'Stated in manufacturer documentation.',reported:'Recorded in supporting documentation.',derived:'Calculated from inputs. Check their provenance.',inferred:'Supported indirectly.',proxy:'Borrowed from another device.',assumed:'Engineering assumption.',estimate:'Model estimate with limited evidence.',unknown:'Insufficient evidence.',conflict:'Sources disagree.'})){
  const tr=node(table,'tr','');badge(node(tr,'td',''),kind);node(tr,'td',text);
 }
}
let lastRoute;
function render(){
 const [route,...parts]=(location.hash||'#'+document.documentElement.dataset.start).split('?')[0].replace(/^#\/?/,'').split('/').map(decodeURIComponent);
 if(route!==lastRoute)plotView=route==='compare'?'Gyro X':'Gyro XYZ';
 lastRoute=route;
 const active=['compare','methodology'].includes(route)?route:'catalog';
 for(const a of document.querySelectorAll('nav a')){
  if(a.hash==='#/'+active)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
 }
 main.replaceChildren();main.focus({preventScroll:true});window.scrollTo(0,0);
 const box=node(main,'div','','wrap');
 if(route==='compare')comparison(box,parts);
 else if(route==='methodology')methodology(box);
 else if(route==='device'&&records.has(parts[0])){
  const d=records.get(parts[0]);devicePage(box,d.profiles.find(r=>r.offering.profile===parts[1])||baseline(d));
 }else if(route==='catalog'&&parts.length){
  const rows=hardware.filter(r=>maker(r)===parts[0]&&(!parts[1]||family(r)===parts[1]));
  if(rows.length)collection(box,rows,parts.length>1);else home();
 }else home();
 document.title=main.querySelector('h1').textContent+' · IMU Error Model Catalog';
}
window.addEventListener('hashchange',render);
render();
