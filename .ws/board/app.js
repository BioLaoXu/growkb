const S = {planned:['#60a5fa','已建未开工'], wip:['#f59e0b','进行中'],
           blocked:['#ef4444','受阻'], done:['#10b981','已完成'], delivered:['#0ea5e9','已交付']};
let STATE=null, PAGE=1;
let PSIZE = +(localStorage.getItem('ct_psize') || 15);  // 0=全部
const esc = s => String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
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
    (!q || [t.task_id,t.batch,t.contract,t.product,t.request,t.site,t.rel_path].join(' ').toLowerCase().includes(q)))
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
      <td><span class="tag" style="background:${c}">${label}</span>${t.halted?` <span class="tag" style="background:#dc2626" title="物理熔断：${esc(t.halted_reason||'Level 2')}">🔴 熔断</span>`:''}</td>
      <td><b>${esc(t.site || t.batch || '—')}</b>${t.site && t.batch ? ` <small class="mut">${esc(t.batch)}</small>` : ''}<br><small>${esc(t.contract || '—')}</small></td>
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
        ${t.halted?`<button class="danger" data-act="unhalt" data-task="${esc(t.rel_path)}">解锁</button>`:''}
        ${t.status!=='planned'?`<button data-act="previewReport" data-task="${esc(t.rel_path)}" title="delivery/ 优先，results/ 回落">报告</button>`:''}
        ${t.status==='wip'?`<button data-act="approveOutline" data-task="${esc(t.rel_path)}" title="Option A：--by board 记入审计流">批大纲</button>`:''}
      </td>
      <td><b class="path" title="${esc(absPath(t))}（点击复制）" onclick="copyTaskPath('${esc(t.task_id)}')">${esc(t.task_id)}</b></td>
      <td>${t.product||'—'}</td>
      <td><small>${t.updated||'—'}</small></td></tr>`);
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

// ---------- 会话列（v2.1 三.1）：插件内一键「进入会话」+「详情」；网页版点击弹层 ----------
function absPath(t){   // UI 微调：任务绝对路径 = state.root + rel_path（后端 8792 重启后提供 root）
  const root = (STATE.root || '').replace(/\/+$/,'');
  return root + '/' + String(t.rel_path || '').replace(/^\/+/,'');
}
function copyTaskPath(tid){
  const t = STATE.tasks.find(x => x.task_id === tid);
  if (!t) return;
  // UI 批次：root 缺失（后端未重启）时禁止复制无根路径，明确提示而非复制错值
  if (!STATE.root) return toast('后端未提供根路径，请重启 8792 后再复制', true);
  copyText(absPath(t));
}
function sessCell(tid){
  const list = (STATE.sessions || {})[tid] || [];
  if (!list.length) return '<span class="mut">—</span>';
  const s0 = list.find(s => !s.is_noise) || list[0];
  if (window.ctBridge && window.ctBridge.openSession) {
    // UI 微调：去摘要行 + sess-btns 单行（进入会话/详情不折行）
    return `<div class="sess-btns"><button class="primary" onclick="ctOpen('${esc(s0.id)}')" ` +
      `title="${esc((s0.title||'') + ' | ' + (s0.date||'') + ' | ' + s0.id)}">进入会话</button> ` +
      `<button onclick="openSess('${esc(tid)}')" title="查看全部会话、对话预览与绑定">详情${list.length>1?' ('+list.length+')':''}</button></div>`;
  }
  return `<span class="sess sess-1line" style="cursor:pointer" onclick="openSess('${esc(tid)}')" ` +
    `title="${esc((s0.date||'') + ' ' + (s0.title || '(无标题)'))}">
    <small>${(s0.date||'').slice(5)} ${esc((s0.title || '(无标题)').slice(0,10))}${list.length>1?` <b>+${list.length-1}</b>`:''}</small></span>`;
}
const MT_BADGE = {stamped:['#10b981','精确烙印'], task_hit:['#2563eb','专一命中'],
                  batch_hit:['#7c3aed','批次命中'], legacy_map:['#64748b','历史']};
function sessRow(s){
  const b = MT_BADGE[s.match_type] || ['#7c3aed','索引命中'];
  const hits = s.hits || s.batch_hits || 0;   // V2-04：by-batch 返回 batch_hits
  const btns = [];
  if (window.ctBridge && window.ctBridge.openSession)
    btns.push('<button class="primary" onclick="ctOpen(\'' + esc(s.id) + '\')" title="' +
      esc((s.title||'') + ' | ' + (s.date||'') + ' | ' + s.id) + '">进入会话</button>');
  btns.push('<button onclick="previewSess(\'' + esc(s.id) + '\')">预览对话</button>');
  if (window.ctBridge && window.ctBridge.resumeSession)
    btns.push('<button onclick="ctResume(\'' + esc(s.id) + '\')">续接上下文</button>');
  btns.push('<button onclick="copyText(\'' + esc(s.id) + '\')">复制 ID</button>');
  return '<div class="srow"' + (s.is_noise ? ' style="opacity:.72"' : '') + '>' +
    '<span style="min-width:64px"><small>' + esc(s.date||'') + '</small></span>' +
    '<span style="flex:1"><span style="white-space:pre-wrap">' + esc(s.title||'(无标题)') + '</span><br><small>' +
    '<span class="tag" style="background:' + b[0] + '">' + b[1] + '</span> ' +
    '命中 <b>' + hits + '</b> · 涉及 ' + (s.n_tasks||0) + ' 任务 / ' + (s.n_batches||0) + ' 批次' +
    (s.is_noise ? ' · <b style="color:#f59e0b">全局巡检噪声</b>' : '') + '</small></span>' +
    '<span class="sid">' + esc(s.id) + '</span>' + btns.join('') + '</div>';
}
function openSess(tid){
  const list = (STATE.sessions || {})[tid] || [];
  const main = list.filter(s => !s.is_noise);
  const noise = list.filter(s => s.is_noise);
  document.getElementById('sessTitle').textContent = '历史会话 · ' + tid;
  document.getElementById('sessList').innerHTML =
    (main.map(sessRow).join('') || '<p class="mut">无业务会话</p>') +
    (noise.length ? '<details style="margin-top:8px"><summary class="mut">显示全局巡检会话（+' +
      noise.length + '）</summary>' + noise.map(sessRow).join('') + '</details>' : '') +
    '<div style="margin-top:10px;display:flex;gap:6px;align-items:center">' +
    '<input id="bindSid" placeholder="绑定其他 Session ID 到此任务（粘贴完整 ID）" style="flex:1">' +
    '<button onclick="bindSess(\'' + tid + '\')">绑定</button></div>';
  document.getElementById('sessMask').style.display = 'flex';
}
function ctOpen(sid){ if (window.ctBridge) window.ctBridge.openSession(sid); else toast('直达会话仅在 IDE 插件内可用', true); }
function ctResume(sid){ if (window.ctBridge) window.ctBridge.resumeSession(sid); else toast('续接仅在 IDE 插件内可用；请复制 ID 后在 Chat 中续接', true); }
function bindSess(tid){
  const inp = document.getElementById('bindSid');
  const sid = (inp && inp.value || '').trim();
  if (!sid) return toast('请先粘贴完整 Session ID', true);
  // V2-03：后端 _resolve_task_dir 要求相对路径，task_id 短名必报越界——回查 rel_path
  const tObj = ((STATE && STATE.tasks) || []).find(x => x.task_id === tid);
  post('/api/session/bind', { task: tObj ? tObj.rel_path : tid, session_id: sid });
}
function previewSess(sid){
  fetch('/api/session/' + encodeURIComponent(sid)).then(r => r.json()).then(d => {
    if (!d.ok) { toast('会话读取失败：' + fmtText(d.error || '未知错误'), true, 8000); return; }
    const s = d.session;
    const turns = (s.turns || []).map(t =>
      '<div style="margin-bottom:10px"><small style="color:#64748b">[' + esc(t.ts||'') + ' ' + esc(t.role) + ']</small><br>' +
      esc(t.text||'').slice(0, 800) +
      ((t.tools||[]).length ? '<br><small style="color:#64748b">🛠 ' + esc(t.tools.join(' | ')).slice(0, 200) + '</small>' : '') +
      '</div>').join('');
    showOverlay('对话预览 · ' + (s.title||sid) + '（共 ' + s.total_turns + ' 轮' + (s.truncated ? '，已截断仅展示最近部分' : '') + '）',
      '<div style="margin-bottom:10px">' +
      (window.ctBridge ? '<button class="primary" onclick="ctOpen(\'' + esc(sid) + '\')">打开此会话</button> ' +
        '<button onclick="ctResume(\'' + esc(sid) + '\')">续接上下文</button> ' : '') +
      '<button onclick="copyText(\'' + esc(sid) + '\')">复制 ID</button></div>' +
      (turns || '<p class="mut">无对话记录</p>'));
  }).catch(e => toast('预览失败：' + e, true));
}
function showOverlay(title, html){
  const old = document.getElementById('ctPrevMask');
  if (old) old.remove();
  const mask = document.createElement('div');
  mask.id = 'ctPrevMask';
  mask.style.cssText = 'position:fixed;inset:0;background:#000c;z-index:70;display:flex;align-items:flex-start;justify-content:center;overflow:auto;padding:26px 14px';
  mask.innerHTML = '<div style="background:#0f172a;border:1px solid #334155;border-radius:8px;width:860px;max-width:96vw;padding:16px 20px">' +
    '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:10px">' +
    '<b>' + esc(title) + '</b><button onclick="this.closest(\'#ctPrevMask\').remove()">关闭</button></div>' +
    '<div style="font-size:.9em;line-height:1.55;white-space:pre-wrap;word-break:break-word">' + html + '</div></div>';
  mask.addEventListener('click', e => { if (e.target === mask) mask.remove(); });
  document.body.appendChild(mask);
}
function openBatchSearch(){
  mOpen('按批次号直查历史会话（含未建卡批次）',
        '输入批次号或关键词（如 SP20260810013），直接反查会话索引：精确批次命中优先，噪声会话折叠在后。', true, v => {
    if (!v || v.trim().length < 2) return toast('请输入至少 2 个字符', true);
    fetch('/api/sessions/by-batch?batch=' + encodeURIComponent(v.trim()))
      .then(r => r.json()).then(d => {
        if (!d.ok) { toast('查询失败：' + fmtText(d.error || '未知错误'), true, 8000); return; }
        const list = d.sessions || [];
        const main = list.filter(s => !s.is_noise);
        const noise = list.filter(s => s.is_noise);
        showOverlay('批次会话 · ' + esc(d.batch) + '（' + d.total + ' 条）',
          (main.map(sessRow).join('') || '<p class="mut">无业务会话</p>') +
          (noise.length ? '<details style="margin-top:8px"><summary class="mut">显示全局巡检会话（+' +
            noise.length + '）</summary>' + noise.map(sessRow).join('') + '</details>' : ''));
      }).catch(e => toast('查询失败：' + e, true));
  }, '查询');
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

// ---------- 二次点击确认（UI 批次：替代输入 DELETE 弹窗）----------
// 首次点击按钮变红「确认…?」，再点同一按钮才执行；3 秒未确认或点击页面其他处自动复原
function armConfirm(btn, label, exec){
  if (btn.dataset.armed === '1'){ exec(); return; }
  disarmAll(btn);
  btn.dataset.armed = '1'; btn.dataset.old = btn.textContent;
  btn.textContent = label; btn.classList.add('armed');
  setTimeout(() => { if (btn.isConnected && btn.dataset.armed === '1') disarm(btn); }, 3000);
}
function disarm(btn){
  btn.dataset.armed = '';
  if (btn.dataset.old) btn.textContent = btn.dataset.old;
  btn.classList.remove('armed');
}
function disarmAll(except){
  document.querySelectorAll('button[data-armed="1"]').forEach(b => { if (b !== except) disarm(b); });
}
document.addEventListener('click', e => {
  document.querySelectorAll('button[data-armed="1"]').forEach(b => { if (!b.contains(e.target)) disarm(b); });
});

// ---------- 任务表操作按钮：data-act 事件委托（BUG-09，替代内联 onclick 字符串拼接） ----------
document.querySelector('#tasks tbody').addEventListener('click', e => {
  const btn = e.target.closest('button[data-act]');
  if (!btn) return;
  const task = btn.dataset.task;
  const act = btn.dataset.act;
  if (act === 'del'){   // UI 批次：二次点击确认；后端 confirm 契约不变（前端代填）
    armConfirm(btn, '确认删除?', () => post('/api/delete', {task, confirm:'DELETE'}));
    return;
  }
  if (act === 'unhalt'){   // P2：熔断一键解锁——二次点击确认；后端唯一动作 ws_loop_guard.py reset
    armConfirm(btn, '确认解锁?', () => post('/api/unhalt', {task, confirm:'UNHALT'}));
    return;
  }
  if (act === 'previewReport'){   // FIX-P2-01：报告预览（delivery/ 优先，results/ 回落）
    window.open('/api/report-preview?task=' + encodeURIComponent(task), '_blank');
    return;
  }
  if (act === 'approveOutline'){   // FIX-P2-01：看板直览批准大纲（--by board；strict 契约下合法的 Option A）
    armConfirm(btn, '确认批准交付大纲?', () => post('/api/approve-outline', {task}));
    return;
  }
  const fn = {receipt, editStatus, editField, deliver}[act];
  if (!fn) return;
  if (act === 'editField') fn(task, 'request', btn.dataset.cur);
  else fn(task, btn.dataset.cur);
});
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
function clearSearch(){   // UI 批次：搜索框右侧 × 快捷清空
  document.getElementById('fText').value = '';
  PAGE = 1; render();
}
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
     <button class="danger" onclick="trashPurge('${t.name}', this)">彻底删除</button></td></tr>`).join('')
    || '<tr><td colspan=3 class="mut">回收站为空</td></tr>';
}
function trashRestore(name){
  mOpen('找回任务', '将把 ' + name + ' 移回原路径（原路径被占用则报错）。', false,
        v => post('/api/trash/restore', {name}), '找回');
}
function trashPurge(name, btn){
  // UI 批次：二次点击确认（替代输入 DELETE 弹窗）；后端 confirm 契约不变
  if (!btn) return toast('按钮状态异常，请刷新页面', true);
  armConfirm(btn, '确认永久删除?', () => post('/api/trash/purge', {name, confirm:'DELETE'}));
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
