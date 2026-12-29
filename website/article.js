// Share the selected analysis through the offline router. Section jumps alone
// should keep live charts, keyboard focus and open disclosures intact.
function analysisKey(){
 const params=queryState();
 for(const key of ['section','model'])params.delete(key);
 params.sort();
 return params.toString();
}
let lastAnalysis;
function saveAnalysis(params){
 const base=location.hash.split('?')[0];
 const query=params.toString().replace(/^model=(?=&|$)/,'model');
 const next=base+(query?'?'+query:'');
 history.replaceState(null,'',next);
 if(base.startsWith('#/compare/'))lastComparison=next;
 lastAnalysis=analysisKey();
 main.querySelector('article')?.dispatchEvent(new Event('analysischange'));
}
function figureLink(parent,id){
 const button=node(parent,'button','Copy link','copyFigure');
 button.onclick=async()=>{
  const params=queryState();
  params.delete('model');params.delete('note');params.set('section',id);
  const url=location.href.split('#')[0]+location.hash.split('?')[0]+'?'+params;
  try{
   await navigator.clipboard.writeText(url);
   button.textContent='Copied';
   setTimeout(()=>button.textContent='Copy link',1800);
  }catch{
   const field=node(parent,'input','');
   field.readOnly=true;field.value=url;field.setAttribute('aria-label','Figure link');
   field.select();field.onblur=()=>field.remove();
  }
 };
}
// Section links stay inside the offline hash router. Scrolling must not reset plots.
function articleContents(box,list){
 const links=new Map();
 let major=0;
 for(const target of box.querySelectorAll('[data-chapter]')){
  const item=node(list,'li','',target.matches('.plot,.profileSettings,.processList')?'subtopic':'');
  if(!item.className)item.value=++major;
  const link=anchor(item,target.dataset.chapter,'');
  links.set(target.id,link);
 }
 // Overview shortcuts follow the same section URLs and selected analysis as the contents.
 const shortcuts=box.querySelectorAll('[data-jump]');
 const refresh=()=>{
  for(const [id,link] of links){
   const params=queryState();
   for(const k of ['note','model'])params.delete(k);
   params.set('section',id);
   link.href=location.hash.split('?')[0]+'?'+params;
  }
  for(const a of shortcuts)a.href=links.get(a.dataset.jump).href;
 };
 const current=()=>{
  let active=list.firstChild.firstChild;
  for(const [id,link] of links){
   const target=el(id);
   if(!target)continue;
   if(id==='allan'&&link.textContent!==target.dataset.title)link.textContent=target.dataset.title;
   const bounds=target.getBoundingClientRect();
   const top=target.matches('tbody')?parseFloat(getComputedStyle(target).scrollMarginTop)+22:100;
   if(bounds.top<top&&(!target.matches('.plot')||bounds.left<=box.getBoundingClientRect().left+1||id===queryState().get('section')))active=link;
  }
  if(window.innerHeight+window.scrollY>=document.documentElement.scrollHeight-2)active=list.lastChild.firstChild;
  if(!active.hasAttribute('aria-current')){
   list.querySelector('[aria-current]')?.removeAttribute('aria-current');
   active.setAttribute('aria-current','location');
  }
 };
 refresh();current();
 box.addEventListener('analysischange',refresh);
 box.addEventListener('change',()=>{refresh();current()});
 const revisit=event=>{
  const link=event.target.closest('a');
  if(link&&link.hash===location.hash)scrollGuide(queryState().get('section'));
 };
 list.onclick=revisit;
 for(const a of shortcuts)a.onclick=revisit;
 window.addEventListener('scroll',current,{passive:true,signal:pageEvents.signal});
 const viewport=box.querySelector('.compareScroll');
 if(viewport){
  const head=viewport.querySelector('thead');
  function measureTable(){
   viewport.style.setProperty('--head',head.offsetHeight+'px');
   viewport.classList.toggle('fits',head.offsetWidth<=viewport.clientWidth);
  }
  measureTable();
  const resize=new ResizeObserver(measureTable);
  resize.observe(head);resize.observe(viewport);
  pageEvents.signal.addEventListener('abort',()=>resize.disconnect(),{once:true});
  viewport.addEventListener('scroll',current,{passive:true});
 }
}
function sectionLink(parent,id,text){
 const a=anchor(parent,text,'');
 a.dataset.jump=id;
 return a;
}
function chapter(block,id,label){
 block.id=id;block.dataset.chapter=label;
 return block;
}
function componentSpecs(r){
 if(!isPerceptionModel(r))return [];
 return (lidar.devices[r.identity.model_name]||[]).filter(s=>s.evidence==='published'&&s.value!=null);
}
function hardwareFields(r){
 const result=fields(r);
 const specs=componentSpecs(r);
 const names={adc_bits:'ADC resolution',imu_component:'IMU component',imu_origin_in_lidar_frame:'IMU origin in LiDAR frame'};
 for(const s of specs){
  const sensor=/^(gyro|accel)_full_scale(_options)?$/.exec(s.parameter)?.[1];
  const axis=s.axis&&s.axis!=='all/unspecified'?s.axis:'';
  const id=sensor?sensor+'_range':'spec_'+s.parameter+axis;
  const source=lidar.sources[s.source_id];
  const name=names[s.parameter]||lidar.labels?.[s.source_id]?.[s.parameter]||human(s.parameter);
  const description=sensor?result[id].description:joinLabel(name,axis);
  // Repeated claims with different conditions stay in the source register.
  if(result[id]?.record)continue;
  const prefix=s.statistic?.startsWith('±')?'±':s.statistic==='strict upper bound'?'< ':'';
  const value=sensor?[s.value].flat().map(v=>'±'+v).join(', '):
   Array.isArray(s.value)?s.value.join(s.parameter.endsWith('_bounds')?' – ':', '):prefix+s.value;
  result[id]={description,default:value,unit:(s.unit||'').replaceAll('deg/','°/'),evidence:s.evidence,
   sources:[{url:source.url}],record:s};
 }
 return result;
}
function rangeText(k,p){
 return p?.record?p.default+' '+p.unit:quantity(k,p);
}
// Exports belong to their source blocks. Replacing a plot or channel drops stale actions.
const artifacts=new WeakMap();
function fileAction(parent,label,make){
 if(!parent.closest('.deviceArticle,.familyArticle,.comparisonArticle')){
  node(parent,'button',label).onclick=()=>{const [data,name]=make();if(name.endsWith('.csv'))saveCSV(data,name);else download(data,name)};
  return;
 }
 parent.dataset.files='';
 if(!artifacts.has(parent))artifacts.set(parent,[]);
 artifacts.get(parent).push({label,make});
}
function characterizationCSV(r){
 const rows=[['sensor','axis','source','unit','segment','tau_s','observed_deviation','configured_deviation','source_sha256',
  'provisional','source_low95','source_high95','experimental_board_deviation','board_region','whole_record_windows',
  'observed_over_configured','observed_over_board','printed_statistic','printed_unit','reading_allowance_decades']];
 for(const [sensor,source] of Object.entries(r.horizon.comparison)){
  for(const [axis,t] of Object.entries(source.traces)){
   let segment=1;
   t.tau_s.forEach((tau,i)=>{
    if(t.gap_indices.includes(i))segment++;
    const board=t.board_deviation?.[i],configured=t.agreement?.configured_deviation[i];
    const span=r.horizon.board_fit?.panels[sensor][axis].calibration_s;
    const region=span?(tau<span[0]?tau>=0.1?'white calibration':'below calibration':tau>span[1]?'extrapolation':'slow calibration'):'';
    rows.push([sensor,axis,source.url,source.unit,segment,tau,t.deviation[i],configured,source.source_sha256,
     source.provisional,t.source_limits95?.[i]?.[0],t.source_limits95?.[i]?.[1],board,region,
     r.horizon.source_record_s?Math.floor(r.horizon.source_record_s/tau):null,
     configured?t.deviation[i]/configured:null,board?t.deviation[i]/board:null,
     t.printed_statistic,t.printed_unit,t.reading_allowance_decades]);
   });
  }
 }
 return rows;
}
// ZIP32, UTF-8 names, raw DEFLATE. Browser gzip supplies CRC32 and uncompressed size.
async function deviceZip(files){
 const encoder=new TextEncoder(),body=[],index=[];
 let offset=0,bytes=0;
 for(const [filename,content] of files){
  const name=encoder.encode(filename);
  const stream=new Blob([content]).stream().pipeThrough(new CompressionStream('gzip'));
  const gzip=new Uint8Array(await new Response(stream).arrayBuffer());
  const data=gzip.subarray(10,-8);
  const header=new Uint8Array(26),view=new DataView(header.buffer);
  view.setUint16(0,20,true);view.setUint16(2,2048,true);view.setUint16(4,8,true);
  view.setUint16(8,33,true);
  header.set(gzip.subarray(-8,-4),10);view.setUint32(14,data.length,true);
  header.set(gzip.subarray(-4),18);view.setUint16(22,name.length,true);
  body.push(new Uint8Array([80,75,3,4]),header,name,data);
  const directory=new Uint8Array(46);
  directory.set([80,75,1,2,20,0]);directory.set(header,6);
  new DataView(directory.buffer).setUint32(42,offset,true);
  index.push(directory,name);
  offset+=30+name.length+data.length;bytes+=46+name.length;
 }
 const end=new Uint8Array(22),view=new DataView(end.buffer);
 end.set([80,75,5,6]);
 view.setUint16(8,files.size,true);view.setUint16(10,files.size,true);
 view.setUint32(12,bytes,true);view.setUint32(16,offset,true);
 return new Blob([...body,...index,end],{type:'application/zip'});
}
function deviceExports(row,article,r){
 const stem=r.identity.name+'-'+r.offering.profile;
 const readings=characterizationCSV(r);
 fileAction(row,'Selected profile · JSON',()=>[r.document,stem+'.json']);
 fileAction(row,'Engineering parameters · CSV',()=>[[['parameter','description','value','unit','evidence','source_urls'],
  ...Object.entries(fields(r)).map(([key,p])=>[key,p.description,Array.isArray(p.default)?JSON.stringify(p.default):p.default,
   p.unit,p.evidence,(p.sources||[]).map(s=>s.url).join(' ')])],stem+'-parameters.csv']);
 fileAction(row,'Engineering parameters and provenance · JSON',()=>[{
  identity:r.identity,profile:r.offering,settings:r.parameters,parameters:fields(r),hardware:componentSpecs(r),
  citations:r.citations,source_recovery:recoveryLinks(r)
 },stem+'-parameters.json']);
 if(readings.length>1)fileAction(row,'Characterization readings · CSV',()=>[readings,stem+'-readings.csv']);
 articleExports(row,article,stem,displayName(r),()=>labelFor(r)+' · '+channelName(plotView),r);
}
function profileExports(row,article,rows,compare=false){
 const stem=compare?'comparison':family(rows[0]);
 const data=rows.map(r=>({identity:r.identity,profile:r.offering,scope:scopeCode(r),
  rate_hz:r.offering.output_hz,hardware:hardwareFields(r),noise_basis:noiseBasis(r),channels:r.channels,
  citations:r.citations,document:r.document}));
 fileAction(row,compare?'Selected profiles and specifications · JSON':'Variant specifications and profiles · JSON',()=>[data,stem+'-variants.json']);
 fileAction(row,'Configured noise · CSV',()=>[[['device','profile','scope','rate_hz','noise_basis','channel','walk','unit'],
  ...rows.flatMap(r=>channels.map(c=>[displayName(r),labelFor(r),classNameFor('scope',scopeCode(r)),r.offering.output_hz,
   noiseBasis(r,c.startsWith('Gyro')?'gyro':'accel'),c,r.channels[c].walk,c.startsWith('Gyro')?'°/√h':'m/s/√h']))],stem+'-noise.csv']);
 articleExports(row,article,stem,compare?'Compare sensors':familyName(rows[0]),
  ()=>joinLabel(countLabel(rows.length,'selected profile'),compare&&channelName(plotView)));
}
function articleExports(row,article,stem,name,subtitle,r=null){
 const compare=article.matches('.comparisonArticle');
 const button=node(row,'button','Export','exportButton');
 button.setAttribute('aria-haspopup','dialog');
 button.onclick=async()=>{
  const dialog=node(article,'dialog','','classDialog exportDialog');
  dialog.setAttribute('aria-label','Export');
  const head=node(dialog,'div','','row');
  node(head,'h3','Export · '+name);
  node(head,'button','Close').onclick=()=>dialog.close();
  dialog.onclose=()=>dialog.remove();
  dialog.showModal();
  node(dialog,'small',subtitle());
  const status=node(dialog,'p','Preparing files…');
  try{
   const data=article.datasetReady?await article.datasetReady.catch(()=>null):true;
   if(!dialog.isConnected)return;
   if(data)status.remove();else status.textContent='The plot dataset is missing. Individual files remain available.';
   const actions=Array.from(article.querySelectorAll('[data-files]')).flatMap(p=>artifacts.get(p));
   const bundle=node(dialog,'button',r?'Complete device package · ZIP':compare?'Selected comparison · ZIP':'Family comparison · ZIP');
   bundle.disabled=!data;
   node(dialog,'small',compare?'Includes the selected profiles, plot arrays, projections and supporting evidence. Original documents are linked in References.':r?'Selected profile, chart arrays, evidence and available alternatives. Original documents are linked in References.':'Includes the profiles shown in the table and available family research. Original documents are linked in References.');
   const groups=[
    ['Model configuration',/^Selected profile · JSON$/],
    ['Engineering parameters',/^(Engineering parameters|Selected profiles|Variant specifications|Configured noise)/],
    ['Measurements and predictions',/^(Characterization readings|Download projections)/],
    ['Evidence and assumptions',/^(Export research evidence|Download model evidence|Export family research)/]
   ].map(([title,pattern])=>{
    const group=node(dialog,'div','','exportGroup');
    node(group,'h4',title);
    return {group,pattern};
   });
   const supporting=fold(dialog,'Individual studies, scenarios and calculations');
   for(const {label,make} of actions){
    const [value,name]=make(),csv=name.endsWith('.csv');
    const group=groups.find(g=>g.pattern.test(label))?.group;
    const title=group?label.replace(/^(Download|Export) /,'').replace(/( · | )(CSV|JSON)$/,''):label;
    const action=node(group||supporting,'button',group?title.charAt(0).toUpperCase()+title.slice(1):title);
    if(group||!label.includes('JSON')&&!label.includes('CSV'))action.append(csv?' · CSV':' · JSON');
    if(group)action.setAttribute('aria-label',label);
    action.onclick=()=>csv?saveCSV(value,name):download(value,name);
    action.title=name;
    if(actions.filter(a=>a.label===label).length>1)node(action,'small',name);
   }
   for(const {group} of groups)if(group.childElementCount===1)group.remove();
   if(supporting.childElementCount>1)dialog.append(supporting);else supporting.remove();
   bundle.onclick=async()=>{
    bundle.disabled=true;
    try{
     const files=new Map();
     for(const {make} of actions){
      const [value,name]=make();
      const content=name.endsWith('.csv')?csvText(value):JSON.stringify(value,null,2);
      // Two registers can supply distinct files under the same device name.
      let path=name;
      for(let i=2;files.has(path);i++)path=i+'-'+name;
      files.set(path,content);
     }
     if(compare||r)files.set(stem+'-plots.json',JSON.stringify(data));
     if(r){
      files.set(stem+'-model.json',JSON.stringify(r));
     }
     const url=URL.createObjectURL(await deviceZip(files));
     const a=document.createElement('a');a.href=url;a.download=stem+'.zip';a.click();
     setTimeout(()=>URL.revokeObjectURL(url),10000);
    }catch(error){node(dialog,'p','Package creation failed. Individual files remain available.');console.error(error)}
    finally{bundle.disabled=false}
   };
  }catch(error){status.textContent='Missing chart data. Keep the catalog-data folder beside the page.';console.error(error)}
 };
}
function articleReferences(article,r,profiles=record(r).profiles){
 const refs=chapter(article.querySelector('.refs')||section(article,'References'),'references','References');
 refs.classList.add('refs');
 let n=refs.querySelectorAll('article').length;
 for(const entry of article.querySelectorAll('.studySource')){
  const study=entry.study;
  const match=[...refs.querySelectorAll('article')].find(item=>
   [...item.querySelectorAll('a')].some(a=>a.href===study.url)&&
   (!study.sha256||item.textContent.includes(study.sha256)));
  const item=match||node(refs,'article','');
  if(!match){
   item.id='ref-'+(++n);
   node(item,'strong','['+n+'] '+studyTitle(study));
  }
  const number=item.id.slice(4);
  for(const a of article.querySelectorAll('.footnote')){
   if(new URLSearchParams(a.hash.split('?')[1]).get('note')!==entry.id)continue;
   a.textContent='['+number+']';a.setAttribute('aria-label','Open reference '+number);
  }
  entry.firstChild.remove();
  // Keep the study's original record available without repeating the same links.
  const urls=new Set([...item.querySelectorAll('a')].map(a=>a.href));
  const duplicate=match&&[...entry.querySelectorAll('a')].every(a=>urls.has(a.href));
  if(duplicate&&item.querySelector('details')){
   const details=item.querySelector('details');
   if(study.locator)details.before(node(item,'small',study.locator));
   details.append(entry);
  }else{
   if(!match)entry.querySelector('a').textContent='Original source ↗';
   item.append(entry);
  }
  if(study.sha256&&!match)node(fold(item,'Citation details'),'small','SHA-256 '+study.sha256);
 }
 const seen=new Map();
 function sourceReference(source){
  const key=source.source_sha256||source.url;
  if(seen.has(key))return seen.get(key);
  const item=[...refs.querySelectorAll('article')].find(block=>source.source_sha256&&block.textContent.includes(source.source_sha256)||
   [...block.querySelectorAll('a')].some(a=>a.href===source.url)&&(!source.source_sha256||!block.textContent.includes('SHA-256')));
  if(item){
   node(item,'small',source.title);
   seen.set(key,item);
   return item;
  }
  const ref=node(refs,'article','');ref.id='ref-'+(++n);
  node(ref,'strong','['+n+'] '+source.title);
  const bar=node(ref,'div','','links');
  link(bar,source.url,'Original source ↗');
  const capture=reviewedSource(source.url,source.source_sha256);
  if(capture)link(bar,capture.url,capture.label+' ↗');
  if(source.source_sha256)node(fold(ref,'Citation details'),'small','SHA-256 '+source.source_sha256);
  seen.set(key,ref);
  return ref;
 }
 for(const profile of profiles){
  for(const source of Object.values(profile.horizon.comparison))if(source.url)sourceReference(source);
 }
 for(const node of article.querySelectorAll('#evidence h4,#evidence p')){
  if(!node.familySource?.url)continue;
  const item=sourceReference(node.familySource),number=item.id.slice(4);
  footnote(node,item.id,'['+number+']','Open reference '+number);
 }
 if(!n)node(refs,'p',r.horizon.basis==='reference'?'No external hardware source applies to this reference.':'No source document is attached.');
}
