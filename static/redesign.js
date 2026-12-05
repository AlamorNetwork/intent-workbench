(() => {
  const home=$('home-dashboard'), editor=$('editor'), header=document.querySelector('.header');
  const empty=$('empty'), nav=[...document.querySelectorAll('.side-item')];
  const picker=$('project-picker'), pickerSearch=$('project-picker-search');
  const pickerList=$('project-picker-list'), pickerStatus=$('project-picker-status');
  const sidebar=$('workspace-sidebar'), main=document.querySelector('.main');
  const menu=$('mobile-menu'), dismiss=$('drawer-dismiss'), backdrop=$('drawer-backdrop');
  const mobile=matchMedia('(max-width: 700px)');
  const number=new Intl.NumberFormat('fa-IR');
  const date=new Intl.DateTimeFormat('fa-IR', {dateStyle:'medium',timeStyle:'short'});
  let requestedTool='intent', opening=false;
  const pageNames={evidence:'شواهد پذیرش','ai-review':'ارزیابی هوش مصنوعی',handoff:'پروفایل‌های تحویل',
    history:'تاریخچه قرارداد',trace:'ردیابی نیازمندی‌ها',home:'خانه',projects:'پروژه‌ها',
    intent:'شناسنامه',requirements:'نیازمندی‌ها',tasks:'برنامه و وظایف',references:'مراجع تصویری',
    visual:'طراحی صفحات',journeys:'مسیرهای تست',bank:'مهارت‌ها و نقش‌ها',
    context:'اسناد پروژه',review:'بازبینی و خروجی',engineering:'ابزارهای مهندسی Atlas'};

  function setDrawer(open, restoreFocus=false){
    const expanded=mobile.matches && open;
    document.body.classList.toggle('sidebar-open',expanded);
    sidebar.inert=mobile.matches && !expanded;
    main.inert=expanded;
    backdrop.hidden=!expanded;
    menu.setAttribute('aria-expanded',String(expanded));
    if(expanded){
      sidebar.scrollTop=0;
      dismiss.focus({preventScroll:true});
    }
    else if(restoreFocus && mobile.matches) menu.focus({preventScroll:true});
  }

  function closeDrawer(){
    if(!backdrop.hidden) setDrawer(false,true);
  }

  function selectNav(page){
    const changed=$('topbar-page').textContent!==(pageNames[page] || page);
    nav.forEach(button=>{
      const selected=button.dataset.nav===page;
      button.classList.toggle('active',selected);
      if(selected) button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    });
    document.querySelectorAll('.tab').forEach(button=>{
      if(button.dataset.tab===page) button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    });
    $('topbar-page').textContent=pageNames[page] || page;
    closeDrawer();
    if(changed) window.scrollTo(0,0);
  }

  function showHome(){
    if(dirty && !confirm('تغییرات ذخیره‌نشده داری. به داشبورد برگردی؟')) return;
    home.hidden=false; editor.hidden=true; empty.hidden=true; header.hidden=true;
    selectNav('home');
    refreshDashboard();
  }

  function showEditorTab(page){
    if(!active){ showProjectPicker(page); return; }
    home.hidden=true; header.hidden=false; editor.hidden=false; empty.hidden=true;
    gather();
    switchTab(page);
  }

  async function selectProject(id){
    if(opening) return;
    try {
      opening=true;
      if(!await openProject(id)) return;
      if(picker.open){
        picker.close();
        showEditorTab(requestedTool);
      }
    } catch(e){
      if(picker.open) pickerStatus.textContent=e.message;
      else toast(e.message);
    } finally { opening=false; }
  }

  function projectButton(project,recent=false){
    const button=document.createElement('button');
    button.type='button';
    button.className='recent-entry';
    if(recent) button.dataset.homeProject=project.id;
    else button.dataset.pickerProject=project.id;
    const text=document.createElement('span'), name=document.createElement('strong');
    const title=document.createElement('bdi'), detail=document.createElement('small');
    const version=document.createElement('bdi');
    const status=document.createElement('span');
    text.className='recent-text';
    title.textContent=project.title;
    name.append(title);
    detail.className='contract-stamp';
    version.dir='ltr';
    version.textContent='v'+(project.version || 1);
    status.dataset.status=project.status;
    status.textContent=project.status==='approved'?'تأییدشده':'پیش‌نویس';
    detail.append(version,status);
    text.append(name,detail);
    button.append(text);
    const updated=new Date(project.updated_at || '');
    if(recent && !Number.isNaN(updated.getTime())){
      const time=document.createElement('time');
      time.dateTime=updated.toISOString();
      time.textContent=date.format(updated);
      button.append(time);
    }
    button.onclick=()=>selectProject(project.id);
    return button;
  }

  function renderPicker(){
    const query=pickerSearch.value.trim().toLowerCase();
    const matches=projects.filter(project=>project.title.toLowerCase().includes(query));
    pickerStatus.textContent=matches.length?'':projects.length?'پروژه‌ای مطابق جست‌وجو پیدا نشد.':'هنوز پروژه‌ای ذخیره نشده است.';
    pickerList.replaceChildren(...matches.map(project=>projectButton(project)));
  }

  function showProjectPicker(tool='intent',query=''){
    requestedTool=tool;
    pickerSearch.value=query;
    $('project-picker-title').textContent=tool==='intent'?'انتخاب پروژه':`انتخاب پروژه برای ${pageNames[tool] || tool}`;
    renderPicker();
    if(!picker.open) picker.showModal();
    pickerSearch.focus();
  }

  function refreshDashboard(){
    $('home-project-count').textContent=number.format(projects.length);
    $('home-active').textContent=active?.title || '—';
    $('home-req-count').textContent=number.format(active?.requirements.length || 0);
    $('home-review-count').textContent=number.format(projects.filter(project=>project.status==='approved').length);
    const list=$('home-recent');
    list.replaceChildren(...projects.slice(0,5).map(project=>projectButton(project,true)));
    if(!projects.length) list.textContent='هنوز پروژه‌ای نداری. از «پروژه جدید» شروع کن.';
    if(picker.open) renderPicker();
  }

  pickerSearch.addEventListener('input',renderPicker);
  const actions={new:()=> $('new').click(),import:()=> $('import-launch').click(),
    templates:()=> $('template').click(),projects:()=>showProjectPicker()};
  document.querySelectorAll('[data-home-action]').forEach(button=>{
    button.onclick=()=>actions[button.dataset.homeAction]?.();
  });
  document.querySelectorAll('[data-quick]').forEach(button=>{
    button.onclick=()=>showEditorTab(button.dataset.quick);
  });
  nav.forEach(button=>{
    button.onclick=()=>{
      const page=button.dataset.nav;
      if(page==='home') showHome();
      else if(page==='projects') showProjectPicker();
      else showEditorTab(page);
    };
  });

  window.iwbOnProjectTrash=showHome;
  window.iwbOnProjectOpen=()=>{
    home.hidden=true; header.hidden=false; editor.hidden=false;
    selectNav(currentTab);
    refreshDashboard();
  };
  const switchProjectTab=window.switchTab;
  window.switchTab=tab=>{switchProjectTab(tab); selectNav(tab);};
  new MutationObserver(refreshDashboard).observe($('project-list'),{childList:true});

  $('global-search').addEventListener('keydown',event=>{
    if(event.key!=='Enter') return;
    const query=event.currentTarget.value.trim();
    if(!query) return;
    if(projects.some(project=>project.title.toLowerCase().includes(query.toLowerCase())) || !active){
      showProjectPicker('intent',query);
    } else {
      showEditorTab('requirements');
      $('req-search').value=query;
      renderReqs();
    }
  });
  menu.addEventListener('click',()=>setDrawer(true));
  dismiss.addEventListener('click',closeDrawer);
  backdrop.addEventListener('click',closeDrawer);
  sidebar.addEventListener('click',event=>{
    if(event.target.closest('button:not(#drawer-dismiss)')) closeDrawer();
  },true);
  document.addEventListener('keydown',event=>{
    if(event.key!=='Escape' || backdrop.hidden || document.querySelector('dialog[open]')) return;
    event.preventDefault();
    closeDrawer();
  });
  mobile.addEventListener('change',()=>{
    const hadSidebarFocus=sidebar.contains(document.activeElement);
    setDrawer(false,hadSidebarFocus);
    if(!mobile.matches && hadSidebarFocus && document.activeElement===dismiss){
      sidebar.querySelector('[aria-current="page"]')?.focus({preventScroll:true});
    }
  });
  setDrawer(false);

  home.hidden=false; header.hidden=true; empty.hidden=true; editor.hidden=true;
  selectNav('home');
  refreshDashboard();
})();
