// Each control selects an exact Python result, including the caption and units.
let guideData;
const guideLink=(box,title,id)=>anchor(box,title,'#/methodology/'+id);
function experiment(parent,id){
 const figure=node(parent,'figure','','experiment');
 figure.id=id;
 const controls=node(figure,'div','','controls');
 const legend=node(figure,'div','','axes');
 const panel=node(figure,'div','','figures');
 const windows=id==='analysis'?node(figure,'div','','recordWindows'):null;
 const caption=node(figure,'figcaption','');
 if(id==='analysis')expandControl(controls,figure,'Allan deviation and spectrum');
 if(id==='accumulation')expandControl(controls,figure,'Accumulated angle');
 caption.setAttribute('aria-live','polite');
 const meta=fold(figure,'Figure data and controls');
 const info=node(meta,'small','');
 const observer=new IntersectionObserver(events=>{
  if(!events.some(e=>e.isIntersecting)||!figure.isConnected)return;
  observer.disconnect();
  guideData??=new Response(new Blob([Uint8Array.from(atob('/*EXAMPLES*/'),s=>s.charCodeAt(0))]).stream()
   .pipeThrough(new DecompressionStream('gzip'))).json();
  guideData.then(data=>{if(figure.isConnected)initialize(data[id])});
 },{rootMargin:'320px'});
 observer.observe(figure);
 activeCharts.set(figure,()=>observer.disconnect());
 function initialize(options){
  let current=options[0],charts=[];
  const keys=[...new Set(options.flatMap(o=>Object.keys(o.settings)))];
  const selects=keys.map(key=>selectControl(controls,key,[...new Set(options.map(o=>o.settings[key]).filter(Boolean))],current.settings[key],value=>{
   const desired={...current.settings,[key]:value};
   current=options.find(o=>Object.entries(desired).every(([k,v])=>!(k in o.settings)||o.settings[k]===v));
   draw();
  }));
  const reset=node(controls,'button',id==='transfer'?'Ideal response':'Reset');
  reset.onclick=()=>{current=id==='transfer'?options.find(o=>Object.values(o.settings).every(v=>parseFloat(v)===0)):options[0];draw()};
  if(id==='analysis')node(meta,'button','Download synthetic IMU config').onclick=()=>download(current.reference_config,'synthetic-imu-config.json');
  node(meta,'button','Download figure JSON').onclick=()=>download(current,id+'.json');
  const zoom=node(meta,'button','Reset zoom');
  zoom.onclick=()=>charts.forEach(c=>c.dispatchAction({type:'dataZoom',start:0,end:100}));
  function draw(){
   const {settings,seed,samples,dt}=current;
   const plots=current.plots;
   selects.forEach((s,i)=>{s.parentNode.hidden=!(keys[i] in settings);s.value=settings[keys[i]]||''});
   caption.textContent=current.caption;
   if(windows){
    const last=plots[0].extra_x.Simulation.at(-1);
    windows.replaceChildren();
    node(windows,'strong',settings.Record+' simulated record · '+current.disjoint_windows+' non-overlapping windows at the last estimate');
    const strip=node(windows,'div','');
    for(let j=0;j<current.disjoint_windows;j++)node(strip,'span','τ = '+timeLabel(last));
   }
   info.textContent='Paper §'+current.paper+(seed!=null?' · '+('Seed '+seed)+' · '+samples+' samples · Δt '+dt+' s':'')+' · Ctrl + wheel to zoom, drag to pan.';
   panel.querySelectorAll('.chartHost').forEach(h=>{activeCharts.get(h)();activeCharts.delete(h)});
   panel.replaceChildren();legend.replaceChildren();
   const names=[...new Set(plots.flatMap(p=>Object.keys(p.lines)))];
   const color=name=>({Ideal:'#667887',Simulation:'#00695c',Combined:'#172e3b',White:'#225ab0','Gauss–Markov':'#a25212',Flicker:'#754999',Walk:'#526823','Turn-on bias':'#914568'}[name]||colors[names.indexOf(name)%colors.length]);
   const component=name=>['analysis','accumulation'].includes(id)&&!['Combined','Simulation'].includes(name);
   charts=plots.map((p,index)=>{
    const slot=node(panel,'div','');
    const title=id==='accumulation'?'Accumulated angle':id==='analysis'?(index?settings.Spectrum==='PSD'?'Power spectral density':'Amplitude spectral density':'Allan deviation'):'';
    if(title)node(slot,'h3',title);
    const raw=p.unit==='Allan deviation (rad/s)'?'rad/s':p.unit;
   const yDisplay=id==='accumulation'?{label:raw,unit:'rad'}:title||['°/s','rad/s','m/s²'].includes(raw)?ordinate(title,raw,raw==='m/s²'?'Accel':'Gyro'):
     {label:raw==='rad'?'Angle (rad)':raw,unit:raw};
    const host=node(slot,'div','','chartHost');
    host.setAttribute('role','img');host.setAttribute('aria-label',joinLabel(title,yDisplay.label)+' versus '+p.xlabel+' · '+Object.keys(p.lines).join(', '));
    const chart=chartInstance(host);
    const vector=id==='frames',fixed=vector||p.scatter;
    const axis=(label,side)=>({...axisOptions(label,p.log?'log':'linear',side),...(vector&&side==='y'?{nameGap:34}:{}),...(fixed?{min:vector?-1.1:-4,max:vector?1.1:4}:{})});
    const series=Object.entries(p.lines).map(([name,y],i)=>{
     const x=p.extra_x[name]||p.x;
     return {name,type:p.scatter&&!i?'scatter':'line',symbolSize:4,showSymbol:vector,color:color(name),
      lineStyle:{width:name==='Combined'?2.6:1.8,type:component(name)?'dotted':p.references.includes(name)||name==='Ideal'?'dashed':'solid'},
      data:y.map((v,j)=>p.log&&(x[j]<=0||v<=0)?null:[x[j],v])};
    });
    if(vector){
     series.forEach((trace,i)=>{
      trace.symbol='arrow';trace.symbolSize=11;
      trace.data=[{value:trace.data[0],symbol:'none'},{value:trace.data[1],symbolRotate:current.arrow_angles[i]}];
     });
     series.unshift({type:'line',silent:true,showSymbol:false,data:current.mount_outline,
      lineStyle:{color:'#617187',width:1.5,type:'dashed'},tooltip:{show:false}});
    }
    chart.setOption({animation:false,grid:vector?{left:54,right:26,top:22,bottom:58}:{left:73,right:22,top:18,bottom:51},xAxis:{...axis(p.xlabel,'x'),...(p.log?{min:'dataMin',max:'dataMax'}:{})},yAxis:{...axis(yDisplay.label,'y'),...(id==='analysis'&&!index?{min:'dataMin',max:'dataMax'}:{})},
     tooltip:{trigger:fixed?'item':'axis',renderMode:'richText',confine:true,axisPointer:crosshair(),
      formatter:items=>[items].flat().map(a=>a.seriesName+' · '+p.xlabel+' '+numberLabel(a.value[0])+' → '+numberLabel(a.value[1])+' '+yDisplay.unit).join('\n')},
     legend:{show:false},series,dataZoom:fixed?[]:[{type:'inside',zoomOnMouseWheel:'ctrl',preventDefaultMouseMove:false}]});
    return chart;
   });
   zoom.hidden=plots[0].scatter||id==='frames';
   if(charts.length===2&&id!=='analysis'&&settings.Process!=='Gauss–Markov'){
    charts.forEach(c=>c.group='guide-'+id);echarts.connect('guide-'+id);
   }
   for(const name of names){
    const label=['analysis','accumulation'].includes(id)?({Walk:'Rate random walk',Combined:'Analytical prediction',White:'White noise'}[name]||name):name;
    const b=node(legend,'button',(component(name)?'··· ':plots.some(p=>p.references.includes(name))||name==='Ideal'?'┄ ':'━ ')+label);
    b.style.color=color(name);b.setAttribute('aria-pressed','true');
    b.onclick=()=>{
     const show=b.getAttribute('aria-pressed')==='false';
     b.setAttribute('aria-pressed',String(show));
     charts.forEach(c=>c.dispatchAction({type:show?'legendSelect':'legendUnSelect',name}));
    };
   }
  }
  draw();
 }
}
function contentsList(box){
 box.classList.add('reader');
 const contents=fold(box,'On this page');contents.className='contents';
 const desktop=matchMedia('(min-width: 960px)');
 contents.open=desktop.matches;
 desktop.addEventListener('change',event=>{contents.open=event.matches},{signal:pageEvents.signal});
 return node(contents,'ol','');
}
function readingGuide(box){
 const list=contentsList(box);
 const body=node(box,'div','');
 const intro=section(body);
 node(intro,'h1','Understanding IMU errors');
 node(intro,'p','Follow a motion sample from ideal input to reported increment. Change one error at a time, then see what survives averaging.','lead');
 node(intro,'small','Illustrative Python simulations and analytical predictions. No hardware measurements.');
 const actions=node(intro,'div','','links');
 guideLink(actions,'Explore the model ↓','pipeline').className='button';
 function chapter(id,title,label){
  guideLink(node(list,'li',''),label||title,id);
  const block=section(body,title);block.id=id;return block;
 }
 const text=(b,t)=>node(b,'p',t);
 const pipeline=chapter('pipeline','How the model works','Signal path');
 text(pipeline,'An external simulator supplies time, gravity-excluded velocity, orientation and optional temperature. The first sample establishes the start state. Each subsequent sample closes one interval.');
 const path=node(pipeline,'div','','path');
 const stages=[
  ['External truth','Time, velocity, orientation','frames'],
  ['Ideal increments','Body Δv and Δθ','frames'],
  ['Average rates','Divide by the interval','frames'],
  ['Channel response','Scale, radial gain, thermal bias and rotation','transfer'],
  ['Additive errors','Startup, drift, flicker and white noise','signals'],
  ['Saturation','Limit each rate component','electronics'],
  ['Quantization','Round to discrete levels','electronics'],
  ['Encode','Multiply by Δt and output scales','output'],
  ['Report increments','Deliver Δv and Δθ to the caller','integration']];
 for(const [title,start,end] of [['Ideal measurement',0,3],['Physical sensor errors',3,5],['Output electronics and reporting',5,9]]){
  const phase=node(path,'div','','phase');
  node(phase,'h3',title);
  for(let i=start;i<end;i++){
   const [stage,description,id]=stages[i];
   const a=guideLink(phase,'',id);
   node(a,'small',String(i+1).padStart(2,'0'));node(a,'strong',stage);node(a,'span',description);
  }
 }
 node(pipeline,'small','Adapted from Figure 1.1. Vehicle dynamics, gravity, navigation and estimation belong to the caller.');
 const frames=chapter('coordinates','Which way is forward?','Frames and mounting');
 text(frames,'Look down the positive Z axis. The world acceleration points east along X. Turn the body counterclockwise and watch the same vector acquire a negative body Y component. The starting orientation maps body coordinates to world coordinates. Its transpose brings the velocity change into the starting body axes.');
 text(frames,'Mount σ sets the spread of a seeded Z misalignment drawn once per run. The arrows show positive X directions. The dashed outline represents a sensor mounted in the body, viewed from above. Aligned axes overlap. The gyro stays aligned in this example.');
 experiment(frames,'frames');
 guideLink(frames,'Rotation convention · §2.1','rotation-convention');
 const response=chapter('response','Offset, gain and curvature','Deterministic errors');
 text(response,'At zero input a fixed offset remains. A scale error changes the slope. Enable radial gain and add a Y input to see why the X response depends on the whole vector. These exaggerated settings isolate the effect. The offset represents one fixed startup realization.');
 experiment(response,'transfer');
 guideLink(response,'Scale factor and radial nonlinearity · §3.3','scale-factor-and-radial-nonlinearity');
 node(response,'h3','What happens when the input reverses?');
 text(response,'Apply acceleration along X only. Change the calibration term to see cross-axis leakage, a gain drawn once per run, or curvature confined to one axis. This example uses exaggerated coefficients and a 4 m/s² range with clipping off.');
 experiment(response,'triad');
 node(response,'h3','What changes with temperature?');
 text(response,'The temperature ramp uses +0.001 rad/s per °C of bias, +0.002 per °C of gain and +0.01 per °C of noise amplitude. Reverse the input to separate the gain contribution from the offset. Omitting temperature bypasses these corrections.');
 experiment(response,'thermal');
 guideLink(response,'Thermal coefficients · §3.2','thermal-state');
 const noise=chapter('processes','Five ways a stationary gyro can move','Stochastic processes');
 text(noise,'Compare 16 seconds at zero true rate. Double the sampling rate with white noise selected. Rate samples spread out while individual angle increments shrink. For density N and interval Δt the two standard deviations are N/√Δt and N√Δt.');
 text(noise,'Switch to Gauss–Markov for stationary drift with memory, or Walk for a bias whose variance grows with time. Flicker combines several decay times. Turn-on bias lasts until reset.');
 experiment(noise,'signals');
 guideLink(noise,'White noise and sample time · §4.3','white-rate-noise-and-sample-time-scaling');
 node(noise,'h3','When axes move together');
 text(noise,'Change the off-diagonal covariance while holding both marginal variances fixed. The cloud tilts without changing the expected spread on either axis. These samples represent fresh white noise. Persistent bias retains memory across samples.');
 experiment(noise,'correlation');
 const output=chapter('output','Where the signal loses information','Output electronics');
 text(output,'Clipping limits each component before rounding. Choose a step of 0.8 rad/s with a 3 rad/s limit. Rounding can move the reported value beyond the limit. With nearest-step rounding the rounding error stays within half a step, while saturation error can grow much larger.');
 experiment(output,'electronics');
 text(output,'Disabling clipping bypasses a simulation stage. It says nothing about physical overload. The model multiplies the final rate by the interval and channel scales. Use to_si before interpreting encoded output as physical increments.');
 guideLink(output,'Saturation and quantization · §3.6','saturation-and-quantization');
 const analysis=chapter('allan','Anatomy of Allan deviation','Allan deviation and spectra');
 text(analysis,'Average adjacent blocks and compare their means. White noise falls with slope −½. A wandering bias rises with slope +½. Gauss–Markov drift turns over near its correlation time. Flicker stays nearly flat over a limited band. A constant offset cancels within a run.');
 text(analysis,'Synthetic gyroscope adapted from Figure 6.1 · Toggle the dotted contributions to isolate their shapes. The dashed prediction includes all four independent variances. The solid line shows the simulation. Extend the record to see how far the simulated curve reaches.');
 experiment(analysis,'analysis');
 anchor(analysis,'Inspect the ADIS16470 figure fit →','#/device/ADIS16470?model');
 text(analysis,'The paper uses non-overlapping blocks. Here the start advances one sample at a time. Overlapping pairs share observations. Even a long list of pairs can represent only a few independent intervals at large averaging times. The continuous reference curves can differ from discrete samples near the sample interval.');
 text(analysis,'Allan variance is half the mean squared difference of adjacent averages. Allan deviation is its square root, in the original rate units. A constant startup offset disappears on subtraction. Use repeated starts to measure it.');
 guideLink(analysis,'Stationary bias and correlation time · §4.5','stationary-first-order-gaussmarkov-bias');
 const config=fold(analysis,'Model inputs and spectral conventions');
 text(config,'Figure 6.1 adapted for a 16 Hz gyro. Seed 81 drives a single simulation with a constant startup draw (σ 0.01 rad/s), white noise (0.004 rad/s/√Hz), stationary drift (σ 0.002 rad/s, 4 s), independent bias_random_walk_density (0.00055 rad/s/√s) and eight flicker components (0.05–80 s, target 0.002 rad/s at 2 s). Shorter records use the same initial samples. Clipping and rounding are off.');
 text(config,'Welch averages mean-removed 256-sample Hann windows with 50% overlap. The one-sided interior white power density is 2N². Nyquist is undoubled and DC is omitted on log axes. Amplitude density is the square root of power density. The dashed spectral lines use the sampled autocovariance before windowing.');
 text(analysis,'A published bias instability coefficient needs a stated convention. A plateau may correspond to 0.664 times that coefficient. The model’s flicker_bias_std directly targets Allan deviation at the geometric center of the time band. The stationary drift σ describes a different process.');
 guideLink(analysis,'Independent variances · Eq. 6.10','addition-of-independent-allan-variances');
 const study=chapter('characterization-guide','Reading a characterization plot','Characterization');
 text(study,'The dashed line shows what the selected model predicts. Diamonds mark readings from a published figure. Where the diamonds lie above the line, the model underestimates the observed variation. Where no readings are available, the prediction rests on the model assumptions alone.');
 node(study,'h3','How closely does the model follow the measurements?');
 text(study,'On the device page, open Characterization limits and source conversion to check the axis, units and test conditions. A faint segment marks a gap in the evidence or an extension beyond it.');
 text(study,'For the ADIS1647x family, we fitted the slower bias terms to part of each curve and checked the remaining readings. We also repeated the fit using only the earlier part of the curve. That second check asks whether the model can predict the later trend. Both checks use the same source figure.');
 const review=node(study,'div','','links');
 guideLink(review,'Measuring the discrepancy · §6.6','from-a-source-figure-to-a-model');
 anchor(review,'Compare the ADIS16475-1 fit and baseline →','#/compare/ADIS16475-1~figure_fit/ADIS16475-1~nominal');
 node(study,'h3','Why the drift curves separate').id='drift-test';
 text(study,'At one second of averaging, the two predictions for the ICM-42688-P nearly coincide. Both models use the same white noise level, initial bias spread and variance of each new bias disturbance.');
 text(study,'In the baseline, the effect of each disturbance fades as the bias returns toward its mean. In the random walk, each change persists. At one hour of averaging, the walk predicts about 55 times the baseline variance, or 7.4 times the deviation.');
 text(study,'The stress test shows how much that assumption matters. Only measurements can tell us which curve better describes the gyroscope.');
 const drift=node(study,'div','','links');
 guideLink(drift,'Mean reversion · §6.7','drift-without-recovery');
 guideLink(drift,'Worked example · §6.9','a-gyroscope-example-at-1-khz');
 anchor(drift,'Try the ICM-42688-P stress test →','#/device/ICM-42688-P?model&variance=1&stress=1&section=characterization');
 node(study,'h3','What the simulation checks').id='stress-check';
 text(study,'The stress simulation dots show how closely the simulator follows the random-walk prediction in this example. Each dot combines 512 runs. The calculation averages their Allan variances before taking the square root for the deviation view.');
 text(study,'Each run contains 16 consecutive blocks. At one hour of averaging, that means 16 hours of simulated data per run. To assess the accuracy of the sensor over an hour, we would need independent measurements of the error accumulated during that hour.');
 const other=fold(study,'Other simulation series');
 text(other,'The solid line comes from one record at the configured sample rate, including any clipping and quantization. The multiscale simulation summarizes a separate set of runs at each scale. Its dots give the median and its shaded band spans the 10th to 90th percentiles. The band describes variation among simulations.');
 const checks=node(study,'div','','links');
 guideLink(checks,'Simulation estimates · §6.8','what-the-simulation-dots-verify');
 guideLink(checks,'Adjacent averages · §6.1','estimator-used-by-the-analysis-examples');
 guideLink(checks,'Error over elapsed time','propagation');
 const growth=chapter('propagation','How errors accumulate','Accumulated error');
 text(growth,'An average and an integral answer different questions. A constant turn-on bias cancels between adjacent averages. Its angle error keeps growing throughout the run. White noise averages down, yet its accumulated spread grows with the square root of elapsed time.');
 experiment(growth,'accumulation');
 text(growth,'Follow one contribution at a time. A correlated bias can average down after its correlation time. A free bias walk keeps wandering. Uncertainty in that choice can dominate a long projection even when two short records look alike.');
 guideLink(growth,'White-noise covariance growth · §7.3','white-noise-covariance-growth');
 node(growth,'h3','From increments to motion');
 node(growth,'strong','Illustrative downstream error propagation — not an INS simulation');
 text(growth,'Compare the signed effect of a positive bias with the ensemble standard deviation from white noise. Assume ideal integration, no feedback or frame rotation and small tilt near level with fixed gravity of 9.80665 m/s². A gyro bias can produce cubic horizontal position growth through gravity projection.');
 experiment(growth,'growth');
 guideLink(growth,'Constant bias and gravity projection · §7.2','constant-bias-approximations');
 const evidence=chapter('evidence','From a specification to a profile','Catalog evidence');
 text(evidence,'A source curve gives readings at particular averaging times (τ). Its recording length describes the experiment. The elapsed time (T) on a device page asks how much random error the model accumulates after initialization. A verified run duration would require independent checks of that prediction.');
 text(evidence,'The RealSense L515 uses component noise from a Bosch BMI085. Compare the selected prediction with the optional stress test to see how an assumed slow bias changes the spread. The component study cannot establish how the assembled instrument behaves.');
 anchor(evidence,'Explore the L515 projection →','#/device/intel_realsense_l515?model');
 const icm=baseline(records.get('ICM-42688-P'));
 text(evidence,'The ICM-42688-P datasheet gives accelerometer densities of 65, 65 and 70 µg/√Hz. Multiplying by 9.80665 × 10⁻⁶ converts each value to m/s²/√Hz. Their squares form the diagonal of noise_covariance. Zero cross terms and the spectral convention are modeling choices. The generated traces show what follows from those choices.');
 const refs=node(evidence,'div','','links');
 anchor(refs,'ICM-42688-P · baseline →',deviceUrl(icm));
 const sheet=icm.citations.find(c=>c.inspection?.edition?.includes('1.8'));
 if(sheet)link(refs,(localPdf(sheet)||sheet.capture).split('#')[0]+'#page=12','Rev 1.8 · p. 12 ↗');
 text(evidence,'A profile selects parameters for one device. A seed selects a realization. Several Cat assemblies borrow GS520 parameters, so matching curves cannot establish hardware equivalence.');
 anchor(evidence,'Inspect a GS520 proxy →','#/device/cat_5630598');
 const archives=fold(evidence,'Source archive and open requests');
 const sources=Object.values(simulationDownloads.sources);
 const pending=sources.filter(row=>row.action).length;
 text(archives,countLabel(sources.length,'source record')+' in the built-in catalog. '+pending+' still need a matching archive. Check the edition and file hash before reusing a source. A search link alone gives no proof of a saved copy.');
 const exports=node(archives,'div','','links');
 node(exports,'button','Archive register CSV').onclick=()=>saveCSVText(simulationDownloads.register,'archive_register.csv');
 if(pending)node(exports,'button','Sources awaiting archiving CSV').onclick=()=>saveCSVText(simulationDownloads.needed,'archive_needed.csv');
 const integration=chapter('integration','From a run to a verification test','Integration and checks');
 node(integration,'p','Truth simulator → IMU model → corrupted increments → estimator or controller → feedback to simulator','explain');
 node(integration,'small','Adapted from Figure 9.1 · Chapters 5, 9 and 10');
 text(integration,'Reset draws mounting and startup terms. Each interval advances persistent states and draws fresh white noise. Resume a checkpoint to continue the same trajectory. Reset to begin a new run. Stateless characterization reports predicted statistics without advancing the sampler.');
 text(integration,'Start with the ideal response, then add a single term. Compare white sample variance at two rates and check drift correlations across many resets. These tests establish implementation behavior. Physical validation needs independent recordings under documented conditions.');
 guideLink(integration,'Repeat the noise experiment ↑','signals');
 const paper=chapter('specification','Mathematical specification','Paper and references');
 return {actions,paper,evidence};
}
