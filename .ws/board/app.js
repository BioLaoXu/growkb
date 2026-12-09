const S = {planned:['#60a5fa','已建未开工'], wip:['#f59e0b','进行中'],
           blocked:['#ef4444','受阻'], done:['#10b981','已完成'], delivered:['#0ea5e9','已交付']};
let STATE=null, PAGE=1;
let PSIZE = +(localStorage.getItem('ct_psize') || 15);  // 0=全部
const esc = s => (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
let mCb=null;

function toast(msg, err, ms){
  const t = document.getElementById('toast');
  t.textContent = msg; t.className = err ? 'err' : ''; t.style.display = 'block';
  clearTimeout(t._h); t._h = setTimeout(()=>t.style.display='none', ms || 4200);
}
function fmtText(x){
  if (x == null) return '';
  if (typeof x === 'string') return x;
  if (Array.isArray(x)) return x.map(fmtText).filter(Boolean).join('\n');
  if (typeof x === 'object'){
    const out = [];
    if (x.message) out.push(x.message);
    if (x.next_steps) out.push('建议：' + (Array.isArray(x.next_steps)
      ? x.next_steps.join('；') : fmtText(x.next_steps)));
    if (out.length) return out.join('\n');
    try { return JSON.stringify(x); } catch(e) { return String(x); }
  }
  return String(x);
}
function mOpen(title, body, withInput, cb, okText, choices, current, defVal){
  document.getElementById('mTitle').textContent = title;
  document.getElementById('mBody').textContent = body || '';
  const inp = document.getElementById('mInput');
  const sel = document.getElementById('mSelect');
  const isChoice = Array.isArray(choices) && choices.length > 0;
  inp.style.display = (!isChoice && withInput) ? 'block' : 'none';
  if (!isChoice) inp.value = defVal || '';
  sel.style.display = isChoice ? 'block' : 'none';
  if (isChoice){
    sel.replaceChildren();
    choices.forEach(([v,label]) => {
      const opt = document.createElement('option');
      opt.value = v; opt.textContent = label;
      if (v === current) opt.selected = true;
      sel.appendChild(opt);
    });
    if (current && Array.from(sel.options).some(o=>o.value===current)) sel.value = current;
  }
  document.getElementById('mOk').textContent = okText || '确定';
  document.getElementById('mask').style.display = 'flex';
  mCb = cb;
  if (isChoice) sel.focus(); else if (withInput) inp.focus();
}
function mClose(ok){
  const sel = document.getElementById('mSelect');
  const useSelect = sel && sel.style.display !== 'none';
  const v = useSelect ? sel.value : document.getElementById('mInput').value;
  document.getElementById('mask').style.display = 'none';
  if (ok && mCb) mCb(v);
  mCb = null;
}
async function post(url, body){
  const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'},
                              body: JSON.stringify(body||{})});
  let j;
  try { j = await r.json(); }
  catch(e){ toast('失败：响应不是合法 JSON（HTTP ' + r.status + '）', true, 8000); return null; }
  if (j.ok) toast(j.note || '完成');
  else {
    const parts = ['失败：' + fmtText(j.error)];
    if (j.log) parts.push(fmtText(j.log));
    toast(parts.join('\n'), true, 8000);
  }
  await load(); return j;
}
async function load(){
  const r = await fetch('/api/state'); STATE = await r.json();
  document.getElementById('time').textContent = '· 刷新于 ' + STATE.server_time;
  const fs = document.getElementById('fStatus'); const cur = fs.value;
  fs.innerHTML = '<option value="">全部状态</option>' +
    Object.keys(S).map(k=>`<option ${cur===k?'selected':''}>${k}</option>`).join('');
  if (PAGE > 1 && filtered().length <= (PAGE-1)*(PSIZE || 1e9)) PAGE = 1;
  render();
}
function filtered(){
  const fs = document.getElementById('fStatus').value;
  const q = document.getElementById('fText').value.trim().toLowerCase();
  return STATE.tasks.filter(t =>
    (!fs || t.status === fs) &&
    (!q || [t.task_id,t.batch,t.contract,t.product,t.request].join(' ').toLowerCase().includes(q)))
    .sort((a,b) => (b.task_id.slice(0,8)).localeCompare(a.task_id.slice(0,8))  // 提交日期降序，最新在前
      || (b.updated||'').localeCompare(a.updated||''));
}
function render(){
  const rows = filtered();
  const size = PSIZE || rows.length || 1;   // 「全部」= 0 时不除零
  const pages = Math.max(1, Math.ceil(rows.length / size));
  if (PAGE > pages) PAGE = pages;
  const slice = rows.slice((PAGE-1)*size, PAGE*size);
  const tb = document.querySelector('#tasks tbody'); tb.innerHTML = '';
  for (const t of slice){
    const [c, label] = S[t.status] || ['#9ca3af', t.status];
    const planned = t.status === 'planned';
    tb.insertAdjacentHTML('beforeend', `<tr>
      <td><span class="tag" style="background:${c}">${label}</span></td>
      <td><b>${t.task_id}</b><br><small>${t.rel_path}</small></td>
      <td>${t.batch||'—'}<br><small>${t.contract||'—'}</small></td>
      <td>${t.product||'—'}</td><td><small>${t.updated||'—'}</small></td>
      <td><div class="clamp" title="${esc(t.request)}">${esc(t.request)||'—'}</div></td>
      <td>${sessCell(t.task_id)}</td>
      <td>
        ${planned?(t.receipt_accepted
          ?'<span class="tag" style="background:#10b981">✓ 已受理</span>'
          :`<button class="primary" data-act="receipt" data-task="${esc(t.rel_path)}">受理</button>`):''}
        <button data-act="editStatus" data-task="${esc(t.rel_path)}" data-cur="${t.status}">改状态</button>
        <button data-act="editField" data-task="${esc(t.rel_path)}" data-cur="${esc(t.request||'')}">改需求</button>
        ${planned ? `<button class="danger" data-act="del" data-task="${esc(t.rel_path)}">删除</button>`:''}
        ${(t.status==='done'||t.status==='wip')?`<button data-act="deliver" data-task="${esc(t.rel_path)}">打包+交付</button>`:''}
      </td></tr>`);
  }
  document.getElementById('pager').innerHTML = rows.length > size ?
    `<button onclick="go(${PAGE-1})" ${PAGE<=1?'disabled':''}>‹ 上一页</button>
     第 ${PAGE} / ${pages} 页（共 ${rows.length} 行）
     <button onclick="go(${PAGE+1})" ${PAGE>=pages?'disabled':''}>下一页 ›</button>` : '';
  document.querySelector('#cards tbody').innerHTML = STATE.cards.map(c =>
    `<tr><td><b>${c.batch||'?'}</b>${c.state==='new'&&STATE.overview.duplicates.includes(c.file)
      ?' <b style="color:#f59e0b">疑似重复</b>':''}<br><small>${c.date||''}</small></td>
     <td>${c.contract||'—'}<br><small>${c.product||'—'}</small></td>
     <td>${(c.request||'详见卡文件').slice(0,90)}</td>
     <td>${c.state==='in-progress'?`<span class="mut">任务已 ${c.task_status}</span>`:''}
       ${c.state!=='in-progress'?`<button class="primary" onclick="accept('${c.file}')">受理</button>`:''}
       <button onclick="ignore('${c.file}')">忽略</button>
       <button onclick="viewCard('${c.file}')">查看</button></td></tr>`).join('')
    || '<tr><td colspan=4 class="mut">收件箱为空</td></tr>';
  const cnt = {}; rows.forEach(t=>cnt[t.status]=(cnt[t.status]||0)+1);
  document.getElementById('count').textContent = `显示 ${slice.length} / 筛选 ${rows.length} / 总 ${STATE.tasks.length}`;
  renderTrash();
  document.getElementById('sum').innerHTML = '汇总（当前筛选）：' +
    Object.keys(S).map(k=>`${S[k][1]} <b>${cnt[k]||0}</b>`).join(' · ') +
    ` · 待受理卡 <b>${STATE.cards.filter(c=>c.state==='new').length}</b>`;
}
function go(p){ PAGE = p; render(); }

// ---------- 会话列：点击弹层列出全部历史会话，可复制 ID ----------
function sessCell(tid){
  const list = (STATE.sessions || {})[tid] || [];
  if (!list.length) return '<span class="mut">—</span>';
  const s0 = list[0];
  return `<span class="sess" style="cursor:pointer" onclick="openSess('${tid}')">
    <small>${s0.date.slice(5)} ${esc((s0.title || '(无标题)').slice(0,10))}${list.length>1?` <b>+${list.length-1}</b>`:''}</small></span>`;
}
function copyText(t){
  const done = () => toast('已复制：'+t.slice(0,8)+'…');
  const selectFallback = () => {
    const ta = document.createElement('textarea');
    ta.value = t;
    ta.style.cssText = 'position:fixed;left:50%;top:16%;transform:translateX(-50%);'
      + 'z-index:99;width:460px;height:56px;font-size:14px;color:#e2e8f0;background:#0f172a';
    document.body.appendChild(ta);
    ta.focus(); ta.select();
    toast('已选中会话 ID，请按 Ctrl+C 复制', true, 15000);
    ta.addEventListener('blur', () => ta.remove());
  };
  const legacy = () => {
    const ta = document.createElement('textarea');
    ta.value = t; ta.style.cssText = 'position:fixed;left:-9999px;top:0';
    document.body.appendChild(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch(e) {}
    ta.remove();
    ok ? done() : selectFallback();
  };
  if (navigator.clipboard && navigator.clipboard.writeText)
    navigator.clipboard.writeText(t).then(done, legacy);
  else legacy();
}
function openSess(tid){
  const list = (STATE.sessions || {})[tid] || [];
  document.getElementById('sessTitle').textContent = '历史会话 · ' + tid;
  document.getElementById('sessList').innerHTML = list.map(s => `<div class="srow">
    <span style="min-width:64px"><small>${s.date}</small></span>
    <span style="flex:1">${esc(s.title || '(无标题)')}</span>
    <span class="sid">${s.id}</span>
    <button onclick="copyText('${s.id}')">复制 ID</button></div>`).join('')
    || '<p class="mut">无记录</p>';
  document.getElementById('sessMask').style.display = 'flex';
}

// ---------- 每页行数选择（记忆到 localStorage） ----------
const fSize = document.getElementById('fSize');
const PSIZES = [[10,'10'],[15,'15'],[20,'20'],[30,'30'],[50,'50'],[100,'100'],[0,'全部']];
fSize.innerHTML = PSIZES.map(([v,l])=>`<option value="${v}" ${v===PSIZE?'selected':''}>${l}</option>`).join('');
fSize.onchange = ()=>{ PSIZE = +fSize.value; localStorage.setItem('ct_psize', fSize.value); PAGE = 1; render(); };

function editStatus(task, cur){
  const choices = Object.keys(S).map(k => [k, S[k][1]]);
  mOpen('修改状态', '任务：' + task + '\n请选择状态：', false, v => {
    if (!v || !S[v]) return toast('非法状态：' + v, true);
    post('/api/update', {task, field:'status', value:v});
  }, '保存', choices, cur);
}
function editField(task, field, cur){
  mOpen('修改 ' + field, '任务：' + task, true, v => {
    if (!v) return toast('值不能为空', true);
    post('/api/update', {task, field, value:v});
  }, '保存', null, null, cur);
}

// ---------- 任务表操作按钮：data-act 事件委托（BUG-09，替代内联 onclick 字符串拼接） ----------
document.querySelector('#tasks tbody').addEventListener('click', e => {
  const btn = e.target.closest('button[data-act]');
  if (!btn) return;
  const task = btn.dataset.task;
  const fn = {receipt, editStatus, editField, del, deliver}[btn.dataset.act];
  if (!fn) return;
  if (btn.dataset.act === 'editField') fn(task, 'request', btn.dataset.cur);
  else fn(task, btn.dataset.cur);
});
function del(task){
  mOpen('删除任务', '将把 ' + task + ' 移入回收站 .trash/（未开工任务；未真删，可找回）。\n请输入 DELETE 确认：',
        true, v => {
    if ((v||'').trim() !== 'DELETE') return toast('未输入 DELETE，已取消', true);
    post('/api/delete', {task, confirm:'DELETE'});
  }, '删除');
}
function receipt(task){
  mOpen('受理确认', '将为 ' + task + ' 写受理回执（接单确认；不改任务状态）。', false,
        v => post('/api/receipt', {task}), '受理');
}
function deliver(task){
  mOpen('打包 + 交付', '将对 ' + task + ' 执行 ws_pack.sh 打包并写交付回执（同名包已存在会失败）。', false,
        v => post('/api/deliver', {task}), '执行');
}
function accept(card){
  mOpen('受理信息卡', '将自动建项目/任务（如缺）并写受理回执。', false,
        v => post('/api/accept', {card}), '受理');
}
function ignore(card){
  mOpen('忽略信息卡', '卡将移入 .inbox/ignored/（不受理）。', false,
        v => post('/api/ignore', {card}), '忽略');
}
function viewCard(f){ window.open('/.inbox/' + f); }
function create(f){
  const b = Object.fromEntries(new FormData(f).entries());
  mOpen('创建任务', '批次 ' + b.batch + ' · 产品 ' + b.product +
        (b.site ? ' · site ' + b.site : '') + (b.source_dir ? ' · ' + b.source_dir : ''), false,
        v => { post('/api/create', b); f.reset(); }, '创建');
}
document.getElementById('fStatus').onchange = ()=>{ PAGE=1; render(); };
document.getElementById('fText').oninput = ()=>{ PAGE=1; render(); };
load();

// 模态框按钮接线（此前漏绑导致点击无效）+ 回车确认 / Esc 取消
document.getElementById('mOk').onclick = () => mClose(true);
document.getElementById('mInput').addEventListener('keydown', e => { if (e.key === 'Enter') mClose(true); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') mClose(false); });

// ---------- 回收站 ----------
function renderTrash(){
  const tb = document.querySelector('#trash tbody');
  const items = STATE.trash || [];
  document.getElementById('trashN').textContent = items.length;
  tb.innerHTML = items.map(t =>
    `<tr><td><b>${t.name}</b></td><td><small>${t.origin||'—（手工移入，无原始路径记录）'}</small></td>
     <td><button onclick="trashRestore('${t.name}')">找回</button>
     <button class="danger" onclick="trashPurge('${t.name}')">彻底删除</button></td></tr>`).join('')
    || '<tr><td colspan=3 class="mut">回收站为空</td></tr>';
}
function trashRestore(name){
  mOpen('找回任务', '将把 ' + name + ' 移回原路径（原路径被占用则报错）。', false,
        v => post('/api/trash/restore', {name}), '找回');
}
function trashPurge(name){
  mOpen('彻底删除', '将永久删除 ' + name + '（含全部脚本与结果，不可恢复！）。请输入 DELETE 确认：',
        true, v => {
    if (v !== 'DELETE') return toast('未输入 DELETE，已取消', true);
    post('/api/trash/purge', {name, confirm:'DELETE'});
  }, '永久删除');
}

// ---------- 帮助文档（实时读取 help.md，改文档即更新） ----------
function openHelp(){
  const m = document.getElementById('helpMask');
  m.style.display = 'flex';
  const c = document.getElementById('helpBody');
  c.innerHTML = '<p class="mut">加载中…</p>';
  fetch('/api/help').then(r => r.json()).then(d => { c.innerHTML = d.html; })
    .catch(e => { c.innerHTML = '<p>加载失败：' + e + '</p>'; });
}
function closeHelp(){ document.getElementById('helpMask').style.display = 'none'; }
document.getElementById('helpMask').addEventListener('click', e => {
  if (e.target.id === 'helpMask') closeHelp();
});
