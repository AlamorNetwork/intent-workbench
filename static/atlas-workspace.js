(() => {
  const panel=$('engineering'), status=panel.querySelector('[data-tool-status]');
  const profile=$('atlas-profile'), result=$('atlas-report'), catalogResult=$('atlas-catalog-result');
  const previewButton=$('atlas-preview'), saveButton=$('atlas-save'), download=$('atlas-download');
  const initialProfile={classes:[],facts:{}};
  let visibleReport=null, pending=null, generation=0;
  const coveragePanel=$('atlas-coverage'), coverageFilter=$('atlas-coverage-filter'), coverageResult=$('atlas-coverage-result');
  let coverageRows=[];
  function drawCoverage(){
    const filter=coverageFilter.value.trim().toLowerCase();
    const list=document.createElement('ul');
    for(const row of coverageRows.filter(row=>`${row.id} ${row.name}`.toLowerCase().includes(filter))){
      const item=document.createElement('li');
      const local=row.local_sources.map(source=>`${source.id} · ${source.license} · ${source.sections} بخش · ${source.bytes} B · ${source.snapshot.slice(0,12)}`);
      item.dir='auto';
      item.textContent=`${row.name} · ${local.join(' / ') || 'مستند محلی در دسترس نیست'}`;
      list.append(item);
    }
    coverageResult.replaceChildren(list);
  }
  coverageFilter.oninput=drawCoverage;
  coveragePanel.ontoggle=async()=>{
    if(!coveragePanel.open) return;
    coverageResult.textContent='در حال بررسی منابع محلی…';
    try { coverageRows=(await api('/api/atlas/v1/coverage')).rows; drawCoverage(); }
    catch(error) { coverageResult.textContent=error.message; }
  };

  function draw(report, label){
    visibleReport=report;
    download.disabled=!report;
    result.replaceChildren();
    if(!report) return;
    const heading=document.createElement('p');
    heading.textContent=`${label} · کاتالوگ ${report.knowledge.version}`;
    const list=document.createElement('ul');
    for(const decision of report.decisions){
      const row=document.createElement('li');
      const selected=decision.alternatives.find(option=>option.id===decision.selected);
      row.textContent=`${decision.layer} · ${selected?.title || 'نیازمند بررسی'} · ${decision.status}`;
      list.append(row);
    }
    result.append(heading,list);
    if(report.questions.length || report.conflicts.length){
      const title=document.createElement('h3'), questions=document.createElement('ul');
      title.textContent='پرسش‌ها و تعارض‌ها';
      for(const question of [...report.questions,...report.conflicts.map(conflict=>conflict.detail)]){
        const row=document.createElement('li');
        row.textContent=question;
        questions.append(row);
      }
      result.append(title,questions);
    }
  }

  toolRenderers.engineering=async id=>{
    generation++;
    const request=generation;
    pending=null;
    saveButton.disabled=true;
    previewButton.disabled=true;
    catalogResult.replaceChildren();
    draw(null);
    profile.value=JSON.stringify(initialProfile,null,2);
    const response=await api(projectPath('engineering',id));
    if(active?.id!==id || currentTab!=='engineering' || request!==generation) return;
    if(response.current){
      profile.value=JSON.stringify(response.current.contract.profile,null,2);
      draw(response.current.contract,response.current.stale?'قرارداد تغییر کرده است؛ بازبینی لازم است':'گزارش ذخیره‌شده');
    }
    previewButton.disabled=false;
  };

  $('atlas-catalog-form').addEventListener('submit',async event=>{
    event.preventDefault();
    const button=event.currentTarget.querySelector('button'), query=$('atlas-query').value.trim();
    button.disabled=true;
    catalogResult.textContent='در حال جست‌وجو…';
    try {
      const response=await api('/api/atlas/v1/catalog?'+new URLSearchParams({q:query}));
      const list=document.createElement('ul');
      for(const entry of response.records){
        const row=document.createElement('li');
        row.textContent=`${entry.title} · ${entry.kind} · ${entry.id}`;
        list.append(row);
      }
      catalogResult.replaceChildren(response.records.length?list:document.createTextNode('نتیجه‌ای پیدا نشد.'));
    } catch(e) { catalogResult.textContent=e.message; }
    finally { button.disabled=false; }
  });

  profile.addEventListener('input',()=>{
    generation++;
    pending=null;
    saveButton.disabled=true;
  });

  previewButton.onclick=async()=>{
    if(dirty){ status.textContent='ابتدا تغییرات قرارداد را ذخیره کنید.'; return; }
    const id=active.id, request=++generation;
    pending=null;
    saveButton.disabled=true;
    previewButton.disabled=true;
    status.textContent='در حال تحلیل آفلاین…';
    try {
      const input=JSON.parse(profile.value);
      const data=await api(projectPath('engineering/preview',id),json('POST',{profile:input}));
      if(active?.id!==id || currentTab!=='engineering' || request!==generation) return;
      pending={id,profile:input,digest:data.digest};
      draw(data.contract,'پیش‌نمایش پیشنهادی');
      status.textContent='گزارش آماده است.';
      saveButton.disabled=false;
    } catch(e) {
      if(active?.id===id && currentTab==='engineering') status.textContent=e.message;
    } finally {
      if(active?.id===id && currentTab==='engineering') previewButton.disabled=false;
    }
  };

  saveButton.onclick=async()=>{
    if(!pending || pending.id!==active?.id || dirty) return;
    if(!confirm('گزارش پیشنهادی در همین پروژه ذخیره شود؟')) return;
    const candidate=pending;
    saveButton.disabled=true;
    try {
      const data=await api(projectPath('engineering/save',candidate.id),json('POST',{
        profile:candidate.profile,digest:candidate.digest,confirm:true
      }));
      if(active?.id!==candidate.id || currentTab!=='engineering' || pending!==candidate) return;
      pending=null;
      draw(data.contract,'گزارش ذخیره‌شده');
      status.textContent='گزارش ذخیره شد.';
    } catch(e) {
      if(pending===candidate){
        status.textContent=e.message;
        saveButton.disabled=false;
      }
    }
  };

  download.onclick=()=>{
    if(visibleReport) downloadBlob(visibleReport,'engineering-contract.json');
  };
})();
