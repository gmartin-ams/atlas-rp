import {Renderer} from './renderer.js';

const main=document.querySelector('#main'), withdrawal=document.querySelector('#withdraw'),newSessionButton=document.querySelector('#new-session');
let protocol, state, c, cancelTrial;
const motion=matchMedia('(prefers-reduced-motion: reduce)');
const $=(s)=>main.querySelector(s);
const sleep=(ms)=>new Promise(resolve=>setTimeout(resolve,ms));
function element(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function button(text,action,primary=false){const e=element('button',text,primary?'primary':'');e.type='button';e.addEventListener('click',action);return e;}
function page(step,html){if(c)document.querySelector('#mode').textContent=c.mode==='pilot'&&c.target_code_mode==='readable_pilot'?'PILOT / DEBUG CODES ON':`${c.mode.toUpperCase()} / OBSERVER STUDY`;document.body.classList.remove('testing');main.innerHTML=html;document.querySelectorAll('#steps li').forEach((e,i)=>{e.className=i===step?'active':i<step?'finished':'';});main.focus();window.scrollTo(0,0);withdrawal.classList.toggle('hidden',!state);newSessionButton.classList.toggle('hidden',!state);}
function error(message){let e=$('.error');if(!e){e=element('p',undefined,'error');e.setAttribute('role','alert');main.append(e);}e.textContent=message;}
async function api(path,body){const r=await fetch(`/api/${path}`,{method:body===undefined?'GET':'POST',headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
  const data=await r.json();if(!r.ok)throw new Error(typeof data.detail==='string'?data.detail:'Please check your answers and try again.');return data;}
function env(){const ua=navigator.userAgent;return {viewport_width:innerWidth,viewport_height:innerHeight,screen_width:screen.width,screen_height:screen.height,
  device_pixel_ratio:devicePixelRatio,browser:/Edg\//.test(ua)?'Edge':/Firefox\//.test(ua)?'Firefox':/Chrome\//.test(ua)?'Chrome':/Safari\//.test(ua)?'Safari':'other',
  platform:/Windows/.test(ua)?'Windows':/Mac/.test(ua)?'macOS':/Linux/.test(ua)?'Linux':'other',reduced_motion:motion.matches,fullscreen:!!document.fullscreenElement};}
function suitable(){return innerWidth>=c.minimum_viewport_width&&innerHeight>=c.minimum_viewport_height&&!motion.matches;}
function attachActions(...buttons){const div=element('div',undefined,'actions');div.append(...buttons);main.append(div);}
function sessionLabel(){main.append(element('p',`Participant ${state.participant_id} · ${state.completed}/${state.total} trials saved`,'session-info'));}
function landing(){page(0,`<p class="eyebrow">ATLAS / HUMAN OBSERVER STUDY</p><h1>How much can<br>you resolve?</h1><p class="lead">Help us study how people interpret simulated thermal images. You’ll complete two visual tasks, with clear instructions and a short practice before each.</p><div class="cards"><div class="card"><span class="number">01 / MRTD</span><span class="symbol">▥</span><h3>Resolve the bars</h3><p>Tell us whether you can distinguish all four bars and the spaces between them.</p></div><div class="card"><span class="number">02 / TOD</span><span class="symbol">△</span><h3>Find the direction</h3><p>View a triangle briefly, then identify the direction it points.</p></div></div><div class="note">Use a laptop or desktop in a quiet setting. Keep your screen settings and viewing distance consistent. You can stop at any time.</div>`);
  main.append(element('p',`${c.trials_per_contrast*c.contrasts_k.length} exposures per test · about 15–25 minutes · anonymous responses`,'small muted'));
  attachActions(button('Read about participation →',consent,true));}
function consent(){page(0,`<p class="eyebrow">BEFORE YOU BEGIN</p><h1>Taking part in this study</h1><p class="lead">This study collects human responses to simulated thermal images for the ATLAS research project.</p><div class="note"><strong>What you will do</strong><p>Answer a brief vision and experience questionnaire, practise both visual tasks, and complete two sets of visual exposures. Some images will be difficult to see. This is expected.</p><strong>What we record</strong><p>Your questionnaire choices, random participant ID, responses, timing, target settings, and basic browser/display measurements. We do not ask for your name, email, exact age or date of birth. The application does not store IP addresses or full browser user-agent strings. Hosting providers may keep separate connection logs.</p><strong>Your choice</strong><p>Participation is voluntary and limited to adults aged 18 or older in this version. You may stop or use “Withdraw & delete my responses” to remove records from the active study database on this browser. Previously downloaded research copies and backups need to be handled by the researcher. Leaving without withdrawing retains your partial responses for quality assessment. These images are not a clinical vision test; take a break if you experience discomfort.</p><strong>Anonymous session</strong><p>A first-party session cookie links the two tests and allows this browser to resume for up to 30 days. Do not open multiple study tabs or clear the cookie during the session. Without the cookie, we cannot recover your session through identifying information.</p></div><p id="contact" class="small muted"></p><label class="check"><input id="adult" type="checkbox">I am at least 18 years old.</label><label class="check"><input id="consent" type="checkbox">I have read this information and voluntarily agree to participate and to the research use of my anonymous responses.</label>`);
  $('#contact').textContent=`Study contact: ${c.researcher_contact} · Consent ${c.consent_version} · ${c.mode.toUpperCase()}`;
  attachActions(button('Continue to questionnaire →',()=>{if(!$('#adult').checked||!$('#consent').checked)return error('Please confirm both statements to participate.');questionnaire();},true),button('Back',landing));}
const LABELS={age_group:'Age group',corrective_lenses:'Do you use corrective lenses?',wearing_correction:'Are you wearing your usual correction now?',colour_vision:'Known colour vision condition',coloured_lenses:'Do you need or currently use tinted / coloured lenses?',thermal_experience:'Experience using or testing thermal imaging',decompression_experience:'Experience with thermal image decompression / processing',tod_mrtd_experience:'Previous MRTD or TOD testing experience',other_vision:'Any other condition affecting your vision?',fatigue:'Current eye strain or fatigue',ambient_light:'Lighting around your screen',display_type:'Display you will use',display_adjustments:'Night Shift, blue-light filter or colour enhancement',previous_participation:'Have you already taken part in this study?',brightness:'Current screen brightness'};
// Group presentation only: field names and stored option values remain unchanged.
const QUESTION_SECTIONS=[
  {title:'About you',description:'Your age group and previous participation.',keys:['age_group','previous_participation']},
  {title:'Vision and correction',description:'Tell us about your vision and what you are wearing for this session.',keys:['corrective_lenses','wearing_correction','colour_vision','coloured_lenses','other_vision','fatigue']},
  {title:'Imaging and test experience',description:'Previous experience can help us interpret your responses.',keys:['thermal_experience','decompression_experience','tod_mrtd_experience']},
  {title:'Display and surroundings',description:'Describe the screen and environment you will use for both tests.',keys:['display_type','brightness','display_adjustments','ambient_light']},
];
function questionnaire(){page(1,`<p class="eyebrow">01 / QUESTIONNAIRE</p><h1>A little about your vision</h1><p class="lead">These details help us interpret differences between observers. Choose “prefer not to say” for personal questions you do not wish to answer. Please do not provide identifying or medical details.</p><p class="small muted" id="questionnaire-help">Select one answer for each question. The two measurements at the end are optional.</p><form id="questionnaire" aria-describedby="questionnaire-help"><div id="fields"></div><p class="small muted">For consistent results, use your usual vision correction and turn off display colour enhancements if comfortable. Keep brightness and viewing distance unchanged during the study.</p><button type="submit" class="primary">Check my setup →</button></form>`);
  let measurementSection;
  QUESTION_SECTIONS.forEach((group,index)=>{
    const section=element('section',undefined,'questionnaire-section'),heading=element('h2',group.title);
    heading.id=`questionnaire-section-${index+1}`;section.setAttribute('aria-labelledby',heading.id);
    section.append(element('p',`SECTION ${index+1} / ${QUESTION_SECTIONS.length}`,'eyebrow'),heading,element('p',group.description,'section-description'));
    for(const key of group.keys){
      // Native fieldsets and shared names provide keyboard navigation, one-choice
      // selection and required-answer validation without custom radio behavior.
      const field=element('fieldset',undefined,'question'),options=element('div',undefined,'radio-options');
      field.append(element('legend',LABELS[key]));
      protocol.question_options[key].forEach(choice=>{
        const label=element('label',undefined,'radio-option'),input=element('input');
        input.type='radio';input.name=key;input.value=choice;input.required=true;
        input.checked=key==='previous_participation'&&protocol.session_context?.kind==='repeat'&&choice==='yes';
        label.append(input,element('span',choice.charAt(0).toUpperCase()+choice.slice(1)));options.append(label);
      });
      field.append(options);section.append(field);
    }
    $('#fields').append(section);measurementSection=section;
  });
  const measurements=element('div',undefined,'form-grid questionnaire-measurements');
  for(const [key,labelText,min,max] of [['viewing_distance_cm','Approximate viewing distance (cm)',20,200],['screen_diagonal_in','Screen diagonal size (inches)',8,100]]){
    const label=element('label',undefined,'field');label.append(element('span',labelText));const input=element('input');input.type='number';input.name=key;input.min=min;input.max=max;input.step='0.1';input.placeholder='Leave blank if unknown';label.append(input,element('small','Optional · leave blank if unknown'));measurements.append(label);}
  measurementSection.append(measurements);
  $('#questionnaire').addEventListener('submit',e=>{e.preventDefault();const q=Object.fromEntries(new FormData(e.target));for(const key of ['viewing_distance_cm','screen_diagonal_in'])q[key]=q[key]?Number(q[key]):'unknown';setup(q);});}
function setup(q){page(1,`<p class="eyebrow">DISPLAY CHECK</p><h1>Settle in. Keep it consistent.</h1><p class="lead">Use the same browser window, screen, viewing distance and lighting for both tests. During each test, keep this window active and avoid resizing it.</p><div class="note"><p id="setup-info"></p><p>The test image uses a fixed display size. A larger screen does not automatically enlarge the targets. These are simulated images, not calibrated thermal measurements.</p></div><p class="small muted">Fullscreen is recommended. Animated grain is part of this protocol; reduced-motion mode must be off to participate.</p>`);
  const info=()=>{$('#setup-info').textContent=`Window: ${innerWidth} × ${innerHeight} · Required: ${c.minimum_viewport_width} × ${c.minimum_viewport_height} or larger · Animated noise: ${motion.matches?'unavailable in reduced-motion mode':'enabled'}`;};info();
  attachActions(button('Enter fullscreen',async()=>{try{await document.documentElement.requestFullscreen();info();}catch{error('Fullscreen is unavailable. You can continue with a sufficiently large browser window.');}}),
    button('Start my session →',async e=>{if(!suitable())return error('Please enlarge your window and turn off reduced-motion mode before starting.');
      // currentTarget is cleared after the event dispatch; retain the button across await.
      const startButton=e.currentTarget;startButton.disabled=true;
      try{state=await api('enroll',{consent:true,adult:true,questionnaire:q,environment:env()});c=state.config;instructions();}catch(err){error(err.message);startButton.disabled=false;}},true));}
function instructions(){const test=state.next_test,t=c[test];page(test==='mrtd'?2:3,`<p class="eyebrow">${test.toUpperCase()} / INSTRUCTIONS</p><h1>${test==='mrtd'?'Can you resolve all four bars?':'Which way does the triangle point?'}</h1><p class="lead" id="instruction-lead"></p><div class="cards"><div class="card"><span class="number">LOOK</span><span class="symbol">${test==='mrtd'?'▥':'△'}</span><h3 id="look-title"></h3><p id="look-text"></p></div><div class="card"><span class="number">RESPOND</span><span class="symbol">${test==='mrtd'?'Y / N':'↑ → ↓ ←'}</span><h3 id="respond-title"></h3><p id="respond-text"></p></div></div><div class="note" id="trial-note"></div>`);
  if(test==='mrtd'){
    $('#instruction-lead').textContent='You will see a four-bar target in animated image noise. Report whether you can distinguish all four individual bars and all three spaces between them.';
    $('#look-title').textContent=t.response_ms?`Up to ${t.response_ms/1000} seconds per image`:'No time limit · observer controlled';
    $('#look-text').textContent=`Bars may be ${t.orientations.join(' or ')}. Their size and contrast vary. A vague stripe or patch is not enough to report “resolved”.`;
    $('#respond-title').textContent='Resolved or can’t resolve';$('#respond-text').textContent='Press Y for resolved or N for can’t resolve. You may also click the buttons. The image closes as soon as you answer.';
    $('#trial-note').textContent=(t.response_ms?`Answer while the image is visible. After ${t.response_ms/1000} seconds with no answer, we record a timeout.`:'The shutter stays open until you select resolved or can’t resolve. There is no countdown or automatic timeout.')+(t.blank_trials_per_contrast?' Some trials deliberately contain no bars; judge only what you can see.':'');
  }else{
    $('#instruction-lead').textContent='You will see a triangle briefly in animated image noise. Report which way its pointed tip faces.';
    $('#look-title').textContent=`Watch for ${t.exposure_ms/1000} seconds`;
    $('#look-text').textContent='The triangle can point up, right, down or left. Its size and position may change. '+((c.timing_schema??1)>=2?'You may answer as soon as the image appears. Your first answer is recorded; the image stays visible for the full exposure.':'Responses are disabled while it is visible.');
    $('#respond-title').textContent=`${t.response_ms/1000} extra seconds after closure`;
    $('#respond-text').textContent='Use the arrow keys or the direction buttons. Press Space or choose “Can’t resolve / pass” if you cannot identify the direction.';
    $('#trial-note').textContent=((c.timing_schema??1)>=2?'Answer during the exposure or afterward. If you have not answered when the shutter closes, a countdown shows the extra answer time. ':'The answer window starts after the image closes. ')+'A pass is an answer; giving no answer before the deadline is a timeout.';
  }
  main.append(element('p',`You’ll practise ${c.practice_trials} exposures first. Practice is separate from research trials and gives feedback. The recorded test gives no correctness feedback.`,'small muted'));
  attachActions(button('Begin practice →',()=>practice(0),true));sessionLabel();}
function practicePayload(test,index){const t=c[test];return {test,trial_id:`practice-${index}`,test_trial:index+1,size:test==='mrtd'?t.bar_widths_in[0]:t.triangle_heights_mm.at(-1),orientation:t.orientations[index%t.orientations.length],phase:[0,0],blank:false,noise_seed:123456+index,opacity:.16,display:c.display,settings:t,aperture_css_px:c.aperture_css_px,fixation_ms:c.fixation_ms,timing_schema:c.timing_schema??1,target_code_mode:c.target_code_mode};}
async function practice(index){if(!suitable())return pause('Please enlarge the window and ensure animated noise is enabled before practice.',()=>practice(index));
  const p=practicePayload(state.next_test,index),result=await trial(p,true,index);
  page(p.test==='mrtd'?2:3,`<p class="eyebrow">PRACTICE ${index+1} / ${c.practice_trials}</p><h1>Practice recorded.</h1><p id="feedback" class="lead"></p><div class="note">Practice targets use stronger contrast to explain the task. Research targets may be much harder to see.</div>`);
  $('#feedback').textContent=result.outcome==='interrupted'?'Practice was interrupted. Repeat this practice exposure before continuing.':p.test==='tod'?`This triangle pointed ${p.orientation}. Your response: ${result.answer||result.outcome}.`:`This image contained four ${p.orientation} bars. Your response: ${result.answer||result.outcome}.`;
  attachActions(button(result.outcome==='interrupted'?'Repeat practice →':index+1<c.practice_trials?'Next practice →':'Finish practice →',async()=>{
    if(result.outcome==='interrupted')return practice(index);
    if(index+1<c.practice_trials)return practice(index+1);
    try{await api('practice-complete',{test:p.test});state=await api('session');ready();}catch(err){error(err.message);}
  },true));}
function ready(){if(state.done)return complete();if(!state.practice[state.next_test])return instructions();
  page(state.next_test==='mrtd'?2:3,`<p class="eyebrow">${state.next_test.toUpperCase()} / READY</p><h1>${state.next_trial===1?'You’re ready to begin.':'Continue when you’re ready.'}</h1><p class="lead">Keep your eyes on the centre of the image. Each exposure starts with a small fixation cross. Some targets will be hard to resolve; answer based on what you see.</p><div class="note">We’ll pause after each group of exposures. During a trial, switching tabs, resizing or leaving the window interrupts that exposure. It will be retained with a quality flag.</div>`);
  attachActions(button(`Begin ${state.next_test.toUpperCase()} ${state.next_trial===1?'test':'next group'} →`,run,true),button('Review instructions',instructions));sessionLabel();}
function pause(message,resume=ready){page(state?.next_test==='tod'?3:2,`<p class="eyebrow">PAUSED</p><h1>Take a moment.</h1><p id="pause-message" class="lead"></p>`);$('#pause-message').textContent=message;attachActions(button('Continue →',resume,true));if(state)sessionLabel();}
async function submit(payload){const key=`atlas-pending-${state.participant_id}`;
  // Persist before sending. A reload retries this exact response, never a second exposure.
  sessionStorage.setItem(key,JSON.stringify(payload));
  const updated=await api('respond',payload);sessionStorage.removeItem(key);state=updated;return updated;
}
async function saveWithRetry(payload){try{await submit(payload);}catch(err){
    await new Promise(resolve=>{page(state.next_test==='tod'?3:2,`<p class="eyebrow">RESPONSE HELD</p><h1>Let’s save your response.</h1><p class="lead">Your answer is held in this browser tab. Keep it open and retry when your connection is available.</p>`);error(err.message);
      const retry=button('Retry saving →',async()=>{retry.disabled=true;try{await submit(payload);resolve();}catch(e){error(e.message);retry.disabled=false;}},true);attachActions(retry);});}}
async function run(){if(!suitable())return pause('Please enlarge the browser window and ensure animated noise is enabled.');
  const test=state.next_test;
  while(!state.done&&state.next_test===test){
    if(!suitable())return pause('Please restore the browser setup before continuing.');
    let p;try{p=await api('start',{});}catch(err){return pause(err.message,restore);}
    const result=await trial(p,false,p.test_trial-1);await saveWithRetry(result);
    if(result.outcome==='interrupted')return pause('This exposure was interrupted and has been saved with a quality flag. We will continue with the next target.');
    if(state.done)return complete();
    if(state.next_test!==test)return instructions();
    if(p.test_trial%c.break_every===0)return pause(`You’ve completed ${p.test_trial} of ${state.per_test_total} ${test.toUpperCase()} exposures. Rest your eyes. Keep your screen settings and viewing distance the same.`);
    await sleep(c.intertrial_ms);
  }
}
function trial(p,isPractice,index){return new Promise(resolve=>{
  const test=p.test,t=p.settings,v2=(p.timing_schema??1)>=2;
  const fixedExposure=test==='tod',canAnswerDuring=test==='mrtd'||v2;
  page(test==='mrtd'?2:3,`<div class="trial-heading"><div><p class="eyebrow">${isPractice?'PRACTICE':'RECORDED TEST'} / ${test.toUpperCase()}</p><h1>${test==='mrtd'?'Four-bar resolution':'Triangle orientation'}</h1></div><span id="count" class="badge"></span></div><div class="progress"><span id="progress-fill"></span></div><div class="trial-stage"><canvas aria-label="Visual stimulus aperture"></canvas><div class="shutter-countdown hidden" role="timer" aria-live="off"><span>SHUTTER CLOSED</span><strong></strong><small>Time remaining to answer</small></div></div><p class="target-code hidden"></p><div class="trial-status" role="status">Get ready · focus on the cross</div><div class="response-buttons"></div><p class="trial-help"></p><div class="actions"><button id="stop">Stop & take a break</button></div>`);
  $('#count').textContent=`${index+1} / ${isPractice?c.practice_trials:state.per_test_total}`;
  $('#progress-fill').style.width=`${100*index/(isPractice?c.practice_trials:state.per_test_total)}%`;
  $('.trial-help').textContent=test==='mrtd'?'Y = resolved · N = can’t resolve':'Arrow keys = direction · Space = can’t resolve / pass';
  const code=$('.target-code');
  if(p.target_code_mode){
    code.classList.remove('hidden');
    if(p.target_code_mode==='readable_pilot'){
      const sizes=test==='mrtd'?t.bar_widths_in:t.triangle_heights_mm;
      const id=sizes.indexOf(p.size)+1;
      const px=p.size*(test==='mrtd'?25.4:1)*(t.display_size_scale??1)*p.aperture_css_px/t.aperture_diameter_mm;
      const size=p.blank?'BLANK':`${test==='mrtd'?'B':'T'}${id} (${p.size}${test==='mrtd'?'in':'mm'}; ${px.toFixed(2)}px)`;
      code.textContent=`PILOT / DEBUG · S=${size} | O=${p.blank?'—':p.orientation.toUpperCase()} | ΔT=${p.delta_k??'practice'} K`;
      code.classList.add('debug');
    }else{
      const codes=p.target_codes??{size:'PRACTICE',orientation:'PRACTICE',delta:'PRACTICE'};
      code.textContent=`S=${codes.size} | O=${codes.orientation} | Δ=${codes.delta}`;
    }
  }
  const choices=test==='mrtd'?[['resolved','Resolved','Y'],['unresolved','Can’t resolve','N']]:[['up','↑ Up','↑'],['right','→ Right','→'],['down','↓ Down','↓'],['left','← Left','←'],['pass','Can’t resolve / pass','Space']];
  const buttons=choices.map(([value,label,key])=>{const b=button(label,()=>answer(value,'pointer'));b.append(element('kbd',key));b.disabled=true;$('.response-buttons').append(b);return b;});
  document.body.classList.add('testing');
  const renderer=new Renderer($('canvas'),p),flags=new Set();
  let raf,first,onset,closed,last,done=false,frames=0,maxGap=0,clientUTC=null,latched=null;
  withdrawal.disabled=true;newSessionButton.disabled=true;
  function status(text){$('.trial-status').textContent=text;}
  function cleanup(){
    cancelAnimationFrame(raf);withdrawal.disabled=false;newSessionButton.disabled=false;cancelTrial=null;
    document.removeEventListener('keydown',key);document.removeEventListener('visibilitychange',visibility);
    window.removeEventListener('blur',blur);window.removeEventListener('resize',resize);
    document.removeEventListener('fullscreenchange',fullscreen);motion.removeEventListener('change',motionChange);
  }
  function finish(outcome,value=null,method='timer',at=performance.now()){
    if(done)return;done=true;const now=performance.now();
    const inputTime=latched?.at??at;
    const phase=onset===undefined?null:fixedExposure&&closed!==undefined&&inputTime>=closed?'post_close':'exposure';
    const origin=!v2&&fixedExposure?closed:onset;
    const nonnegative=value=>value===undefined?null:Math.max(0,value);
    renderer.shutter();$('.shutter-countdown').classList.add('hidden');buttons.forEach(b=>b.disabled=true);cleanup();
    const result={trial_id:p.trial_id,outcome,answer:value,
      response_ms:origin===undefined?null:nonnegative(inputTime-origin),
      exposure_ms:onset===undefined?null:nonnegative((closed??now)-onset),
      onset_to_response_ms:onset===undefined?null:nonnegative(inputTime-onset),
      response_phase:phase,post_close_response_ms:phase==='post_close'?nonnegative(inputTime-closed):null,
      first_input_answer:latched?.value??(outcome==='answered'?value:null),
      first_input_onset_ms:latched?nonnegative(latched.at-onset):outcome==='answered'?nonnegative(inputTime-onset):null,
      max_frame_gap_ms:Math.min(maxGap,3600000),frame_count:frames,noise_frames:renderer.noiseFrames,
      flags:[...flags],input_method:method,client_onset_utc:clientUTC,environment:env()};
    status(outcome==='interrupted'?'Exposure interrupted · saving…':'Saving response…');resolve(result);
  }
  function interrupt(flag){flags.add(flag);finish('interrupted',null,'recovery');}
  function close(now){
    closed=now;renderer.shutter();
    if(latched){finish('answered',latched.value,latched.method,latched.at);return;}
    buttons.forEach(b=>b.disabled=false);
    $('.shutter-countdown').classList.remove('hidden');
    status('Image closed · choose your answer');
  }
  function answer(value,method){
    if(done||latched||onset===undefined||(!canAnswerDuring&&closed===undefined))return;
    const now=performance.now();
    if(fixedExposure&&closed===undefined&&now-onset>=t.exposure_ms)close(now);
    const deadlineStart=fixedExposure?closed:onset;
    if(t.response_ms&&deadlineStart!==undefined&&now-deadlineStart>=t.response_ms)return finish('timeout');
    if(fixedExposure&&closed===undefined){
      // Capture the first answer now, but keep the target visible for the full exposure.
      latched={value,method,at:now};buttons.forEach(b=>b.disabled=true);
      status('Answer recorded · target remains visible for the full exposure');return;
    }
    finish('answered',value,method,now);
  }
  function key(e){
    if(e.repeat||e.altKey||e.metaKey||e.ctrlKey)return;
    const mapping=test==='mrtd'?{y:'resolved',n:'unresolved'}:{ArrowUp:'up',ArrowRight:'right',ArrowDown:'down',ArrowLeft:'left',' ':'pass'};
    const choice=mapping[test==='mrtd'?e.key.toLowerCase():e.key];
    if(choice){e.preventDefault();answer(choice,'keyboard');}
  }
  function visibility(){if(document.hidden)interrupt('hidden');}
  function blur(){interrupt('blur');}function resize(){interrupt('resize');}
  function fullscreen(){if(!document.fullscreenElement)interrupt('fullscreen_exit');}
  function motionChange(){if(motion.matches)interrupt('reduced_motion');}
  document.addEventListener('keydown',key);document.addEventListener('visibilitychange',visibility);
  window.addEventListener('blur',blur);window.addEventListener('resize',resize);
  document.addEventListener('fullscreenchange',fullscreen);motion.addEventListener('change',motionChange);
  $('#stop').addEventListener('click',()=>interrupt('user_stop'));cancelTrial=()=>interrupt('user_stop');
  function paint(now){
    if(done)return;frames++;
    if(last!==undefined){maxGap=Math.max(maxGap,now-last);if(now-last>c.maximum_frame_gap_ms)flags.add('frame_gap');}last=now;
    if(first===undefined)first=now;
    if(onset===undefined&&now-first<p.fixation_ms)renderer.shutter(true);
    else{
      if(onset===undefined){
        onset=now;clientUTC=new Date().toISOString();buttons.forEach(b=>b.disabled=!canAnswerDuring);
        status(test==='mrtd'?'Image visible · can you resolve all four bars?':canAnswerDuring?'Image visible · you may answer now':'Look at the triangle · responses open after closure');
      }
      if(fixedExposure&&closed===undefined&&now-onset>=t.exposure_ms){close(now);if(done)return;}
      if(closed===undefined)renderer.draw(now-onset);
      const start=fixedExposure?closed:onset;
      if(t.response_ms&&start!==undefined){
        const remaining=Math.max(0,t.response_ms-(now-start));
        if(closed!==undefined)$('.shutter-countdown strong').textContent=`${(remaining/1000).toFixed(1)} s`;
        if(remaining<=0)return finish('timeout');
      }
    }
    raf=requestAnimationFrame(paint);
  }
  raf=requestAnimationFrame(paint);
});}
function complete(){page(4,`<p class="eyebrow">STUDY COMPLETE</p><h1>Thank you for taking part.</h1><p class="lead">Both tests are complete and your responses have been saved. Your observations contribute to the ATLAS simulation research dataset.</p><div class="note"><strong>Your anonymous participant ID</strong><p class="id" id="participant-id"></p><p class="small">Completion means every scheduled trial has a recorded outcome. The researcher will separately review interrupted trials and timing quality. Your results are not a clinical measure of your vision.</p></div><p class="small muted">You may close this window. To withdraw from the active database, use the withdrawal control in this session before clearing your browser cookie.</p>`);$('#participant-id').textContent=state.participant_id;attachActions(button('Start another pilot session →',newSessionChoice,true));sessionLabel();}
async function restore(){try{state=await api('session');c=state.config;}catch{state=null;c=protocol.config;return landing();}
  const pending=sessionStorage.getItem(`atlas-pending-${state.participant_id}`);
  if(pending){await saveWithRetry(JSON.parse(pending));}
  if(state.active_id){page(state.next_test==='tod'?3:2,`<p class="eyebrow">SESSION RECOVERED</p><h1>An exposure was interrupted.</h1><p class="lead">The previous target will be recorded as interrupted. It won’t be replayed as a fresh exposure.</p>`);
    attachActions(button('Record interruption & continue →',async()=>{await saveWithRetry({trial_id:state.active_id,outcome:'interrupted',answer:null,response_ms:null,exposure_ms:null,onset_to_response_ms:null,max_frame_gap_ms:null,frame_count:0,noise_frames:0,flags:['reload'],input_method:'recovery',client_onset_utc:null,environment:env()});ready();},true));return;}
  ready();}
function newSessionChoice(){
  page(0,'<p class="eyebrow">FRESH QUESTIONNAIRE</p><h1>Who is starting the next session?</h1><p class="lead">Earlier records stay saved. A new session gets a new session ID and a fresh questionnaire. Another attempt by the same observer stays linked anonymously so it is not counted as a new independent observer.</p><div class="note">Choosing another participant on this computer starts a separate anonymous observer record. An unfinished earlier session is retained as incomplete.</div>');
  const start=async same=>{try{await api('new-session',{same_observer:same});sessionStorage.removeItem(`atlas-pending-${state.participant_id}`);state=null;protocol=await api('protocol');c=protocol.config;landing();}catch(err){error(err.message);}};
  attachActions(button('Same observer · another session',()=>start(true),true),button('Different participant',()=>start(false)),button('Return to current session',restore));
}
newSessionButton.addEventListener('click',newSessionChoice);
withdrawal.addEventListener('click',()=>{if(!state)return;page(1,`<p class="eyebrow">VOLUNTARY WITHDRAWAL</p><h1>Withdraw from this study?</h1><p class="lead">This removes your questionnaire and trial responses from the active database and ends this browser session. The researcher must handle any previously exported copies or backups separately.</p>`);
  attachActions(button('Keep my responses',ready),button('Delete my responses & withdraw',async()=>{try{await api('withdraw',{});sessionStorage.removeItem(`atlas-pending-${state.participant_id}`);state=null;page(0,'<h1>Your responses were removed.</h1><p class="lead">You have withdrawn from this session. You may close this window.</p>');}catch(err){error(err.message);}}));});
try{protocol=await api('protocol');c=protocol.config;document.querySelector('#mode').textContent=`${c.mode.toUpperCase()} / OBSERVER STUDY`;await restore();}catch(err){error(`The study could not load. ${err.message}`);}
