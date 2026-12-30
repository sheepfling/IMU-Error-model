// The selected profile, digitized observations and optional studies stay separate.
// Only a projection's elapsed time is selectable here. It never selects an Allan τ.
const processNames={white:'White noise',startup:vocabulary.startup.title,drift:'Gauss–Markov drift',flicker:'Finite-band flicker',walk:'Bias random walk'};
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
  case 'figure_fit':return r.offering.noise_evidence==='estimate'?'Fitted noise and bias':'Specification noise · fitted bias';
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
 return h.usage[sensor].terms.filter(t=>!h.accumulation.length||h.accumulation.some(w=>ids.some(i=>w[sensor].variance_si[t]?.[i]>0)));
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
 const pairs=sources.flatMap(s=>selectedTraces(s,axes).filter(a=>s.traces[a]).map(a=>[a,s.traces[a]]));
 const traces=pairs.map(([,trace])=>trace);
 const times=[...new Set(traces.flatMap(t=>t.tau_s))].sort((a,b)=>a-b);
 const missing=primary&&!primary.traces.unspecified?[...axes].filter(a=>!primary.traces[a]):[];
 const gaps=traces.some(t=>t.gap_indices.length);
 // A device-wide record can refer to another sensor or an unnamed axis.
 const recordApplies=h.source_record_s&&(!h.repeats.length||primary||repeats.length);
 const records=[...new Set([...(recordApplies?[h.source_record_s]:[]),...repeats.map(p=>p.record_s)].filter(Boolean))].sort((a,b)=>a-b);
 const ranges=traces.map(t=>{
  const bounds=[0,...t.gap_indices,t.tau_s.length];
  return bounds.slice(1).map((end,i)=>{
   const lo=t.tau_s[bounds[i]],hi=t.tau_s[end-1];
   return timeLabel(lo)+(lo===hi?'':' – '+timeLabel(hi));
  }).join(', ');
 });
 const span=new Set(ranges).size<=1?ranges[0]:ranges.map((range,i)=>pairs[i][0]+' '+range).join(' · ');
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
 const last=h.accumulation.at(-1);
 metricRow(list,'Source Allan interval · τ',info.evidence);
 metricRow(list,'Recording duration',info.records.length?info.records.map(t=>timeLabel(t)+(t===h.source_record_s?'':' · separate study')).join(' / '):reference?'Not applicable':'Unreported');
 // The duration selector uses requested times. Show when the native grid rounds the last request.
 const rounded=last&&displayedSeconds(last.elapsed_s)!==last.requested_s;
 metricRow(list,'Model projection · T',last?'Up to '+timeLabel(last.requested_s)+(rounded?' · nearest sample':''):'Unavailable');
 classified(list,'validation',validationCode(r),h.physical_run_limit_s==null?null:timeLabel(h.physical_run_limit_s));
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
   const panel=el('model')?.querySelector(selector);
   if(!panel){location.hash=withView(deviceUrl(r));return}
   if(panel.tagName==='DETAILS')panel.open=true;
   const focus=panel.querySelector('summary,h2,h3');
   focus.tabIndex=-1;focus.focus({preventScroll:true});
   panel.scrollIntoView({block:'start'});
  };
 }
 if(source){
  const cells=source.cells.filter(c=>c.field===values.field&&(c.axes==='Shared'||[...axes].some(a=>c.axes.includes(a))));
  const text=cells.map(c=>(cells.length>1?c.axes+' ':'')+(/e/i.test(c.printed)?numberLabel(Number(c.printed)):c.printed)).join(' · ');
  const label=values.variance_period_s!=null?'Sample variance':values.field==='arw'?'Angular random walk':values.field==='vrw'?'Velocity random walk':'Noise coefficient';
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
 node(input,'small',conversionNote(values));
 const optional=h.scenario||h.stress_case;
 const last=step(optional?'Optional comparison':'Longer runs',longerRunLabel(h));
 if(optional)jump(last,'Compare assumptions','.assumptions');
 else node(last,'small',h.basis==='reference'?'No hardware claim':trace.comparison.long_option==='isolation'?'No drift prediction':'Model projection only');
}
// Report the actual primary spans on which adjacent readings agree.
// Keep them separate from the elapsed time of an uncorrected run.
function agreementSpans(readings){
 if(!readings?.brackets_s?.length)return 'No consecutive matches';
 return readings.brackets_s.map(([a,b])=>timeLabel(a)+' – '+timeLabel(b)).join(', ');
}
function agreementSummary(box,source,axes,guide,includeGrowth=true){
 if(!source)return;
 for(const axis of selectedTraces(source,axes)){
  const trace=source.traces[axis],data=trace?.agreement;
  if(!data)continue;
  const selected=guide?.selected[axis];
  const prefix=axis==='unspecified'?'':axis+' · ';
  if(selected&&selected.last_s==null){
   node(box,'small',prefix+'No eligible primary reading for this model.','agreementSummary');
   continue;
  }
  const last=selected?.observed_over_model??1/data.predicted_over_reading.at(-1);
  const time=selected?.last_s??trace.tau_s.at(-1);
  const other=includeGrowth&&guide?.extended[axis];
  // Only compare ratios observed at the same printed ordinate. The
  // selected prediction and the growth test can both miss to one side.
  const comparison=selected&&other?.last_s===time?
   'the reading is '+numberLabel(last)+'× the selected prediction and '+numberLabel(other.observed_over_model)+'× the growth test':
   last===1?'reading and model agree':last>1?'reading is '+numberLabel(last)+'× the model':'model is '+numberLabel(1/last)+'× the reading';
  const ranges=selected?.brackets_s;
  const label=ranges?.length===1?'Selected model agrees at readings from '+agreementSpans(selected):
   ranges?.length?'Selected model agrees in '+ranges.length+' separate intervals':
   selected?'No consecutive matches for the selected model':'Median deviation mismatch '+numberLabel(data.overall.median_factor)+'×';
  node(box,'small',prefix+label+' · At τ = '+numberLabel(time)+' s, '+comparison+'.','agreementSummary');
 }
}
function sourceComparison(box,r,info,sensor,axes){
 const guide=r.horizon.guide;
 if(!guide?.extended_role)return;
 const checks=guide.agreement[sensor];
 const shown=selectedTraces(info.primary,axes).filter(a=>checks.selected[a]);
 if(!shown.length)return;
 const table=tableHead(box,['Primary figure','Selected · τ','Growth sensitivity · τ']);
 for(const axis of shown){
  const tr=node(table,'tr','');
  node(tr,'th',axis==='unspecified'?'Axis unspecified':axis+' axis');
  for(const role of ['selected','extended']){
   const sample=checks[role][axis];
   const cell=node(tr,'td',sample?.last_s?agreementSpans(sample):'No comparison');
   cell.sortKey=sample?.brackets_s[0]?.[0]??null;
   if(sample?.last_s&&sample.observed_over_model>0)node(cell,'small','Model / reading at '+timeLabel(sample.last_s)+' · '+numberLabel(1/sample.observed_over_model)+'×');
  }
 }
 node(box,'small','Consecutive readings within ±0.15 log₁₀ decades, including reading margins. Gaps break an interval. A fit may reuse these data. The final ratio uses the last eligible point, even when it falls outside tolerance.');
}
function agreementDetails(box,source,axes){
 if(!source)return;
 for(const axis of selectedTraces(source,axes)){
  const trace=source.traces[axis],data=trace?.agreement;
  if(!data)continue;
  const stats=data.overall;
  const detail=fold(box,'Deviation residuals · '+(axis==='unspecified'?'axis unspecified':axis)+' · '+trace.tau_s.length+' readings');
  detail.classList.add('digitizedReadings');
  node(detail,'small',source.title+' · '+source.condition);
  node(detail,'small','Log₁₀ RMS '+numberLabel(stats.rms_decades)+' decades · Maximum mismatch '+numberLabel(stats.max_factor)+'×. Mismatch is the larger deviation divided by the smaller at each printed point. This comparison cannot validate elapsed run time.');
  const table=tableHead(detail,['τ (s)','Reading ('+source.unit+')','Configured ('+source.unit+')','Model / reading',
   ...(trace.board_deviation?['Board ('+source.unit+')','Board / reading']:[])]);
  trace.tau_s.forEach((t,i)=>{
   const row=node(table,'tr','');
   const values=[t,trace.deviation[i],data.configured_deviation[i],data.predicted_over_reading[i]];
   if(trace.board_deviation)values.push(trace.board_deviation[i],trace.board_deviation[i]/trace.deviation[i]);
   for(const v of values)node(row,'td',numberLabel(v)).sortKey=v;
  });
 }
}
// Keep labels in the reading order when the comparison stacks. Forward sorts
// to the shared header and keep one keyboard target per column on phones.
function fieldLabels(body,columns){
 const headers=body.closest('table').tHead.rows[0].cells;
 for(const tr of body.rows)columns.forEach((title,i)=>{
  const cell=tr.cells[i];
  if(!('sortKey' in cell))cell.sortKey=cell.textContent.trim();
  cell.prepend(node(cell,'span',title,'fieldLabel'));
 });
 if(body.rows.length<2)return;
 const controls=columns.map((title,i)=>{
  const button=document.createElement('button');
  button.type='button';button.className='fieldOrder';button.textContent=title;
  button.onclick=()=>{headers[i].querySelector('button').click();button.focus({preventScroll:true})};
  return button;
 });
 function refresh(){
  controls.forEach((button,i)=>{
   const direction=headers[i].getAttribute('aria-sort');
   button.dataset.direction=direction||'none';
   button.setAttribute('aria-label','Sort by '+columns[i]+(direction?' · currently '+direction:''));
   body.rows[0].cells[i].prepend(button);
  });
 }
 body.closest('table').tHead.addEventListener('click',refresh);
 refresh();
}
// Contextual observations are excluded from the primary source intervals.
function fieldComparison(box,r,sensor,axes,open){
 const id=r.identity.name,study=fieldStudies[id];
 if(record(r).external||!study)return null;
 if(study.system){
  const note=fold(box,'HG9900 in a positioning experiment');
  note.open=open;note.className='fieldCheck';
  node(note,'p',study.system.condition);
  link(note,study.system.url+'#page='+study.system.page,'NASA · stellar positioning, Table 2 ↗');
  return study;
 }
 const selected=study.profiles[r.offering.profile];
 if(!selected)return null;
 const panels=Object.values(study.studies),key=panels[0].name;
 const titles={Hou:'HG1700 studies · grade unknown',cpt7:'HG4930 in a CPT7 · grade unknown',
  adis:'ADIS16475-2 · unusual calibration record',alphasense:'BMI085 in a camera',livox:'MID-360 · separate calibration'};
 const panel=fold(box,titles[key]);
 panel.className='fieldCheck';panel.open=open;
 const scope={
  Hou:'Hou recorded two hours at room temperature. Yi removed a temperature trend from about eight hours of data. Neither study identifies this grade.',
  cpt7:'The 100 Hz CPT7 stream identifies the family only. AN01 and AN04 remain separate configurations.',
  adis:'The 200 Hz stream shows a common pattern across all six axes. One level change explains that pattern better than a pure random walk. The cause is unknown.',
  alphasense:'The 200 Hz stream comes from a CoreResearch camera. Installation and filtering can change a component’s response.',
  livox:'The independent Boxi recording uses the original MID-360 topic. '+(sensor==='accel'?'Conversion from g assumes the documented driver. ':'')+'The later calibration settings differ.'
 };
 node(panel,'p',scope[key]);
 const labels=key==='livox'?['Chip proxy','M3DGR fit']:['Baseline','Growth test'];
 const lag=study.lag?.[sensor],trial=lag&&axes.includes('Z');
 const headings=labels.map((name,i)=>name+((i===0?'configured':'growth')===selected?' (selected)':''));
 if(trial)headings.push('Longer correlation');
 node(panel,'small','Each row uses the last reading on that axis. A ratio of 0.5× means the model predicts half the observed Allan deviation. Elapsed accuracy remains unverified.');
 const columns=['Source','Axis','τ (s)','Reading ('+panels[0][sensor].X.display_unit+')',...headings];
 const lines=tableHead(panel,columns);
 const windows=[];
 for(const source of panels){
  for(const axis of axes){
   const check=source[sensor][axis];
   if(!check)continue;
   const tr=node(lines,'tr','');
   link(node(tr,'th',''),source.links[sensor],(lag?source.name:'Boxi CSV')+' ↗');
   node(tr,'td',axis);
   node(tr,'td',numberLabel(check.last_s)).sortKey=check.last_s;
   node(tr,'td',numberLabel(check.display_observed)).sortKey=check.last_observed_si;
   if(check.last_complete_windows!=null)windows.push(check.last_complete_windows);
   for(const role of ['configured','growth',...(trial?['lag_trial']:[])]){
    const ratio=check[role]?.last_ratio;
    node(tr,'td',ratio==null?'—':numberLabel(ratio)+(ratio>=.001&&ratio<10000?'×':'')).sortKey=ratio;
   }
  }
 }
 fieldLabels(lines,columns);
 if(windows.length){
  const low=Math.min(...windows),high=Math.max(...windows);
  node(panel,'small','Only about '+low+(low===high?'':'–'+high)+' complete averaging windows fit at these last points. The ratios are sensitive to the recording length.');
 }
 if(trial){
  const note=node(panel,'small','The Z trial keeps the same drift spread and tests a '+numberLabel(lag.reported_correlation_s)+' s time constant from a separate eight-hour recording. The study reports about '+lag.approximate_error_printed+' error in the correlation sequence. Uncertainty in the time constant is unknown. ');
  link(note,lag.url+'#page='+lag.page,'Nassar · Fig. '+lag.figure+' ↗');
 }
 if(lag&&sensor==='accel')node(panel,'small','The growth test uses Hou’s acceleration coefficient. The comparison with Hou reuses that study.');
 if(study.event)link(panel,study.event.discussion,'Calibration team’s observation ↗');
 return study;
}
function modelCoverage(box,rows,view,conclusion=null){
 const {sensor,axes}=selectedChannel(view);
 const limitsOpen=box.querySelector(":scope > details")?.open;
 const fieldOpen=box.querySelector(':scope > .fieldCheck')?.open;
 box.replaceChildren();
 if(rows.length>1){
  conclusion.replaceChildren();
  node(conclusion,'p',channelName(view)+' · The source intervals describe averaging times. Agreement within them does not establish accuracy over an elapsed run.');
  const table=tableHead(conclusion,['Selected profile','Parameter basis','Model scope','Source Allan interval · τ','Recording duration'],'intervals');
  for(const r of rows){
   const row=node(table,'tr',''),info=timeEvidence(r,view);
   const name=joinLabel(displayName(r),labelFor(r));
   anchor(node(row,'th',''),name,withView(deviceUrl(r)));
   node(row,'td',noiseBasis(r,sensor),isProxy(r)?'proxy':'');
   node(row,'td',classNameFor('scope',scopeCode(r,view)));
   node(row,'td',info.evidence);
   node(row,'td',info.records.length?info.records.map(timeLabel).join(' / '):r.horizon.basis==='reference'?'Not applicable':'Unreported');
   const summary=node(conclusion,'div','','fitSummary');
   const guide=r.horizon.guide?.agreement[sensor];
   agreementSummary(summary,info.primary,axes,guide,false);
   if(summary.childElementCount)summary.prepend(node(summary,'strong',name));else summary.remove();
  }
  return;
 }
 const r=rows[0],h=r.horizon,u=h.usage,terms=activeTerms(r,view),model=u[sensor];
 const reference=h.basis==='reference',ideal=u.noise_input==='zero';
 const summary=profileSummary(r,view);
 const blocks=node(box,'div','','coverageGrid');
 const list=node(blocks,'dl','','processList');
 classified(list,'scope',summary.scope);
 classified(list,'basis',summary.basis,noiseBasis(r,sensor),p=>evidenceNote(p,r,mechanism(r,'white',[sensor]).details));
 classified(list,'startup',terms.includes('startup')?h.parameter_basis[sensor].turn_on:'off',null,p=>evidenceNote(p,r,mechanism(r,'startup',[sensor]).details));
 const slow=terms.filter(t=>!['white','startup'].includes(t));
 const description=slow.map(t=>t==='drift'?processNames[t]+' ('+timeLabel(model.correlation_s)+')':processNames[t]).join(' + ');
 const dynamic=mechanism(r,'dynamic',[sensor]);
 const item=metricRow(list,vocabulary.dynamic.title,description?joinLabel(description,dynamic.values.map(v=>classNameFor('basis',v)).join(' / ')):classNameFor('basis','off'));
 if(!slow.length||dynamic.values.length===1)markEvidence(item,slow.length?dynamic.values[0]:'off');
 classHelp(item.previousElementSibling,'dynamic',slow.length?dynamic.values:['off'],p=>evidenceNote(p,r,dynamic.details));
 const info=timeEvidence(r,view);
 timeCoverage(blocks,r,info);
 let meaning='';
 if(h.recommendation)meaning='The fitted processes drive the simulation and accumulated error. Startup uncertainty is separate from the Allan fit.';
 else if(r.offering.profile==='huang_experimental'&&!record(r).external)meaning='This model uses the study’s 100 Hz noise and bias estimates. The authors fitted wavelet moments. The curve below checks their estimates against Figure 9.';
 else if(ideal)meaning='Use this control to check the measurement pipeline. All modeled error contributions are zero.';
 else if(reference)meaning='Illustrative vestibular threshold approximation. Adaptation and physiological time limits are unknown.';
 else if(u.noise_input==='component_proxy')meaning='Component noise is a proxy for this assembly.';
 else if(u.noise_input==='scenario_proxy')meaning='The GS520 assumptions describe a proxy. The assembly’s own noise and drift remain unknown.';
 else if(u.noise_input==='assembly_fit')meaning='The assembly fit assumes independent bias diffusion. Recording duration and fit interval are unknown. The projected rise assumes this diffusion continues.';
 else if(info.sources[0]?.separate){
  const frequency=info.sources[0].sample_hz;
  meaning='The '+(frequency?frequency+' Hz ':'')+'study is a separate recording. The selected profile uses '+rate(r)+'.';
 }
 else if(info.primary?.provisional&&r.identity.name==='sbg_pulse_40'){
  meaning='SBG labels the figure variance but gives unsquared units. The diamonds provisionally show deviation. '+
   (terms.includes('drift')?'The assumed drift averages down beyond its turnover. It was never fitted to these readings.':'This profile isolates white noise.');
 }
 else if(info.primary?.provisional)meaning='The source has conflicting labels. Treat the digitized readings as provisional.';
 else if(info.primary&&!info.times.length)meaning='Select '+Object.keys(info.primary.traces).join('/')+' to see the reported curve. A different axis has no matching readings.';
 else if(u.noise_input==='extension')meaning=u.restriction;
 else if(h.basis==='specifications'&&/suffix|grade/.test(h.note))meaning=h.note;
 else if(info.repeats.length&&!info.times.length)meaning='The study does not identify a sensor axis. Its readings are available separately under Allan evidence.';
 else if(sensor==='gyro'&&axes.includes('X')&&u.restriction.includes('X gyro'))meaning=u.restriction;
 else if(!slow.length)meaning='';
 else if(!info.times.length)meaning=terms.includes('walk')?'The bias walk continues without a restoring force. Its persistence over long runs is unknown.':'The time for drift to average down is assumed. Long-term behavior remains unverified.';
 else if(terms.includes('drift'))meaning='The modeled turnover depends on assumed correlation times. Compare the prediction with the source readings below.';
 if(summary.scope==='white'){
  const limit='White noise only. Startup bias and drift are omitted. A falling curve cannot establish long-term accuracy.';
  meaning=meaning?limit+' '+meaning:limit;
 }
 if(meaning)node(box,'small',meaning,'scopeNote');
 if(conclusion){
  conclusion.replaceChildren();
  const title=info.times.length?'Comparison with source readings':reference?'Reference model':'No matching physical curve';
  node(conclusion,'strong',channelName(view)+' · '+title);
  const matched=info.traces.some(t=>t.agreement);
  if(!matched)node(conclusion,'p',reference?u.restriction:'There is no direct fit assessment for this selection. Simulation agreement checks the implementation only.');
  if(info.primary?.provisional)node(conclusion,'p','Conflicting source labels make this comparison provisional.');
  const frequency=info.primary?.sample_hz;
  if(frequency)node(conclusion,'small','Recording rate · '+frequency+' Hz · Configured rate · '+rate(r));
  if(info.times.length&&summary.scope==='white')node(conclusion,'p','This prediction includes white noise alone. It cannot capture a bias plateau or rising drift.');
 }
 agreementSummary(conclusion||box,info.primary,axes,h.guide?.agreement[sensor]);
 if(conclusion){
  if(info.times.length)node(conclusion,'p','Agreement at sampled averaging times does not establish accuracy over an elapsed run.');
  node(conclusion,'div','','coverageGrid').append(blocks.querySelector('.timeCoverage'));
 }
 if(h.guide?.comparison_profile){
  const sibling=baseline(record(r));
  const link=anchor(box,'Longer runs · compare '+labelFor(sibling)+' assumptions →',withView(deviceUrl(sibling)+'?model'));
  link.className='siblingGuide';
 }
 const detail=fold(box,'Characterization limits and source conversion');
 detail.open=!!limitsOpen;
 const limits=node(node(detail,'div','','coverageGrid'),'dl','');
 for(const field of ['provenance','long','fit','projection'])classified(limits,field,summary[field]);
 if(u.restriction&&meaning!==u.restriction)node(detail,'small',u.restriction);
 node(detail,'small','τ describes averaging within a recording. T is elapsed model time. Neither establishes physical accuracy over a run.');
 guideLink(detail,'How source readings and predictions are compared','characterization-guide');
 sourceComparison(detail,r,info,sensor,axes);
 agreementDetails(conclusion||detail,info.primary,axes);
 sourcePath(detail,r,view);
 const field=fieldComparison(box,r,sensor,axes,!!fieldOpen);
 fileAction(detail,'Export characterization',()=>[{
  device:r.identity.name,profile:r.offering.profile,view,summary,model_guide:h.guide,vocabulary,mechanisms:h.process_evidence,
  separate_checks:field,
  basis:h.parameter_basis,recording_s:info.records,source_traces:info.sources.map(s=>({title:s.title,url:s.url,source_sha256:s.source_sha256,traces:s.traces})),projection_s:h.accumulation.map(x=>x.elapsed_s),
  physical_run_limit_s:h.physical_run_limit_s,sources:r.citations
 },r.identity.name+'-'+r.offering.profile+'-characterization.json']);
 if(axes==='XYZ'&&terms.length&&terms.some(t=>[...axes].some(a=>!activeTerms(r,view.split(' ')[0]+' '+a).includes(t))))
  node(box,'small','Coverage varies by axis. Select one axis to see its active terms.');
}
// Keep the assumption visible before either figure displays an alternative.
function scenarioDescription(s,h,sensor,axes){
 const cases={
  experimental:['Experimental fit','Uses a separate model fitted to the published figure.'],
  reported:[s.label,'Uses the study’s fitted noise and bias parameters.'],
  figure_stress:['Continue the published trend','Assume the trend fitted to the source figure continues beyond its last reading.'],
  shape_stress:['Use the component’s drift trend',s.donor_device==='bmi085'?
   'Applies the BMI085 X-axis trend across axes, with an estimated flicker level.':'Applies a trend measured on the component to this device.'],
  stress:['Let bias keep drifting','The bias wanders without returning toward its mean.'],
  class_stress:['Borrow drift from another sensor','Uses the relative rise measured on a different MEMS device.'],
  drift_stress:['Let bias keep drifting','Keeps the initial spread and step noise, then lets the bias wander without returning toward its mean.'],
  family_stress:[s.label,'Holds the initial offset fixed and adds a random walk to acceleration only.'],
  persistence:['Hold the initial bias constant','The initial drift stays fixed throughout the run.'],
  grade:['Use the grade’s stability rating','Treats published stability as the RMS amplitude of a stationary bias.'],
  axis_fit:['Fit each axis separately','Uses a separate fit to each axis in the published figure.'],
  replay:['Reproduce the source figure','This fit reproduces the figure but failed a separate prediction check.'],
  window_fit:['Fit through 2 h of averaging','Uses only the source figure between 0.1 s and 2 h of averaging at 25 °C.'],
  component:['Use the component’s measured trend','Assumes the assembly follows the component despite possible differences in filtering and mounting.'],
  family:[s.label,'Borrows parameters from a study of another unit in this family.'],
  correlation_stress:[s.label,'Shortens the bias correlation time from 1 h to 100 s.'],
  slow_walk:['Let the slowest bias keep drifting','Only the slowest bias component loses its tendency to return toward zero.']
 };
 let [title,note]=cases[s.kind]||[s.label,s.warning],summary;
 if(s.kind==='walk_stress'){
  const affected=h.walk_axes[sensor].filter(a=>axes.includes(a)).join(', ');
  // A recommended profile can already be the parent fit.
  const parent=h.stress_case||h.scenario;
  const base=parent?scenarioDescription(parent,h,sensor,axes).title:'the selected fit';
  title='Add bias random walk'+(affected?' · '+affected:'');
  summary='Starts with '+(parent?'“'+base+'”':base)+' and adds wandering bias.';
  note=summary+' At 2 h of averaging, the starting model and the extra drift each contribute half the total Allan variance by assumption.';
 }
 if(s.changes_white_input)note+=' White noise also changes.';
 return {title,note,summary};
}
function fitLimitation(h,sensor){
  const intervals=h.alternative_intervals_s[sensor];
  if(intervals?.length)return 'Fit agreement concerns Allan averaging times of '+intervals.map(([lo,hi])=>timeLabel(lo)+' – '+timeLabel(hi)).join(', ')+'. Elapsed accuracy remains unverified.';
  if(h.coordinate_fit_intervals_s[sensor]?.length)return 'The fitted curve failed the independent recording check for this channel.';
  return 'No averaging interval passed all checks for this channel.';
}
const projectionScope='Standard deviation of the uncorrected first integral since startup, before clipping and quantization. Includes configured random startup and additive errors. No changing temperature, motion, gravity coupling or corrections. Alternative cases are unqualified sensitivity tests.';
function projectedReadings(r,view){
 const {sensor,axes,ids,factor,unit,quantity}=selectedChannel(view),h=r.horizon;
 const columns=Object.keys(processNames);
 const out=[],source=Object.fromEntries(ids.map((_,i)=>[axes[i],timeEvidence(r,view.split(' ')[0]+' '+axes[i])]));
 for(const sample of h.accumulation){
  const {sigma_si,variance_si,alternatives_si,known_turn_on}=sample[sensor];
  ids.forEach((j,i)=>{
   const info=source[axes[i]];
   const fields={selected_model_scope:classNameFor('scope',scopeCode(r,view.split(' ')[0]+' '+axes[i])),
    physical_validation:classNameFor('validation',validationCode(r)),device:r.identity.name,profile:r.offering.profile,profile_label:labelFor(r),sensor,axis:axes[i],
    statistic:'Uncorrected additive first integral · 1σ',quantity,unit,unit_si:sensor==='gyro'?'rad':'m/s',
    source_allan_samples:info.evidence,matched_tau_min_s:info.times[0]??null,matched_tau_max_s:info.times.at(-1)??null,
    source_record_lengths_s:info.records.length?info.records:null,
    requested_s:sample.requested_s,elapsed_s:sample.elapsed_s,samples:sample.samples,
    sample_period_s:h.usage.sample_period_s,physical_run_limit_s:h.physical_run_limit_s};
   const base=sigma_si[j];
   const contributions=Object.fromEntries(columns.map(k=>[k+'_variance_si',variance_si[k]?.[j]??null]));
   out.push({...fields,role:'Selected profile',six_axis_growth:false,basis:noiseBasis(r,sensor),sigma:base*factor,sigma_si:base,
    known_turn_on_sigma_si:known_turn_on?.sigma_si[j]??null,relative_to_selected:base>0?1:null,limitation:h.usage.restriction,...contributions});
   for(const [role,alt] of Object.entries(alternatives_si)){
    const s=h[role];
    out.push({...fields,role:'Sensitivity only · '+s.kind,basis:s.label,sigma:alt[j]*factor,sigma_si:alt[j],
     six_axis_growth:role===growthRole(h),known_turn_on_sigma_si:known_turn_on?.alternatives_si[role]?.[j]??null,relative_to_selected:base>0?alt[j]/base:null,source:s.source,limitation:s.warning,changes_white_input:s.changes_white_input});
   }
  });
 }
 return out;
}
function projectionDetails(panel,rows,view){
 const {unit,quantity}=selectedChannel(view);
 const columns=['Elapsed time','Axis',quantity+' σ ('+unit+')','Model'];
 const area=fold(panel,'Projection values by duration');
 area.className='projectionDetails';
 {
  const readings=rows.flatMap(r=>projectedReadings(r,view));
  node(area,'p',projectionScope);
  const tools=node(area,'div','','links');
  const stem='accumulated-'+view.toLowerCase().replace(' ','-');
  fileAction(tools,'Download projections JSON',()=>[{
   statistic:projectionScope,channel:view,readings,vocabulary,profiles:rows.map(r=>({classification:profileSummary(r,view),device:r.identity.name,profile:r.offering.profile,seed:r.seed,
    evidence:r.horizon.coverage,model_guide:r.horizon.guide,processes:r.horizon.process_evidence,parameter_basis:r.horizon.parameter_basis,document:r.document,
    allan:r.horizon.comparison,separate_studies:r.horizon.repeats,usage:r.horizon.usage,
    experimental_allan_intervals_s:r.horizon.alternative_intervals_s,
    sources:r.citations.map(c=>c.source.url),source_recovery:recoveryLinks(r),scenario:r.horizon.scenario,stress_case:r.horizon.stress_case,growth_case:r.horizon.growth_case,walk_case:r.horizon.walk_case}))
  },stem+'.json']);
  fileAction(tools,'Download projections CSV',()=>{
   const fields=[...new Set(readings.flatMap(r=>Object.keys(r)))];
   return [[fields,...readings.map(row=>fields.map(k=>row[k]))],stem+'.csv'];
  });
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
function walkApplies(h,sensor,axes){
 return h.walk_axes?.[sensor]?.some(a=>axes.includes(a));
}
function growthRole(h,sensor=null,axes=null){
 const role=h.guide?.extended_role;
 // On unchanged axes the parent's label is more informative than
 // a description of a hypothetical term applied only to other axes.
 if(role==='walk_case'&&sensor&&axes&&!walkApplies(h,sensor,axes))return h.stress_case?'stress_case':'scenario';
 return role==='run_scenario'?'scenario':role;
}
function accumulationPanel(box,rows,view){
 const {sensor,quantity,unit,factor,ids,axes}=selectedChannel(view);
 const times=[...new Set(rows.flatMap(r=>r.horizon.accumulation.map(w=>w.requested_s)))].sort((a,b)=>a-b);
 const wasOpen=box.querySelector('.altOptions')?.parentElement.open;
 const selected=new Set(queryState().getAll('scenario'));
 box.replaceChildren();
 if(box.id==='accumulation'){
  const heading=node(box,'div','','row');
  node(heading,'h2','Error accumulation');
  figureLink(heading,box.id);
 }else node(box,'h3','Accumulated error');
 if(!times.length){node(box,'small','No projection on this profile’s sampling grid.');return}
 const h=rows[0].horizon;
 if(rows.some(r=>r.horizon.recommendation))node(box,'small','A fit to averaging times does not validate accumulated error over the same elapsed time.');
 const measure=node(box,'small',channelName(view)+' · '+quantity.toLowerCase()+' error spread (1σ)');
 helpButton(measure,'Error spread across runs','What does 1σ mean?',panel=>{
  node(panel,'p','Imagine repeating the same run many times. One standard deviation (1σ) describes how far the errors typically spread around their mean. It gives neither a fixed offset nor a maximum error.');
  node(panel,'p',sensor==='gyro'?'Gyroscope errors add up to an angle error. The angle can exceed a full turn.':'Accelerometer errors add up to a velocity error.');
  node(panel,'p','The model accumulates errors from startup without corrections, before clipping or rounding. Changing the run duration leaves the Allan chart’s averaging times unchanged.');
 });
 if(rows.length>1){
  const terms=rows.map(r=>activeTerms(r,view));
  const different=term=>terms.some(t=>t.includes(term))&&!terms.every(t=>t.includes(term));
  if(different('startup'))node(box,'p','Only some profiles include startup bias. A constant offset cancels in Allan deviation, but its accumulated error grows in proportion to elapsed time.');
  else if(['drift','flicker','walk'].some(different))node(box,'p','The profiles include different drift processes. Omitted terms contribute no variance to the prediction.');
 }
 const requested=Number(queryState().get('elapsed')||3600);
 const active=times.includes(requested)?requested:times.includes(3600)?3600:times[0];
 const controls=node(box,'div','','duration');
 const out=node(box,'div','','elapsedResult');
 out.setAttribute('aria-live','polite');
 node(box,'small','Modeled spread across runs without corrections. '+(h.basis==='reference'&&rows.length===1?'Reference model only.':'Hardware accuracy over this time is unverified.'),'projectionNote');
 const options=node(box,'div','','altOptions');
 const toggles=new Map(),results=new Map();
 if(rows.length===1){
  for(const role of ['scenario','stress_case','growth_case','walk_case']){
   const s=h[role];
   // The HG1700 acceleration alternative has the same gyro as the
   // persistent offset case. Both original cases remain in the exports.
   if(role==='walk_case'&&!walkApplies(h,sensor,axes))continue;
   if(!s||sensor==='gyro'&&s.kind==='family_stress'&&h.scenario?.kind==='persistence')continue;
   const {title,note,summary}=scenarioDescription(s,h,sensor,axes);
   const item=node(options,'div','');
   const heading=node(item,'div','','caseHeading');
   const l=node(heading,'label','');
   const input=node(l,'input','');input.type='checkbox';input.value=role;input.checked=selected.has(role);
   l.append(title);
   if(summary){
    helpButton(heading,'Bias random walk','How does bias random walk work?',panel=>{
     node(panel,'p',note);
     node(panel,'p','The 2 h point is an assumption used to set the drift strength. It stays fixed when you change the run duration.');
    });
   }
   const description=node(item,'small',summary||note);
   description.id='assumption-'+role;
   input.setAttribute('aria-describedby',description.id);
   const result=node(item,'div','');
   result.setAttribute('aria-live','polite');
   results.set(role,result);
   input.onchange=()=>{
    const params=queryState();params.delete('scenario');
    for(const [key,control] of toggles)if(control.checked)params.append('scenario',key);
    saveAnalysis(params);draw();
   };
   toggles.set(role,input);
  }
 }
 if(toggles.size){
  const detail=fold(box,'Compare alternative assumptions');
  detail.open=wasOpen??Array.from(toggles.values()).some(input=>input.checked);
  node(detail,'small','Each case gives a separate estimate for the same duration. These estimates don’t add together or set limits on hardware error.');
  detail.append(options);
  if(h.stress_case?.kind==='drift_stress')guideLink(detail,'What changes when drift has no recovery?','drift-test');
 }else options.remove();
 const duration=node(controls,'label','Time since startup');
 const picker=node(duration,'select','');
 for(const t of times){
  const [value,unit]=t%3600===0?[t/3600,'hour']:t%60===0?[t/60,'minute']:[t,'second'];
  const option=node(picker,'option',numberLabel(value)+' '+unit+(value===1?'':'s'));
  option.value=String(t);
 }
 picker.value=String(active);
 picker.onchange=()=>{
  const params=queryState();
  if(picker.value==='3600')params.delete('elapsed');else params.set('elapsed',picker.value);
  saveAnalysis(params);draw();
 };
 function display(values,suffix=unit){
  const nums=ids.map(i=>values[i]);
  const one=new Set(nums).size===1;
  const format=n=>suffix==='×'?numberLabel(+n.toPrecision(3)):numberLabel(n);
  return (one?format(nums[0]):nums.map((n,j)=>axes[j]+' '+format(n)).join(' / '))+(suffix==='m/s'?' ':'')+suffix;
 }
 function draw(){
  const elapsed=Number(picker.value);
  out.replaceChildren();
  for(const result of results.values())result.replaceChildren();
  for(const r of rows){
   const w=r.horizon.accumulation.find(row=>row.requested_s===elapsed);
   const current=node(out,'div','','projectedValue');
   node(current,'small',rows.length>1?joinLabel(displayName(r),labelFor(r)):'Selected profile after '+timeLabel(elapsed));
   if(!w){node(current,'strong','Unavailable');continue}
   const m=w[sensor],sigma=m.sigma_si.map(x=>x*factor);
   const role=growthRole(r.horizon,sensor,axes);
   const alt=m.alternatives_si[role],residual=m.known_turn_on;
   const compact=toggles.get(role)?.checked&&alt&&residual?.alternatives_si[role]&&ids.length===1;
   node(current,'strong',display(sigma),'sigma');
   if(compact){
    const previews=results.get(role);
    const body=tableHead(previews,['Startup bias','Selected','Alternative'],'startupGrid');
    body.closest('table').setAttribute('aria-label','Sensitivity to the independent startup offset');
    for(const [name,selected,other] of [['As modeled',m.sigma_si,alt],['Known offset',residual.sigma_si,residual.alternatives_si[role]]]){
     const row=node(body,'tr','');
     node(row,'th',name).scope='row';
     node(row,'td',display(selected.map(v=>v*factor)),name==='As modeled'?'sigma':'').sortKey=selected[ids[0]];
     node(row,'td',display(other.map(v=>v*factor))).sortKey=other[ids[0]];
    }
    node(previews,'small','Known offset removes startup uncertainty only. Slow drift remains.');
   }
   if(displayedSeconds(w.elapsed_s)!==elapsed)node(current,'small',w.samples+' sample intervals · '+Number(w.elapsed_s.toPrecision(10))+' s');
   const scope=scopeCode(r,view);
   if(rows.length>1&&scope==='white')node(current,'small','White noise only · Excludes startup bias and time-dependent drift.');
   if(rows.length===1&&!compact&&ids.some(j=>m.variance_si.startup?.[j]>0.99*m.sigma_si[j]**2))
    node(current,'small','Startup uncertainty can mask differences in slow drift. Check the Allan curve separately.');
   let known;
   if(m.known_turn_on&&!compact){
    known=fold(current,'If the turn-on offset were known');
    node(known,'small','This isolates slow drift and noise by removing only the independent startup offset. Initial drift remains uncertain. An actual calibration may leave other errors.');
    const residual=m.known_turn_on;
    node(known,'strong','Selected · '+display(residual.sigma_si.map(x=>x*factor)));
    for(const [role,alt] of Object.entries(residual.alternatives_si)){
     if(rows.length===1&&!toggles.get(role)?.checked)continue;
     if(role==='walk_case'&&!walkApplies(r.horizon,sensor,axes))continue;
     const caseInfo=r.horizon[role];
     if(sensor==='gyro'&&caseInfo.kind==='family_stress'&&r.horizon.scenario?.kind==='persistence')continue;
     node(known,'small',caseInfo.label+' · '+display(alt.map(x=>x*factor)));
    }
   }
   if(rows.length>1&&scope!=='white')node(current,'small',classNameFor('scope',scope));
   const shares=Object.entries(m.variance_si).filter(([k,v])=>ids.some(i=>v[i]>0));
   if(shares.length&&ids.length===1&&scope!=='white'){
    const j=ids[0];
    const detail=node(current,'small','','dominance');
    if(shares.length===1)detail.textContent=processNames[shares[0][0]]+' accounts for all modeled variance.';
    else{
     const [top,variance]=shares.reduce((a,b)=>a[1][j]>b[1][j]?a:b);
     const percentage=100*variance[j]/(m.sigma_si[j]**2);
     detail.textContent=processNames[top]+' accounts for '+(percentage>99.9?'over 99.9':numberLabel(percentage))+'% of modeled variance.';
    }
   }
   if(r.identity.name==='sbg_pulse_40'&&shares.some(([k])=>k==='startup')){
    node(current,'small',sensor==='gyro'?
     'The model treats SBG’s 250 °/h one-year repeatability under accelerated aging as startup σ. That conversion is unverified.':
     'The 1,375 µg startup spread is an engineering assumption. SBG’s repeatability figures do not establish startup σ.');
   }
   if(rows.length>1){
    if(known)current.append(known);
    continue;
   }
   for(const [role,input] of toggles){
    if(!input.checked)continue;
    const scenario=h[role],v=m.alternatives_si[role];
    const line=node(results.get(role),'div','','relative');
    if(!v){node(line,'small','No alternative at this elapsed time.');continue}
    node(line,'strong',display(v.map(x=>x*factor)));
    if(ids.every(j=>m.sigma_si[j]>0)){
     const ratios=v.map((n,j)=>n/m.sigma_si[j]);
     node(line,'span',display(ratios,'×')+' the profile estimate');
    }
    if(scenario.kind==='experimental')node(line,'small',fitLimitation(h,sensor));
   }
  }
 }
 draw();
 projectionDetails(box,rows,view);
}
