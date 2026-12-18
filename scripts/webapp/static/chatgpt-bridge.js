(() => {
  const el = id => document.getElementById('cg-' + id);
  const modal = document.getElementById('chatgpt-bridge');
  const button = action => modal.querySelector('[data-cg="' + action + '"]');
  const flags = {
    projects: 'Đọc project, brief và lời thoại gốc',
    history: 'Đọc nhật ký, video và cấu hình xuất',
    images: 'Gửi cả ảnh thô chưa che từ project được phép',
    assets: '📸 Kho sticker chung và tài nguyên được phép của project',
    internet: '🌐 Cho đề nghị bật/tắt Cloudflare trên PC',
    remote: '📱 Duyệt giới hạn qua Cloudflare Access',
    plans: 'Đề nghị lưu kế hoạch dựng',
    control: 'Đề nghị điều khiển render và tài nguyên',
    auto: 'Tự kết nối khi mở app, trừ khi đã bấm Dừng MCP'
  };
  for (const [id, text] of Object.entries(flags)) {
    const label = document.createElement('label');
    label.className = 'flex gap-2 items-center min-h-11';
    const box = document.createElement('input');
    box.id = 'cg-' + id;
    box.type = 'checkbox';
    box.className = 'w-4 h-4 shrink-0 accent-emerald-500';
    label.append(box, text);
    el('flags').append(label);
  }
  let busy = false, dirty = false, state, lastRequests = '';
  function fitViewport() {
    if (!modal.open) return;
    const v = window.visualViewport;
    const w = v?.width || innerWidth, h = v?.height || innerHeight;
    Object.assign(modal.style, {
      width: Math.min(512, w - 16) + 'px',
      left: ((v?.offsetLeft || 0) + w / 2) + 'px',
      top: ((v?.offsetTop || 0) + h / 2) + 'px',
      margin: '0', transform: 'translate(-50%,-50%)', right: 'auto', bottom: 'auto'
    });
    const size = Math.floor(h * .94) + 'px';
    if (modal.firstElementChild.style.maxHeight !== size) {
      modal.firstElementChild.style.maxHeight = size;
      requestAnimationFrame(centerInput);
    }
  }
  function centerInput() {
    const field = document.activeElement;
    if (!modal.contains(field) || !field.matches('input:not([type=checkbox])')) return;
    const root = el('scroll'), rect = root.getBoundingClientRect();
    root.scrollTop += field.getBoundingClientRect().top - rect.top - (rect.height - field.offsetHeight) / 2;
  }
  modal.addEventListener('focusin', () => requestAnimationFrame(centerInput));
  window.addEventListener('resize', fitViewport);
  window.visualViewport?.addEventListener('resize', fitViewport);
  window.visualViewport?.addEventListener('scroll', fitViewport);
  function controls() {
    for (const b of modal.querySelectorAll('button')) b.disabled = busy;
    el('full').disabled = busy || !!state?.running;
    el('config').disabled = busy || !!state?.running;
    for (const id of ['plans', 'images']) {
      el(id).disabled = !el('projects').checked;
      if (el(id).disabled) el(id).checked = false;
    }
    if (!state?.running) {
      const access = el('full').value;
      const reminder = state?.user_stopped ? 'Đã dừng chủ động. Bấm Bắt đầu để kết nối lại. ' : '';
      el('scope').textContent = reminder + (access === 'manual' ? 'Duyệt từng lệnh ghi hoặc cấp quyền tạm thời cho một project.' :
        (access === 'always' ? 'Lưu trên máy này, kể cả khi tự kết nối sau Update hoặc khởi động lại. ' : 'Chỉ áp dụng đến khi ngắt kết nối. ') +
        'Theo quyền đã bật, ChatGPT có thể sửa hàng đợi, render, chia sẻ tệp và mở Internet mà không cần duyệt tại app.');
      el('link').textContent = access === 'manual' ? '▶ Bắt đầu MCP' : '⚡ Bắt đầu MCP toàn quyền';
    }
    const mode = el('attachment-mode');
    mode.disabled = !el('assets').checked || !el('control').checked;
    if (mode.disabled) mode.value = 'strict';
    const hint = el('attachment-hint');
    hint.classList.toggle('text-amber-200', mode.value === 'flexible');
    hint.classList.toggle('text-zinc-400', mode.value !== 'flexible');
    hint.textContent = mode.disabled ? 'Cần quyền kho sticker và điều khiển.' :
      mode.value === 'flexible' ? 'Chỉ áp dụng khi nhập sticker. Máy có thể tải ảnh từ máy chủ HTTPS công khai chưa xác minh thuộc OpenAI. Máy chủ đó sẽ thấy IP Internet của bạn.' :
      'Chỉ tải ảnh sticker từ các nguồn đã cho phép trên máy này.';
    button('save').hidden = !!state?.running;
    el('link').disabled = busy || (!state?.running &&
      (dirty || !state?.installed || !state.has_key || !state.tunnel));
    for (const b of modal.querySelectorAll('button')) b.classList.toggle('opacity-50', b.disabled);
  }
  function approvals(rows) {
    const key = JSON.stringify(rows.map(row => row.id));
    if (key === lastRequests) return;
    lastRequests = key;
    el('requests').replaceChildren();
    for (const row of rows) {
      const card = document.createElement('section');
      card.className = 'rounded-xl p-3 border border-amber-600/50 bg-amber-500/10 text-amber-100';
      const details = document.createElement('pre');
      details.className = 'text-xs my-2 whitespace-pre-wrap break-all max-h-40 overflow-auto';
      details.textContent = JSON.stringify({...row.args, ...row.preview}, null, 2);
      card.append('⚠️ ' + row.label + (row.project ? ' · ' + row.project : ''), details);
      for (const [op, label] of [['deny','Từ chối'],['approve','Duyệt lệnh']]) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'min-h-11 px-3 mr-2 rounded-lg border border-amber-600/50 bg-zinc-900';
        b.textContent = label;
        b.dataset.cg = op;
        b.dataset.id = row.id;
        card.append(b);
      }
      el('requests').append(card);
    }
  }
  function render(s, load, keepSession = false) {
    state = s;
    el('machine').textContent = [s.name, s.machine_id, s.gpu, s.ip].filter(Boolean).join(' · ');
    el('state').textContent = 'MCP ' + (s.running ? 'đang bật' : 'đang tắt') + ' · ' +
      (!s.installed ? 'Chưa cài Tunnel Client' : s.ready ? '🟢 Tunnel sẵn sàng' :
       s.running ? '🟡 Chưa sẵn sàng, kiểm tra mạng và quyền Tunnel' : 'Đã cài Tunnel Client');
    el('last').textContent = s.last_call ? 'Yêu cầu MCP gần nhất · ' + new Date(s.last_call * 1000).toLocaleString('vi-VN') : 'Chưa nhận yêu cầu MCP trong phiên này.';
    const limited = Object.keys(flags).filter(k => s[k] && s.effective?.[k] === false);
    el('tools').textContent = s.running && s.tool_count ? [
      '🧰 ' + s.tool_count + ' công cụ trên máy · ' + s.manifest_hash,
      s.last_list ? 'Client đã lấy danh sách lúc ' + new Date(s.last_list*1000).toLocaleString('vi-VN') : 'Chưa nhận yêu cầu lấy danh sách trong phiên này',
      limited.length ? 'Bị giới hạn trên máy · ' + limited.join(', ') : '',
      'Nếu thiếu, chọn Làm mới công cụ trong cài đặt plugin ChatGPT.'
    ].filter(Boolean).join(' · ') : '';
    el('open').textContent = s.autonomous ? '⚡ MCP · Toàn quyền' : '🔌 ChatGPT';
    el('choice').style.display = s.running ? 'none' : '';
    if (load || s.running) {
      el('full').value = s.always_allow ? 'always' : keepSession ? 'session' : 'manual';
    }
    el('scope').textContent = s.running ? [
      s.autonomous ? (s.always_allow ? '⚡ Luôn cho phép' : '⚡ Toàn quyền trong phiên') + ' · Không cần duyệt tại app' : 'Duyệt theo chính sách phiên',
      (s.live_links || 0) + ' link còn hạn',
      'Quick Review ' + (s.quick_review === 'ACTIVE' ? 'bật' : 'tắt'),
      s.named_owned ? 'MCP đang quản lý Named Tunnel' : '',
      'Dừng MCP vẫn giữ render và hàng đợi.'
    ].filter(Boolean).join(' · ') :
      '';
    el('history-panel').hidden = !s.recent_actions?.length;
    el('recent').textContent = (s.recent_actions || []).map(a =>
      new Date(a.time*1000).toLocaleTimeString('vi-VN')+' · '+a.tool+' · '+a.decision).reverse().join('\n');
    el('trust').hidden = s.autonomous || !(s.admin && s.running && s.projects && s.control);
    el('preview-links').disabled = !(s.history && s.assets && s.images);
    if (el('preview-links').disabled) el('preview-links').checked = false;
    const g = s.policy || {};
    el('policy').textContent = g.mode === 'trusted' ?
      g.project_id + ' · Còn ' + g.remaining + ' job · Hết hạn ' + new Date(g.expires*1000).toLocaleString('vi-VN') :
      'Duyệt thủ công · Có thể duyệt gộp kế hoạch và chạy video.';
    el('local').hidden = s.admin || s.can_review;
    if (s.can_review) el('tools').textContent += ' · 📱 Có thể duyệt lệnh giới hạn';
    if ((s.remote || s.internet) && !s.access_configured) el('tools').textContent += ' · Thiếu cấu hình Cloudflare Access';
    el('admin').hidden = el('actions').hidden = !s.admin;
    if (load) {
      dirty = false;
      for (const id of Object.keys(flags)) el(id).checked = s[id];
      el('attachment-mode').value = s.attachment_mode === 'flexible' ? 'flexible' : 'strict';
      el('name').value = s.name;
      el('tunnel').value = s.tunnel;
      el('key').value = '';
    }
    el('key').placeholder = s.has_key ? 'Đã lưu · để trống để giữ nguyên' : 'sk-…';
    button('forget').hidden = !s.has_key;
    button('install').hidden = s.running;
    button('install').textContent = s.installed ? '↻ Cài lại Tunnel Client' : '⬇ Cài Tunnel Client';
    el('link').dataset.cg = s.running ? 'disconnect' : 'connect';
    if (s.running) el('link').textContent = '⏹ Dừng MCP & thu hồi quyền';
    el('link').classList.toggle('from-rose-700',!!s.running);
    el('link').classList.toggle('to-rose-600',!!s.running);
    el('link').classList.toggle('from-emerald-600',!s.running);
    el('link').classList.toggle('to-teal-500',!s.running);
    approvals(s.pending);
    if (!dirty) el('note').textContent = s.note || (s.running ? 'Ngắt kết nối để sửa quyền.' : '');
  }
  async function run(action, id) {
    if (busy) return;
    if (action === 'forget' && !confirm('Xóa khóa runtime trên máy này và tắt tự kết nối?')) return;
    if (action === 'approve' && !confirm('Thực hiện trên ' + state.name + ' · ' + state.machine_id + '?')) return;
    if (action === 'grant' && (!el('project').value.trim() ||
      !confirm('Cho phép tự chạy ' + el('jobs').value + ' job cho ' + el('project').value.trim() +
        ' trong ' + el('hours').value + ' giờ trên ' + state.machine_id + '?'))) return;
    busy = true;
    controls();
    const read = ['open','check','poll'].includes(action);
    const body = {action, id};
    if (action === 'connect') body.autonomous = el('full').value === 'session';
    if (action === 'grant') Object.assign(body, {project_id: el('project').value.trim(),
      jobs: Number(el('jobs').value), hours: Number(el('hours').value), analysis: el('analysis').checked, preview_links: el('preview-links').checked});
    if (action === 'save') {
      for (const k of Object.keys(flags)) body[k] = el(k).checked;
      body.always_allow = el('full').value === 'always';
      body.attachment_mode = el('attachment-mode').value;
      for (const k of ['name','key','tunnel']) body[k] = el(k).value;
    }
    if (action !== 'poll') el('note').textContent = action === 'install' ? 'Đang tải và xác minh bộ cài…' : 'Đang xử lý…';
    try {
      const remote = !read && state?.can_review && !state.admin;
      const res = await fetch('/api/chatgpt/' + (read ? 'status' : remote ? 'review' : 'manage'), read ? {cache:'no-store'} :
        {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Không thể thực hiện.');
      if (remote) {
        approvals([]);
        el('note').textContent = action === 'approve' ? 'Đã duyệt' : 'Đã từ chối';
        return;
      }
      render(data, ['open','save','forget'].includes(action), action === 'save' && el('full').value === 'session');
      if (dirty) el('note').textContent = 'Còn thay đổi chưa lưu.';
      else if (action === 'check') el('note').textContent = 'Đã kiểm tra ' + new Date().toLocaleTimeString() + ' · ' + data.note;
    } catch (err) {
      el('note').textContent = '⚠️ ' + err.message;
    } finally {
      busy = false;
      controls();
    }
  }
  el('full').onchange = () => {
    if ((el('full').value === 'always') !== !!state?.always_allow) {
      dirty = true;
      el('note').textContent = 'Lưu để áp dụng chế độ điều khiển trên máy này.';
    }
    controls();
  };
  el('config').oninput = () => {
    dirty = true;
    el('note').textContent = 'Còn thay đổi chưa lưu.';
    controls();
  };
  modal.onclick = e => {
    const b = e.target.closest('[data-cg]');
    if (b) run(b.dataset.cg, b.dataset.id);
  };
  el('open').onclick = () => {
    if (busy) return;
    el('admin').hidden = el('actions').hidden = true;
    el('scroll').scrollTop = 0;
    approvals([]);
    modal.showModal();
    fitViewport();
    run('open');
  };
  el('close').onclick = () => modal.close();
  modal.onclose = () => { el('key').value = ''; };
  async function badge() {
    if (modal.open || document.hidden) return;
    try {
      const res = await fetch('/api/chatgpt/status?badge=true', {cache:'no-store'});
      if (res.ok) el('open').textContent = (await res.json()).autonomous ? '⚡ MCP · Toàn quyền' : '🔌 ChatGPT';
    } catch { /* Dashboard offline */ }
  }
  badge();
  setInterval(badge, 30000);
  setInterval(() => {
    if (modal.open && !document.hidden && state?.running && !busy) run('poll');
  }, 5000);
})();
