const $ = id => document.getElementById(id);
const esc = s => String(s??'').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const enc = encodeURIComponent;
const paths = {
 studio:'M3 4h18v13H3zM8 21h8m-4-4v4M7 13l4-4 3 3 2-2 2 2',
 library:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 direction:'M12 2 2 7l10 5 10-5zM2 12l10 5 10-5M2 17l10 5 10-5',
 book:'M3 4h5q4 0 4 3 0-3 4-3h5v15h-5q-4 0-4 2-1-2-4-2H3ZM12 7v13',
 refresh:'M21 10A9 9 0 1 0 21 15M21 4v6h-6', plus:'M5 12h14M12 5v14', close:'M5 5l14 14M19 5 5 19',
 image:'M3 3h18v18H3zM3 17l6-6 5 5 4-4 3 3M15 8a1 1 0 1 0 2 0 1 1 0 1 0-2 0',
 cube:'M12 2 3 7v10l9 5 9-5V7ZM3 7l9 5 9-5M12 12v10',
 light:'M12 8a4 4 0 1 0 .01 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
 split:'M12 2v20M9 5H3v14h6m6 0h6V5h-6',
 full:'M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6',
 down:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5', check:'m4 12 5 5L20 6',
 edit:'M5 14 16 3l5 5-11 11-6 1zM13 6l5 5', file:'M6 3h8l4 4v14H6zm3 8h6m-6 4h5m0-12v4h4',
 copy:'M8 8h12v13H8zM15 5V3H4v13h1', arrow:'m9 6 6 6-6 6', slide:'m8 8-4 4 4 4m8-8 4 4-4 4'
};
const icon = k => '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[k]+'"/></svg>';
const act = (a,t,c='',i='')=>'<button type="button" data-act="'+a+'" class="'+c+'">'+(i?icon(i):'')+t+'</button>';
const file = (j,n)=>'/file/'+enc(j.id)+'/'+n.split('/').map(enc).join('/');
const items = a => '<ul>'+a.map(s=>'<li>'+esc(s)+'</li>').join('')+'</ul>';
const fold = (name,s)=>'<details><summary>'+esc(name)+'</summary>'+s+'</details>';
const row = (a,b)=>'<div class="row"><span>'+esc(a)+'</span><strong>'+esc(b)+'</strong></div>';
const date = s=>s?new Date(s).toLocaleString('ko-KR',{dateStyle:'medium',timeStyle:'short'}):'';
const labels={studio:'작업실',library:'에셋 보관함',direction:'아트 디렉션'};
const kinds={radio:'라디오',prop:'정적 소품',concept:'콘셉트',character:'캐릭터',environment:'환경',material:'재질',animation:'애니메이션',lighting:'조명',vfx:'VFX',ui:'UI',technical:'테크니컬 아트'};
const forms={home:'탁상형 라디오',field:'휴대형 무전기',graphic:'공명 통신기'};
const states={planned:'제작 전',incomplete:'완료 미확인',running:'제작 중',candidate:'검토 대기',approved:'기준작',revise:'수정 요청',invalid:'기록 오류',failed:'제작 실패'};
const phases={start:'입력 준비',source:'Blender 원본 제작',bake:'정적 모델과 재질 가공',verify:'결과 확인'};
const sceneName = b=>b.scene==='default'?'기본 장면':b.scene+' · '+b.subject;
const status = j=>j.running?'running':j.failure?'failed':j.status;
const badge = j=>'<span class="tag '+status(j)+'">'+states[status(j)]+'</span>';
const title = j=>(j.kind==='radio' && j.asset==='radio'&&(forms[j.design?.form||j.brief?.radio?.form]||'라디오'))||j.asset||j.id;
const thumb = j=>j.preview?'<img alt="" src="'+file(j,j.preview)+'">':icon('file');
const opts=(options,value)=>Object.entries(options).map(([k,t])=>'<option value="'+esc(k)+'" '+(value===k?'selected':'')+'>'+esc(t)+'</option>').join('');
let catalog, list=[], project, page, job, viewer, panel='review', compare, mode, timer, serial=0, toastTimer;
const profile = ()=>catalog.modules.find(p=>p.id===project);
const group = ()=>list.filter(j=>j.module===project||(!j.module&&j.id.startsWith(project.toLowerCase()+'-')));
const target = j=>'#job/'+enc(j.id);
const token = document.querySelector('meta[name=studio-token]').content;

async function api(url,body){
 const upload=body instanceof FormData;
 const r=await fetch('/api/'+url,body?{method:'POST',headers:{'X-Studio-Token':token,...(upload?{}:{'Content-Type':'application/json'})},body:upload?body:JSON.stringify(body)}:{});
 const data=await r.json();
 if(!r.ok)throw Error(data.error||'연결을 확인하세요.');
 return data;
}
function warn(e){
 const box=$($('modal').open?'issue':'error');
 box.textContent=e.message==='Failed to fetch'?'로컬 서버와 연결이 끊겼습니다. 실행 창을 확인하세요.':e.message;
 box.hidden=false;
 if($('modal').open)box.scrollIntoView({block:'nearest'});
}
function toast(s){
 $('toast').textContent=s;$('toast').hidden=false;clearTimeout(toastTimer);
 toastTimer=setTimeout(()=>$('toast').hidden=true,3600);
}
function dialog(t,html){
 $('issue').hidden=true;
 $('dialogTitle').textContent=t;$('form').innerHTML=html;
 if(!$('modal').open)$('modal').showModal();
 $('modal').scrollTop=0;
}
function heading(t,sub,j){
 $('title').textContent=t;$('crumb').textContent=sub;$('status').innerHTML=j?badge(j):'';
 document.title=t+' · DuDu Art Studio';
}
function sidebar(){
 $('projects').innerHTML=opts(Object.fromEntries(catalog.modules.map(p=>[p.id,p.id])),project);
 $('nav').innerHTML=Object.entries(labels).map(([k,t])=>'<a href="#'+k+'/'+project+'" '+(page===k?'aria-current="page"':'')+'>'+icon(k)+t+'</a>').join('');
 $('recent').innerHTML=group().slice(0,5).map(j=>'<a href="'+target(j)+'" '+(job?.id===j.id?'aria-current="true"':'')+'><div class="mini">'+thumb(j)+'</div><div><b>'+esc(title(j))+'</b><small>'+states[status(j)]+(j.design?' · 다이얼 '+j.design.knobs+'개':'')+'</small></div></a>').join('')||'<small>아직 작업이 없습니다.</small>';
 $('connected').textContent=list.some(j=>j.running)?'제작 중':'로컬 연결됨';
}
function navigate(hash){if(location.hash===hash)load();else location.hash=hash}
function release(){viewer?.dispose();viewer=null}
async function load(poll=false){
 const ticket=++serial;
 clearTimeout(timer);
 try{
  $('error').hidden=true;
  const [next,rows]=await Promise.all([api('catalog'),api('jobs')]);
  if(ticket!==serial)return;
  const [section,id]=location.hash.slice(1).split('/');
  catalog=next;list=rows;
  const chosen=section==='job'?rows.find(j=>j.id===id):null;
  const requested=chosen?.module||(section==='job'?project:id)||catalog.active;
  project=catalog.modules.find(p=>p.id===requested)?.id;
  if(!project)throw new Error('사용할 프로필을 확인하세요.');
  page=Object.hasOwn(labels,section)?section:'studio';
  const pick=chosen||group().find(j=>j.running)||group().find(j=>j.status==='candidate')||group()[0];
  const key=page==='studio'?pick?.id:null;
  const previous=job;
  const data=key && pick.status!=='invalid'?await api('job/'+enc(key)):null;
  if(ticket!==serial)return;
  job=data;
  if(previous?.id!==key){panel='review';compare=null}
  $('create').disabled=false;sidebar();
  if(job?.running||list.some(j=>j.running))timer=setTimeout(()=>load(true),1500);
  if(poll===true&&previous&&job&&previous.id===job.id&&status(previous)===status(job)&&previous.phase===job.phase)return;
  release();
  if(page==='library')library();
  else if(page==='direction')direction();
  else if(job)renderJob();
  else{
   heading(project+' 작업실',profile().title);
   $('content').innerHTML='<div class="card empty">'+icon('studio')+'<h2>'+(pick?'작업 기록을 확인하세요':'첫 의뢰를 시작하세요')+'</h2><p>'+esc(pick?.reason||'게임의 제작 기준을 확인하고 원하는 작업을 선택하세요.')+'</p>'+act('create','새 의뢰','primary','plus')+'</div>';
  }
  if(section==='job'&&!chosen)warn(Error('현재 작업공간에 해당 작업이 없습니다.'));
 }catch(e){if(ticket===serial){$('connected').textContent='연결 확인 필요';warn(e)}}
}
function library(){
 const filter=$('filter')?.value||'all';
 heading('에셋 보관함',project+'   /   전체 작업 '+group().length+'건');
 $('content').innerHTML='<div class="between filter"><p>현재 프로필의 의뢰와 검토 기록</p><select id="filter" aria-label="상태별 필터">'+opts({all:'전체 상태',...states},filter)+'</select></div><div class="grid" id="cards"></div>';
 const render=()=>{
  $('cards').innerHTML=group().filter(j=>$('filter').value==='all'||status(j)===$('filter').value).map(j=>'<a class="card tile" href="'+target(j)+'"><div class="tilephoto">'+thumb(j)+badge(j)+'</div><div><h3>'+esc(title(j))+'</h3><p>'+esc(kinds[j.kind])+(j.design?' · 다이얼 '+j.design.knobs+'개':'')+(j.parent?' · 수정안':'')+'</p><small>'+esc(date(j.created)||j.reason)+'</small></div></a>').join('')||'<p>이 조건의 작업이 없습니다.</p>';
 };
 $('filter').onchange=render;render();
}
function refs(a){
 return a.filter(x=>x.url.startsWith('https://')).map(x=>'<p><a class="text" href="'+esc(x.url)+'" target="_blank" rel="noreferrer">'+esc(x.title)+' ↗</a><br>'+esc(x.lesson)+'</p>').join('');
}
function direction(){
 const p=profile();
 heading('아트 디렉션',project+'   /   프로필 기준');
 $('content').innerHTML='<div class="columns"><section class="card block"><h2>'+esc(p.title)+'</h2><p>'+esc(p.direction)+'</p><h3>장면별 조건</h3>'+Object.entries(p.scenes).map(([key,v])=>fold(key+' · '+v.subject,'<p>'+esc(v.setup)+'</p>'+items(v.must)+'<b>반려 조건</b>'+items(v.reject))).join('')+'<h3>전문 분야별 지침</h3>'+Object.entries(p.departments).map(([key,line])=>fold(kinds[key],'<p>'+esc(line)+'</p>')).join('')+'</section><section class="card block"><h2>필수 조건</h2>'+items(p.must)+'<h3>반려 조건</h3>'+items(p.reject)+'<h3>자료 사용 범위</h3><p>'+esc(p.rights)+'</p><h3>참고 사례</h3>'+refs(p.references)+'</section></div>';
}
function context(b){
 return fold('장면과 검토 기준','<p>'+esc(b.setup)+'</p>'+items(b.must)+'<b>반려 조건</b>'+items(b.reject))+
  (b.rules?.length?fold('적용한 공통 규칙',b.rules.map(r=>'<h4>'+esc(r.id)+' · v'+esc(r.version)+'</h4>'+items([r.condition,r.method,r.exception])).join('')):'')+
  fold('분야별 작업 지침',Object.values(b.departments).map(x=>'<h4>'+esc(x.name)+'</h4><p>'+esc(x.direction)+'</p>'+items(x.tasks)+items(x.evidence)).join(''))+fold('참고 사례와 사용 범위','<p>'+esc(b.rights)+'</p>'+refs(b.references));
}
function parameters(b){
 const r=b.radio;
 return (r?'<div class="chips"><span><i style="background:'+esc(/^#[0-9a-f]{6}$/i.test(r.body)?r.body:'transparent')+'"></i>본체 '+esc(r.body)+'</span><span><i style="background:'+esc(/^#[0-9a-f]{6}$/i.test(r.accent)?r.accent:'transparent')+'"></i>강조 '+esc(r.accent)+'</span></div>'+row('형태',forms[r.form])+row('다이얼',r.knobs+'개'):'')+
 (b.request?'<div class="note"><b>추가 지시 · 자동 적용 안 됨</b><p>'+esc(b.request)+'</p></div>':'');
}
function prompt(b){
 return 'DuDuArtStudio에서 '+b.module+'의 '+sceneName(b)+' 의뢰를 확인해 줘. '+(b.radio?forms[b.radio.form]+'에 다이얼 '+b.radio.knobs+'개(--knobs '+b.radio.knobs+')':kinds[b.kind]+' · '+b.asset)+'. '+(b.request?'추가 검토 요청은 “'+b.request+'”. ':'')+'자동 적용된 조건과 남은 검토를 구분해 줘. 승인과 게임 반영은 보류해 줘.';
}

function renderJob(){
 const j=job,b=j.brief;
 heading(title(j),b.module+'   /   '+sceneName(b)+'   /   '+(j.parent?'수정안':'작업실'),j);
 $('content').innerHTML='<div class="columns"><section class="card media"><div id="player"><div id="stage"></div><div id="views"></div></div><div id="caption"></div><div id="strip"></div></section><section class="card inspector"><div class="tabs" id="tabs"></div><div id="info"></div></section></div><section id="relations"></section>';
 if(j.maker){
  display('image');
 }else{
  const phase=phases[j.phase]||'';
  const heading=j.running?phase:j.failure?'제작을 완료하지 못했어요':j.status==='planned'?'의뢰서가 준비됐어요':'시작 기록만 남아 있어요';
  const sub=j.running?'작업을 마치면 시안이 여기에 나타납니다. 실행 창을 열어 두세요.':j.failure?j.failure.tip:j.status==='planned'?(b.radio?'저장한 설정으로 Blender에서 원본과 정적 모델을 만듭니다.':b.kind==='prop'?'정적 소품을 가공하거나 원본과 검토 자료를 등록하세요.':'원본과 검토 자료를 등록할 수 있습니다.'):'외부에서 실행 중인지 중단됐는지 로그를 확인한 뒤 재시도하세요.';
  $('stage').innerHTML='<div class="empty">'+(j.running?'<span class="spinner"></span>':icon('file'))+'<h2 aria-live="polite">'+esc(heading)+'</h2><p>'+esc(sub)+'</p>'+(j.failure?fold('오류 기록','<p>'+esc(j.failure.reason)+'</p>'):'')+(!j.running&&j.status==='planned'?startButtons(b):'')+'</div>';
  $('stage').classList.add('blank');
  $('caption').innerHTML='<b>예정 산출물</b><p>'+esc(b.deliverables.join(' · '))+'</p>';
 }
 inspector();
 const related=group().filter(x=>x.id===j.parent||x.parent===j.id);
 $('relations').innerHTML=related.length?'<h3>연결된 작업</h3><div class="line">'+related.map(x=>'<a class="relation" href="'+target(x)+'">'+(x.id===j.parent?'이전 작업':'수정안')+' · '+esc(x.id)+icon('arrow')+'</a>').join('')+'</div>':'';
}
function startButtons(b){
 return '<div class="line">'+(b.radio?act('run','라디오 제작 시작','primary','cube'):b.kind==='prop'?act('bake','소품 가공','primary','cube'):'')+act('submit','원본과 자료 등록',b.radio||b.kind==='prop'?'outline':'primary','plus')+'</div>';
}
function reviewInfo(j){
 const b=j.brief,c=j.checks,d=j.design;
 const questions={home:'눈금과 조작부가 당시 가정용 라디오처럼 보이나요?',field:'화면에서 작게 보여도 무전기로 알아볼 수 있나요?',graphic:'조명이 약해져도 장식과 조작부를 구분할 수 있나요?'};
 const q=b.scene==='default'&&questions[d?.form]||b.must.at(-1);
 const before=group().find(x=>x.id===j.parent)?.design;
 let html='';
 if(c){
  html+='<h3>제작 결과</h3>';
  if(d){
   const change=(key)=>before&&before[key]!==d[key]?before[key]+' → '+d[key]+'개':d[key]+'개';
   html+=row('다이얼',change('knobs'))+row('편집 부품',change('parts'));
  }
  if(c.triangles){
   html+=row('정적 모델',c.triangles.toLocaleString('ko-KR')+' 삼각형')+row('크기 · cm',c.dimensions_cm.map(x=>+x.toFixed(2)).join(' × '))+
    '<div class="pass">'+icon('check')+' UV 겹침 '+c.uv_overlap+' · 퇴화 '+c.uv_collapsed+'</div>';
  }else html+='<div class="pass">'+icon('check')+' 제출 파일 무결성 확인</div><p>형상이나 재질 검사는 수행하지 않았습니다.</p>';
  html+='<div class="question"><b>확인할 부분</b><p>'+esc(q)+'</p></div>';
  if(b.scene==='default'&&d)html+='<p class="fine">'+esc(b.setup)+'</p>';
 }else html+=parameters(b)+context(b);
 if(j.review)html+='<div class="note"><b>'+states[j.status]+' · '+esc(j.review.reviewer)+'</b><p>'+esc(j.review.note)+'</p><small>'+esc(date(j.review.time))+'</small></div>';
 if(j.parent)html+='<a class="text" href="#job/'+enc(j.parent)+'">이전 의뢰 열기 ↗</a>';
 if(b.request&&c)html+='<div class="note"><b>추가 지시 · 직접 확인</b><p>'+esc(b.request)+'</p></div>';
 html+='<p class="fine">게임 적용 및 플레이 검증은 별도입니다.</p>';
 if(!j.running)html+='<div class="actions">'+act('revise',j.status==='incomplete'?'새 의뢰로 재시도':'수정안 만들기','primary','edit')+(j.status==='candidate'?act('review','검토 기록','outline','check'):'')+'</div>';
 return html;
}
function recordInfo(j){
 const b=j.brief;
 return '<h3>의뢰서</h3>'+row('작업 ID',j.id)+row('생성 시각',date(j.created))+row('작업 유형',kinds[b.kind])+row('현재 상태',j.running?phases[j.phase]:states[status(j)])+
 (j.maker?row('제작자',j.maker)+row(j.checks.triangles?'제작 시간':'등록 시간',j.seconds+'초')+row('사용 범위',j.rights):'')+
 parameters(b)+context(b)+act('handoff','AI에 전달할 내용','outline wide','copy');
}
function filesInfo(j){
 const names={'brief.md':'작업 지시서','brief.json':'제작 명세','design/source.blend':'편집용 Blender 원본','asset/asset.fbx':'정적 모델 · FBX','asset/basecolor.png':'기본색','asset/normal.png':'표면 방향 · DirectX','asset/orm.png':'가림 · 거칠기 · 금속성','asset/A.png':'기준광','asset/B.png':'약한 주광','design/preview.png':'원본 시안'};
 const files=['brief.md','brief.json',...j.files];
 return '<h3>파일 내려받기</h3>'+(j.files.includes('asset/asset.fbx')?'<p>정적 FBX에는 부품이 합쳐집니다. 재질 이미지 세 장을 별도로 연결하세요.</p>':'')+
 files.map(n=>'<a class="download" download="'+esc(n.split('/').pop())+'" href="'+file(j,n)+'"><div>'+esc(names[n]||n.split('/').pop())+'<small>'+esc(n)+'</small></div>'+icon('down')+'</a>').join('');
}
function inspector(){
 $('tabs').innerHTML=Object.entries({review:'검토',record:'제작 기록',files:'파일'}).map(([k,t])=>act('tab-'+k,t,k===panel?'active':'')).join('');
 $('info').innerHTML=panel==='review'?reviewInfo(job):panel==='record'?recordInfo(job):filesInfo(job);
}
const frameNames={'asset/A.png':'기준광','asset/B.png':'약한 주광','asset/basecolor.png':'기본색','asset/normal.png':'노멀','asset/orm.png':'ORM'};
function pictures(j){
 const frames=j.files.filter(n=>n.toLowerCase().endsWith('.png')&&n!==j.preview);
 if(j.checks.triangles)frames.sort((a,b)=>Object.keys(frameNames).indexOf(a)-Object.keys(frameNames).indexOf(b));
 return [j.preview,...frames].filter(Boolean);
}
async function display(view){
 release();mode=view;
 const j=job, stage=$('stage'),baked=j.files.includes('asset/asset.fbx');
 const versions=group().filter(x=>x.id!==j.id&&x.maker&&x.kind===j.kind&&x.preview&&j.preview);
 const modes={image:'원본',...(baked?{cube:'3D 보기',light:'조명 비교'}:{}),...(versions.length?{split:'버전 비교'}:{})};
 $('views').innerHTML=Object.entries(modes).map(([k,t])=>act('show-'+k,k==='image'&&!j.design?'제출 자료':t,k===view?'active':'',k)).join('');
 $('strip').innerHTML=pictures(j).map((n,i)=>'<button data-act="frame-'+i+'" class="'+(view===n||i===0&&view==='image'?'chosen':'')+'"><img alt="" src="'+file(j,n)+'"><span>'+esc(frameNames[n]||(i===0?(j.design?'원본':'대표 화면'):n.split('/').pop()))+'</span></button>').join('');
 const enlarge='<button data-act="full" class="float" aria-label="보기 확대 및 복원" title="보기 확대 및 복원">'+icon('full')+'</button>';
 const caption=$('caption');
 if(view==='cube'){
  stage.innerHTML='<div id="model"></div><p class="waiting">모델을 여는 중…</p>'+enlarge+act('reset','시점 초기화','float reset','refresh');
  caption.textContent='정적 FBX · 드래그 또는 방향키로 회전, 휠이나 + / − 키로 확대·축소';
  const node=$('model');
  try{
   const {mountViewer}=await import('./viewer.js');
   if(!node.isConnected)return;
   const v=await mountViewer(node,n=>file(j,n));
   if(!node.isConnected){v.dispose();return}
   viewer=v;stage.querySelector('.waiting').remove();
  }catch(e){if(node.isConnected)stage.querySelector('.waiting').textContent='3D 보기 오류 · WebGL 2와 모델을 확인하세요. '+e.message}
  return;
 }
 if(view==='split'||view==='light'){
  let left=file(j,'asset/A.png'),right=file(j,'asset/B.png'),a='기준광',b='약한 주광';
  if(view==='split'){
   const old=versions.find(x=>x.id===compare)||versions.find(x=>x.id===j.parent)||versions[0];
   compare=old.id;left=file(old,old.preview);right=file(j,j.preview);a='비교 대상';b='현재 작업';
   caption.innerHTML='<label>비교 대상 <select id="compare">'+opts(Object.fromEntries(versions.map(x=>[x.id,title(x)+' · '+x.id])),compare)+'</select></label><p id="delta"></p>';
   $('compare').onchange=()=>{compare=$('compare').value;display('split')};
   const line=$('delta');
   api('compare/'+enc(old.id)+'/'+enc(j.id)).then(r=>{
    const d=old.design&&j.design?'다이얼 '+old.design.knobs+' → '+j.design.knobs+'개 · 부품 '+old.design.parts+' → '+j.design.parts+'개 · ':'';
    line.textContent=d+(r.same_brief?'동일한 제작 조건':'제작 조건이 다름')+' · '+(r.same_source?'동일한 원본':'다른 원본');
   }).catch(e=>line.textContent=e.message);
  }else caption.textContent='가운데 선을 움직여 같은 정적 모델에서 주광 세기만 달라진 모습을 확인하세요.';
  stage.innerHTML='<img class="view" alt="'+b+'" src="'+right+'"><img class="view left" alt="'+a+'" src="'+left+'"><span class="splitLabel">'+a+'</span><span class="splitLabel right">'+b+'</span><div class="rule"><i>'+icon('slide')+'</i></div><input id="divider" aria-label="비교선 위치" type="range" min="0" max="100" value="50">'+enlarge;
  stage.style.setProperty('--cut','50%');
  $('divider').oninput=e=>stage.style.setProperty('--cut',e.target.value+'%');return;
 }
 const n=view==='image'?j.preview:view;
 stage.innerHTML=n?'<img class="view" src="'+file(j,n)+'" alt="'+esc(title(j))+'">'+enlarge:'<div class="empty">미리보기용 PNG가 없습니다. 파일 탭에서 제출 자료를 확인하세요.</div>';
 const hints={'asset/basecolor.png':'기본색 · 조명의 영향을 제외한 표면 색상입니다.','asset/normal.png':'노멀 · 작은 굴곡이 빛을 받는 방향을 나타냅니다.','asset/orm.png':'ORM · 빨강은 가림, 초록은 거칠기, 파랑은 금속성입니다.'};
 caption.textContent=n===j.preview&&j.design?'편집 원본을 촬영한 시안입니다. 3D 보기에서는 가공된 정적 모델을 확인할 수 있어요.':hints[n]||frameNames[n]||'외부에서 제출한 검토 자료입니다.';
}

function editor(parent,initial={}){
 const b=parent?.brief, profileId=b?.module||initial.module||project;
 const draft=b?{...b,knobs:b.radio?.knobs}:initial;
 dialog(parent?'수정안 만들기':'새 의뢰',`<form id="editor">
 ${parent?'<p class="note">이전 작업 '+esc(parent.id)+'을 보존하고 새 ID로 만듭니다.'+(parent.review?' '+esc(parent.review.note):'')+'</p>':''}
 <div class="pair">
 <label>프로필<select id="projectInput">${opts(Object.fromEntries(catalog.modules.map(p=>[p.id,p.id])),profileId)}</select></label>
 <label>작업 종류<select id="kind"></select></label></div>
 <label>장면<select id="scene"></select></label>
 <label>에셋 이름<input id="asset" maxlength="120" required placeholder="예시 · 침대 옆 협탁" value="${esc(draft.asset||'')}"></label>
 <div class="note" id="recipe"></div>
 <label>작업자에게 남길 지시 <small>선택 사항</small><textarea id="note" maxlength="4000" placeholder="유지할 부분이나 별도로 검토할 점을 적어 주세요.">${esc(draft.request||'')}</textarea></label>
 <p class="fine">추가 지시는 의뢰서에 기록됩니다. 자동 제작에는 위의 수치와 모듈에 지정된 형태·배색만 적용됩니다.</p>
 <button class="primary wide">의뢰서 확인 ${icon('arrow')}</button></form>`);
 function recipe(n){
  const k=$('kind').value,p=catalog.modules.find(x=>x.id===$('projectInput').value),r=p.radio;
  if(k==='radio'){
   if(!parent)$('asset').value='radio';
   $('recipe').innerHTML='<b>'+esc(forms[r.form])+'</b> · 내장 제작기'+
   '<label>다이얼 수<select id="knobs">'+opts({'1':'1개','2':'2개','3':'3개'},String(n||r.knobs))+'</select></label>'+
   '<small>모듈 기본값 '+r.knobs+'개 · 본체 '+esc(r.body)+' · 강조 '+esc(r.accent)+'</small>';
  }else{
   if($('asset').value==='radio'&&!parent)$('asset').value='';
   $('recipe').textContent=k==='prop'?'보유한 BLEND, FBX, OBJ 원본을 정적 모델로 가공하거나 외부 시안을 접수합니다.':'먼저 작업 지시서를 만듭니다. 작업자 또는 별도 모델이 제작한 원본과 검토 자료를 등록할 수 있습니다.';
  }
  $('asset').readOnly=!!parent||k==='radio';
 }
 function setup(change){
  const p=catalog.modules.find(x=>x.id===$('projectInput').value);
  const type=change?$('kind').value:draft.kind;
  $('kind').innerHTML=opts(Object.fromEntries(catalog.kinds.filter(k=>k!=='radio'||p.radio).map(k=>[k,kinds[k]])),type||(p.radio?'radio':'prop'));
  $('scene').innerHTML=opts(Object.fromEntries(Object.entries(p.scenes).map(([k,s])=>[k,k==='default'?'기본 장면':k+' · '+s.subject])),change?'default':draft.scene||'default');
  recipe(change?null:draft.knobs);
 }
 setup(false);
 for(const key of ['projectInput','scene','kind'])$(key).disabled=!!parent;
 $('projectInput').onchange=()=>setup(true);
 $('kind').onchange=()=>recipe();
 $('editor').onsubmit=e=>{
  e.preventDefault();
  const data={module:$('projectInput').value,asset:$('asset').value.trim(),scene:$('scene').value,kind:$('kind').value,request:$('note').value.trim(),knobs:$('knobs')?Number($('knobs').value):null,parent:parent?.id||null};
  guarded(e.submitter,async()=>{
   const {brief:b,digest}=await api('brief',data);
   dialog('의뢰서 확인','<div class="stack"><div><small>'+esc(b.module)+' · '+esc(sceneName(b))+'</small><h3>'+esc(b.radio?forms[b.radio.form]:b.asset)+'</h3></div>'+
   parameters(b)+'<div><b>받을 결과</b><p>'+esc(b.deliverables.join(' · '))+'</p></div>'+context(b)+
   '<p class="fine">'+(b.radio?'바로 제작하면 Blender가 이 PC에서 실행됩니다.':'저장 후 원본과 제작자, 사용 권한을 확인합니다.')+' 승인이나 게임 반영은 실행하지 않습니다.</p>'+
   '<div class="formactions">'+act('edit','뒤로','outline')+act('save',b.radio?'저장만':'의뢰서 저장','outline')+(b.radio?act('make','저장 후 제작','primary','cube'):'')+'</div></div>');
   $('form').querySelector('[data-act=edit]').onclick=()=>editor(parent,data);
   for(const button of $('form').querySelectorAll('[data-act=save],[data-act=make]')){
    button.onclick=()=>guarded(button,async()=>{
     const result=await api('plan',{...data,digest});
     $('modal').close();
     try{if(button.dataset.act==='make')await produce(result.id,'radio')}
     finally{navigate(target(result))}
    });
   }
  });
 };
}
async function produce(key,operation,form=new FormData()){
 form.set('mode',operation);
 await api('produce/'+enc(key),form);
}
function attach(operation){
 const bake=operation==='bake',key=job.id;
 dialog(bake?'보유 소품 가공':'원본과 검토 자료 등록',`<form id="attach">
 <p>${esc(title(job))} · ${esc(job.module)}</p>
 <label>원본 파일<input required name="source" type="file" ${bake?'accept=".blend,.obj,.fbx"':''}></label>
 ${bake?'<p class="fine">외부 참조 없이 열리는 신뢰하는 정적 소품만 사용하세요. Blender에서 가공합니다.</p>':'<label>검토 자료<input required type="file" name="evidence" multiple></label><p class="fine">첫 RGB 또는 RGBA PNG가 대표 화면입니다. 외부 제작물은 파일 무결성만 검사합니다.</p>'}
 <label>제작자 또는 도구와 버전<input name="maker" required maxlength="160"></label>
 <label>사용 권한과 출처<input name="rights" required maxlength="800" placeholder="예시 · 팀에서 직접 만든 원본"></label>
 <p class="fine">원본 포함 최대 16개, 합계 512MB 미만 · 이 컴퓨터의 작업 폴더에 사본을 저장합니다.</p>
 <button class="primary">${bake?'가공 시작':'등록하기'}</button></form>`);
 $('attach').onsubmit=e=>{
  e.preventDefault();const data=new FormData(e.target);
  guarded(e.submitter,async()=>{await produce(key,operation,data);$('modal').close();await load()});
 };
}
function review(){
 const j=job;
 dialog('검토 기록',`<form id="review">
 <div><b>${esc(j.module)} · ${esc(title(j))}</b><p>${esc(j.id)}</p></div>
 <label>결정<select id="choice" required><option value="">선택하세요</option><option value="revise">수정 요청</option><option value="approved">스튜디오 기준작으로 채택</option></select></label>
 <label>검토자<input required id="reviewer" maxlength="100"></label>
 <label>이유와 적용 범위<textarea required id="reason" maxlength="3000"></textarea></label>
 <p class="fine">이 작업에는 한 번만 기록할 수 있습니다. 게임에는 반영되지 않습니다.</p>
 <button class="primary">입력 내용 확인</button></form>`);
 $('review').onsubmit=e=>{
  e.preventDefault();
  const body={decision:$('choice').value,reviewer:$('reviewer').value.trim(),note:$('reason').value.trim(),confirm:j.id};
  if(!body.reviewer||!body.note)return warn(Error('검토자와 이유를 입력하세요.'));
  const form=e.target;form.hidden=true;
  const box=document.createElement('div');box.className='stack';
  box.innerHTML='<h3>'+esc(j.module)+' · '+esc(title(j))+' · '+states[body.decision]+'</h3><p>'+esc(j.id)+' · '+esc(body.reviewer)+'</p><div class="note">'+esc(body.note)+'</div><b>저장한 결정은 덮어쓸 수 없습니다.</b><div class="formactions">'+act('back','돌아가기','outline')+act('commit','검토 확정','primary')+'</div>';
  $('form').append(box);
  box.firstElementChild.scrollIntoView({block:'nearest'});
  const [back,commit]=box.querySelectorAll('button');back.focus();
  back.onclick=()=>{box.remove();form.hidden=false};
  commit.onclick=()=>guarded(commit,async()=>{const result=await api('review/'+enc(j.id),body);$('modal').close();await load();toast(result.archive_error?'검토를 저장했지만 게임의 Reviews 기록을 확인하세요.':'검토 기록을 저장했습니다.')});
 };
}
function handoff(){
 const text='작업 ID '+job.id+'의 지시서와 현재 상태를 먼저 확인해 줘. '+prompt(job.brief);
 dialog('AI에 전달할 내용','<div class="stack"><p>이 작업공간을 연 Codex에 붙여넣으세요. 이 화면에서 외부로 전송하지 않습니다.</p><textarea readonly id="handoff" aria-label="의뢰문"></textarea>'+act('copy','의뢰문 복사','primary','copy')+'</div>');
 $('handoff').value=text;
}
function help(){
 dialog('DuDu Art Studio 사용 가이드',`<div class="stack">
 <section><h3>1. 프로필과 작업을 선택하세요.</h3><p>프로필을 바꾸면 제작 기준과 작업 목록이 바뀝니다. 이 화면의 선택은 명령줄 기본 설정과 별개입니다.</p></section>
 <section><h3>2. 새 의뢰에서 제작 범위를 확인하세요.</h3><p>라디오는 직접 만들 수 있어요. 정적 소품은 보유한 모델을 가공합니다. 나머지는 지시서와 원본 접수를 지원합니다.</p></section>
 <section><h3>3. 시안과 검토 기준을 살펴보세요.</h3><p>3D 보기에서 회전과 확대를, 조명 비교에서 재질을 확인하세요. 작업자에게 요청할 때는 제작 기록에서 의뢰문을 복사할 수 있습니다.</p></section>
 <section><h3>4. 수정안과 기준작은 따로 남습니다.</h3><p>수정안은 새 ID로 만들며 이전 작업과 비교할 수 있어요. 검토 기록은 작업마다 한 번만 가능합니다. 외부 원본의 등록은 기술 품질을 보증하지 않습니다.</p></section>
 <p class="note">로컬 작업공간 · ${esc(catalog?.workspace)}<br>제작이 끝날 때까지 서버 실행 창은 열어 두세요. 다른 도구에서 만든 작업은 새로고침하면 나타납니다.</p>${act('stop','로컬 서버 종료','outline')}</div>`);
}
let busy=false;
async function guarded(button,fn){
 if(busy)return;
 busy=true;button.disabled=true;$('error').hidden=$('issue').hidden=true;
 try{await fn()}catch(e){warn(e)}finally{button.disabled=false;busy=false}
}
const actions={
 stop:async()=>{
  if(!confirm('이 서버를 사용하는 모든 탭의 연결이 종료됩니다. 저장된 작업은 유지됩니다. 종료할까요?'))return;
  await api('shutdown',{});clearTimeout(timer);release();$('modal').close();
  document.body.innerHTML='<main><h2>스튜디오를 종료했습니다.</h2><p>다시 시작하려면 DuDuArtStudio.cmd를 여세요.</p></main>';
 },
 create:()=>editor(),revise:()=>editor(job),review,handoff,submit:()=>attach('submit'),bake:()=>attach('bake'),
 run:async()=>{await produce(job.id,'radio');await load()},
 copy:async()=>{try{await navigator.clipboard.writeText($('handoff').value);$('modal').close();toast('의뢰문을 복사했습니다.')}catch{$('handoff').select();warn(Error('선택한 문장을 직접 복사해 주세요.'))}},
 reset:()=>viewer?.reset(),full:()=>document.fullscreenElement?document.exitFullscreen():$('player').requestFullscreen()
};
document.addEventListener('click',e=>{
 const button=e.target.closest('button[data-act]');if(!button)return;
 const a=button.dataset.act;
 if(a.startsWith('tab-')){panel=a.slice(4);inspector()}
 else if(a.startsWith('show-'))display(a.slice(5));
 else if(a.startsWith('frame-')){
  const n=Number(a.slice(6)),frames=pictures(job);
  display(frames[n]===job.preview?'image':frames[n]);
 }else if(actions[a])guarded(button,actions[a]);
});
$('projects').onchange=e=>navigate('#'+page+'/'+e.target.value);
$('create').innerHTML=icon('plus')+'새 의뢰';$('create').onclick=()=>editor();
$('refresh').innerHTML=icon('refresh');$('refresh').onclick=()=>load();
$('close').innerHTML=icon('close');$('close').onclick=()=>$('modal').close();
$('help').innerHTML=icon('book')+'사용 가이드';$('help').onclick=help;
window.onhashchange=()=>{$('modal').close();load()};
load();
