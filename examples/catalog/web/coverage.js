// The selected profile, digitized observations and optional studies stay separate.
// Only a projection's elapsed time is selectable here. It never selects an Allan τ.
const processNames={white:'White noise',startup:'Turn-on bias',drift:'Gauss–Markov drift',flicker:'Finite-band flicker',walk:'Bias random walk'};
function selectedChannel(view){
 const [sensor,axes]=view.split(' '),gyro=sensor==='Gyro';
 return {sensor:gyro?'gyro':'accel',axes,gyro,unit:gyro?'°':'m/s',factor:gyro?180/Math.PI:1,
  quantity:gyro?'Angle':'Velocity',ids:[...axes].map(a=>'XYZ'.indexOf(a))};
}
function noiseBasis(r,sensor){
 const h=r.horizon,input=h.usage.noise_input;
 const donor=records.get(h.coverage?.source_device);
 const name=donor&&displayName(baseline(donor));
 const assumed=r.offering.noise_evidence==='estimate';
 const walk=sensor==='gyro'?'ARW':sensor==='accel'?'VRW':'random walk';
 switch(input){
  case 'zero':return 'Zero-error reference';
  case 'walk':return (assumed?'Estimated from ':'Derived from published ')+walk;
  case 'density':return r.offering.noise_evidence==='assumed'?'Published density · assumed model convention':'Published noise density';
  case 'study_noise':return 'Study noise coefficients';
  case 'study_fit':return 'Reported study fit';
  case 'assembly_fit':return 'M3DGR assembly fit';
  case 'component_proxy':return joinLabel('Component proxy',name);
  case 'scenario_proxy':return 'GS520 proxy · assumed noise';
  case 'assumption':return h.basis==='reference'?'Illustrative estimate':'Engineering assumptions';
  default:return human(r.offering.noise_evidence)+' noise · extension';
 }
}
function activeTerms(r,view){
 const {sensor,ids}=selectedChannel(view),h=r.horizon;
 const v=h.accumulation[0]?.[sensor].variance_si;
 return h.usage[sensor].terms.filter(t=>!v||ids.some(i=>v[t]?.[i]>0));
}
function modelLabel(r,view){
 const terms=activeTerms(r,view);
 if(!terms.length)return r.horizon.usage.noise_input==='zero'?'Ideal reference':'No additive noise';
 return terms.join()==='white'?'White noise only':terms.map(t=>processNames[t]).join(' + ');
}
// A single separately recorded component trace is useful, even though it
// cannot qualify an assembly or be combined with a different study.
function sourceFor(r,sensor,axis){
 const h=r.horizon,s=h.comparison[sensor];
 if(s)return s;
 const panels=studyPanels(r,sensor,axis).filter(p=>p.points&&p.axis===axis);
 if(panels.length!==1)return;
 const p=panels[0];
 return {...p,separate:true,traces:{[axis]:p.points}};
}
function timeEvidence(r,view){
 const {sensor,axes}=selectedChannel(view),h=r.horizon;
 const primary=h.comparison[sensor],repeats=studyPanels(r,sensor,axes);
 const sources=primary?[primary]:repeats.filter(p=>p.points).map(p=>sourceFor(r,sensor,p.axis)).filter(Boolean);
 const traces=sources.flatMap(s=>selectedTraces(s,axes).map(a=>s.traces[a]).filter(Boolean));
 const times=[...new Set(traces.flatMap(t=>t.tau_s))].sort((a,b)=>a-b);
 const missing=primary&&!primary.traces.unspecified?[...axes].filter(a=>!primary.traces[a]):[];
 const gaps=traces.some(t=>t.gap_indices.length);
 // A device-wide record can refer to another sensor or an unnamed axis.
 const recordApplies=h.source_record_s&&(!h.repeats.length||primary||repeats.length);
 const records=[...new Set([...(recordApplies?[h.source_record_s]:[]),...repeats.map(p=>p.record_s)].filter(Boolean))].sort((a,b)=>a-b);
 const span=times.length?timeLabel(times[0])+' – '+timeLabel(times.at(-1)):'';
 const scope=primary?.traces.unspecified?'axis unspecified':missing.length?'no '+missing.join('/')+' trace':'';
 const bounds=repeats.flatMap(p=>p.extent_s);
 const evidence=times.length?joinLabel(span,scope,gaps&&'gaps',primary?.provisional?'provisional':!primary&&'separate study'):
  primary?'Only '+Object.keys(primary.traces).join('/')+' available':bounds.length?
  timeLabel(Math.min(...bounds))+' – '+timeLabel(Math.max(...bounds))+' · axis unspecified':
  h.basis==='reference'?'No hardware evidence':h.basis==='proxy'?'No assembly curve':'No matched curve';
 return {primary,records,repeats,sources,traces,times,evidence,gaps};
}
function metricRow(list,title,value,cls=''){
 const row=node(list,'div','',cls);
 node(row,'dt',title);
 return node(row,'dd',value);
}
function timeCoverage(box,r,info){
 const h=r.horizon,reference=h.basis==='reference';
 const list=node(box,'dl','','timeCoverage');
 const projection=h.accumulation.map(w=>w.elapsed_s);
 const rows=[
  ['Allan samples · τ',info.evidence,info.times],
  ['Recording length',info.records.length?info.records.map(t=>timeLabel(t)+(t===h.source_record_s?'':' · separate study')).join(' / '):reference?'Not applicable':'Unreported',info.records],
  ['Elapsed projection · T',projection.length?timeLabel(projection[0])+' – '+timeLabel(projection.at(-1)):'Unavailable',projection],
  ['Physical run validation',reference?'Not applicable':h.physical_run_limit_s==null?'No duration validated':timeLabel(h.physical_run_limit_s),[]],
 ];
 const all=rows.flatMap(row=>row[2]),lo=Math.min(...all),hi=Math.max(...all);
 // Separate rows, common log scale. A mark represents a real sample or a
 // documented length, never the time between two measurements.
 for(const [title,value,times] of rows){
  const dd=metricRow(list,title,value);
  if(!(info.times.length||info.records.length)||!times.length||!(hi>lo))continue;
  const ruler=node(dd,'span','','timeRuler');
  ruler.title='Marks show individual times on a shared logarithmic scale in seconds.';
  ruler.setAttribute('aria-hidden','true');
  for(const t of times){
   const mark=node(ruler,'i','');
   mark.style.left=100*Math.log(t/lo)/Math.log(hi/lo)+'%';
   mark.title=timeLabel(t);
  }
 }
}
// Display the reviewed readings and conversions. Never infer a source value
// by dividing a simulation parameter or transplant a component curve.
function axisValues(values,indices=[0,1,2]){
 const selected=indices.map(i=>values[i]);
 if(selected.every(v=>v===selected[0]))return numberLabel(selected[0]);
 return indices.map(i=>'XYZ'[i]+' '+numberLabel(values[i])).join(' · ');
}
function longerRunLabel(h){
 const kind=h.scenario?.kind;
 switch(h.ingestion.comparison.long_option){
  case 'reference':return h.usage.noise_input==='zero'?'Ideal control':'Illustrative only';
  case 'isolation':return 'White noise in isolation';
  case 'configured':return ['study_fit','assembly_fit'].includes(h.usage.noise_input)?'Reported fit':'Configured bias dynamics';
  case 'stress_only':return 'Hypothetical drift only';
  case 'bounded_and_stress':return 'Bounded fit and separate stress test';
  case 'bounded_only':return 'Bounded fit only';
  case 'comparison':return ({
   grade:'Grade-based estimate',family:'Family-based estimate',class:'Class-based estimate',
   component:'Component trend',persistence:'Persistent bias assumption',
   experimental:'Experimental curve fit',axis_fit:'Axis-specific fit',
   reported:'Study fit',replay:'Figure reproduction',stress:'Hypothetical drift'
  })[kind]||'Separate sensitivity case';
  default:return 'No reviewed extension';
 }
}
function sourcePath(box,r,view){
 const h=r.horizon,trace=h.ingestion;
 if(!trace)return;
 const {sensor,ids,axes}=selectedChannel(view),source=h.usage.source_inputs;
 const values=trace.normalization[sensor].find(c=>c.quantity==='White input');
 const path=node(box,'ol','','sourcePath');
 path.setAttribute('aria-label','From evidence to model');
 function step(title,value){
  const item=node(path,'li','');
  node(item,'small',title);
  node(item,'strong',value);
  return item;
 }
 function jump(item,label,selector){
  const button=node(item,'button',label);
  button.onclick=()=>{
   const panel=el('model').querySelector(selector);
   if(panel.tagName==='DETAILS')panel.open=true;
   const focus=panel.querySelector('summary,h3');
   focus.tabIndex=-1;focus.focus({preventScroll:true});
   panel.scrollIntoView({block:'start'});
  };
 }
 if(source){
  const cells=source.cells.filter(c=>c.field===values.field&&(c.axes==='Shared'||[...axes].some(a=>c.axes.includes(a))));
  const text=cells.map(c=>(cells.length>1?c.axes+' ':'')+(/e/i.test(c.printed)?numberLabel(Number(c.printed)):c.printed)).join(' · ');
  const label=values.field==='arw'?'Angular random walk':values.field==='vrw'?'Velocity random walk':'Noise coefficient';
  const item=step(label+(source.component_proxy?' · component':''),text+' '+cells[0].unit);
  const ref=cells[0],at=ref.page?' · p. '+ref.page:ref.line?' · line '+ref.line:values.web?' · Web':'';
  jump(item,'Source and conversion'+at,'#profileSource');
 }else{
  const ideal=h.usage.noise_input==='zero';
  const basis=trace.model.requires_seed?(trace.model.draw_basis==='assumed'?'Assumed parameter draw':'Seeded parameter draw'):ideal?'Ideal control':noiseBasis(r,sensor);
  const item=step('Parameter origin',basis);
  node(item,'small',trace.model.requires_seed?'Model seed '+trace.model.draw_seed:ideal?'No physical source':'No matched noise reading');
 }
 const input=step('White noise input · SI',axisValues(values.selected_si,ids)+' '+values.unit);
 node(input,'small',values.multiplier==null?'Configured directly':values.multiplier===1?'Source units retained':'Multiply by '+numberLabel(values.multiplier));
 const optional=h.scenario||h.stress_case;
 const last=step(optional?'Optional comparison':'Longer runs',longerRunLabel(h));
 if(optional)jump(last,'Compare assumptions','.assumptions');
 else node(last,'small',h.basis==='reference'?'No hardware claim':trace.comparison.long_option==='isolation'?'No drift prediction':'Model projection only');
}
function modelCoverage(box,rows,view){
 const {sensor,axes}=selectedChannel(view);
 box.replaceChildren();
 if(rows.length>1){
  const table=tableHead(box,['Profile','Noise basis','Modeled processes','Allan samples · τ']);
  for(const r of rows){
   const row=node(table,'tr','');
   anchor(node(row,'th',''),joinLabel(displayName(r),labelFor(r)),withView(deviceUrl(r)));
   node(row,'td',noiseBasis(r,sensor),isProxy(r)?'proxy':'');
   node(row,'td',modelLabel(r,view));
   node(row,'td',timeEvidence(r,view).evidence);
  }
  node(box,'small','A lower curve can reflect omitted bias terms. The sample spans describe source figures, without validating elapsed performance.');
  return;
 }
 const r=rows[0],h=r.horizon,u=h.usage,terms=activeTerms(r,view),model=u[sensor];
 const reference=h.basis==='reference',ideal=u.noise_input==='zero';
 sourcePath(box,r,view);
 const blocks=node(box,'div','','coverageGrid');
 const list=node(blocks,'dl','','processList');
 const explanation=ideal?'Zero-error control':terms.join()==='white'?'White noise only':
  reference||u.noise_input==='extension'?u.purpose:terms.includes('walk')?'White noise with bias walk':'Noise with estimated bias dynamics';
 metricRow(list,'Model scope',explanation);
 metricRow(list,'Short-term noise',ideal?'Disabled by design':noiseBasis(r,sensor),isProxy(r)?'proxy':'');
 const start=h.process_evidence[sensor].turn_on;
 const startup=terms.includes('startup')?joinLabel('One offset per run',reference?'illustrative':start==='estimate'?'estimated':start):'Not modeled';
 metricRow(list,'Turn-on bias',startup);
 const slow=terms.filter(t=>!['white','startup'].includes(t));
 const description=slow.map(t=>t==='drift'?processNames[t]+' ('+timeLabel(model.correlation_s)+')':processNames[t]).join(' + ');
 const origin=['study_fit','assembly_fit'].includes(u.noise_input)?'reported fit':u.noise_input==='extension'?'configured':reference?'illustrative':'assumed timing';
 metricRow(list,'Time-varying bias',description?joinLabel(description,origin):'Not modeled');
 const info=timeEvidence(r,view);
 timeCoverage(blocks,r,info);
 let meaning='';
 if(ideal)meaning='Use this control to check the measurement pipeline. All modeled error contributions are zero.';
 else if(reference)meaning='Illustrative vestibular threshold approximation. Adaptation and physiological time limits are unknown.';
 else if(u.noise_input==='component_proxy')meaning='Assembly bias, drift and filtering remain uncharacterized. Only the component noise enters this projection.';
 else if(u.noise_input==='scenario_proxy')meaning='The GS520 assumptions describe a proxy. The assembly’s own noise and drift remain unknown.';
 else if(u.noise_input==='assembly_fit')meaning='The assembly study reports coefficients without a recording length or fitted time interval. The projected rise assumes the bias keeps wandering.';
 else if(info.sources[0]?.separate){
  const frequency=info.sources[0].sample_hz;
  meaning='The '+(frequency?frequency+' Hz ':'')+'study is a separate recording. The selected profile uses '+rate(r)+'.';
 }
 else if(info.primary?.provisional)meaning='The source has conflicting labels. Treat the digitized readings as provisional.';
 else if(info.primary&&!info.times.length)meaning='Select '+Object.keys(info.primary.traces).join('/')+' to see the reported curve. A different axis has no matching readings.';
 else if(u.noise_input==='extension')meaning=u.restriction;
 else if(h.basis==='specifications'&&/suffix|grade/.test(h.note))meaning=h.note;
 else if(info.repeats.length&&!info.times.length)meaning='The study does not identify a sensor axis. Its readings are available separately under Allan evidence.';
 else if(sensor==='gyro'&&axes.includes('X')&&u.restriction.includes('X gyro'))meaning=u.restriction;
 else if(!slow.length)meaning='The falling white-noise curve omits bias dynamics. It cannot establish long-term accuracy.';
 else if(!info.times.length)meaning=terms.includes('walk')?'The bias walk continues without a restoring force. Its persistence over long runs is unknown.':'The time for drift to average down is assumed. Long-term behavior remains unverified.';
 else if(terms.includes('drift'))meaning='The modeled turnover depends on assumed correlation times. Compare the prediction with the source readings below.';
 if(meaning)node(box,'small',meaning,'scopeNote');
 if(axes==='XYZ'&&terms.length&&terms.some(t=>[...axes].some(a=>!activeTerms(r,view.split(' ')[0]+' '+a).includes(t))))
  node(box,'small','Coverage varies by axis. Select one axis to see its active terms.');
}
const sensitivityLabels={
 experimental:'Compare an experimental fit',reported:'Compare the study fit',
 figure_stress:'Test a continuation of the figure trend',shape_stress:'Test hypothetical component drift',
 stress:'Test hypothetical drift',class_stress:'Test drift borrowed from a similar IMU',
 drift_stress:'Test drift without recovery',family_stress:'Test an acceleration bias walk',
 persistence:'Test a persistent initial bias',grade:'Test the grade stability assumption',
 axis_fit:'Compare an axis-specific fit',replay:'Compare a fit to the figure',
 window_fit:'Compare a fit through 2 h',component:'Test the component trend',
 correlation_stress:'Test a shorter bias correlation time',
};
function sensitivityNote(s,h,sensor){
 if(s.kind==='shape_stress'&&s.donor_device==='bmi085')return 'This assumes the BMI085 X-axis trend applies across axes, with an estimated flicker level.';
 if(s.kind==='family_stress')return 'Only the accelerometer gets a bias walk. The test holds the initial offset fixed.';
 if(s.kind==='persistence')return 'The initial drift stays fixed throughout the run.';
 if(s.kind==='experimental'){
  const intervals=h.alternative_intervals_s[sensor];
  if(intervals?.length)return 'Fit agreement concerns Allan averaging times of '+intervals.map(([lo,hi])=>timeLabel(lo)+' – '+timeLabel(hi)).join(', ')+'. Elapsed accuracy remains unverified.';
  if(h.coordinate_fit_intervals_s[sensor]?.length)return 'The fitted curve failed the independent recording check for this channel.';
  return 'No averaging interval passed all checks for this channel.';
 }
 if(s.kind==='replay')return 'This fit reproduces the source figure but failed an independent prediction check.';
 if(s.kind==='stress'||s.kind==='drift_stress')return 'The bias keeps wandering instead of returning to its mean.';
 return '';
}
const projectionScope='Standard deviation of the uncorrected first integral since startup, before clipping and quantization. Includes configured random startup and additive errors. No changing temperature, motion, gravity coupling or corrections. Alternative cases are unqualified sensitivity tests.';
function projectedReadings(r,view){
 const {sensor,axes,ids,factor,unit,quantity}=selectedChannel(view),h=r.horizon;
 const columns=Object.keys(processNames);
 const out=[],source=Object.fromEntries(ids.map((_,i)=>[axes[i],timeEvidence(r,view.split(' ')[0]+' '+axes[i])]));
 for(const sample of h.accumulation){
  const {sigma_si,variance_si,alternatives_si}=sample[sensor];
  ids.forEach((j,i)=>{
   const info=source[axes[i]];
   const fields={device:r.identity.name,profile:r.offering.profile,profile_label:labelFor(r),sensor,axis:axes[i],
    statistic:'Uncorrected additive first integral · 1σ',quantity,unit,unit_si:sensor==='gyro'?'rad':'m/s',
    source_allan_samples:info.evidence,matched_tau_min_s:info.times[0]??null,matched_tau_max_s:info.times.at(-1)??null,
    source_record_lengths_s:info.records.length?info.records:null,
    requested_s:sample.requested_s,elapsed_s:sample.elapsed_s,samples:sample.samples,
    sample_period_s:h.usage.sample_period_s,physical_run_limit_s:h.physical_run_limit_s};
   const base=sigma_si[j];
   const contributions=Object.fromEntries(columns.map(k=>[k+'_variance_si',variance_si[k]?.[j]??null]));
   out.push({...fields,role:'Selected profile',basis:noiseBasis(r,sensor),sigma:base*factor,sigma_si:base,
    relative_to_selected:base>0?1:null,limitation:h.usage.restriction,...contributions});
   for(const [role,alt] of Object.entries(alternatives_si)){
    const s=h[role];
    out.push({...fields,role:'Sensitivity only · '+s.kind,basis:s.label,sigma:alt[j]*factor,sigma_si:alt[j],
     relative_to_selected:base>0?alt[j]/base:null,source:s.source,limitation:s.warning,changes_white_input:s.changes_white_input});
   }
  });
 }
 return out;
}
function projectionDetails(panel,rows,view){
 const {unit,quantity}=selectedChannel(view);
 const columns=['Elapsed time','Axis',quantity+' σ ('+unit+')','Model'];
 const area=fold(panel,'All values and downloads');
 area.className='projectionDetails';
 area.ontoggle=()=>{
  if(!area.open||area.childElementCount>1)return;
  const readings=rows.flatMap(r=>projectedReadings(r,view));
  node(area,'p',projectionScope);
  const tools=node(area,'div','','links');
  const stem='accumulated-'+view.toLowerCase().replace(' ','-');
  node(tools,'button','Download projections JSON').onclick=()=>download({
   statistic:projectionScope,channel:view,readings,profiles:rows.map(r=>({device:r.identity.name,profile:r.offering.profile,seed:r.seed,
    evidence:r.horizon.coverage,processes:r.horizon.process_evidence,document:r.document,
    allan:r.horizon.comparison,separate_studies:r.horizon.repeats,usage:r.horizon.usage,
    experimental_allan_intervals_s:r.horizon.alternative_intervals_s,
    sources:r.citations.map(c=>c.source.url),scenario:r.horizon.scenario,stress_case:r.horizon.stress_case}))
  },stem+'.json');
  node(tools,'button','Download projections CSV').onclick=()=>{
   const fields=[...new Set(readings.flatMap(r=>Object.keys(r)))];
   saveCSV([fields,...readings.map(row=>fields.map(k=>row[k]))],stem+'.csv');
  };
  const table=tableHead(area,columns);
  for(const row of readings){
   const tr=node(table,'tr','');
   node(tr,'td',timeLabel(row.elapsed_s)).sortKey=row.elapsed_s;
   node(tr,'td',row.axis);
   node(tr,'td',numberLabel(row.sigma)).sortKey=row.sigma;
   const owner=rows.length>1?displayName(rows.find(r=>r.identity.name===row.device)):'';
   node(tr,'td',joinLabel(owner,row.profile_label,row.role==='Selected profile'?'Selected':row.basis));
  }
 };
}
function accumulationPanel(box,rows,view){
 const {sensor,quantity,unit,factor,ids,axes}=selectedChannel(view);
 const times=[...new Set(rows.flatMap(r=>r.horizon.accumulation.map(w=>w.requested_s)))].sort((a,b)=>a-b);
 const selected=new Set([...box.querySelectorAll('.altOptions input:checked')].map(el=>el.value));
 box.replaceChildren();
 node(box,'h3','Accumulated error');
 if(!times.length){node(box,'small','No projection on this profile’s sampling grid.');return}
 const h=rows[0].horizon;
 const label=channelName(view)+' · '+quantity.toLowerCase()+' standard deviation (1σ)';
 node(box,'small',label);
 const active=times.includes(elapsedSelection)?elapsedSelection:times[0];
 const controls=node(box,'div','','duration');
 const out=node(box,'div','','elapsedResult');
 out.setAttribute('aria-live','polite');
 const options=node(box,'div','','altOptions');
 const toggles=new Map();
 if(rows.length===1){
  for(const role of ['scenario','stress_case']){
   const s=h[role];
   // The HG1700 acceleration alternative has the same gyro as the
   // persistent offset case. Both original cases remain in the exports.
   if(!s||sensor==='gyro'&&s.kind==='family_stress'&&h.scenario?.kind==='persistence')continue;
   const l=node(options,'label','');
   const input=node(l,'input','');input.type='checkbox';input.value=role;input.checked=selected.has(role);
   l.append(sensitivityLabels[s.kind]||'Compare with '+s.label);
   input.onchange=draw;
   toggles.set(role,input);
  }
 }
 let elapsed=active;
 const update=timeButtons(controls,'Elapsed time',times,()=>elapsed,t=>{elapsed=elapsedSelection=t;draw()});
 function display(values,suffix=unit){
  const nums=ids.map(i=>values[i]);
  const one=new Set(nums).size===1;
  const format=n=>suffix==='×'?numberLabel(+n.toPrecision(3)):numberLabel(n);
  return (one?format(nums[0]):nums.map((n,j)=>axes[j]+' '+format(n)).join(' / '))+(suffix==='m/s'?' ':'')+suffix;
 }
 function draw(){
  update();out.replaceChildren();
  for(const r of rows){
   const w=r.horizon.accumulation.find(row=>row.requested_s===elapsed);
   const current=node(out,'div','','projectedValue');
   node(current,'small',rows.length>1?joinLabel(displayName(r),labelFor(r)):quantity+' σ after '+timeLabel(elapsed));
   if(!w){node(current,'strong','Unavailable');continue}
   const m=w[sensor],sigma=m.sigma_si.map(x=>x*factor);
   node(current,'strong',display(sigma),'sigma');
   if(w.elapsed_s!==elapsed)node(current,'small',w.samples+' sample intervals · '+w.elapsed_s+' s');
   if(rows.length>1){node(current,'small',modelLabel(r,view));continue}
   const shares=Object.entries(m.variance_si).filter(([k,v])=>ids.some(i=>v[i]>0));
   if(shares.length&&ids.length===1){
    const j=ids[0];
    const detail=node(current,'small','','dominance');
    if(shares.length===1)detail.textContent=processNames[shares[0][0]]+' accounts for all modeled variance.';
    else{
     const [top,variance]=shares.reduce((a,b)=>a[1][j]>b[1][j]?a:b);
     const percentage=100*variance[j]/(m.sigma_si[j]**2);
     detail.textContent=processNames[top]+' accounts for '+(percentage>99.9?'over 99.9':numberLabel(percentage))+'% of modeled variance.';
    }
   }
   for(const [role,input] of toggles){
    if(!input.checked)continue;
    const scenario=h[role],v=m.alternatives_si[role];
    const line=node(out,'div','','relative');
    node(line,'small',joinLabel('Sensitivity only',scenario.label));
    if(!v){node(line,'small','No alternative at this elapsed time.');continue}
    node(line,'strong',display(v.map(x=>x*factor)));
    if(ids.every(j=>m.sigma_si[j]>0)){
     const ratios=v.map((n,j)=>n/m.sigma_si[j]);
     node(line,'span',display(ratios,'×')+' the selected σ');
    }
    node(line,'small',[sensitivityNote(scenario,h,sensor),scenario.changes_white_input&&'White noise also changes.','No measured limit or upper bound.'].filter(Boolean).join(' '));
   }
  }
 }
 draw();
 node(box,'small',(sensor==='gyro'?'Unwrapped angle':'Velocity')+' spread since startup, before clipping or rounding, with no corrections. '+(h.basis==='reference'&&rows.length===1?'Reference model only.':'Hardware accuracy over this time is unverified.'),'projectionNote');
 projectionDetails(box,rows,view);
}
let elapsedSelection=3600;
