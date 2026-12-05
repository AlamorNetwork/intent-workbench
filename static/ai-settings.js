(() => {
  const dialog=$('ai-settings-dialog'), form=$('ai-settings-form'), base=$('ai-settings-base');
  const model=$('ai-settings-model'), key=$('ai-settings-key'), feedback=$('ai-settings-feedback');
  const current=$('ai-settings-current'), test=$('ai-settings-test'), reset=$('ai-settings-reset');
  let connected=false, temporary=false, working=false, changed=false;

  function setWorking(value){
    working=value;
    form.querySelector('button[type="submit"]').disabled=value;
    test.disabled=value || !connected;
    reset.disabled=value || !temporary;
  }

  function show(settings){
    connected=settings.enabled;
    temporary=settings.source==='session';
    base.value=settings.base_url;
    model.value=settings.model;
    const source=temporary?'اتصال موقت': 'تنظیمات محیط سرور';
    current.textContent=connected?`${source} · ${settings.model} · ${settings.endpoint}`
      :settings.configuration_error?'تنظیمات محیط سرور معتبر نیست.':'اتصالی تنظیم نشده است.';
    setWorking(working);
  }

  async function open(){
    if(dialog.open) return;
    key.value='';
    feedback.textContent='';
    current.textContent='در حال خواندن وضعیت اتصال…';
    setWorking(true);
    dialog.showModal();
    try { show(await api('/api/ai-settings')); }
    catch(e){ current.textContent=e.message; }
    finally { setWorking(false); }
  }

  dialog.addEventListener('close',()=>{
    key.value='';
    if(changed && active && currentTab==='ai-review'){
      void loadContractTool('ai-review');
    }
    changed=false;
  });
  document.querySelectorAll('[data-ai-settings]').forEach(button=>{
    button.onclick=()=>open();
  });

  async function run(action){
    if(working) return;
    setWorking(true);
    feedback.textContent='در حال پردازش…';
    try { feedback.textContent=await action(); }
    catch(e){ feedback.textContent=e.message; }
    finally { setWorking(false); }
  }

  function providerChanged(settings){
    changed=true;
    clearAiPreview();
    show(settings);
  }

  form.onsubmit=event=>{
    event.preventDefault();
    void run(async()=>{
      const options={base_url:base.value,model:model.value,api_key:key.value};
      key.value='';
      providerChanged(await api('/api/ai-settings',json('POST',options)));
      return 'اتصال در حافظهٔ سرور ذخیره شد.';
    });
  };
  test.onclick=()=>{
    if(!confirm('یک پیام نمونه برای ارائه‌دهندهٔ ذخیره‌شده ارسال شود؟ داده‌ای از پروژه همراه آن نیست.')) return;
    void run(async()=>{
      await api('/api/ai-settings/test',json('POST',{confirm:true}));
      return 'ارائه‌دهنده به پیام آزمایشی پاسخ معتبر داد.';
    });
  };
  reset.onclick=()=>{
    if(!confirm('اتصال موقت پاک شود و تنظیمات محیط سرور دوباره اعمال شود؟')) return;
    void run(async()=>{
      providerChanged(await api('/api/ai-settings/reset',json('POST',{confirm:true})));
      return 'اتصال موقت پاک شد.';
    });
  };
})();
