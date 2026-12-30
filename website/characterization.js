// Keep the distinction between the selected configuration and optional study overlays.
const symbols={published:'●',reported:'●',derived:'=',inferred:'≈',conflict:'!',source:'●',fit:'◐',assumed:'△',estimate:'◇',proxy:'P',unknown:'?',off:'—',na:'∅'};
function markEvidence(element,kind){
 element.classList.add('evidenceCode',kind);
 element.dataset.symbol=symbols[kind]||'';
}
const classNameFor=(key,value)=>vocabulary[key].values[value][0];
function scopeCode(r,view){
 const terms=view?activeTerms(r,view):['gyro','accel'].flatMap(s=>r.horizon.usage[s].terms);
 if(terms.some(t=>['drift','flicker','walk'].includes(t)))return 'dynamic';
 if(terms.includes('startup'))return 'startup';
 if(terms.includes('white'))return 'white';
 return r.horizon.usage.noise_input==='zero'?'ideal':'none';
}
function helpButton(parent,title,name,describe,label='i'){
 const button=node(parent,'button',label,label==='i'?'classInfo':'classValue');
 button.type='button';
 button.setAttribute('aria-label',name);
 button.setAttribute('aria-haspopup','dialog');
 button.onclick=event=>{
  event.stopPropagation();
  const panel=node(main,'dialog','','classDialog');
  panel.setAttribute('aria-label',title);
  const head=node(panel,'div','','row');
  node(head,'h3',title);
  const close=node(head,'button','Close');
  close.onclick=()=>panel.close();
  describe(panel);
  panel.onclose=()=>{panel.remove();if(document.activeElement===document.body)button.focus({preventScroll:true})};
  panel.showModal();close.focus();
 };
 return button;
}
function classHelp(parent,key,values=[],describe=null,label='i'){
 const spec=vocabulary[key];
 const name=spec.title+' · '+(values.map(v=>classNameFor(key,v)).join(', ')||'Definitions');
 return helpButton(parent,spec.title,name,panel=>{
  node(panel,'p',spec.meaning);
  if(describe)describe(panel);
  const list=node(panel,'dl','');
  for(const [code,[title,meaning]] of Object.entries(spec.values)){
   const selected=values.includes(code);
   const entry=node(list,'div','',selected?'chosen':'');
   const term=node(entry,'dt',(selected?'Selected · ':'')+title);
   if(symbols[code])markEvidence(term,code);
   node(entry,'dd',meaning);
  }
 },label);
}
function scopeCell(row,r){
 const cell=node(row,'td','','scopeCell'),code=scopeCode(r);
 const title=classNameFor('scope',code);
 cell.sortKey=title;
 node(cell,'span',title);
 classHelp(cell,'scope',[code]);
}
function classified(list,key,code,text,describe){
 const dd=metricRow(list,vocabulary[key].title,text||classNameFor(key,code));
 if(symbols[code])markEvidence(dd,code);
 classHelp(dd.previousElementSibling,key,[code],describe);
 return dd;
}
function mechanism(r,key,sensors){
 const h=r.horizon,fields=vocabulary[key].terms;
 const details=sensors.flatMap(sensor=>fields.map(term=>({
  sensor,term,raw:h.process_evidence[sensor][term],basis:h.parameter_basis[sensor][term]
 })));
 const enabled=details.filter(d=>d.basis!=='off');
 const values=[...new Set(enabled.map(d=>d.basis))];
 if(!values.length)values.push('off');
 return {values,details,enabled};
}
function evidenceNote(panel,r,details){
 const h=r.horizon,source=h.usage.source_inputs;
 node(panel,'strong',joinLabel(displayName(r),labelFor(r)));
 for(const {sensor,term,raw,basis} of details){
  const axis=sensor==='gyro'?'Gyroscope':'Accelerometer';
  const status=classNameFor('basis',basis);
  const reason=term==='white'?noiseBasis(r,sensor):term==='rate_random_walk'&&basis==='fit'?'Study coefficient with assumed persistence':raw;
  node(panel,'small',joinLabel(axis,human(term),status,reason));
  if(term==='turn_on'&&basis!=='off'){
   const gyro=sensor==='gyro',config=r.document[gyro?'gyroscope':'accelerometer'];
   const std=config.turn_on_bias_std;
   const values=Array.isArray(std)?std:[std,std,std];
   node(panel,'small','Startup σ · '+axisValues(values.map(v=>gyro?v*180/Math.PI:v))+(gyro?' °/s':' m/s²')+'. A fresh offset is drawn at startup and held constant for that run.');
  }
  if(term==='gauss_markov'&&basis!=='off')node(panel,'small',joinLabel('Correlation time',timeLabel(h.usage[sensor].correlation_s),h.process_evidence[sensor].correlation_s));
 }
 if(!details.length)node(panel,'small','No sensor filter is configured. Output rate alone cannot identify a filter.');
 node(panel,'p',h.usage.restriction);
 if(details.some(d=>d.term==='white')&&source?.url){
  link(panel,source.url,'Noise input · '+source.title+' ↗');
  const citation=r.citations.find(c=>c.source.url===source.url);
  if(citation?.capture)link(panel,citation.capture,'Dated archive ↗');
 }
 if(el('model')){
  const inspect=node(panel,'button','Inspect profile parameters');
  inspect.onclick=()=>{
   panel.close();
   const detail=el('model').querySelector('.profileSettings');
   detail.open=true;detail.firstChild.focus();
  };
 }else{
  const ref=anchor(panel,'Inspect profile evidence →',deviceUrl(r)+'?model');
  ref.onclick=()=>panel.close();
 }
}
function coverageTable(table,rows){
 const body=chapter(node(table,'tbody','','characterization'),'coverage','Model characterization');
 const heading=node(node(body,'tr',''),'th','','groupTitle');
 node(heading,'h2',body.dataset.chapter);
 heading.colSpan=rows.length+1;heading.scope='rowgroup';
 const advanced=[];
 for(const key of ['white','startup','dynamic','validation','drift','flicker','walk','scale','nonlinear','misalignment','thermal','cross','quantization','clipping','filter']){
  const tr=node(body,'tr',''),th=node(tr,'th',vocabulary[key].title);
  th.scope='row';classHelp(th,key);
  if(body.rows.length>5){tr.hidden=true;advanced.push(tr)}
  for(const r of rows){
   const td=node(tr,'td','');
   if(key==='validation'){
    const code=validationCode(r);
    const button=classHelp(td,key,[code],p=>node(p,'strong',joinLabel(displayName(r),labelFor(r))),code==='known'?timeLabel(r.horizon.physical_run_limit_s):classNameFor(key,code));
    markEvidence(button,code);
    continue;
   }
   const {values,details,enabled}=mechanism(r,key,['gyro','accel']);
   const channels=new Set(enabled.map(d=>d.sensor));
   const channel=channels.size===1?(channels.has('gyro')?' · gyro':' · accel'):'';
   const label=values.map(v=>symbols[v]+' '+classNameFor(key,v)).join(' / ')+channel;
   const button=classHelp(td,key,values,box=>evidenceNote(box,r,details),label);
   button.classList.add(values[0]);
   if(values.length>1)button.classList.add('mixed');
   button.setAttribute('aria-label',joinLabel(displayName(r),labelFor(r),vocabulary[key].title,label));
  }
 }
 const cell=node(node(body,'tr',''),'td','');
 cell.colSpan=rows.length+1;
 const toggle=node(cell,'button','Show all error mechanisms');
 toggle.setAttribute('aria-expanded','false');
 toggle.onclick=()=>{
  const open=advanced[0].hidden;
  for(const tr of advanced)tr.hidden=!open;
  toggle.textContent=open?'Show fewer mechanisms':'Show all error mechanisms';
  toggle.setAttribute('aria-expanded',String(open));
 };
}
function validationCode(r){
 return r.horizon.basis==='reference'?'na':r.horizon.physical_run_limit_s==null?'unknown':'known';
}
function profileSummary(r,view){
 const h=r.horizon,{sensor}=selectedChannel(view),info=timeEvidence(r,view);
 const scope=scopeCode(r,view),fit=h.recommendation?'figure_fit':h.ingestion?.comparison?.decision||'unknown';
 const provenance=h.usage.noise_input,validation=validationCode(r);
 const long=h.basis==='reference'?'na':scope==='dynamic'?(fit==='reported_fit'||h.recommendation?'fit':'modeled'):info.times.length?'partial':'unknown';
 const projection=!info.times.length?(scope==='white'?'partial':'model'):
  info.gaps||info.traces.some(trace=>r.preview_x.some(t=>t<trace.tau_s[0]||t>trace.tau_s.at(-1)))?'outside':'inside';
 return {scope,fit,provenance,validation,long,projection,basis:h.parameter_basis[sensor].white};
}
