(() => {
  const docs=[
    'PROJECT_INTENT.md','README.md','README.fa.md','REQUIREMENTS.md','AGENTS.md',
    'ARCHITECTURE.md','DESIGN.md','CONTRIBUTING.md','docs/ARCHITECTURE.md','docs/DESIGN.md'
  ];
  const manifests=['package.json','pyproject.toml','requirements.txt','Cargo.toml',
    'go.mod','pom.xml','composer.json','Gemfile','Dockerfile'];
  const knownDirectories=['src','app','lib','tests','test','docs','static','public'];
  const imageTypes={png:'image/png',jpg:'image/jpeg',gif:'image/gif',webp:'image/webp'};
  const contractBytes=10_000_000;
  const attachmentBudget=6*1024*1024;
  const dialog=$('folder-import-dialog'), input=$('folder-import-files');
  const apply=$('folder-import-apply'), status=$('folder-import-status'), preview=$('folder-import-preview');
  let selection=0, pending=null;

  function indexFolder(files){
    const index=new Map();
    const directories=new Set();
    let root;
    for(const file of files){
      const parts=file.webkitRelativePath.split('/');
      if(parts.length<2 || parts.some(part=>!part || part==='.' || part==='..')) continue;
      root ??= parts[0];
      if(parts[0]!==root) throw Error('در هر بار فقط یک پوشه انتخاب کنید.');
      if(parts.length>2 && knownDirectories.includes(parts[1])) directories.add(parts[1]);
      const name=parts.slice(1).join('/');
      if(docs.includes(name) || manifests.includes(name) || name==='PROJECT_CONTEXT.json' ||
         name==='references/REFERENCE_MAP.md' || /^references\/images\/[a-f0-9]{32}\.(png|jpg|gif|webp)$/.test(name)){
        index.set(name,file);
      }
    }
    if(!root) throw Error('پوشه خالی است یا مرورگر نتوانست آن را بخواند.');
    return {root,index,directories};
  }

  function embeddedImage(file,mime){
    return new Promise((resolve,reject)=>{
      const reader=new FileReader();
      reader.onerror=()=>reject(Error('خواندن فایل تصویر ممکن نبود.'));
      reader.onload=()=>resolve(`data:${mime};base64,${String(reader.result).split(',')[1]}`);
      reader.readAsDataURL(file);
    });
  }

  async function restorePackagedImages(contract,index,read,warnings){
    const registry='references/REFERENCE_MAP.md', file=index.get(registry);
    if(!file || !Array.isArray(contract?.references)) return;
    const map=new Map();
    let refId;
    for(const line of (await file.slice(0,100_000).text()).split('\n')){
      if(line.startsWith('## ')) refId=line.slice(3).split(':',1)[0];
      const asset=/^- Image file: `(references\/images\/[a-f0-9]{32}\.(png|jpg|gif|webp))`/.exec(line);
      if(refId && asset) map.set(refId,asset.slice(1));
    }
    read.push(registry);
    let remaining=attachmentBudget;
    for(const ref of contract.references){
      if(!ref || ref.image_data || !map.has(ref.id)) continue;
      const [path,extension]=map.get(ref.id);
      const image=index.get(path);
      if(!image || !image.size || image.size>remaining){
        warnings.push(`تصویر ${ref.id} در دسترس نیست یا از حد مجاز ورود بزرگ‌تر است.`);
        continue;
      }
      remaining-=image.size;
      ref.image_data=await embeddedImage(image,imageTypes[extension]);
      read.push(path);
    }
  }

  async function extractFolder(files){
    const {root,index,directories}=indexFolder(files);
    const read=[], warnings=[];
    const portable=index.get('PROJECT_CONTEXT.json');
    if(portable){
      if(portable.size>contractBytes) throw Error('فایل PROJECT_CONTEXT.json از ۱۰ مگابایت بزرگ‌تر است.');
      let contract;
      try { contract=JSON.parse(await portable.text()); }
      catch { throw Error('فایل PROJECT_CONTEXT.json معتبر نیست. JSON آن را اصلاح کنید.'); }
      read.push(portable.name);
      await restorePackagedImages(contract,index,read,warnings);
      return {root,contract,read,warnings};
    }
    const excerpts=[];
    for(const path of docs){
      const file=index.get(path);
      if(!file) continue;
      const excerpt=(await file.slice(0,6000).text()).trim();
      read.push(path);
      if(file.size>6000) warnings.push(`فقط ابتدای ${path} خوانده شد.`);
      if(excerpt) excerpts.push([path,excerpt]);
    }
    const introduced=excerpts[0]?.[1].split('\n').find(line=>line.startsWith('# '))?.slice(2).trim();
    const detected=manifests.filter(name=>index.has(name));
    const sourceDirs=[...directories].sort((a,b)=>a===b ? 0 : a<b ? -1 : 1);
    const technical=[
      detected.length && `فایل‌های پیکربندی موجود: ${detected.join(', ')}`,
      sourceDirs.length && `پوشه‌های دیده‌شده: ${sourceDirs.join(', ')}`
    ].filter(Boolean).join('\n');
    const notes=[
      'منبع: پوشهٔ پروژهٔ موجود '+root,
      ...excerpts.map(([name,body])=>`## ${name}\n\n${body}`)
    ].join('\n\n');
    if(!excerpts.length) warnings.push('مستند شناخته‌شده‌ای پیدا نشد. پیش‌نویس از نام و ساختار پوشه ساخته می‌شود.');
    const contract={
      schema_version:'1.6',
      project:{title:(introduced || root).slice(0,150),technical},
      requirements:[],references:[],screens:[],journeys:[],tasks:[],
      notes,bank:{skills:[],roles:[],documents:{}}
    };
    return {root,contract,read,warnings};
  }

  function resetSelection(){
    selection++;
    pending=null;
    status.textContent='';
    preview.textContent='';
    apply.disabled=true;
  }

  $('import-folder').onclick=()=>{
    resetSelection();
    input.value='';
    dialog.showModal();
  };
  dialog.addEventListener('close',resetSelection);

  input.onchange=async()=>{
    resetSelection();
    const generation=selection;
    status.textContent='در حال آماده‌سازی پیش‌نمایش…';
    try {
      const result=await extractFolder(input.files);
      if(generation!==selection || !dialog.open) return;
      const response=await api('/api/import/preview',json('POST',result.contract));
      if(generation!==selection || !dialog.open) return;
      if(response.errors.length) throw Error(response.errors.join('\n'));
      pending=result.contract;
      const listed=result.read.length?result.read.join('\n'):'—';
      preview.textContent=[
        `پوشه: ${result.root}`,`پیش‌نویس: ${response.title}`,
        `نیازمندی: ${response.counts.requirements} · مرجع: ${response.counts.references}`,
        'فایل‌های خوانده‌شده:',listed,...result.warnings
      ].join('\n');
      status.textContent='پیش‌نمایش آماده است.';
      apply.disabled=false;
    } catch(e) {
      if(generation===selection && dialog.open) status.textContent=e.message;
    }
  };

  apply.onclick=async()=>{
    if(!pending) return;
    if(dirty){
      status.textContent='پیش از ساخت پروژه، تغییرات پروژهٔ باز را ذخیره کنید.';
      return;
    }
    const generation=selection;
    apply.disabled=true;
    input.disabled=true;
    try {
      const project=await api('/api/import',json('POST',pending));
      if(generation===selection && dialog.open){
        dialog.close();
        await openProject(project.id);
        toast('پوشه به‌صورت پیش‌نویس وارد شد.');
      } else {
        await loadProjects();
      }
    } catch(e) {
      if(generation===selection && dialog.open){
        status.textContent=e.message;
        apply.disabled=false;
      }
    } finally { input.disabled=false; }
  };
})();
