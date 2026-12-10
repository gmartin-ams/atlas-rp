/* Readable authenticated tables and descriptive analysis. The server shares
   formulas with the CSV exporter; the UI only formats values for display. */
const $=selector=>document.querySelector(selector);
function el(tag,text,className){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(className)e.className=className;return e;}
function value(v){return v===null||v===undefined?'—':typeof v==='object'?JSON.stringify(v):typeof v==='number'&&!Number.isInteger(v)?Number(v.toFixed(3)).toString():String(v);}
function percentage(v){return v===null||v===undefined?'—':(v*100).toFixed(1)+'%';}
function statistic(s){return !s||!s.n?'—':`${value(s.mean)} (n=${s.n}${s.sd===null?'':`, SD ${value(s.sd)}`})`;}
function readableTable(headers,rows){
  const wrap=el('div',undefined,'table-scroll'),table=el('table'),head=el('thead'),tr=el('tr');
  headers.forEach(h=>{const th=el('th',h);th.scope='col';tr.append(th);});head.append(tr);table.append(head);
  const body=el('tbody');rows.forEach(row=>{const line=el('tr');row.forEach(v=>{const td=el('td');if(v instanceof Node)td.append(v);else td.textContent=value(v);line.append(td);});body.append(line);});table.append(body);wrap.append(table);return wrap;
}
function detail(title,description,headers,rows){const d=el('details',undefined,'analysis-detail');d.append(el('summary',title));if(description)d.append(el('p',description,'small muted'));d.append(rows.length?readableTable(headers,rows):el('p','No records in this selection.','small muted'));return d;}
function rate(v){const e=el('span',undefined,'rate-cell');if(v===null||v===undefined){e.textContent='—';return e;}const meter=el('meter');meter.min=0;meter.max=1;meter.value=v;meter.setAttribute('aria-label',percentage(v));e.append(meter,el('span',percentage(v)));return e;}
const COMPACT={
 participants:['participant_id','observer_id','session_kind','session_index','created_at','completed_at','mrtd_trials','tod_trials','expected_total','session_complete','session_clean','quality_flags'],
 mrtd:['participant_id','trial_id','delta_k','bar_width_in','spatial_frequency_cyc_mrad','orientation','blank','answer','response_ms','exposure_ms','false_positive','quality_flags'],
 tod:['participant_id','trial_id','delta_k','triangle_height_mm','orientation','phase_x','phase_y','answer','correct','response_ms','response_phase','post_close_response_ms','exposure_ms','quality_flags'],
 paired:['participant_id','delta_k','mrtd_resolution_rate','tod_accuracy','mrtd_answered_latency_ms','tod_answered_latency_ms','tod_minus_mrtd_answered_latency_ms','latency_comparable_clocks','session_complete','session_clean'],
};
export function initResearchData({request,renderOverview,setMessage}){
  let dataset='participants',offset=0,latest=null,analysis=null,tableEpoch=0,analysisEpoch=0;
  function query(){const p=new URLSearchParams({cohort:$('#cohort').value});for(const [key,id] of [['participant_id','#result-participant'],['config_id','#result-config']]){if($(id).value)p.set(key,$(id).value);}return p;}
  function catalog(data){
    for(const [id,items,empty] of [['#result-participant',data.participants.map(p=>[p.participant_id,`${p.participant_id} · ${p.session_complete?'complete':'incomplete'}`]),'All sessions'],['#result-config',data.configurations.map(id=>[id,id.slice(0,16)]),'All configurations']]){
      const select=$(id),selected=select.value;select.replaceChildren();const all=el('option',empty);all.value='';select.append(all);for(const [key,text] of items){const option=el('option',text);option.value=key;select.append(option);}select.value=selected;
    }
  }
  function record(row){
    const panel=$('#record-details'),fields=$('#record-fields');fields.replaceChildren();for(const [key,v] of Object.entries(row)){fields.append(el('dt',key),el('dd',v===null?'Not applicable / unavailable':typeof v==='string'?v:JSON.stringify(v)));}
    panel.classList.remove('hidden');panel.open=true;panel.scrollIntoView({behavior:'auto',block:'start'});
  }
  function renderRows(){
    const wrap=$('#result-table');wrap.replaceChildren();if(!latest)return;
    const {rows,columns,total,limit}=latest;
    $('#results-status').textContent=total?`${dataset.toUpperCase()} · ${offset+1}–${Math.min(offset+rows.length,total)} of ${total} rows · ${latest.cohort} cohort. ${columns.length} available columns.`:`No ${dataset} rows match these filters. All records retains incomplete and debug sessions; Clean complete excludes flagged sessions.`;
    $('#results-previous').disabled=offset===0;$('#results-next').disabled=offset+limit>=total;
    if(!rows.length){wrap.append(el('p','No matching saved records. Try All records or another session/configuration.','note'));return;}
    const visible=$('#all-columns').checked?columns:COMPACT[dataset].filter(key=>columns.includes(key));
    const table=readableTable([...visible,'Inspect'],rows.map(row=>[...visible.map(key=>{const cell=el('span',value(row[key]),'data-value');cell.title=typeof row[key]==='string'?row[key]:JSON.stringify(row[key]);return cell;}),(()=>{const b=el('button','Full record');b.type='button';b.addEventListener('click',()=>record(row));return b;})()]));
    wrap.append(...table.childNodes);
    // Changing a table/column set should begin at its identifiers, even if the
    // previous wide table was scrolled to its last columns.
    wrap.scrollLeft=0;wrap.scrollTop=0;
  }
  async function loadRows(){
    const epoch=++tableEpoch,p=query();p.set('limit',$('#result-limit').value);p.set('offset',offset);$('#results-status').textContent='Loading saved records…';
    try{const data=await(await request(`results/${dataset}?${p}`)).json();if(epoch!==tableEpoch)return;latest=data;renderRows();}catch(error){if(epoch===tableEpoch)$('#results-status').textContent=error.message;}
  }
  function renderAnalysis(data){
    analysis=data;renderOverview(data.overview);$('#report').textContent=JSON.stringify(data,null,2);$('#download-analysis').disabled=false;
    $('#analysis-status').textContent=`${data.cohort.toUpperCase()} cohort · ${data.selected_sessions} sessions · ${data.selected_observer_groups} declared observer groups · ${data.selected_mrtd_trials} MRTD and ${data.selected_tod_trials} TOD responses.`;
    const notes=$('#analysis-notes');notes.replaceChildren();
    if(!data.selected_trials)notes.append(el('p','No responses match the selected cohort. Readable pilot/debug sessions are intentionally excluded from Clean complete. Select All records or Complete sessions to inspect them.','note warning'));
    if(data.protocols.some(p=>p.target_code_mode==='readable_pilot'&&p.trials))notes.append(el('p','Pilot/debug data: readable target codes revealed size, orientation and contrast. These results are diagnostic and cannot be interpreted as blinded observer performance.','note warning'));
    const explanation=el('details');explanation.append(el('summary','Analysis definitions and limitations'));const list=el('ul');data.interpretation.forEach(text=>list.append(el('li',text)));explanation.append(list);notes.append(explanation);
    const panels=$('#analysis-panels'),configurations=$('#protocols');panels.replaceChildren();configurations.replaceChildren();
    for(const p of data.protocols){
      const card=el('section',undefined,'card analysis-protocol');card.append(el('h3',`${p.protocol_version} · ${p.mode}`),el('p',`${p.config_id.slice(0,16)} · ${p.selected_sessions} selected sessions · ${p.trials} responses`,'small muted'));
      if(!p.trials){card.append(el('p','This saved configuration has no responses in the selected cohort.','small muted'));panels.append(card);continue;}
      card.append(el('h3','Performance by temperature contrast'));
      card.append(el('p','MRTD: reported resolution on genuine bar targets. TOD: correct direction, with passes/timeouts incorrect. Rates average declared observer groups equally. Different tasks measure different outcomes.','small muted'));
      card.append(readableTable(['Task','ΔT (K)','Observers','Trials','Mean observer rate','Observer SD','Answered RT mean (ms)','Pass / timeout / interrupted'],p.summary.map(r=>[r.test.toUpperCase(),r.delta_k,r.participants,r.trials,rate(r.participant_rate.mean),r.participant_rate.sd===null?'—':percentage(r.participant_rate.sd),statistic(r.participant_answered_latency_ms),`${r.passes} / ${r.timeouts} / ${r.interruptions}`])));
      card.append(detail('Performance by target size and contrast','Size groups preserve the distinct MRTD bar-width and TOD triangle-height definitions. These are descriptive cell summaries, not calibrated difficulty equivalence.',['Task','ΔT (K)','Size','Unit','Observers','Trials','Mean observer rate'],p.by_size.map(r=>[r.test.toUpperCase(),r.delta_k,r.target_size,r.size_unit,r.participants,r.trials,rate(r.participant_rate.mean)])));
      card.append(detail('Blank-target false reports','Only blank MRTD trials can establish false reports. The false-report rate uses answered blank trials. Genuine-target MRTD correctness is undefined.',['ΔT (K)','Blank trials','Answered blanks','False reports','Correct rejections','False-report rate'],p.summary.filter(r=>r.test==='mrtd').map(r=>[r.delta_k,r.catch_trials,r.catch_answered,r.catch_false_alarms,r.catch_correct_rejections,percentage(r.catch_false_positive_rate)])));
      card.append(detail('Paired MRTD–TOD comparisons','Pairs share a session, configuration and contrast. Repeat-session values are averaged within observer. Reaction-time differences are excluded when timing origins differ. Exposure rules still differ, so this is exploratory.',['ΔT (K)','Observer groups','Matched sessions','MRTD resolution','TOD accuracy','TOD − MRTD answered RT (ms)','Excluded clock mismatches'],p.paired_summary.map(r=>[r.delta_k,r.observer_groups,r.matched_sessions,percentage(r.mrtd_resolution_rate.mean),percentage(r.tod_accuracy.mean),statistic(r.latency_difference_ms),r.excluded_clock_mismatches])));
      card.append(detail('Exposure and response timing','RT summaries include answered trials only. Timeouts are deadline-censored. TOD exposure error is actual minus planned exposure; MRTD exposure is observer-controlled. Timing summaries here are trial-level diagnostics.',['Task','Trials','Clock','Answered RT (ms)','Exposure (ms)','TOD exposure error (ms)','Max frame gap (ms)','Phases','Outcomes'],p.timing.map(r=>[r.test.toUpperCase(),r.trials,r.response_clocks.join(', '),statistic(r.answered_latency_ms),statistic(r.exposure_ms),statistic(r.exposure_error_ms),statistic(r.frame_gap_ms),r.response_phases,r.outcomes])));
      card.append(detail('TOD orientation confusion','Counts show target direction versus the actual answer, pass, timeout or interruption.',['Target','Answer / outcome','Trials'],p.tod_confusion.map(r=>[r.target,r.answer,r.count])));
      const sequenceRows=['mrtd','tod'].map(test=>{const r=p[test+'_sequence'];return[test.toUpperCase(),r.orientation_counts,r.distinct_presented_configurations,r.adjacent_pairs,percentage(r.consecutive_repeat_fraction),r.marginal_entropy_bits,r.lag_one_conditional_entropy_bits];});
      card.append(detail('Presented-target sequence and variability','Transitions stay within sessions and never bridge missing trials. Entropy is descriptive and sample-biased, not evidence of hardware randomness.',['Task','Orientations','Distinct targets','Adjacent pairs','Repeat fraction','Entropy (bits)','Conditional entropy (bits)'],sequenceRows));
      card.append(detail('Quality flags and input methods','Quality counts are per recorded trial. All raw records remain available.',['Type','Flag / input method','Trials'],[...Object.entries(p.trial_quality_flags).map(([k,v])=>['Quality',k,v]),...Object.entries(p.input_methods).map(([k,v])=>['Input',k,v])]));
      panels.append(card);
    }
    for(const p of data.protocols){const d=el('details');d.append(el('summary',`${p.protocol_version} · ${p.config_id.slice(0,16)}`),el('pre',JSON.stringify(p.configuration,null,2)));configurations.append(d);}
    const demographics=$('#questionnaire-distributions');demographics.replaceChildren(readableTable(['Question','Answer','Observer groups'],Object.entries(data.questionnaire_distributions).flatMap(([key,counts])=>Object.entries(counts).map(([answer,count])=>[key,answer,count]))));
  }
  async function load(){
    const epoch=++analysisEpoch;$('#analysis-status').textContent='Calculating descriptive analysis…';
    try{const data=await(await request('analysis?'+query())).json();if(epoch!==analysisEpoch)return;catalog(data.catalog);renderAnalysis(data);await loadRows();}catch(error){if(epoch===analysisEpoch)setMessage('Research data could not load: '+error.message);}
  }
  for(const b of document.querySelectorAll('[data-dataset]'))b.addEventListener('click',()=>{dataset=b.dataset.dataset;offset=0;document.querySelectorAll('[data-dataset]').forEach(e=>e.setAttribute('aria-pressed',String(e===b)));$('#record-details').classList.add('hidden');loadRows();});
  for(const id of ['#cohort','#result-participant','#result-config'])$(id).addEventListener('change',()=>{offset=0;load();});
  $('#result-limit').addEventListener('change',()=>{offset=0;loadRows();});$('#all-columns').addEventListener('change',renderRows);
  $('#results-previous').addEventListener('click',()=>{offset=Math.max(0,offset-Number($('#result-limit').value));loadRows();});
  $('#results-next').addEventListener('click',()=>{offset+=Number($('#result-limit').value);loadRows();});
  $('#refresh-data').addEventListener('click',load);
  $('#download-analysis').addEventListener('click',()=>{if(!analysis)return;const url=URL.createObjectURL(new Blob([JSON.stringify(analysis,null,2)],{type:'application/json'})),a=el('a');a.href=url;a.download=`atlas-analysis-${analysis.cohort}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
  return {load};
}
