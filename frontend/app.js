/* JobHunter SPA — hash-routed, zero build step. */
const $ = (s, el=document) => el.querySelector(s);
const api = async (path, opts={}) => {
  const r = await fetch(path, {headers:{'Content-Type':'application/json'}, ...opts});
  if (!r.ok) throw Object.assign(new Error((await r.json().catch(()=>({}))).detail || r.statusText), {status:r.status});
  return r.json();
};
let ME = null;

/* ---------- routing ---------- */
const routes = {signin: renderSignin, profile: renderProfile, companies: renderCompanies, pipeline: renderPipeline};
async function router(){
  ME = await api('/api/auth/me');
  const authed = !ME.anonymous;
  authed ? $('#nav').removeAttribute('hidden') : $('#nav').setAttribute('hidden', '');
  authed ? $('#logoutBtn').removeAttribute('hidden') : $('#logoutBtn').setAttribute('hidden', '');
  $('#whoami').textContent = authed ? (ME.name || ME.email) : '';
  let page = location.hash.replace('#','') || (authed ? 'pipeline' : 'signin');
  if (!authed) page = 'signin';
  if (authed && !ME.generic_resume_path && page === 'pipeline') page = 'profile';
  document.querySelectorAll('[data-nav]').forEach(a => a.classList.toggle('active', a.dataset.nav===page));
  await (routes[page] || renderPipeline)();
}
window.addEventListener('hashchange', router);
$('#logoutBtn').onclick = async () => { await api('/api/auth/logout',{method:'POST'}); location.hash=''; router(); };

/* ---------- sign in ---------- */
async function renderSignin(){
  $('#view').innerHTML = `
  <div style="max-width:420px;margin:60px auto">
    <h1>Hunt smarter.</h1>
    <p class="sub">One pipeline from job boards to submitted applications — with you approving the moments that matter.</p>

    <div class="card" id="loginCard">
      <h2>Sign in</h2>
      <label>Username</label>
      <input id="siUser" type="text" placeholder="your username" autocomplete="username">
      <label>Password</label>
      <input id="siPass" type="password" placeholder="••••••••" autocomplete="current-password">
      <p id="siErr" class="note" style="color:var(--red,#e53)" hidden></p>
      <button class="btn primary" id="siBtn" style="width:100%;margin-top:8px">Sign in</button>
      <p class="note" style="text-align:center;margin-top:12px">
        No account? <a href="#" id="showSignup">Create one</a>
      </p>
    </div>

    <div class="card" id="signupCard" hidden>
      <h2>Create account</h2>
      <label>Name (optional)</label>
      <input id="suName" type="text" placeholder="Your name">
      <label>Username</label>
      <input id="suUser" type="text" placeholder="choose a username" autocomplete="username">
      <label>Password</label>
      <input id="suPass" type="password" placeholder="at least 8 characters" autocomplete="new-password">
      <label>Confirm password</label>
      <input id="suConf" type="password" placeholder="repeat password" autocomplete="new-password">
      <p id="suErr" class="note" style="color:var(--red,#e53)" hidden></p>
      <button class="btn primary" id="suBtn" style="width:100%;margin-top:8px">Create account</button>
      <p class="note" style="text-align:center;margin-top:12px">
        Already have one? <a href="#" id="showLogin">Sign in</a>
      </p>
    </div>
  </div>`;

  $('#showSignup').onclick = e => { e.preventDefault(); $('#loginCard').setAttribute('hidden', ''); $('#signupCard').removeAttribute('hidden'); };
  $('#showLogin').onclick  = e => { e.preventDefault(); $('#signupCard').setAttribute('hidden', ''); $('#loginCard').removeAttribute('hidden'); };

  $('#siBtn').onclick = async () => {
    $('#siErr').setAttribute('hidden', '');
    try {
      ME = await api('/api/auth/login', {method:'POST', body: JSON.stringify({
        username: $('#siUser').value.trim(),
        password: $('#siPass').value,
      })});
      location.hash = ME.generic_resume_path ? 'pipeline' : 'profile';
      router();
    } catch(e) {
      $('#siErr').textContent = e.message; $('#siErr').removeAttribute('hidden');
    }
  };

  $('#suBtn').onclick = async () => {
    $('#suErr').setAttribute('hidden', '');
    try {
      ME = await api('/api/auth/signup', {method:'POST', body: JSON.stringify({
        name:             $('#suName').value.trim(),
        username:         $('#suUser').value.trim(),
        password:         $('#suPass').value,
        confirm_password: $('#suConf').value,
      })});
      location.hash = 'profile'; router();
    } catch(e) {
      $('#suErr').textContent = e.message; $('#suErr').removeAttribute('hidden');
    }
  };
}

/* ---------- profile ---------- */
const WT = ['onsite','hybrid','remote'];
const EEO_DROPDOWNS = {
  gender: ['Decline to self-identify', 'Man', 'Woman', 'Non-binary', 'Prefer to self-describe'],
  race_ethnicity: ['Decline to self-identify', 'White', 'Black/African American', 'Hispanic/Latino', 'Asian/Pacific Islander', 'Native American/Alaskan Native', 'Middle Eastern/North African', 'Two or more races'],
  veteran_status: ['I am not a protected veteran', 'I identify as one or more races/ethnicities'],
  disability_status: ['I do not want to answer', 'I have a disability', 'I do not have a disability'],
  needs_sponsorship: ['No', 'Yes, I need visa sponsorship'],
  sexual_orientation: ['Decline to self-identify', 'Straight', 'Gay', 'Lesbian', 'Bisexual', 'Asexual', 'Prefer to self-describe']
};
async function renderProfile(){
  const p = ME;
  $('#view').innerHTML = `
  <h1>Profile</h1><p class="sub">Your resume seeds everything — search terms, locations, and default answers. Edit anything.</p>
  <div class="card">
    <h2>1 · Generic resume</h2>
    <p class="note">${p.generic_resume_path ? `Stored: <span class="joblink">${p.generic_resume_path}</span>` : 'Upload a PDF / Markdown / text resume to begin.'}</p>
    <div class="row"><input type="file" id="resumeFile" accept=".pdf,.md,.txt">
    <button class="btn primary" id="uploadBtn">Upload & analyze</button></div>
  </div>
  <div class="card"><h2>2 · What to hunt for</h2>
    <label>Job titles to search</label><div id="titles"></div>
    <div class="row"><input type="text" id="titleAdd" placeholder="e.g. Senior Data Engineer" style="flex:1"><button class="btn" onclick="addChip('titles','titleAdd')">Add</button></div>
    <label>Core skills</label><div id="skills"></div>
    <div class="row"><input type="text" id="skillAdd" placeholder="e.g. python" style="flex:1"><button class="btn" onclick="addChip('skills','skillAdd')">Add</button></div>
    <label>Work mode & locations</label>
    ${WT.map(w => `<div class="row" style="margin:6px 0">
      <label style="margin:0;min-width:80px"><input type="checkbox" id="wt_${w}" ${p.work_types?.includes(w)?'checked':''}> ${w[0].toUpperCase()+w.slice(1)}</label>
      <input type="text" id="loc_${w}" style="flex:1" placeholder="Enter locations (press Enter or click Add)"
        value="${(p.locations?.[w]||[]).join(', ')}" onkeypress="if(event.key==='Enter'){event.preventDefault();addLocationChip('locs_${w}','loc_${w}')}"><button class="btn" onclick="addLocationChip('locs_${w}','loc_${w}')">Add</button></div>
      <div id="locs_${w}" style="margin-left:80px;margin-top:4px"></div>`).join('')}
  </div>
  <div class="card"><h2>3 · Standard application answers</h2>
    <p class="note">Demographic questions default to “decline to answer” — they are never inferred from your resume. <b>Verify sponsorship and work authorization yourself</b>; a wrong answer has real consequences.</p>
    <div class="grid2" id="eeo">
      <div><label>Authorized to work</label>
        <select data-eeo="authorized_to_work">
          <option ${p.eeo?.authorized_to_work==='Yes'?'selected':''}>Yes</option>
          <option ${p.eeo?.authorized_to_work==='No'?'selected':''}>No</option>
        </select></div>
      <div><label>Gender</label>
        <select data-eeo="gender">
          ${EEO_DROPDOWNS.gender.map(opt => `<option ${p.eeo?.gender===opt?'selected':''}>${opt}</option>`).join('')}
        </select></div>
      <div><label>Race/Ethnicity</label>
        <select data-eeo="race_ethnicity">
          ${EEO_DROPDOWNS.race_ethnicity.map(opt => `<option ${p.eeo?.race_ethnicity===opt?'selected':''}>${opt}</option>`).join('')}
        </select></div>
      <div><label>Veteran Status</label>
        <select data-eeo="veteran_status">
          ${EEO_DROPDOWNS.veteran_status.map(opt => `<option ${p.eeo?.veteran_status===opt?'selected':''}>${opt}</option>`).join('')}
        </select></div>
      <div><label>Disability Status</label>
        <select data-eeo="disability_status">
          ${EEO_DROPDOWNS.disability_status.map(opt => `<option ${p.eeo?.disability_status===opt?'selected':''}>${opt}</option>`).join('')}
        </select></div>
      <div><label>Need Sponsorship</label>
        <select data-eeo="needs_sponsorship">
          ${EEO_DROPDOWNS.needs_sponsorship.map(opt => `<option ${p.eeo?.needs_sponsorship===opt?'selected':''}>${opt}</option>`).join('')}
        </select></div>
      <div><label>Sexual Orientation</label>
        <select data-eeo="sexual_orientation">
          ${EEO_DROPDOWNS.sexual_orientation.map(opt => `<option ${p.eeo?.sexual_orientation===opt?'selected':''}>${opt}</option>`).join('')}
        </select></div>
      <div><label>Willing to Relocate</label>
        <select data-eeo="willing_to_relocate">
          <option ${p.eeo?.willing_to_relocate==='Yes'?'selected':''}>Yes</option>
          <option ${p.eeo?.willing_to_relocate==='No'?'selected':''}>No</option>
        </select></div>
    </div>
  </div>
  <div class="card"><h2>4 · Matching</h2>
    <label>Minimum match level for job search (%)</label>
    <input type="number" id="minMatch" min="0" max="100" value="${p.min_match_pct ?? 80}" style="width:110px">
    <p class="note">Used to filter jobs from your companies based on your profile match score.</p>
  </div>
  <button class="btn primary" id="saveBtn">Save profile</button> <span id="saveMsg" class="note"></span>
  <div id="saveErr" class="note" style="color:var(--red,#e53);margin-top:8px" hidden></div>`;
  drawChips('titles', p.job_titles||[]); drawChips('skills', p.core_skills||[]);
  WT.forEach(w => drawLocationChips('locs_'+w, p.locations?.[w]||[]));

  $('#uploadBtn').onclick = async () => {
    const f = $('#resumeFile').files[0];
    if (!f) return alert('Choose a file first');
    const fd = new FormData(); fd.append('file', f);
    $('#uploadBtn').textContent = 'Analyzing…';
    const r = await fetch('/api/profile/resume', {method:'POST', body: fd});
    if (r.ok){ ME = (await r.json()).profile; renderProfile(); } else alert('Upload failed');
  };
  $('#saveBtn').onclick = async () => {
    $('#saveErr').setAttribute('hidden', '');
    $('#saveMsg').textContent = '';
    const titles = chipValues('titles');
    const skills = chipValues('skills');
    const workTypes = WT.filter(w => $('#wt_'+w).checked);
    const matchLevel = +$('#minMatch').value;
    
    const errors = [];
    if (titles.length === 0) errors.push('Add at least one job title');
    if (skills.length === 0) errors.push('Add at least one core skill');
    if (workTypes.length === 0) errors.push('Select at least one work type');
    if (matchLevel < 10 || matchLevel > 100) errors.push('Match level must be 10-100');
    
    if (errors.length > 0) {
      $('#saveErr').textContent = errors.join('; ');
      $('#saveErr').removeAttribute('hidden');
      return;
    }
    
    try {
      const eeo = {}; document.querySelectorAll('[data-eeo]').forEach(i => eeo[i.dataset.eeo] = i.value);
      const body = {
        job_titles: titles, core_skills: skills,
        work_types: workTypes,
        locations: Object.fromEntries(WT.map(w => [w, chipValues('locs_'+w)])),
        eeo, min_match_pct: matchLevel,
      };
      ME = await api('/api/profile', {method:'PUT', body: JSON.stringify(body)});
      $('#saveMsg').textContent = 'Saved ✓'; setTimeout(()=>$('#saveMsg').textContent='', 2500);
    } catch(e) {
      $('#saveErr').textContent = e.message;
      $('#saveErr').removeAttribute('hidden');
    }
  };
}
function drawChips(id, items){
  $('#'+id).innerHTML = items.map((t,i) =>
    `<span class="chip">${t}<button title="remove" onclick="this.parentNode.remove()">✕</button></span>`).join('') || '<span class="note">None yet.</span>';
}
function chipValues(id){ 
  return [...document.querySelectorAll(`#${id} .chip`)].map(c => {
    const text = c.textContent.trim();
    return text.replace('✕', '').trim();
  }).filter(t => t.length > 0);
}
function addChip(listId, inputId){
  const v = $('#'+inputId).value.trim(); if (!v) return;
  if ($('#'+listId).querySelector('.note')) $('#'+listId).innerHTML='';
  $('#'+listId).insertAdjacentHTML('beforeend', `<span class="chip">${v}<button onclick="this.parentNode.remove()">✕</button></span>`);
  $('#'+inputId).value='';
}
function drawLocationChips(id, items){
  $('#'+id).innerHTML = items.map((t,i) =>
    `<span class="chip">${t}<button title="remove" onclick="this.parentNode.remove()">✕</button></span>`).join('');
}
function addLocationChip(listId, inputId){
  const v = $('#'+inputId).value.trim(); if (!v) return;
  $('#'+listId).insertAdjacentHTML('beforeend', `<span class="chip">${v}<button onclick="this.parentNode.remove()">✕</button></span>`);
  $('#'+inputId).value='';
}

/* ---------- companies ---------- */
async function renderCompanies(){
  const [list, suggested] = await Promise.all([api('/api/companies'), api('/api/companies/suggested')]);
  $('#view').innerHTML = `
  <h1>Target companies</h1>
  <p class="sub">Onboarding resolves each company's ATS endpoint once; it's cached app-level and reused by every poll.</p>  <div class="card"><h2>Onboard a company</h2>
    <div class="row" style="margin-top:10px">
      <input type="text" id="coName" placeholder="Company name, e.g. Stripe" style="flex:1">
      <input type="text" id="coCareers" placeholder="Careers URL (optional, helps resolution)" style="flex:1">
      <button class="btn primary" id="coAdd">Resolve & add</button>
    </div>
    ${suggested.length ? `<label>Suggested for your profile</label><div>${suggested.map(s =>
      `<button class="btn" style="margin:4px" onclick="quickAdd('${s.employer}')">${s.employer} +</button>`).join('')}</div>`:''}
    <p class="note" id="coMsg"></p>
  </div>
  ${list.map(w => `
  <div class="card">
    <div class="row" style="justify-content:space-between;margin-bottom:8px">
      <div style="flex:1">
        <div style="display:flex;align-items:center;gap:8px">
          <h2 style="margin:0">${w.employer}</h2>
          <span class="badge b-neutral" title="ATS System">${w.ats || 'unknown'}</span>
          <span class="badge ${w.status==='active'?'b-ok':w.status==='stale'?'b-bad':'b-wait'}" title="Verification Status">${w.status || 'inactive'}</span>
          ${w.link?.employer_resume_path ? '<span class="badge b-ok" title="Tailored Resume">Resume v'+w.link.resume_version+'</span>':''}
        </div>
        <p class="note" style="margin:4px 0 0 0">API: <code style="font-size:0.85em">${w.api_base_url || 'N/A'}</code></p>
      </div>
      <div style="display:flex;gap:4px;flex-direction:column">
        <button class="btn" onclick="verifyCo('${w.id}')" title="Test ATS connection">Verify</button>
        <button class="btn" onclick="editCo('${w.id}')" title="Edit careers URL">Update URL</button>
        <button class="btn b-bad" onclick="deleteCo('${w.id}')" title="Remove from onboarded companies" style="color:#e53">Delete</button>
      </div>
    </div>
    <div class="kv"><b>Config:</b> ${JSON.stringify(w.config)}</div>
    ${w.link?.employer_resume_path ? `<div class="kv"><b>Resume:</b> ${w.link.employer_resume_path}</div>` : ''}
    ${w.last_verified ? `<div class="kv"><b>Last verified:</b> ${new Date(w.last_verified).toLocaleString()}</div>` : ''}
  </div>`).join('') || '<div class="empty"><b>No companies yet</b>Add your first target above.</div>'}`;
  $('#coAdd').onclick = () => quickAdd($('#coName').value, $('#coCareers').value);
}
async function quickAdd(name, careers=''){
  $('#coMsg').textContent = `Resolving ATS for ${name}…`;
  try { await api('/api/companies', {method:'POST', body: JSON.stringify({employer:name, careers_url:careers})});
    renderCompanies();
  } catch(e){ $('#coMsg').textContent = '⚠ ' + e.message; }
}
async function verifyCo(id){ await api(`/api/companies/${id}/verify`, {method:'POST'}); renderCompanies(); }
async function editCo(id){
  const co = await api(`/api/companies/${id}`);
  const newUrl = prompt(
    `Edit ATS careers URL for ${co.employer}\n\nCurrent: ${co.careers_url || '(none)'}\nATS: ${co.ats || 'unknown'}\n\nEnter careers page URL (e.g., https://jobs.lever.co/spotify):`,
    co.careers_url || ''
  );
  if (newUrl !== null && newUrl.trim() !== ''){
    try {
      const result = await api(`/api/companies/${id}`, {method:'PUT', body: JSON.stringify({careers_url: newUrl.trim()})});
      // Show detected ATS
      alert(`✓ ATS detected: ${result.ats}\nAPI: ${result.api_base_url}`);
      renderCompanies();
    } catch(e) {
      alert(`⚠ Error: ${e.message}`);
    }
  }
}
async function deleteCo(id){
  const co = await api(`/api/companies/${id}`);
  if (confirm(`Remove "${co.employer}" from your companies?\n\nThis will also delete any applications from this company.`)){
    await api(`/api/companies/${id}`, {method:'DELETE'});
    renderCompanies();
  }
}

/* ---------- pipeline ---------- */
const STAGES = ['MATCHED','WAITING_RESUME_APPROVAL','WAITING_APPLY_APPROVAL'];
const BADGE = s => ({APPLIED:'b-ok',REJECTED:'b-bad',NOT_APPLYING:'b-bad',
  WAITING_RESUME_APPROVAL:'b-wait',WAITING_APPLY_APPROVAL:'b-wait'}[s] || 'b-neutral');
function rail(status){
  const finalStates = ['APPLIED','REJECTED','NOT_APPLYING'].includes(status);
  const stageIdx = STAGES.indexOf(status);
  const idx = (stageIdx >= 0) ? stageIdx : (finalStates ? STAGES.length - 1 : 0);
  return `<div class="rail">${STAGES.map((s,i)=>
    `<span class="stop ${i<idx?'done':''} ${i===idx?(finalStates?'done':'here'):''} ${finalStates&&i===STAGES.length-1?'done':''}"></span>${i<STAGES.length-1?`<span class="seg ${i<idx?'done':''}"></span>`:''}`).join('')}
  </div><div class="rail-labels"><span>Matched</span><span>Resume</span><span>Apply</span></div>`;
}
async function renderPipeline(){
  const f = window._filters || {status:'', since:'', until:''};
  const qs = new URLSearchParams(Object.entries(f).filter(([,v])=>v)).toString();
  const apps = await api('/api/applications' + (qs?'?'+qs:''));
  $('#view').innerHTML = `
  <h1>Pipeline</h1><p class="sub">Every job the service matched for you, and exactly where it stands.</p>
  <div class="filters">
    <select id="fStatus"><option value="">All statuses</option>
      ${[...STAGES,'REJECTED','NOT_APPLYING'].map(s=>`<option ${f.status===s?'selected':''}>${s}</option>`).join('')}</select>
    <input type="date" id="fSince" value="${f.since}" title="From date">
    <input type="date" id="fUntil" value="${f.until}" title="To date">
    <button class="btn primary" id="fApply">Filter</button>
  </div>
  ${apps.length ? `<div class="pipeline-feed">
  ${apps.map(a => `
  <div class="app-card">
    <div class="app-card-main">
      <p class="app-card-title" onclick='openPane(${JSON.stringify(a.id)})' style="cursor:pointer">
        ${a.job_title}
      </p>
      <p class="app-card-meta">
        <strong>${a.employer}</strong> · ${new Date(a.created_at).toLocaleDateString()}
      </p>
      <div style="margin-top:8px">
        ${rail(a.status)}
      </div>
    </div>
    <div class="app-card-actions">
      <div class="score">${a.match_score}%</div>
      <span class="badge ${BADGE(a.status)}">${a.status}</span>
      ${actionFor(a)?`<div style="margin-top:8px">${actionFor(a)}</div>`:''}
    </div>
  </div>`).join('')}
  </div>`
  : `<div class="empty"><b>Nothing in the pipeline yet</b><p>Onboard companies in the Companies tab. The system will automatically check company boards for new jobs.</p></div>`
}`;
  $('#fApply').onclick = () => { window._filters = {status:$('#fStatus').value, since:$('#fSince').value, until:$('#fUntil').value}; renderPipeline(); };
  window._apps = Object.fromEntries(apps.map(a=>[a.id,a]));
}
function actionFor(a){
  if (a.status==='WAITING_RESUME_APPROVAL') return `<button class="btn primary" onclick='openPane(${JSON.stringify(a.id)})'>Review suggestions</button>`;
  if (a.status==='WAITING_APPLY_APPROVAL') return `<button class="btn primary" onclick='openPane(${JSON.stringify(a.id)})'>Update Application Status</button>`;
  if (a.status==='PARKED') return `<button class="btn" onclick='openPane(${JSON.stringify(a.id)})'>See what's needed</button>`;
  return '';
}
async function approveApply(id){ await api(`/api/applications/${id}/approve-apply`,{method:'POST'}); renderPipeline(); }

/* ---------- job pane ---------- */
async function openPane(id){
  const a = window._apps?.[id] || await api('/api/applications/'+id);
  const job = (await api('/api/jobs?employer='+encodeURIComponent(a.employer))).find(j=>j.id===a.job_id) || {};
  $('#paneEmployer').textContent = `${a.employer} · match ${a.match_score}%`;
  $('#paneTitle').textContent = a.job_title;
  $('#paneExternal').href = a.job_url || '#';
  $('#paneRail').innerHTML = buildPhaseWorkflow(a);
  let body = '';
  const effectiveResume = a.custom_resume_path || a.resume_used_path;
  if (effectiveResume) {
    body += `<div class="card"><h3>📄 Resume for this application</h3><p class="note">${a.custom_resume_path ? '(Custom uploaded)' : '(Tailored)'}</p><div class="kv" style="word-break:break-all">${effectiveResume}</div><div class="row" style="gap:8px;margin-top:10px"><button class="btn" onclick='showResume(${JSON.stringify(id)})'>View resume</button><button class="btn" onclick='downloadResume(${JSON.stringify(id)})'>Download</button></div><label style="margin-top:12px;display:block"><button class="btn" onclick='triggerResumeUpload(${JSON.stringify(id)})'>Replace resume</button></label><input type="file" id="resumeUploadInput_${id}" style="display:none" accept=".pdf,.doc,.docx,.txt" onchange='uploadResume(${JSON.stringify(id)})'></div>`;
  } else {
    body += `<div class="card"><p>No resume attached to this application yet.</p><button class="btn primary" onclick='triggerResumeUpload(${JSON.stringify(id)})'>Upload resume</button><input type="file" id="resumeUploadInput_${id}" style="display:none" accept=".pdf,.doc,.docx,.txt" onchange='uploadResume(${JSON.stringify(id)})'></div>`;
  }
  body += `<div class="card"><label>Notes for this application</label><textarea id="appNotes_${id}" rows="3" placeholder="Add your notes here...">${a.user_notes || ''}</textarea><button class="btn" style="margin-top:8px" onclick='saveNotes(${JSON.stringify(id)})'>Save notes</button></div>`;
  if (a.status === 'WAITING_RESUME_APPROVAL') body += `<div class="card"><h2>Suggested resume changes</h2>${(a.suggestions||[]).map((s,i)=>`<label class="suggestion"><input type="checkbox" checked data-sug="${i}"><span>${s.item}<br><small>${s.rationale||''}</small></span></label>`).join('') || '<p class="note">No changes suggested.</p>'}<label>Your optional notes for the tailor agent</label><textarea id="sugNotes" rows="2" placeholder="e.g. emphasize the payments-platform project"></textarea><div class="row" style="margin-top:12px"><button class="btn primary" onclick='resumeDecision(${JSON.stringify(a.id)})'>Approve & build tailored resume</button></div></div>`;
  body += `<h2 style="margin:14px 0 6px">Job description</h2>` + ((job.description||'').replace(/<[^>]+>/g,' ').slice(0,8000) || 'Open the job in an external browser for the full posting.');
  if (a.missing_skills?.length) body += `<h2 style="margin:16px 0 6px">Skills in JD missing from resume</h2>` + a.missing_skills.map(s=>`<span class="chip">${s}</span>`).join('');
  $('#paneBody').innerHTML = body;
  $('#pane').removeAttribute('hidden');
  $('#paneScrim').removeAttribute('hidden');
}

function closePane(){ 
  $('#pane').setAttribute('hidden', ''); 
  $('#paneScrim').setAttribute('hidden', ''); 
}
async function resumeDecision(id){
  const approved = [...document.querySelectorAll('[data-sug]')].filter(c=>c.checked).map(c=>+c.dataset.sug);
  const notes = $('#sugNotes').value;
  console.log(`[resume-decision] Approving suggestions: ${JSON.stringify(approved)}, notes: ${notes}`);
  try {
    await api(`/api/applications/${id}/resume-decision`, {method:'POST',
      body: JSON.stringify({approved, notes})});
    console.log(`[resume-decision] ✅ Success, refreshing pipeline...`);
    closePane(); 
    renderPipeline();
  } catch(e) {
    console.error(`[resume-decision] ❌ Error: ${e.message}`);
    alert(`Error approving resume: ${e.message}`);
  }
}
async function resumeParked(id){ await api(`/api/applications/${id}/resume-park`,{method:'POST'}); closePane(); renderPipeline(); }

function buildPhaseWorkflow(a) {
  // Define phases and their statuses
  const phase1 = 'MATCHED';
  const phase2 = ['WAITING_RESUME_APPROVAL'];
  const phase3 = ['WAITING_APPLY_APPROVAL', 'APPLIED', 'REJECTED', 'NOT_APPLYING'];
  
  const currentPhase = a.status === phase1 ? 1 : phase2.includes(a.status) ? 2 : 3;
  
  let html = '<div style="display:flex;gap:12px;align-items:center;margin-bottom:16px;flex-wrap:wrap">';
  
  // Phase 1 - Always green (matched is minimum/default state, can't go below)
  html += `<button class="btn primary" style="min-width:100px;background-color:#10b981;color:white" onclick='switchPhase(${JSON.stringify(a.id)},1)'>① Matched</button>`;
  
  // Phase 2
  html += `<button class="btn ${currentPhase===2?'primary':'ghost'}" onclick='switchPhase(${JSON.stringify(a.id)},2)' style="min-width:150px">② Resume</button>`;
  
  // Phase 3
  html += `<button class="btn ${currentPhase===3?'primary':'ghost'}" onclick='switchPhase(${JSON.stringify(a.id)},3)' style="min-width:150px">③ Ready to Apply</button>`;
  
  html += '</div>';
  
  // Show current status dropdown
  const allStatuses = ['MATCHED', 'WAITING_RESUME_APPROVAL', 'WAITING_APPLY_APPROVAL', 'APPLIED', 'REJECTED', 'NOT_APPLYING'];
  html += `<div style="margin-bottom:12px">
    <label>Current Status</label>
    <select id="statusSelect_${a.id}" style="width:100%;padding:8px;border:1px solid var(--border-color);border-radius:4px">
      ${allStatuses.map(s => `<option value="${s}" ${a.status===s?'selected':''}>${s}</option>`).join('')}
    </select>
    <button class="btn" style="margin-top:8px;width:100%" onclick='updateStatus(${JSON.stringify(a.id)})'>Update Status</button>
  </div>`;
  
  return html;
}

async function switchPhase(id, phase) {
  const a = window._apps?.[id] || await api('/api/applications/'+id);
  const phase1Status = 'MATCHED';
  const phase2Statuses = ['WAITING_RESUME_APPROVAL'];
  const phase3Statuses = ['WAITING_APPLY_APPROVAL', 'APPLIED', 'REJECTED', 'NOT_APPLYING'];
  
  // Determine current phase
  const currentPhase = a.status === phase1Status ? 1 : phase2Statuses.includes(a.status) ? 2 : 3;
  
  // Phase 1 is minimum - can always move to it
  if (phase === 1) {
    await api(`/api/applications/${id}/update-status`, {method:'POST', body: JSON.stringify({status:'MATCHED', note:'User switched to phase 1 (Matched)'})});
  } 
  // Allow moving to phase 2 from any phase (except already in phase 2)
  else if (phase === 2 && currentPhase !== 2) {
    await api(`/api/applications/${id}/update-status`, {method:'POST', body: JSON.stringify({status:'WAITING_RESUME_APPROVAL', note:'User switched to phase 2 (Resume)'})});
  } 
  // Allow moving to phase 3 from any phase (except already in phase 3)
  else if (phase === 3 && currentPhase !== 3) {
    await api(`/api/applications/${id}/update-status`, {method:'POST', body: JSON.stringify({status:'WAITING_APPLY_APPROVAL', note:'User switched to phase 3 (Ready to Apply)'})});
  }
  openPane(id);
  renderPipeline();
}

async function updateStatus(id) {
  const newStatus = $(`#statusSelect_${id}`).value;
  await api(`/api/applications/${id}/update-status`, {method:'POST', body: JSON.stringify({status:newStatus, note:'User updated status'})});
  openPane(id);
  renderPipeline();
}

async function saveNotes(id) {
  const notes = $(`#appNotes_${id}`).value;
  await api(`/api/applications/${id}/update-notes`, {method:'POST', body: JSON.stringify({notes})});
  alert('Notes saved!');
}

function triggerResumeUpload(id) {
  $(`#resumeUploadInput_${id}`).click();
}

async function uploadResume(id) {
  const input = $(`#resumeUploadInput_${id}`);
  const file = input.files[0];
  if (!file) return;
  
  const formData = new FormData();
  formData.append('file', file);
  
  try {
    await fetch(`/api/applications/${id}/upload-resume`, {method:'POST', body:formData});
    alert('Resume uploaded successfully!');
    openPane(id);
    renderPipeline();
  } catch(e) {
    alert(`Error uploading resume: ${e.message}`);
  }
}

async function downloadResume(id) {
  const a = window._apps?.[id] || await api('/api/applications/'+id);
  const r = await api(`/api/applications/${id}/resume-download`);
  
  // Create download link
  const element = document.createElement('a');
  const file = new Blob([r.content], {type: 'text/plain'});
  element.href = URL.createObjectURL(file);
  element.download = `${r.filename}.txt`;
  document.body.appendChild(element);
  element.click();
  document.body.removeChild(element);
}

async function resumeParked(id){ await api(`/api/applications/${id}/resume-park`,{method:'POST'}); closePane(); renderPipeline(); }
async function showResume(id){
  const r = await api(`/api/applications/${id}/resume-file`);
  $('#paneEmployer').textContent = 'Resume used for this application';
  $('#paneTitle').textContent = r.path.split('/').pop();
  $('#paneRail').innerHTML = '';
  $('#paneResumeBtn').setAttribute('hidden', '');
  $('#paneBody').innerHTML = `<div class="kv">${r.path}</div><pre>${r.content.replace(/</g,'&lt;')}</pre>`;
  $('#paneExternal').href = '#';
  $('#pane').removeAttribute('hidden'); 
  $('#paneScrim').removeAttribute('hidden');
}
router();
