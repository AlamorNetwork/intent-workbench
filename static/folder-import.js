(() => {
  const docs=[
    'PROJECT_INTENT.md','PROJECT.md','docs/PROJECT.md','README.md','README.fa.md',
    'REQUIREMENTS.md','docs/REQUIREMENTS.md','ACCEPTANCE_TESTS.md','docs/ACCEPTANCE_TESTS.md','AGENTS.md',
    'ARCHITECTURE.md','DESIGN.md','CONTRIBUTING.md','docs/ARCHITECTURE.md','docs/DESIGN.md'
  ];
  const projectDocs=['PROJECT_INTENT.md','README.md','README.fa.md','PROJECT.md','docs/PROJECT.md'];
  const manifests=['package.json','pyproject.toml','requirements.txt','Cargo.toml',
    'go.mod','pom.xml','composer.json','Gemfile','Dockerfile'];
  const knownDirectories=['src','app','lib','tests','test','docs','static','public'];
  const imageTypes={png:'image/png',jpg:'image/jpeg',gif:'image/gif',webp:'image/webp'};
  const contractBytes=10_000_000;
  const structuredDocBytes=256_000;
  const attachmentBudget=6*1024*1024;
  const dialog=$('folder-import-dialog'), input=$('folder-import-files');
  const apply=$('folder-import-apply'), status=$('folder-import-status'), preview=$('folder-import-preview');
  const choice=$('folder-import-contract-choice'), contractSelect=$('folder-import-contract');
  let selection=0, pending=null;
  const portableName=name=>/^PROJECT_CONTEXT(?:\.1\.7)?\.json$/i.test(name) ||
    /^[^/]+_Intent(?:_1\.7)?\.json$/i.test(name);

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
      if(docs.includes(name) || manifests.includes(name) || portableName(name) ||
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

  function markdownLines(text){
    let fence='';
    return text.split(/\r?\n/).map(line=>{
      const marker=/^\s*(`{3,}|~{3,})/.exec(line);
      if(marker){
        if(!fence) fence=marker[1];
        else if(marker[1][0]===fence[0] && marker[1].length>=fence.length &&
                !line.trim().slice(marker[1].length).trim()) fence='';
        return '';
      }
      return fence?'':line.trim();
    });
  }

  function productSummary(excerpts){
    const sources=['PROJECT_INTENT.md','PROJECT.md','docs/PROJECT.md','README.md','README.fa.md'];
    const summaryHeading=/^#{2,6}\s+(?:\d+[.)]\s*)?(?:product summary|project summary|what it does|overview|شرح (?:محصول|پروژه)|معرفی(?: پروژه| محصول)?)\s*$/i;
    for(const name of sources){
      const body=excerpts.get(name);
      if(!body) continue;
      const lines=markdownLines(body);
      const heading=lines.findIndex(line=>summaryHeading.test(line));
      const start=heading>=0?heading+1:lines.findIndex(line=>/^#\s/.test(line))+1;
      if(start===0) continue;
      const section=[];
      for(const line of lines.slice(start)){
        if(/^#/.test(line)) break;
        if(!line){if(section.length) break;continue;}
        if(/^(?:[>|<]|[-*+]\s|!\[|\[\!\[|\*\*[^*]+:\*\*)/.test(line)){
          if(section.length) break;
          continue;
        }
        section.push(line);
      }
      if(section.length) return section.join(' ').slice(0,2000);
    }
    return '';
  }

  function tableCells(line){
    return line.slice(1).replace(/(?<!\\)\|$/,'').split(/(?<!\\)\|/)
      .map(cell=>cell.replace(/\\\|/g,'|').trim());
  }

  function documentedRequirements(text,path,warnings){
    const lines=markdownLines(text);
    const records=new Map();
    for(let i=0,columns=null;i<lines.length;i++){
      if(!lines[i].startsWith('|')){columns=null;continue;}
      const cells=tableCells(lines[i]);
      if(lines[i+1]?.startsWith('|') && tableCells(lines[i+1]).every(cell=>/^:?-{2,}:?$/.test(cell))){
        const headers=cells.map(cell=>cell.replace(/[*_`]/g,'').trim().toLowerCase());
        const id=headers.findIndex(x=>['id','requirement id','شناسه'].includes(x));
        const title=headers.findIndex(x=>['requirement','title','requirement title','نیازمندی','عنوان'].includes(x));
        const acceptance=headers.findIndex(x=>['acceptance','acceptance criterion','acceptance criteria','معیار پذیرش'].includes(x));
        columns=id>=0 && title>=0?{id,title,acceptance}:null;
        i++;
        continue;
      }
      if(!columns) continue;
      const id=(cells[columns.id]||'').replace(/^[*`]+|[*`]+$/g,'').trim();
      const text=cells[columns.title]||'';
      if(!/^(?:[A-Z0-9]+-)?(?:REQ|FR|NFR)-\d+[a-z]?$/i.test(id) || id.length>30 || !text) continue;
      const key=id.toUpperCase();
      if(records.has(key)){warnings.push(`${path}:${i+1} · شناسهٔ تکراری ${id} وارد نشد.`);continue;}
      if(records.size===500){warnings.push('فقط ۵۰۰ نیازمندی اول وارد می‌شوند.');break;}
      const acceptance=cells[columns.acceptance]||'';
      if(text.length>5000 || acceptance.length>5000) warnings.push(`${path}:${i+1} · متن ${id} از حد مجاز کوتاه شد.`);
      records.set(key,{id,title:text.slice(0,300),text:text.slice(0,5000),
        acceptance:acceptance.slice(0,5000),policy:'approval',source:'document',
        source_note:`${path}:${i+1}`});
    }
    return [...records.values()];
  }

  function addDocumentedAcceptance(requirements,text,path,warnings){
    const records=new Map(requirements.map(row=>[row.id.toUpperCase(),row]));
    let requirement;
    for(const [i,line] of markdownLines(text).entries()){
      if(/^#/.test(line)){
        const heading=/^#{2,6}\s+([A-Z0-9-]+)\s*(?:[—–:]|\s-\s|$)/i.exec(line);
        requirement=heading?records.get(heading[1].toUpperCase()):null;
      }
      if(!requirement) continue;
      const criterion=/^(?:-\s*)?(?:\*\*)?(?:acceptance(?: criteria| criterion)?|معیار پذیرش):(?:\*\*)?\s*(.+)$/i.exec(line)?.[1]?.trim();
      if(!criterion || /^NOT_SPECIFIED$/i.test(criterion)) continue;
      if(requirement.acceptance){
        if(requirement.acceptance!==criterion)
          warnings.push(`${path}:${i+1} · معیار پذیرش ${requirement.id} با جدول نیازمندی‌ها متفاوت است.`);
      }else{
        if(criterion.length>5000) warnings.push(`${path}:${i+1} · معیار پذیرش ${requirement.id} کوتاه شد.`);
        requirement.acceptance=criterion.slice(0,5000);
        requirement.source_note+=`; ${path}:${i+1}`;
      }
      requirement=null;
    }
  }

  async function structuredDocument(index,path,warnings){
    const file=index.get(path);
    if(file.size>structuredDocBytes) warnings.push(`${path} فقط تا ${structuredDocBytes} بایت بررسی شد.`);
    return file.slice(0,structuredDocBytes).text();
  }

  async function extractFolder({root,index,directories}, portable){
    const read=[], warnings=[];
    if(portable){
      if(portable.size>contractBytes) throw Error(`فایل ${portable.name} از ۱۰ مگابایت بزرگ‌تر است.`);
      let contract;
      try { contract=JSON.parse(await portable.text()); }
      catch { throw Error(`فایل ${portable.name} JSON معتبر ندارد.`); }
      read.push(portable.name);
      await restorePackagedImages(contract,index,read,warnings);
      return {root,contract,read,warnings};
    }
    warnings.push('فایل قرارداد قابل‌حمل پیدا نشد. این پیش‌نویس از مستندات پوشه ساخته می‌شود.');
    const excerpts=new Map();
    for(const path of docs){
      const file=index.get(path);
      if(!file) continue;
      const excerpt=(await file.slice(0,6000).text()).trim();
      read.push(path);
      if(file.size>6000) warnings.push(`فقط ابتدای ${path} در یادداشت‌ها آمده است.`);
      if(excerpt) excerpts.set(path,excerpt);
    }
    const introduced=projectDocs.map(path=>excerpts.get(path)?.split('\n')
      .find(line=>line.startsWith('# '))?.slice(2).trim()).find(Boolean);
    const detected=manifests.filter(name=>index.has(name));
    const sourceDirs=[...directories].sort((a,b)=>a===b ? 0 : a<b ? -1 : 1);
    const technical=[
      detected.length && `فایل‌های پیکربندی موجود: ${detected.join(', ')}`,
      sourceDirs.length && `پوشه‌های دیده‌شده: ${sourceDirs.join(', ')}`
    ].filter(Boolean).join('\n');
    const notes=[
      'منبع: پوشهٔ پروژهٔ موجود '+root,
      ...[...excerpts].map(([name,body])=>`## ${name}\n\n${body}`)
    ].join('\n\n');
    if(notes.length>80000) warnings.push('بخشی از یادداشت‌های گردآوری‌شده از حد مجاز طولانی‌تر بود.');
    if(!excerpts.size) warnings.push('مستند شناخته‌شده‌ای پیدا نشد. پیش‌نویس از نام و ساختار پوشه ساخته می‌شود.');
    const requirementPath=['REQUIREMENTS.md','docs/REQUIREMENTS.md'].find(path=>index.has(path));
    const requirements=requirementPath?
      documentedRequirements(await structuredDocument(index,requirementPath,warnings),requirementPath,warnings):[];
    const acceptancePath=['ACCEPTANCE_TESTS.md','docs/ACCEPTANCE_TESTS.md'].find(path=>index.has(path));
    if(acceptancePath && requirements.length){
      addDocumentedAcceptance(requirements,await structuredDocument(index,acceptancePath,warnings),acceptancePath,warnings);
    }
    const contract={
      schema_version:'1.7',
      project:{title:(introduced || root).slice(0,150),summary:productSummary(excerpts),technical},
      requirements,notes:notes.slice(0,80000)
    };
    return {root,contract,read,warnings};
  }

  function resetPreview(){
    selection++;
    pending=null;
    status.textContent='';
    preview.textContent='';
    apply.disabled=true;
  }

  function resetSelection(){
    resetPreview();
    choice.hidden=true;
    contractSelect.replaceChildren();
    contractSelect.onchange=null;
  }

  $('import-folder').onclick=()=>{
    resetSelection();
    input.value='';
    dialog.showModal();
  };
  dialog.addEventListener('close',resetSelection);

  async function previewFolder(folder,portable){
    resetPreview();
    const generation=selection;
    status.textContent='در حال آماده‌سازی پیش‌نمایش…';
    try {
      const result=await extractFolder(folder,portable);
      if(generation!==selection || !dialog.open) return;
      const response=await api('/api/import/preview',json('POST',result.contract));
      if(generation!==selection || !dialog.open) return;
      if(response.errors.length){
        preview.textContent=formatImportPreview(response);
        throw Error(response.errors.join('\n'));
      }
      pending=response.schema_version==='1.7'
        ?{contract:result.contract,digest:response.digest,confirm:true}:result.contract;
      const listed=result.read.length?result.read.join('\n'):'—';
      const summary=String(result.contract.project?.summary||'').trim();
      const missingAcceptance=(result.contract.requirements||[]).filter(row=>!row.acceptance?.trim()).length;
      preview.textContent=[
        `پوشه: ${result.root}`,
        formatImportPreview(response),
        summary?`شرح محصول: ${summary}`:'شرح محصول پیدا نشد و پیش از تأیید باید تکمیل شود.',
        !response.counts.requirements?'نیازمندی مستند پیدا نشد و پیش از تأیید باید اضافه شود.':'',
        missingAcceptance?`معیار پذیرش ${missingAcceptance} نیازمندی باید تکمیل شود.`:'',
        'فایل‌های خوانده‌شده:',listed,...result.warnings
      ].filter(Boolean).join('\n');
      status.textContent='پیش‌نمایش آماده است.';
      apply.disabled=false;
    } catch(e) {
      if(generation===selection && dialog.open) status.textContent=e.message;
    }
  }

  input.onchange=()=>{
    resetSelection();
    if(!input.files.length) return;
    try {
      const folder=indexFolder(input.files);
      const candidates=[...folder.index.entries()].filter(([name])=>portableName(name));
      const canonical=candidates.filter(([name])=>name.toLowerCase()==='project_context.json');
      if(canonical.length===1 || candidates.length<=1){
        void previewFolder(folder,(canonical[0] || candidates[0])?.[1]);
        return;
      }
      choice.hidden=false;
      contractSelect.add(new Option('یک فایل را انتخاب کنید',''));
      for(const [name] of candidates.sort(([a],[b])=>a.localeCompare(b))) {
        contractSelect.add(new Option(name,name));
      }
      status.textContent='چند قرارداد در پوشه پیدا شد. فایل موردنظر را انتخاب کنید.';
      contractSelect.onchange=()=>{
        if(contractSelect.value) void previewFolder(folder,folder.index.get(contractSelect.value));
        else resetPreview();
      };
    } catch(e) { status.textContent=e.message; }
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
    contractSelect.disabled=true;
    try {
      const project=await api('/api/import',json('POST',pending));
      if(generation===selection && dialog.open){
        dialog.close();
        await openProject(project.id);
        toast(formatImportResult(project,'پوشه به‌صورت پیش‌نویس وارد شد.'));
      } else {
        await loadProjects();
      }
    } catch(e) {
      if(generation===selection && dialog.open){
        status.textContent=e.message;
        apply.disabled=false;
      }
    } finally { input.disabled=false; contractSelect.disabled=false; }
  };
})();
