import {Renderer} from './renderer.js';
const $=s=>document.querySelector(s);let token='',baseSettings=null,settingsId='';
function el(tag,text){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;}
async function request(path,body){
  const r=await fetch(`/api/admin/${path}`,{method:body===undefined?'GET':'POST',headers:{Authorization:`Bearer ${token}`,...(body===undefined?{}:{'Content-Type':'application/json'})},body:body===undefined?undefined:JSON.stringify(body)});
  if(!r.ok){const data=await r.json();throw new Error(typeof data.detail==='string'?data.detail:'Check the settings and researcher access key.');}return r;
}
function renderSummary(data){
  $('#stats').replaceChildren();
  for(const [key,label] of [['started','Sessions started'],['completed','Completed'],['clean_complete','Clean complete'],['incomplete','Incomplete'],['withdrawn','Withdrawn'],['observer_groups','Observer groups'],['repeated_sessions','Repeat sessions']]){
    const box=el('div');box.className='stat';box.append(el('strong',String(data[key])),el('span',label));$('#stats').append(box);
  }
  $('#protocols').replaceChildren();
  for(const p of data.protocols){
    const debug=p.target_code_mode==='readable_pilot';const box=el('div');box.className='card';
    box.append(el('h3',`${p.protocol_version} · ${p.mode}`),el('p',`${p.sessions??p.participants} sessions · ${p.participants} observer groups · ${p.complete} complete · ${p.clean} clean complete`),el('p',`Configuration ${p.config_id.slice(0,16)}`));
    const table=el('table'),head=el('tr');
    ['Test','ΔT (K)','Participants','Trials','Mean participant rate','Blank false reports'].forEach(s=>head.append(el('th',s)));table.append(head);
    for(const r of debug?p.summary_all:p.summary_clean){
      const tr=el('tr');[r.test.toUpperCase(),r.delta_k,r.participants,r.trials,r.participant_rate.mean===null?'—':`${(100*r.participant_rate.mean).toFixed(1)}%`,r.catch_answered?`${r.catch_false_alarms}/${r.catch_answered}`:'—'].forEach(v=>tr.append(el('td',String(v))));table.append(tr);
    }
    box.append(table,el('p',debug?'Diagnostic pilot records: target details were visible, so these are excluded from the clean cohort. Rates describe debugging, not blinded observer performance.':'Clean complete participants only. MRTD rate = reported resolution on real targets; TOD rate = correct direction. Blank false reports use answered blank trials as the denominator.'));
    $('#protocols').append(box);
  }
  $('#report').textContent=JSON.stringify(data,null,2);
}
$('#login').addEventListener('submit',async e=>{
  e.preventDefault();token=$('#token').value;$('#token').value='';
  try{
    const data=await (await request('summary')).json();renderSummary(data);
    $('#dashboard').classList.remove('hidden');$('#message').textContent='Overview loaded. Settings below apply to new sessions.';
    // A temporarily unavailable settings route must not invalidate a verified access key.
    try{await loadSettings();}catch(err){$('#settings-message').textContent=`Overview access verified; settings could not load: ${err.message}`;}
  }catch(err){token='';$('#dashboard').classList.add('hidden');$('#message').textContent=err.message;}
});
for(const [filename,label] of [['mrtd.csv','MRTD CSV ↓'],['tod.csv','TOD CSV ↓'],['participants.csv','Participant status ↓'],['archive.json','Full JSON archive ↓']]){
  const b=el('button',label);b.type='button';b.addEventListener('click',async()=>{
    try{const cohort=$('#cohort').value,r=await request(`export/${filename}?cohort=${cohort}`),blob=await r.blob();
      const url=URL.createObjectURL(blob),a=el('a');a.href=url;a.download=`${cohort}-${filename}`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(err){$('#message').textContent=err.message;}
  });$('#exports').append(b);
}
// Full settings remain available through JSON; these controls cover common study edits.
const FIELDS=[
 ['protocol_version','Protocol version','text'],['mode','Collection mode',['pilot','research']],
 ['trials_per_contrast','Exposures per contrast (including blanks)','number'],['contrasts_k','Descending contrast deltas (K), comma separated','list'],
 ['seed_mode','Sequence seed',['random','fixed']],['fixed_seed','Fixed seed','number'],
 ['display.noise_pct','Animated noise (%)','number'],['display.noise_rate_hz','Noise refresh (Hz)','number'],
 ['mrtd.response_ms','MRTD deadline (ms; 0 = no limit)','number'],['mrtd.blank_trials_per_contrast','Blank MRTD trials per contrast','number'],
 ['tod.exposure_ms','TOD exposure (ms)','number'],['tod.response_ms','TOD extra answer time after closure (ms)','number'],
 ['mrtd.bar_widths_in','MRTD bar widths (in), comma separated','list'],['tod.triangle_heights_mm','TOD triangle heights (mm), comma separated','list'],
 ['mrtd.display_size_scale','MRTD display size multiplier','number'],['tod.display_size_scale','TOD display size multiplier','number'],
 ['mrtd.aperture_diameter_mm','MRTD model aperture diameter (mm)','number'],['tod.aperture_diameter_mm','TOD model aperture diameter (mm)','number'],
 ['aperture_css_px','Displayed aperture diameter (CSS px)','number'],['target_code_mode','Target details under aperture',['readable_pilot','masked']],
 ['practice_trials','Practice exposures per task','number'],['break_every','Break after this many trials','number'],
 ['mrtd.orientations','MRTD orientations, comma separated','words'],['tod.orientations','TOD orientations, comma separated','words'],
 ['tod.phases','TOD phase pairs, e.g. [[0,0]] for fixed centre','json'],['tod.phase_height_fraction','TOD phase offset as fraction of target height','number'],
 ['researcher_contact','Participant study contact','text'],['consent_version','Consent version','text']
];
function get(object,path){return path.split('.').reduce((a,key)=>a[key],object);}
function set(object,path,value){const keys=path.split('.');const last=keys.pop();keys.reduce((a,key)=>a[key],object)[last]=value;}
function buildForm(){
  $('#settings-fields').replaceChildren();
  for(const [path,label,type] of FIELDS){
    const wrapper=el('label');wrapper.className='field';wrapper.append(el('span',label));
    const input=el(Array.isArray(type)?'select':'input');input.name=path;input.setAttribute('aria-label',label);
    if(Array.isArray(type)){for(const option of type){const o=el('option',option);o.value=option;input.append(o);}}
    else{input.type=type==='number'?'number':'text';if(type==='number')input.step='any';}
    const value=get(baseSettings,path);input.value=type==='list'||type==='words'?value.join(', '):type==='json'?JSON.stringify(value):value;
    input.required=true;wrapper.append(input);$('#settings-fields').append(wrapper);
  }
  $('#settings-json').value=JSON.stringify(baseSettings,null,2);updateCounts();
}
function formConfig(){
  const result=structuredClone(baseSettings);
  for(const [path,,type] of FIELDS){const value=$('#settings-form').elements.namedItem(path).value.trim();
    const parsed=type==='number'?Number(value):type==='list'?value.split(',').map(v=>Number(v.trim())):type==='words'?value.split(',').map(v=>v.trim()):type==='json'?JSON.parse(value):value;
    if(type==='number'&&!Number.isFinite(parsed))throw new Error(`Invalid ${path}`);set(result,path,parsed);
  }return result;
}
function updateCounts(){
  try{const c=formConfig(),per=c.trials_per_contrast*c.contrasts_k.length,blanks=c.mrtd.blank_trials_per_contrast*c.contrasts_k.length;
    $('#settings-counts').textContent=`MRTD: ${per} exposures (${per-blanks} bar targets + ${blanks} blanks). TOD: ${per} exposures. Contrast order: ${c.contrast_order}. Task order: ${c.test_order.join(' → ').toUpperCase()}. MRTD ${c.mrtd.response_ms?'has an optional deadline':'stays open until an explicit answer'}. TOD accepts answers during exposure.`;
  }catch{$('#settings-counts').textContent='Check the entered values.';}
}
async function loadSettings(){const data=await (await request('settings')).json();baseSettings=data.config;settingsId=data.config_id;buildForm();}
$('#settings-fields').addEventListener('input',()=>{updateCounts();try{$('#settings-json').value=JSON.stringify(formConfig(),null,2);}catch{}});
$('#reload-settings').addEventListener('click',async()=>{try{await loadSettings();$('#settings-message').textContent='Saved settings reloaded.';}catch(err){$('#settings-message').textContent=err.message;}});
$('#apply-json').addEventListener('click',()=>{try{const parsed=JSON.parse($('#settings-json').value);baseSettings=parsed;buildForm();$('#settings-message').textContent='JSON applied to form. Save to use it for new sessions.';}catch(err){$('#settings-message').textContent=err.message;}});
$('#settings-form').addEventListener('submit',async e=>{
  e.preventDefault();const b=e.submitter;b.disabled=true;
  try{const data=await (await request('settings',{expected_config_id:settingsId,config:formConfig()})).json();baseSettings=data.config;settingsId=data.config_id;buildForm();
    $('#settings-message').textContent=`Saved for new sessions · configuration ${settingsId.slice(0,16)}. Existing sessions keep their original settings.`;
  }catch(err){$('#settings-message').textContent=err.message;}finally{b.disabled=false;}
});
$('#preview-settings').addEventListener('click',()=>{
  try{const c=formConfig();$('#size-preview').classList.remove('hidden');$('#size-table').replaceChildren();
    const table=el('table'),header=el('tr');['Task','Model target size','Displayed feature size (CSS px)'].forEach(v=>header.append(el('th',v)));table.append(header);
    for(const test of ['mrtd','tod']){
      const t=c[test],sizes=test==='mrtd'?t.bar_widths_in:t.triangle_heights_mm;
      const payload={test,size:Math.max(...sizes),orientation:t.orientations[0],phase:[0,0],blank:false,noise_seed:0,opacity:.75,settings:t,aperture_css_px:c.aperture_css_px,display:{...c.display,noise_pct:0}};
      new Renderer($(`#preview-${test}`),payload).draw(0);
      for(const size of sizes){const px=size*(test==='mrtd'?25.4:1)*t.display_size_scale*c.aperture_css_px/t.aperture_diameter_mm;
        const row=el('tr');[test.toUpperCase(),`${size} ${test==='mrtd'?'in bar width':'mm triangle height'}`,px.toFixed(2)].forEach(v=>row.append(el('td',v)));table.append(row);}
    }$('#size-table').append(table);
  }catch(err){$('#settings-message').textContent=err.message;}
});
