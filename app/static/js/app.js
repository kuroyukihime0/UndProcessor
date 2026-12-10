import { api } from "./api.js";

const state = {
  view: "scan",
  fsCurrentPath: "",
  fsParentPath: null,
  selectedPaths: new Set(),
  languages: [],
  settings: null,
  fixedRules: [],
  profiles: [],
  tasks: [],
  activeTaskId: null,
  activeTask: null,
  pollTimer: null,
  lastDryRun: null,
  embyScanData: null,
  embySelectedPaths: new Set(),
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return "-";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let idx = 0;
  let val = bytes;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx++;
  }
  return `${val.toFixed(idx >= 2 ? 2 : 0)} ${units[idx]}`;
}

function formatTime(iso) {
  if (!iso) return "-";
  try {
    return new Date(iso).toLocaleString("zh-CN", { hour12: false });
  } catch (_) {
    return iso;
  }
}

/* ---------------- Toast & Dialog Helpers ---------------- */
function notify(message, type = "info", durationMs = 4500) {
  const region = $("#toast-region");
  const live = $("#aria-live-region");
  if (live) live.textContent = message;

  const toast = document.createElement("div");
  toast.className = `toast-item ${type === "error" ? "is-error" : type === "warn" ? "is-warn" : ""}`;
  toast.innerHTML = `
    <span>${escapeHtml(message)}</span>
    <button type="button" class="toast-close" aria-label="关闭通知">✕</button>
  `;
  const remove = () => {
    if (toast.isConnected) toast.remove();
  };
  toast.querySelector(".toast-close").addEventListener("click", remove);
  region.appendChild(toast);

  if (durationMs > 0) {
    let timer = setTimeout(remove, durationMs);
    toast.addEventListener("focusin", () => clearTimeout(timer));
    toast.addEventListener("focusout", () => {
      timer = setTimeout(remove, 2500);
    });
  }
}

function setupDialogLightDismissFallback() {
  if ("closedBy" in HTMLDialogElement.prototype) return;
  const outside = (e, dialog) => {
    const r = dialog.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  for (const dialog of $$('dialog[closedby="any"]')) {
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", (e) => {
      pressedOutside = outside(e, dialog);
    });
    dialog.addEventListener("pointerup", (e) => {
      if (pressedOutside && outside(e, dialog)) dialog.close();
    });
  }
}

function confirmAction(title, message, confirmLabel = "确认") {
  return new Promise((resolve) => {
    const dialog = $("#dialog-confirm");
    $("#dialog-confirm-title").textContent = title;
    $("#dialog-confirm-message").textContent = message;
    $("#dialog-confirm-ok").textContent = confirmLabel;
    dialog.returnValue = "";
    const onClose = () => {
      const ok = dialog.returnValue === "confirm";
      dialog.returnValue = "";
      resolve(ok);
    };
    dialog.addEventListener("close", onClose, { once: true });
    dialog.showModal();
  });
}

/* ---------------- Theme Management (3-state in settings) ---------------- */
function applyThemePreference(mode) {
  const meta = $('meta[name="color-scheme"]');
  try {
    if (mode === "light" || mode === "dark") {
      localStorage.setItem("color-scheme", mode);
      meta.content = mode;
    } else {
      localStorage.removeItem("color-scheme");
      meta.content = "light dark";
    }
  } catch (_) {
    meta.content = mode === "light" || mode === "dark" ? mode : "light dark";
  }
}

function syncThemeRadios() {
  let saved = "system";
  try {
    const v = localStorage.getItem("color-scheme");
    if (v === "light" || v === "dark") saved = v;
  } catch (_) {}
  for (const radio of $$('input[name="theme-mode"]')) {
    radio.checked = radio.value === saved;
  }
}

/* ---------------- Navigation ---------------- */
function switchView(viewName) {
  state.view = viewName;
  for (const btn of $$(".nav-item")) {
    btn.classList.toggle("is-active", btn.dataset.view === viewName);
  }
  for (const sec of $$(".view")) {
    sec.classList.toggle("is-active", sec.id === `view-${viewName}`);
  }
  if (viewName === "fixed-rules") loadFixedRules();
  if (viewName === "prompts") loadProfiles();
  if (viewName === "history") loadHistory();
  if (viewName === "emby-und") syncEmbyConfigFromSettings();
  if (viewName === "settings") {
    loadSettings();
    loadSystemStatus();
  }
  if (viewName === "workbench" && state.activeTaskId) {
    loadTaskDetail(state.activeTaskId);
  }
}

/* ---------------- System Status ---------------- */
async function loadSystemStatus() {
  const pill = $("#mkvtoolnix-pill");
  try {
    const data = await api.getSystemStatus();
    const ok = data.mkvtoolnix?.all_available;
    pill.classList.toggle("is-ok", Boolean(ok));
    pill.classList.toggle("is-err", !ok);
    pill.querySelector("span:last-child").textContent = ok
      ? "MKVToolNix 就绪"
      : "缺少 MKVToolNix 工具";

    const toolsPanel = $("#sys-tools-panel");
    toolsPanel.innerHTML = Object.entries(data.mkvtoolnix?.tools || {})
      .map(
        ([name, info]) => `
        <div class="sys-row">
          <strong>${escapeHtml(name)}</strong>
          <span class="badge ${info.available ? "badge-ok" : "badge-danger"}">${escapeHtml(info.version)}</span>
        </div>`
      )
      .join("");

    const rootsPanel = $("#sys-roots-panel");
    rootsPanel.innerHTML = (data.media_roots || [])
      .map(
        (r) => `
        <div class="sys-row">
          <code>${escapeHtml(r.path)}</code>
          <span class="badge ${r.exists ? "badge-ok" : "badge-warn"}">${r.exists ? "已挂载" : "目录不存在"}</span>
        </div>`
      )
      .join("");
  } catch (err) {
    pill.classList.add("is-err");
    pill.querySelector("span:last-child").textContent = "系统检测失败";
    notify(`系统检测失败: ${err.message}`, "error");
  }
}

/* ---------------- File Browser & Scan ---------------- */
async function browsePath(path = "") {
  const listEl = $("#fs-list");
  listEl.innerHTML = `<div class="empty-hint">正在读取目录…</div>`;
  try {
    const data = await api.browseFs(path);
    state.fsCurrentPath = data.current_path;
    state.fsParentPath = data.parent_path;
    $("#fs-current-path").textContent = data.is_root_list ? "已挂载媒体根目录" : data.current_path;
    $("#btn-fs-up").disabled = data.is_root_list;

    if (!data.entries || data.entries.length === 0) {
      listEl.innerHTML = `<div class="empty-hint">当前目录下没有子目录或 MKV 文件</div>`;
      return;
    }

    listEl.innerHTML = data.entries
      .map((entry) => {
        const checked = state.selectedPaths.has(entry.path) ? "checked" : "";
        const icon = entry.is_dir ? "📁" : "🎬";
        const hlBadge = entry.is_hardlink
          ? `<span class="badge badge-warn" title="硬链接数 ${entry.nlink}">硬链接(${entry.nlink})</span>`
          : "";
        const meta = entry.is_dir
          ? ""
          : `<span class="muted">${formatBytes(entry.size)}</span><button type="button" class="btn btn-sm btn-ghost fs-inspect-btn" data-inspect-path="${escapeHtml(entry.path)}" title="使用 mkvmerge 查看该文件所有轨道语言标签">轨道</button>`;
        return `
          <div class="fs-row" role="listitem">
            <input type="checkbox" class="fs-check" data-path="${escapeHtml(entry.path)}" ${checked} aria-label="选择 ${escapeHtml(entry.name)}">
            <button type="button" class="fs-name-btn ${entry.is_dir ? "is-dir" : ""}" data-open-dir="${entry.is_dir ? escapeHtml(entry.path) : ""}">
              ${icon} ${escapeHtml(entry.name)}
            </button>
            ${hlBadge}
            ${meta}
          </div>`;
      })
      .join("");

    for (const cb of $$(".fs-check", listEl)) {
      cb.addEventListener("change", () => {
        const p = cb.dataset.path;
        if (cb.checked) state.selectedPaths.add(p);
        else state.selectedPaths.delete(p);
        renderSelectedPaths();
      });
    }
    for (const btn of $$(".fs-name-btn", listEl)) {
      if (btn.dataset.openDir) {
        btn.addEventListener("click", () => browsePath(btn.dataset.openDir));
      }
    }
    for (const btn of $$(".fs-inspect-btn", listEl)) {
      btn.addEventListener("click", () => handleInspectSingleFile(btn.dataset.inspectPath));
    }
  } catch (err) {
    listEl.innerHTML = `<div class="empty-hint">${escapeHtml(err.message)}</div>`;
  }
}

async function handleInspectSingleFile(filePath) {
  try {
    const info = await api.inspectFile(filePath);
    const lines = (info.tracks || []).map((t) => {
      const undFlag = t.is_und ? "[UND]" : "[已标]";
      return `${t.short_ref || "?"} (#${t.number} ${t.type}) ${undFlag}  language=${t.language}  ietf=${t.language_ietf || "-"}  name=${t.name || "-"}  codec=${t.codec}`;
    });
    $("#dialog-sample-title").textContent = `MKV 轨道探查：${info.file_name}`;
    $("#dialog-sample-meta").textContent = `${info.file_path} · ${formatBytes(info.file_size)} · nlink=${info.nlink}${info.nfo_summary ? ` · NFO: ${info.nfo_summary}` : ""}`;
    $("#dialog-sample-content").textContent = lines.join("\n") || "(无轨道信息)";
    $("#dialog-sample").showModal();
  } catch (err) {
    notify(`探查轨道失败: ${err.message}`, "error");
  }
}

function renderSelectedPaths() {
  const arr = Array.from(state.selectedPaths);
  $("#selected-count").textContent = String(arr.length);
  const box = $("#selected-paths-chips");
  if (arr.length === 0) {
    box.innerHTML = `<span class="muted">请从上方勾选文件夹或 MKV 文件，或手动输入路径</span>`;
    return;
  }
  box.innerHTML = arr
    .map(
      (p) => `
      <span class="chip" title="${escapeHtml(p)}">
        <span>${escapeHtml(p)}</span>
        <button type="button" data-remove-path="${escapeHtml(p)}" aria-label="移除 ${escapeHtml(p)}">×</button>
      </span>`
    )
    .join("");
  for (const btn of $$("button[data-remove-path]", box)) {
    btn.addEventListener("click", () => {
      state.selectedPaths.delete(btn.dataset.removePath);
      renderSelectedPaths();
      const cb = $(`.fs-check[data-path="${CSS.escape(btn.dataset.removePath)}"]`);
      if (cb) cb.checked = false;
    });
  }
}

async function handleCreateTask(e) {
  e.preventDefault();
  const paths = Array.from(state.selectedPaths);
  if (paths.length === 0) {
    notify("请至少选择一个媒体目录或 MKV 文件", "warn");
    return;
  }
  const btn = $("#btn-start-scan");
  btn.disabled = true;
  try {
    const profileVal = $("#opt-profile").value;
    const payload = {
      paths,
      recursive: $("#opt-recursive").checked,
      und_only: $("#opt-und-only").checked,
      include_subtitles: $("#opt-include-subtitles").checked,
      include_audio: $("#opt-include-audio").checked,
      use_fixed_rules: $("#opt-use-fixed-rules").checked,
      use_ai: $("#opt-use-ai").checked,
      ai_audio_inference: $("#opt-ai-audio-inference").checked,
      extract_text_subtitles: true,
      skip_hardlinks: $("#opt-skip-hardlinks").checked,
      profile_id: profileVal ? Number(profileVal) : null,
      task_hint: $("#opt-task-hint").value.trim(),
    };
    const task = await api.createTask(payload);
    notify(`任务 ${task.id} 已启动，正在后台扫描与分析…`);
    state.activeTaskId = task.id;
    await loadTasksList();
    switchView("workbench");
    await loadTaskDetail(task.id);
  } catch (err) {
    notify(`创建任务失败: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
}

/* ---------------- Tasks List & Workbench ---------------- */
const TASK_STATUS_LABEL = {
  queued: ["排队中", "badge-neutral"],
  running: ["分析中…", "badge-info"],
  completed: ["待审核", "badge-ok"],
  failed: ["失败", "badge-danger"],
};

async function loadTasksList() {
  try {
    const data = await api.listTasks();
    state.tasks = data.items || [];
    renderRecentTasks();
    renderTaskSelector();
  } catch (err) {
    notify(`加载任务列表失败: ${err.message}`, "error");
  }
}

function renderRecentTasks() {
  const tbody = $("#recent-tasks-tbody");
  if (!state.tasks.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">暂无分析任务</td></tr>`;
    return;
  }
  tbody.innerHTML = state.tasks
    .map((t) => {
      const [label, cls] = TASK_STATUS_LABEL[t.status] || [t.status, "badge-neutral"];
      return `
        <tr>
          <td><code>${escapeHtml(t.id)}</code></td>
          <td><span class="badge ${cls}">${label}</span></td>
          <td>${t.processed_files} / ${t.total_files}</td>
          <td>${t.matched_files} 文件 / <strong>${t.total_proposals}</strong> 轨</td>
          <td>${t.applied_count}</td>
          <td>${formatTime(t.created_at)}</td>
          <td>
            <button type="button" class="btn btn-sm btn-primary" data-open-task="${escapeHtml(t.id)}">打开审核</button>
            <button type="button" class="btn btn-sm btn-ghost" data-del-task="${escapeHtml(t.id)}">删除</button>
          </td>
        </tr>`;
    })
    .join("");

  for (const btn of $$("[data-open-task]", tbody)) {
    btn.addEventListener("click", () => {
      state.activeTaskId = btn.dataset.openTask;
      switchView("workbench");
      loadTaskDetail(state.activeTaskId);
    });
  }
  for (const btn of $$("[data-del-task]", tbody)) {
    btn.addEventListener("click", async () => {
      const ok = await confirmAction("删除分析任务", `确定删除任务 ${btn.dataset.delTask} 记录吗？（不会影响任何媒体文件与修改历史）`, "删除");
      if (!ok) return;
      await api.deleteTask(btn.dataset.delTask);
      if (state.activeTaskId === btn.dataset.delTask) {
        state.activeTaskId = null;
        state.activeTask = null;
      }
      await loadTasksList();
      renderWorkbench();
      notify("任务已删除");
    });
  }
}

function renderTaskSelector() {
  const sel = $("#wb-task-selector");
  sel.innerHTML = `<option value="">-- 选择任务 --</option>` + state.tasks
    .map((t) => `<option value="${escapeHtml(t.id)}" ${t.id === state.activeTaskId ? "selected" : ""}>${escapeHtml(t.id)} (${t.total_proposals} 轨 · ${formatTime(t.created_at)})</option>`)
    .join("");
}

function schedulePolling(task) {
  if (state.pollTimer) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
  if (task && (task.status === "queued" || task.status === "running")) {
    state.pollTimer = setTimeout(() => {
      if (state.activeTaskId === task.id) {
        loadTaskDetail(task.id, true);
      }
    }, 1500);
  }
}

async function loadTaskDetail(taskId, silent = false) {
  if (!taskId) return;
  try {
    const detail = await api.getTask(taskId);
    state.activeTaskId = detail.id;
    state.activeTask = detail;
    renderTaskSelector();
    renderWorkbench();
    schedulePolling(detail);
    if (detail.status === "completed") {
      loadTasksList();
    }
  } catch (err) {
    if (!silent) notify(`加载任务详情失败: ${err.message}`, "error");
  }
}

function sourceBadge(source, ruleName) {
  if (source === "fixed_rule") {
    return `<span class="badge badge-rule" title="${escapeHtml(ruleName)}">固定规则</span>`;
  }
  if (source === "ai_subtitle") {
    return `<span class="badge badge-ai">AI 字幕抽样</span>`;
  }
  if (source === "ai_metadata") {
    return `<span class="badge badge-warn">AI 元数据推测</span>`;
  }
  if (source === "manual") {
    return `<span class="badge badge-ok">人工修改</span>`;
  }
  if (source === "unmatched") {
    return `<span class="badge badge-neutral">未匹配</span>`;
  }
  return `<span class="badge badge-neutral">${escapeHtml(source)}</span>`;
}

function confidenceBadge(conf, trackType, source) {
  if (trackType === "audio" && source === "ai_metadata") {
    return `<span class="badge badge-warn">音轨需复核 (${conf})</span>`;
  }
  if (conf === "high") return `<span class="badge badge-high">高置信度</span>`;
  if (conf === "medium") return `<span class="badge badge-medium">中置信度</span>`;
  return `<span class="badge badge-low">待人工确认</span>`;
}

function buildLangPresetOptions(curLang, curIetf, curName) {
  const matched = state.languages.find(
    (l) => l.language === curLang && l.language_ietf === curIetf && (!curName || l.default_name === curName)
  );
  const opts = [`<option value="">⚡ Emby 快捷语言…</option>`];
  for (const item of state.languages) {
    const sel = matched && matched.id === item.id ? "selected" : "";
    opts.push(`<option value="${escapeHtml(item.id)}" ${sel}>${escapeHtml(item.label)}</option>`);
  }
  return opts.join("");
}

function renderWorkbench() {
  const task = state.activeTask;
  const badge = $("#nav-proposal-badge");
  if (!task) {
    $("#wb-empty").hidden = false;
    $("#wb-body").hidden = true;
    badge.hidden = true;
    return;
  }

  $("#wb-empty").hidden = true;
  $("#wb-body").hidden = false;

  const [stLabel] = TASK_STATUS_LABEL[task.status] || [task.status];
  $("#wb-subtitle").textContent = `任务 ${task.id} · 创建于 ${formatTime(task.created_at)}`;
  $("#wb-stat-status").textContent = stLabel;
  $("#wb-stat-progress").textContent = `${task.processed_files} / ${task.total_files}`;
  $("#wb-stat-proposals").textContent = String(task.total_proposals);

  let approvedCount = 0;
  let pendingCount = 0;
  for (const f of task.files || []) {
    for (const p of f.proposals || []) {
      if (p.apply_status !== "applied") pendingCount++;
      if (p.approved && p.apply_status !== "applied") approvedCount++;
    }
  }
  $("#wb-stat-approved").textContent = `${approvedCount} / ${task.applied_count}`;
  badge.hidden = pendingCount === 0;
  badge.textContent = String(pendingCount);

  const progWrap = $("#wb-progress-wrap");
  if (task.status === "running" || task.status === "queued") {
    progWrap.hidden = false;
    const pct = task.total_files > 0 ? Math.round((task.processed_files / task.total_files) * 100) : 10;
    $("#wb-progress-bar").style.width = `${Math.max(8, pct)}%`;
  } else {
    progWrap.hidden = true;
  }

  // 日志
  const logs = task.logs || [];
  $("#wb-log-count").textContent = String(logs.length);
  $("#wb-logs").innerHTML = logs
    .map(
      (l) =>
        `<div class="log-line-${escapeHtml(l.level || "info")}">[${formatTime(l.ts)}] ${escapeHtml(l.message)}</div>`
    )
    .join("");

  // 文件卡片
  const container = $("#wb-files-container");
  const files = task.files || [];
  if (files.length === 0) {
    container.innerHTML = `<div class="card empty-hint">${task.status === "running" ? "正在扫描分析中，请稍候…" : "本次扫描未发现需要处理的 und 轨道。"}</div>`;
    return;
  }

  container.innerHTML = files
    .map((f) => {
      const hlBadge = f.is_hardlink
        ? `<span class="badge badge-warn">⚠ 硬链接 (nlink=${f.nlink})</span>`
        : "";
      const errBadge =
        f.status === "error" || f.status === "skipped_hardlink"
          ? `<span class="badge badge-danger">${escapeHtml(f.error_message || f.status)}</span>`
          : "";
      const nfoHtml = f.nfo_summary
        ? `<div class="nfo-line">📄 NFO 线索：${escapeHtml(f.nfo_summary)}</div>`
        : "";

      const allTracksBadges = (f.tracks || [])
        .map(
          (t) =>
            `<span class="badge badge-neutral">${t.short_ref ? `<strong>${escapeHtml(t.short_ref)}</strong> ` : ""}#${t.number} ${escapeHtml(t.type)} · ${escapeHtml(t.language)}${t.language_ietf ? `(${escapeHtml(t.language_ietf)})` : ""} ${t.name ? `「${escapeHtml(t.name)}」` : ""} · ${escapeHtml(t.codec)}</span>`
        )
        .join("");

      const rowsHtml = (f.proposals || [])
        .map((p) => {
          const applied = p.apply_status === "applied";
          const typeLabel = p.track_type === "audio" ? "🔊 音轨" : "💬 字幕";
          const shortBadge = p.track_short_ref
            ? `<span class="badge badge-info">${escapeHtml(p.track_short_ref)}</span>`
            : "";
          const sampleBtn = p.sample_text
            ? `<button type="button" class="btn btn-sm btn-ghost" data-view-sample="${p.id}">查看字幕样本</button>`
            : "";
          const statusTag =
            p.apply_status === "applied"
              ? `<span class="badge badge-ok">已写入</span>`
              : p.apply_status === "failed"
              ? `<span class="badge badge-danger" title="${escapeHtml(p.apply_message)}">写入失败</span>`
              : p.apply_status === "skipped"
              ? `<span class="badge badge-warn" title="${escapeHtml(p.apply_message)}">已跳过</span>`
              : "";

          return `
            <tr data-proposal-id="${p.id}">
              <td>
                <input type="checkbox" class="prop-approve-cb" data-pid="${p.id}" ${p.approved ? "checked" : ""} ${applied ? "disabled" : ""} aria-label="勾选轨道 #${p.track_number}">
              </td>
              <td>
                <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">${shortBadge}<strong>${typeLabel} #${p.track_number}</strong></div>
                <div class="muted">${escapeHtml(p.codec)}</div>
                <div class="muted">原: <code>${escapeHtml(p.orig_language)}</code>${p.orig_language_ietf ? ` / <code>${escapeHtml(p.orig_language_ietf)}</code>` : ""}${p.orig_name ? ` · ${escapeHtml(p.orig_name)}` : ""}</div>
              </td>
              <td>
                <div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center;">
                  ${sourceBadge(p.source, p.rule_name)}
                  ${confidenceBadge(p.confidence, p.track_type, p.source)}
                  ${statusTag}
                  ${sampleBtn}
                </div>
                <div class="reason-text">${escapeHtml(p.reason || "等待人工选择")}</div>
              </td>
              <td>
                <div class="proposal-editor-grid">
                  <select class="prop-preset-sel" data-pid="${p.id}" ${applied ? "disabled" : ""} aria-label="快捷语言预设">
                    ${buildLangPresetOptions(p.proposed_language, p.proposed_language_ietf, p.proposed_name)}
                  </select>
                  <input type="text" class="prop-lang-in" data-pid="${p.id}" value="${escapeHtml(p.proposed_language)}" placeholder="ISO(chi)" ${applied ? "disabled" : ""} aria-label="ISO 639-2 语言代码">
                  <input type="text" class="prop-ietf-in" data-pid="${p.id}" value="${escapeHtml(p.proposed_language_ietf)}" placeholder="IETF(zh-Hans)" ${applied ? "disabled" : ""} aria-label="BCP 47 IETF 代码">
                  <input type="text" class="prop-name-in" data-pid="${p.id}" value="${escapeHtml(p.proposed_name ?? "")}" placeholder="${escapeHtml(p.orig_name ? `留空保留: ${p.orig_name}` : "Emby 轨道名(可选)")}" ${applied ? "disabled" : ""} aria-label="轨道名称">
                </div>
              </td>
            </tr>`;
        })
        .join("");

      const tableSection =
        f.proposals && f.proposals.length > 0
          ? `
          <div tabindex="0" role="region" aria-label="${escapeHtml(f.file_name)} 轨道提案" class="table-wrapper">
            <table class="data-table">
              <thead>
                <tr>
                  <th style="width:42px;">选</th>
                  <th style="width:170px;">原轨道</th>
                  <th>判定来源与依据</th>
                  <th style="width:470px;">目标 Emby 标签（预设 / ISO / IETF / 轨道名）</th>
                </tr>
              </thead>
              <tbody>${rowsHtml}</tbody>
            </table>
          </div>`
          : "";

      return `
        <article class="file-card">
          <div class="file-card-head">
            <div class="file-card-title-row">
              <span class="file-title">🎬 ${escapeHtml(f.file_name)}</span>
              <span class="badge badge-neutral">${formatBytes(f.file_size)}</span>
              ${hlBadge}
              ${errBadge}
            </div>
            <div class="file-path-sub">${escapeHtml(f.file_path)}</div>
            ${nfoHtml}
            ${
              allTracksBadges
                ? `<details class="context-tracks-details"><summary>查看全部轨道上下文（${f.tracks.length} 轨）</summary><div class="context-tracks-list">${allTracksBadges}</div></details>`
                : ""
            }
          </div>
          ${tableSection}
        </article>`;
    })
    .join("");

  bindProposalRowEvents(container);
}

function findProposalInState(pid) {
  for (const f of state.activeTask?.files || []) {
    for (const p of f.proposals || []) {
      if (p.id === pid) return p;
    }
  }
  return null;
}

function bindProposalRowEvents(container) {
  for (const cb of $$(".prop-approve-cb", container)) {
    cb.addEventListener("change", async () => {
      const pid = Number(cb.dataset.pid);
      try {
        const updated = await api.updateProposal(pid, { approved: cb.checked });
        const target = findProposalInState(pid);
        if (target) Object.assign(target, updated);
        renderWorkbench();
      } catch (err) {
        notify(`更新勾选失败: ${err.message}`, "error");
        cb.checked = !cb.checked;
      }
    });
  }

  for (const sel of $$(".prop-preset-sel", container)) {
    sel.addEventListener("change", async () => {
      const pid = Number(sel.dataset.pid);
      const preset = state.languages.find((l) => l.id === sel.value);
      if (!preset) return;
      const currentProp = findProposalInState(pid);
      const preserveOrig = state.settings?.preserve_existing_track_name !== false;
      const keepName =
        preserveOrig && currentProp && (currentProp.orig_name || "").trim()
          ? (currentProp.proposed_name ?? null)
          : preset.default_name;
      try {
        const updated = await api.updateProposal(pid, {
          proposed_language: preset.language,
          proposed_language_ietf: preset.language_ietf,
          proposed_name: keepName,
          approved: true,
        });
        const target = findProposalInState(pid);
        if (target) Object.assign(target, updated);
        renderWorkbench();
      } catch (err) {
        notify(`应用快捷语言失败: ${err.message}`, "error");
      }
    });
  }

  const saveTextInputs = async (pid) => {
    const row = $(`tr[data-proposal-id="${pid}"]`, container);
    if (!row) return;
    const lang = $(".prop-lang-in", row).value.trim();
    const ietf = $(".prop-ietf-in", row).value.trim();
    const name = $(".prop-name-in", row).value.trim();
    try {
      const updated = await api.updateProposal(pid, {
        proposed_language: lang,
        proposed_language_ietf: ietf,
        proposed_name: name || null,
        approved: Boolean(lang),
      });
      const target = findProposalInState(pid);
      if (target) Object.assign(target, updated);
      renderWorkbench();
    } catch (err) {
      notify(`保存修改失败: ${err.message}`, "error");
    }
  };

  for (const inp of $$(".prop-lang-in, .prop-ietf-in, .prop-name-in", container)) {
    inp.addEventListener("change", () => saveTextInputs(Number(inp.dataset.pid)));
  }

  for (const btn of $$("[data-view-sample]", container)) {
    btn.addEventListener("click", () => {
      const p = findProposalInState(Number(btn.dataset.viewSample));
      if (!p) return;
      $("#dialog-sample-title").textContent = "文本字幕抽样预览";
      $("#dialog-sample-meta").textContent = `轨道 #${p.track_number} (${p.codec}) · ${p.file_path}`;
      $("#dialog-sample-content").textContent = p.sample_text || "(无内容)";
      $("#dialog-sample").showModal();
    });
  }
}

async function openDryRunDialog(showConfirmBtn = true) {
  if (!state.activeTaskId) return;
  try {
    const plan = await api.dryRunTask(state.activeTaskId, {});
    state.lastDryRun = plan;
    if (!plan.items || plan.items.length === 0) {
      notify("没有已勾选且已填写目标语言的待写入提案", "warn");
      return;
    }
    const hasHardlink = plan.items.some((i) => i.is_hardlink);
    $("#dialog-apply-title").textContent = showConfirmBtn
      ? "确认写入 MKV 语言标签"
      : "Dry-Run 命令预览（不会修改文件）";
    $("#dialog-apply-summary").textContent = `即将对 ${plan.total_files} 个 MKV 文件执行 mkvpropedit 原位无损修改（执行前自动保存快照，支持随时回滚）：`;
    $("#dialog-apply-hardlink-box").hidden = !hasHardlink;
    $("#opt-break-hardlinks").checked = false;
    $("#btn-confirm-apply").hidden = !showConfirmBtn;

    $("#dialog-apply-commands").innerHTML = plan.items
      .map(
        (item) => `
        <div class="cmd-item">
          <div class="cmd-item-head">
            <span>🎬 ${escapeHtml(item.file_name)}（${item.proposal_ids.length} 条轨道）</span>
            ${item.is_hardlink ? `<span class="badge badge-warn">硬链接 nlink=${item.nlink}</span>` : ""}
          </div>
          <pre class="code-block">${escapeHtml(item.command_shell)}</pre>
        </div>`
      )
      .join("");

    $("#dialog-apply").showModal();
  } catch (err) {
    notify(`生成预览失败: ${err.message}`, "error");
  }
}

async function handleConfirmApply() {
  if (!state.activeTaskId) return;
  const btn = $("#btn-confirm-apply");
  btn.disabled = true;
  btn.textContent = "正在写入…";
  try {
    const res = await api.applyTask(state.activeTaskId, {
      break_hardlinks: $("#opt-break-hardlinks").checked,
    });
    $("#dialog-apply").close();
    const parts = [`成功写入 ${res.applied_proposals} 条轨道`];
    if (res.skipped_hardlinks) parts.push(`跳过硬链接 ${res.skipped_hardlinks} 个`);
    if (res.failed_files) parts.push(`失败 ${res.failed_files} 个`);
    notify(parts.join("，"), res.failed_files ? "warn" : "info", 6000);
    await loadTaskDetail(state.activeTaskId);
    await loadTasksList();
  } catch (err) {
    notify(`执行写入失败: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "确认并执行 mkvpropedit";
  }
}

/* ---------------- Fixed Rules ---------------- */
async function loadFixedRules() {
  try {
    const data = await api.listFixedRules();
    state.fixedRules = data.items || [];
    renderFixedRules();
  } catch (err) {
    notify(`加载固定规则失败: ${err.message}`, "error");
  }
}

function renderFixedRules() {
  const tbody = $("#fixed-rules-tbody");
  if (!state.fixedRules.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">暂无固定规则</td></tr>`;
    return;
  }
  const fieldMap = {
    track_name: "轨道名",
    language_ietf: "原 IETF",
    file_name: "文件名",
    file_path: "路径",
    codec: "编码",
    any: "任意字段",
  };
  tbody.innerHTML = state.fixedRules
    .map((r) => {
      const actions = r.actions && r.actions.length
        ? r.actions
        : [{ selector: "*", language: r.target_language, language_ietf: r.target_language_ietf, name: r.target_name }];
      const actionsHtml = actions
        .map(
          (a) => `
          <div class="rule-action-line">
            <span class="badge badge-info">${escapeHtml(a.selector || "*")}</span>
            <span>→</span>
            <code>${escapeHtml(a.language)}</code>${a.language_ietf ? ` / <code>${escapeHtml(a.language_ietf)}</code>` : ""}
            ${a.name ? `<span class="muted">「${escapeHtml(a.name)}」</span>` : ""}
          </div>`
        )
        .join("");

      return `
      <tr>
        <td><input type="checkbox" class="rule-toggle-cb" data-rid="${r.id}" ${r.enabled ? "checked" : ""} aria-label="启用 ${escapeHtml(r.name)}"></td>
        <td><strong>${r.priority}</strong></td>
        <td>
          <div><strong>${escapeHtml(r.name)}</strong></div>
          <div class="muted">${escapeHtml(r.notes || "")}</div>
        </td>
        <td>
          <div><span class="badge badge-neutral">${fieldMap[r.match_field] || r.match_field} · ${escapeHtml(r.match_mode)}</span></div>
          <code style="font-size:12px;word-break:break-all;">${escapeHtml(r.pattern)}</code>
        </td>
        <td><div class="rule-actions-preview">${actionsHtml}</div></td>
        <td>${r.auto_approve ? `<span class="badge badge-ok">自动勾选</span>` : `<span class="badge badge-neutral">需手动勾</span>`}</td>
        <td>
          <button type="button" class="btn btn-sm btn-secondary" data-edit-rule="${r.id}">编辑</button>
          <button type="button" class="btn btn-sm btn-ghost" data-del-rule="${r.id}">删除</button>
        </td>
      </tr>`;
    })
    .join("");

  for (const cb of $$(".rule-toggle-cb", tbody)) {
    cb.addEventListener("change", async () => {
      try {
        await api.updateFixedRule(Number(cb.dataset.rid), { enabled: cb.checked });
        notify("规则状态已更新");
      } catch (err) {
        notify(`更新失败: ${err.message}`, "error");
        cb.checked = !cb.checked;
      }
    });
  }
  for (const btn of $$("[data-edit-rule]", tbody)) {
    btn.addEventListener("click", () => {
      const rule = state.fixedRules.find((x) => x.id === Number(btn.dataset.editRule));
      if (rule) openRuleDialog(rule);
    });
  }
  for (const btn of $$("[data-del-rule]", tbody)) {
    btn.addEventListener("click", async () => {
      const ok = await confirmAction("删除固定规则", "确定删除这条固定规则吗？", "删除");
      if (!ok) return;
      await api.deleteFixedRule(Number(btn.dataset.delRule));
      notify("规则已删除");
      loadFixedRules();
    });
  }
}

function appendRuleActionRow(action = {}) {
  const list = $("#rule-actions-list");
  const row = document.createElement("div");
  row.className = "rule-action-row";
  const presetOpts =
    `<option value="">⚡ Emby 快捷…</option>` +
    state.languages
      .map((l) => `<option value="${escapeHtml(l.id)}">${escapeHtml(l.label)}</option>`)
      .join("");

  row.innerHTML = `
    <input type="text" class="ra-selector" list="selector-datalist" value="${escapeHtml(action.selector || "a1")}" placeholder="a1/s1/s2" required aria-label="轨道选择器">
    <select class="ra-preset" aria-label="Emby 快捷语言">${presetOpts}</select>
    <input type="text" class="ra-lang" value="${escapeHtml(action.language || "")}" placeholder="zh / chi / yue" required aria-label="语言代码">
    <input type="text" class="ra-ietf" value="${escapeHtml(action.language_ietf || "")}" placeholder="zh-Hans (可选)" aria-label="BCP 47 代码">
    <input type="text" class="ra-name" value="${escapeHtml(action.name ?? "")}" placeholder="轨道名 (可选)" aria-label="轨道名">
    <button type="button" class="btn btn-sm btn-ghost ra-remove" title="删除此条映射" aria-label="删除此条映射">✕</button>
  `;

  $(".ra-preset", row).addEventListener("change", (e) => {
    const preset = state.languages.find((l) => l.id === e.target.value);
    if (!preset) return;
    $(".ra-lang", row).value = preset.language;
    $(".ra-ietf", row).value = preset.language_ietf;
    $(".ra-name", row).value = preset.default_name;
  });

  $(".ra-remove", row).addEventListener("click", () => {
    if ($$(".rule-action-row", list).length <= 1) {
      notify("至少需要保留一条轨道映射", "warn");
      return;
    }
    row.remove();
  });

  list.appendChild(row);
}

function openRuleDialog(rule = null) {
  $("#dialog-rule-title").textContent = rule ? "编辑固定规则" : "新增固定规则";
  $("#rule-id").value = rule ? String(rule.id) : "";
  $("#rule-name").value = rule?.name || "";
  $("#rule-priority").value = String(rule?.priority ?? 20);
  $("#rule-match-field").value = rule?.match_field || "file_name";
  $("#rule-match-mode").value = rule?.match_mode || "contains";
  $("#rule-pattern").value = rule?.pattern || "";
  $("#rule-enabled").checked = rule ? rule.enabled : true;
  $("#rule-case-sensitive").checked = rule ? rule.case_sensitive : false;
  $("#rule-auto-approve").checked = rule ? rule.auto_approve : true;
  $("#rule-notes").value = rule?.notes || "";

  const list = $("#rule-actions-list");
  list.innerHTML = "";
  const actions =
    rule?.actions && rule.actions.length
      ? rule.actions
      : rule?.target_language
      ? [
          {
            selector: "*",
            language: rule.target_language,
            language_ietf: rule.target_language_ietf || "",
            name: rule.target_name || "",
          },
        ]
      : [
          { selector: "a1", language: "chi", language_ietf: "zh-CN", name: "国语" },
          { selector: "s1", language: "chi", language_ietf: "zh-Hans", name: "简体中文" },
          { selector: "s2", language: "chi", language_ietf: "zh-Hant", name: "繁体中文" },
        ];
  for (const act of actions) appendRuleActionRow(act);
  $("#dialog-rule").showModal();
}

async function handleSaveRule(e) {
  e.preventDefault();
  const id = $("#rule-id").value;
  const rows = $$("#rule-actions-list .rule-action-row");
  const actions = rows
    .map((row) => ({
      selector: $(".ra-selector", row).value.trim(),
      language: $(".ra-lang", row).value.trim(),
      language_ietf: $(".ra-ietf", row).value.trim(),
      name: $(".ra-name", row).value.trim() || null,
    }))
    .filter((a) => a.selector && (a.language || a.language_ietf));

  if (actions.length === 0) {
    notify("请至少填写一条有效的轨道映射", "warn");
    return;
  }

  const payload = {
    name: $("#rule-name").value.trim(),
    priority: Number($("#rule-priority").value) || 20,
    track_type: "all",
    match_field: $("#rule-match-field").value,
    match_mode: $("#rule-match-mode").value,
    pattern: $("#rule-pattern").value.trim(),
    actions,
    enabled: $("#rule-enabled").checked,
    case_sensitive: $("#rule-case-sensitive").checked,
    auto_approve: $("#rule-auto-approve").checked,
    notes: $("#rule-notes").value.trim(),
  };
  try {
    if (id) await api.updateFixedRule(Number(id), payload);
    else await api.createFixedRule(payload);
    $("#dialog-rule").close();
    notify("固定规则已保存");
    loadFixedRules();
  } catch (err) {
    notify(`保存失败: ${err.message}`, "error");
  }
}

async function handleTestFixedRules(e) {
  e.preventDefault();
  const box = $("#rule-test-result");
  const filePath = $("#test-file-path").value.trim();
  const trackName = $("#test-track-name").value.trim();
  const simulatedTracks = [
    { selector: "a1", track_type: "audio", type_index: 1, number: 2, track_name: trackName },
    { selector: "a2", track_type: "audio", type_index: 2, number: 3, track_name: trackName },
    { selector: "s1", track_type: "subtitles", type_index: 1, number: 4, track_name: trackName },
    { selector: "s2", track_type: "subtitles", type_index: 2, number: 5, track_name: trackName },
    { selector: "s3", track_type: "subtitles", type_index: 3, number: 6, track_name: trackName },
  ];
  try {
    const res = await api.testFixedRules({
      file_path: filePath,
      track_name: trackName,
      tracks: simulatedTracks,
    });
    box.hidden = false;
    box.className = `test-result ${res.matched ? "is-ok" : ""}`;
    const cards = (res.tracks || [])
      .map((t) => {
        if (t.matched && t.result) {
          const r = t.result;
          return `
            <div class="test-track-card is-hit">
              <div><span class="badge badge-info">${escapeHtml(t.selector)}</span> <strong>✅ ${escapeHtml(r.rule_name)}</strong></div>
              <div>→ <code>${escapeHtml(r.proposed_language)}</code>${r.proposed_language_ietf ? ` / <code>${escapeHtml(r.proposed_language_ietf)}</code>` : ""}${r.proposed_name ? ` 「${escapeHtml(r.proposed_name)}」` : ""}</div>
            </div>`;
        }
        return `
          <div class="test-track-card">
            <div><span class="badge badge-neutral">${escapeHtml(t.selector)}</span> <span class="muted">未命中（转 AI / 人工）</span></div>
          </div>`;
      })
      .join("");
    box.innerHTML = `
      <div>${res.matched ? "✅ 已模拟该文件各轨道的固定规则命中结果：" : "⚪ 该文件下 a1/a2/s1/s2/s3 均未命中启用中的固定规则："}</div>
      <div class="test-tracks-grid">${cards}</div>`;
  } catch (err) {
    notify(`测试失败: ${err.message}`, "error");
  }
}

/* ---------------- Prompt Profiles ---------------- */
async function loadProfiles() {
  try {
    const [profData, setData] = await Promise.all([api.listProfiles(), api.getSettings()]);
    state.profiles = profData.items || [];
    state.settings = setData;
    $("#global-prompt-textarea").value = setData.global_prompt || "";
    renderProfileDropdown();
    renderProfilesGrid();
  } catch (err) {
    notify(`加载提示词预设失败: ${err.message}`, "error");
  }
}

function renderProfileDropdown() {
  const sel = $("#opt-profile");
  sel.innerHTML = state.profiles
    .map(
      (p) =>
        `<option value="${p.id}" ${p.is_default ? "selected" : ""}>${escapeHtml(p.name)}${p.is_default ? " (默认)" : ""}</option>`
    )
    .join("");
}

function renderProfilesGrid() {
  const grid = $("#profiles-grid");
  grid.innerHTML = state.profiles
    .map(
      (p) => `
      <article class="card profile-card">
        <div class="card-header" style="margin-bottom:0;">
          <h2>${escapeHtml(p.name)}</h2>
          ${p.is_default ? `<span class="badge badge-ok">默认预设</span>` : ""}
        </div>
        <div class="muted">${escapeHtml(p.description || "无简介")}</div>
        <div class="profile-preview">${escapeHtml(p.prompt_text)}</div>
        <div class="form-footer">
          <button type="button" class="btn btn-sm btn-secondary" data-edit-profile="${p.id}">编辑</button>
          <button type="button" class="btn btn-sm btn-ghost" data-del-profile="${p.id}">删除</button>
        </div>
      </article>`
    )
    .join("");

  for (const btn of $$("[data-edit-profile]", grid)) {
    btn.addEventListener("click", () => {
      const prof = state.profiles.find((x) => x.id === Number(btn.dataset.editProfile));
      if (prof) openProfileDialog(prof);
    });
  }
  for (const btn of $$("[data-del-profile]", grid)) {
    btn.addEventListener("click", async () => {
      const ok = await confirmAction("删除场景预设", "确定删除这个 AI 场景预设吗？", "删除");
      if (!ok) return;
      await api.deleteProfile(Number(btn.dataset.delProfile));
      notify("预设已删除");
      loadProfiles();
    });
  }
}

function openProfileDialog(prof = null) {
  $("#dialog-profile-title").textContent = prof ? "编辑 AI 场景预设" : "新增 AI 场景预设";
  $("#profile-id").value = prof ? String(prof.id) : "";
  $("#profile-name").value = prof?.name || "";
  $("#profile-desc").value = prof?.description || "";
  $("#profile-text").value = prof?.prompt_text || "";
  $("#profile-is-default").checked = Boolean(prof?.is_default);
  $("#dialog-profile").showModal();
}

async function handleSaveProfile(e) {
  e.preventDefault();
  const id = $("#profile-id").value;
  const payload = {
    name: $("#profile-name").value.trim(),
    description: $("#profile-desc").value.trim(),
    prompt_text: $("#profile-text").value.trim(),
    is_default: $("#profile-is-default").checked,
  };
  try {
    if (id) await api.updateProfile(Number(id), payload);
    else await api.createProfile(payload);
    $("#dialog-profile").close();
    notify("AI 场景预设已保存");
    loadProfiles();
  } catch (err) {
    notify(`保存预设失败: ${err.message}`, "error");
  }
}

/* ---------------- History & Rollback ---------------- */
async function loadHistory() {
  try {
    const data = await api.listHistory();
    const items = data.items || [];
    const tbody = $("#history-tbody");
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="empty-cell">暂无修改记录</td></tr>`;
      return;
    }
    tbody.innerHTML = items
      .map((rec) => {
        const changesSummary = (rec.after_changes || [])
          .map(
            (c) =>
              `#${c.track_number} → <code>${escapeHtml(c.language)}</code>${c.language_ietf ? `(${escapeHtml(c.language_ietf)})` : ""}${c.name ? ` 「${escapeHtml(c.name)}」` : ""}`
          )
          .join("<br>");
        const statusMap = {
          applied: ["已应用", "badge-ok"],
          rolled_back: ["已回滚", "badge-neutral"],
          failed: ["失败", "badge-danger"],
          rollback_failed: ["回滚失败", "badge-danger"],
        };
        const [stLabel, stCls] = statusMap[rec.status] || [rec.status, "badge-neutral"];
        const canRollback = rec.status === "applied" || rec.status === "rollback_failed";
        return `
          <tr>
            <td>${formatTime(rec.applied_at)}</td>
            <td>
              <div><strong>${escapeHtml(rec.file_name)}</strong> ${rec.broke_hardlink ? `<span class="badge badge-warn">已打破硬链接</span>` : ""}</div>
              <div class="muted" style="word-break:break-all;">${escapeHtml(rec.file_path)}</div>
            </td>
            <td>${changesSummary || "-"}</td>
            <td>
              <span class="badge ${stCls}">${stLabel}</span>
              ${rec.error_message ? `<div class="muted">${escapeHtml(rec.error_message)}</div>` : ""}
            </td>
            <td>
              <button type="button" class="btn btn-sm btn-secondary" data-rollback-id="${rec.id}" ${canRollback ? "" : "disabled"}>一键回滚</button>
            </td>
          </tr>`;
      })
      .join("");

    for (const btn of $$("[data-rollback-id]", tbody)) {
      btn.addEventListener("click", async () => {
        const ok = await confirmAction(
          "确认回滚 MKV 标签",
          "将使用保存的变更前快照，通过 mkvpropedit 恢复该文件对应轨道的原始语言与名称，是否继续？",
          "确认回滚"
        );
        if (!ok) return;
        try {
          const res = await api.rollbackHistory(Number(btn.dataset.rollbackId));
          notify(res.message || "回滚完成", res.ok ? "info" : "error");
          loadHistory();
        } catch (err) {
          notify(`回滚失败: ${err.message}`, "error");
        }
      });
    }
  } catch (err) {
    notify(`加载历史记录失败: ${err.message}`, "error");
  }
}

/* ---------------- Settings ---------------- */
async function loadSettings() {
  try {
    const s = await api.getSettings();
    state.settings = s;
    $("#set-base-url").value = s.openai_base_url || "";
    $("#set-api-key").value = "";
    $("#set-key-hint").textContent = s.openai_api_key_configured
      ? `（已配置：${s.openai_api_key_masked}）`
      : "（未配置）";
    $("#set-model").value = s.openai_model || "";
    $("#set-temperature").value = String(s.openai_temperature ?? 0.1);
    $("#set-timeout").value = String(s.openai_timeout ?? 60);
    $("#set-concurrency").value = String(s.max_concurrency ?? 3);
    $("#set-sub-lines").value = String(s.subtitle_sample_lines ?? 24);
    $("#set-allow-ai-audio").checked = Boolean(s.allow_ai_audio_inference);
    $("#set-skip-hardlinks").checked = Boolean(s.skip_hardlinks_default);
    $("#set-preserve-orig-name").checked = s.preserve_existing_track_name !== false;
    $("#opt-ai-audio-inference").checked = Boolean(s.allow_ai_audio_inference);
    $("#opt-skip-hardlinks").checked = Boolean(s.skip_hardlinks_default);
    syncEmbyConfigFromSettings();
    syncThemeRadios();
  } catch (err) {
    notify(`加载设置失败: ${err.message}`, "error");
  }
}

/* ---------------- Emby DB Read-Only Und Detector ---------------- */
function appendEmbyMappingRow(fromVal = "", toVal = "") {
  const list = $("#emby-mappings-list");
  const row = document.createElement("div");
  row.className = "emby-map-row";
  row.innerHTML = `
    <input type="text" class="emby-map-from" value="${escapeHtml(fromVal)}" placeholder="Emby 内路径前缀，如 /data/media" aria-label="Emby 原路径前缀">
    <span class="emby-map-arrow" aria-hidden="true">→</span>
    <input type="text" class="emby-map-to" value="${escapeHtml(toVal)}" placeholder="本容器路径前缀，如 /media" aria-label="本容器路径前缀">
    <button type="button" class="btn btn-sm btn-ghost emby-map-del" title="删除映射" aria-label="删除映射">✕</button>
  `;
  $(".emby-map-del", row).addEventListener("click", () => row.remove());
  list.appendChild(row);
}

function collectEmbyMappings() {
  return $$("#emby-mappings-list .emby-map-row")
    .map((row) => ({
      from: $(".emby-map-from", row).value.trim(),
      to: $(".emby-map-to", row).value.trim(),
    }))
    .filter((m) => m.from && m.to);
}

function syncEmbyConfigFromSettings() {
  const s = state.settings;
  if (!s) return;
  $("#emby-db-path").value = s.emby_db_path || "/emby-data/library.db";
  $("#emby-opt-no-ext").checked = s.emby_exclude_external_subtitles !== false;
  $("#emby-opt-explicit-und").checked = s.emby_include_explicit_und !== false;
  const list = $("#emby-mappings-list");
  list.innerHTML = "";
  const maps = s.emby_path_mappings || [];
  if (maps.length === 0) {
    appendEmbyMappingRow("", "");
  } else {
    for (const m of maps) appendEmbyMappingRow(m.from || "", m.to || "");
  }
}

async function handleSaveEmbyConfig() {
  const payload = {
    emby_db_path: $("#emby-db-path").value.trim(),
    emby_path_mappings: collectEmbyMappings(),
    emby_exclude_external_subtitles: $("#emby-opt-no-ext").checked,
    emby_include_explicit_und: $("#emby-opt-explicit-und").checked,
  };
  try {
    state.settings = await api.updateSettings(payload);
    notify("Emby 数据库配置已保存");
  } catch (err) {
    notify(`保存配置失败: ${err.message}`, "error");
  }
}

async function handleTestEmbyDb() {
  const box = $("#emby-status-result");
  box.hidden = false;
  box.className = "test-result";
  box.textContent = "正在通过只读快照检测 Emby 数据库…";
  try {
    const res = await api.getEmbyStatus($("#emby-db-path").value.trim());
    box.className = `test-result ${res.ok ? "is-ok" : "is-err"}`;
    const extra = res.ok
      ? ` · 文件大小 ${formatBytes(res.file_size)}${res.wal_detected ? " · 已检测到 WAL 日志（自动同步读取）" : ""}`
      : "";
    box.textContent = `${res.ok ? "✅" : "❌"} ${res.message}${extra}`;
  } catch (err) {
    box.className = "test-result is-err";
    box.textContent = `❌ ${err.message}`;
  }
}

async function handleScanEmbyDb() {
  const btn = $("#btn-emby-scan");
  btn.disabled = true;
  btn.textContent = "正在只读拉取…";
  try {
    const payload = {
      db_path: $("#emby-db-path").value.trim(),
      path_mappings: collectEmbyMappings(),
      include_audio: $("#emby-opt-audio").checked,
      include_subtitles: $("#emby-opt-sub").checked,
      mkv_only: $("#emby-opt-mkv").checked,
      exclude_external_subtitles: $("#emby-opt-no-ext").checked,
      include_explicit_und: $("#emby-opt-explicit-und").checked,
    };
    const data = await api.scanEmbyDb(payload);
    state.embyScanData = data;
    state.embySelectedPaths.clear();
    // 默认自动勾选本地可处理且非硬链接的文件，方便一键送审
    for (const item of data.items || []) {
      if (item.can_process && !item.is_hardlink) {
        state.embySelectedPaths.add(item.local_path);
      }
    }
    const navBadge = $("#nav-emby-badge");
    navBadge.hidden = !data.total_files;
    navBadge.textContent = String(data.total_files);

    renderEmbyScanResults();
    notify(`Emby 只读检测完成：共发现 ${data.total_files} 个含未标记语言轨道的 MKV`);
  } catch (err) {
    notify(`拉取 Emby 数据库失败: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "立即拉取 Und MKV";
  }
}

function getFilteredEmbyItems() {
  const items = state.embyScanData?.items || [];
  const fType = $("#emby-filter-type").value;
  const kw = $("#emby-filter-keyword").value.trim().toLowerCase();
  return items.filter((item) => {
    if (fType === "audio" && !item.has_und_audio) return false;
    if (fType === "subtitles" && !item.has_und_subtitle) return false;
    if (fType === "processable" && !item.can_process) return false;
    if (fType === "unreachable" && item.can_process) return false;
    if (kw) {
      const hay = `${item.file_name} ${item.emby_path} ${item.local_path}`.toLowerCase();
      if (!hay.includes(kw)) return false;
    }
    return true;
  });
}

function renderEmbyScanResults() {
  const data = state.embyScanData;
  const sec = $("#emby-results-section");
  if (!data) {
    sec.hidden = true;
    return;
  }
  sec.hidden = false;
  $("#emby-stat-total").textContent = String(data.total_files);
  $("#emby-stat-audio").textContent = String(data.audio_files);
  $("#emby-stat-sub").textContent = String(data.subtitle_files);
  $("#emby-stat-ready").textContent = `${data.processable_files} / ${data.unreachable_files}`;
  $("#emby-selected-count").textContent = String(state.embySelectedPaths.size);

  const filtered = getFilteredEmbyItems();
  const tbody = $("#emby-results-tbody");
  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="empty-cell">当前筛选条件下没有匹配文件</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((item) => {
      const checked = state.embySelectedPaths.has(item.local_path) ? "checked" : "";
      const mappedDiff = item.local_path !== item.emby_path;
      const audioBadges = (item.audio_streams || [])
        .map(
          (s) =>
            `<span class="badge badge-warn">🔊 音轨${s.stream_index != null ? ` #${s.stream_index}` : ""} · ${escapeHtml(s.codec || "?")} (${escapeHtml(s.language)})</span>`
        )
        .join(" ");
      const subBadges = (item.subtitle_streams || [])
        .map(
          (s) =>
            `<span class="badge badge-ai">💬 字幕${s.stream_index != null ? ` #${s.stream_index}` : ""} · ${escapeHtml(s.codec || "?")} (${escapeHtml(s.language)})</span>`
        )
        .join(" ");

      let reachHtml = "";
      if (item.can_process) {
        reachHtml = item.is_hardlink
          ? `<span class="badge badge-warn">⚠ 硬链接 (nlink=${item.nlink})</span>`
          : `<span class="badge badge-ok">✅ 可处理 (${formatBytes(item.file_size)})</span>`;
      } else if (!item.exists) {
        reachHtml = `<span class="badge badge-danger" title="请检查 Emby 到本容器的路径映射">❌ 本地未找到</span>`;
      } else {
        reachHtml = `<span class="badge badge-danger" title="路径不在 MEDIA_ROOTS 允许范围内">🔒 未挂载授权</span>`;
      }

      return `
        <tr>
          <td>
            <input type="checkbox" class="emby-row-cb" data-local-path="${escapeHtml(item.local_path)}" ${checked} ${item.can_process ? "" : "disabled"} aria-label="选择 ${escapeHtml(item.file_name)}">
          </td>
          <td>
            <div><strong>🎬 ${escapeHtml(item.file_name)}</strong></div>
            <div class="muted" style="word-break:break-all;">Emby: <code>${escapeHtml(item.emby_path)}</code></div>
            ${mappedDiff ? `<div class="muted" style="word-break:break-all;">映射: <code>${escapeHtml(item.local_path)}</code></div>` : ""}
          </td>
          <td>
            <div style="display:flex;flex-wrap:wrap;gap:4px;">${audioBadges}${subBadges}</div>
          </td>
          <td>${reachHtml}</td>
        </tr>`;
    })
    .join("");

  for (const cb of $$(".emby-row-cb", tbody)) {
    cb.addEventListener("change", () => {
      const lp = cb.dataset.localPath;
      if (cb.checked) state.embySelectedPaths.add(lp);
      else state.embySelectedPaths.delete(lp);
      $("#emby-selected-count").textContent = String(state.embySelectedPaths.size);
    });
  }
}

function handleEmbyImportToScan() {
  const paths = Array.from(state.embySelectedPaths);
  if (!paths.length) {
    notify("请先勾选至少一个本地可处理的 MKV 文件", "warn");
    return;
  }
  state.selectedPaths = new Set(paths);
  renderSelectedPaths();
  switchView("scan");
  notify(`已将 ${paths.length} 个 MKV 文件导入「扫描与新建任务」，可按需调整预设与提示词后启动`);
}

async function handleEmbyDirectAnalyze() {
  const paths = Array.from(state.embySelectedPaths);
  if (!paths.length) {
    notify("请先勾选至少一个本地可处理的 MKV 文件", "warn");
    return;
  }
  const btn = $("#btn-emby-direct-analyze");
  btn.disabled = true;
  try {
    const profileVal = $("#opt-profile").value;
    const task = await api.createTask({
      paths,
      recursive: false,
      und_only: true,
      include_audio: $("#emby-opt-audio").checked,
      include_subtitles: $("#emby-opt-sub").checked,
      use_fixed_rules: true,
      use_ai: true,
      ai_audio_inference: Boolean(state.settings?.allow_ai_audio_inference ?? true),
      extract_text_subtitles: true,
      skip_hardlinks: Boolean(state.settings?.skip_hardlinks_default ?? true),
      profile_id: profileVal ? Number(profileVal) : null,
      task_hint: "",
    });
    notify(`已为 ${paths.length} 个 Emby 检测文件创建分析任务 ${task.id}`);
    state.activeTaskId = task.id;
    await loadTasksList();
    switchView("workbench");
    await loadTaskDetail(task.id);
  } catch (err) {
    notify(`创建分析任务失败: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
}

async function handleSaveSettings(e) {
  e.preventDefault();
  const payload = {
    openai_base_url: $("#set-base-url").value.trim(),
    openai_api_key: $("#set-api-key").value.trim(),
    openai_model: $("#set-model").value.trim(),
    openai_temperature: Number($("#set-temperature").value),
    openai_timeout: Number($("#set-timeout").value),
    max_concurrency: Number($("#set-concurrency").value),
    subtitle_sample_lines: Number($("#set-sub-lines").value),
    allow_ai_audio_inference: $("#set-allow-ai-audio").checked,
    skip_hardlinks_default: $("#set-skip-hardlinks").checked,
    preserve_existing_track_name: $("#set-preserve-orig-name").checked,
  };
  try {
    await api.updateSettings(payload);
    notify("系统设置已保存");
    loadSettings();
  } catch (err) {
    notify(`保存设置失败: ${err.message}`, "error");
  }
}

async function handleTestOpenAI() {
  const box = $("#openai-test-result");
  box.hidden = false;
  box.className = "test-result";
  box.textContent = "正在连接测试，请稍候…";
  try {
    const res = await api.testOpenAI({
      openai_base_url: $("#set-base-url").value.trim(),
      openai_api_key: $("#set-api-key").value.trim() || undefined,
      openai_model: $("#set-model").value.trim(),
      openai_timeout: Number($("#set-timeout").value) || 20,
    });
    box.className = `test-result ${res.ok ? "is-ok" : "is-err"}`;
    box.textContent = `${res.ok ? "✅" : "❌"} ${res.message}`;
  } catch (err) {
    box.className = "test-result is-err";
    box.textContent = `❌ ${err.message}`;
  }
}

async function handleFetchModels() {
  const btn = $("#btn-fetch-models");
  btn.disabled = true;
  try {
    const data = await api.fetchOpenAIModels({
      openai_base_url: $("#set-base-url").value.trim(),
      openai_api_key: $("#set-api-key").value.trim() || undefined,
    });
    const list = $("#openai-models-datalist");
    list.innerHTML = (data.items || []).map((m) => `<option value="${escapeHtml(m)}"></option>`).join("");
    notify(`已拉取 ${data.items.length} 个模型，可在输入框下拉选择`);
  } catch (err) {
    notify(`拉取模型失败: ${err.message}`, "error");
  } finally {
    btn.disabled = false;
  }
}

/* ---------------- Init & Event Wiring ---------------- */
async function init() {
  setupDialogLightDismissFallback();
  syncThemeRadios();

  for (const btn of $$(".nav-item")) {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  }
  for (const btn of $$("[data-jump-view]")) {
    btn.addEventListener("click", () => switchView(btn.dataset.jumpView));
  }
  for (const btn of $$("[data-close-dialog]")) {
    btn.addEventListener("click", () => $(`#${btn.dataset.closeDialog}`)?.close());
  }
  for (const radio of $$('input[name="theme-mode"]')) {
    radio.addEventListener("change", () => applyThemePreference(radio.value));
  }
  window.addEventListener("storage", (e) => {
    if (e.key === "color-scheme") {
      applyThemePreference(e.newValue || "system");
      syncThemeRadios();
    }
  });

  // 扫描与文件浏览器事件
  $("#btn-fs-roots").addEventListener("click", () => browsePath(""));
  $("#btn-fs-up").addEventListener("click", () => browsePath(state.fsParentPath || ""));
  $("#btn-clear-selected").addEventListener("click", () => {
    state.selectedPaths.clear();
    renderSelectedPaths();
    browsePath(state.fsCurrentPath);
  });
  $("#btn-add-manual-path").addEventListener("click", () => {
    const val = $("#manual-path-input").value.trim();
    if (!val) return;
    state.selectedPaths.add(val);
    $("#manual-path-input").value = "";
    renderSelectedPaths();
  });
  $("#btn-refresh-scan").addEventListener("click", () => {
    browsePath(state.fsCurrentPath);
    loadTasksList();
  });
  $("#create-task-form").addEventListener("submit", handleCreateTask);

  // 工作台事件
  $("#wb-task-selector").addEventListener("change", (e) => {
    if (e.target.value) loadTaskDetail(e.target.value);
  });
  $("#btn-wb-refresh").addEventListener("click", () => {
    if (state.activeTaskId) loadTaskDetail(state.activeTaskId);
  });
  for (const btn of $$("[data-batch-mode]")) {
    btn.addEventListener("click", async () => {
      if (!state.activeTaskId) return;
      try {
        await api.batchApprove(state.activeTaskId, btn.dataset.batchMode);
        await loadTaskDetail(state.activeTaskId);
      } catch (err) {
        notify(`批量操作失败: ${err.message}`, "error");
      }
    });
  }
  $("#btn-dry-run").addEventListener("click", () => openDryRunDialog(false));
  $("#btn-apply-open").addEventListener("click", () => openDryRunDialog(true));
  $("#btn-confirm-apply").addEventListener("click", handleConfirmApply);

  // 固定规则事件
  $("#btn-new-rule").addEventListener("click", () => openRuleDialog(null));
  $("#btn-reset-rules").addEventListener("click", async () => {
    const ok = await confirmAction(
      "恢复内置固定规则",
      "将清空当前所有固定规则并恢复为最新内置规则（所有内置轨道名规则均保留原轨道名，不覆盖原名），确定继续吗？",
      "恢复内置规则"
    );
    if (!ok) return;
    try {
      await api.resetFixedRules();
      notify("已恢复最新内置固定规则");
      loadFixedRules();
    } catch (err) {
      notify(`恢复失败: ${err.message}`, "error");
    }
  });
  $("#rule-edit-form").addEventListener("submit", handleSaveRule);
  $("#rule-test-form").addEventListener("submit", handleTestFixedRules);
  $("#btn-add-rule-action").addEventListener("click", () => appendRuleActionRow({ selector: "s1" }));
  $("#btn-fill-a1s1s2").addEventListener("click", () => {
    const list = $("#rule-actions-list");
    list.innerHTML = "";
    appendRuleActionRow({ selector: "a1", language: "chi", language_ietf: "zh-CN", name: "国语" });
    appendRuleActionRow({ selector: "s1", language: "chi", language_ietf: "zh-Hans", name: "简体中文" });
    appendRuleActionRow({ selector: "s2", language: "chi", language_ietf: "zh-Hant", name: "繁体中文" });
  });

  // 提示词预设事件
  $("#btn-new-profile").addEventListener("click", () => openProfileDialog(null));
  $("#profile-edit-form").addEventListener("submit", handleSaveProfile);
  $("#btn-save-global-prompt").addEventListener("click", async () => {
    try {
      await api.updateSettings({ global_prompt: $("#global-prompt-textarea").value });
      notify("全局补充规则已保存");
    } catch (err) {
      notify(`保存失败: ${err.message}`, "error");
    }
  });

  // 历史与设置事件
  $("#btn-refresh-history").addEventListener("click", loadHistory);
  $("#settings-form").addEventListener("submit", handleSaveSettings);
  $("#btn-test-openai").addEventListener("click", handleTestOpenAI);
  $("#btn-fetch-models").addEventListener("click", handleFetchModels);
  $("#btn-recheck-sys").addEventListener("click", loadSystemStatus);

  // Emby 数据库 Und 检测事件
  $("#btn-emby-add-map").addEventListener("click", () => appendEmbyMappingRow("", ""));
  $("#btn-emby-save-cfg").addEventListener("click", handleSaveEmbyConfig);
  $("#btn-emby-test").addEventListener("click", handleTestEmbyDb);
  $("#btn-emby-scan").addEventListener("click", handleScanEmbyDb);
  $("#emby-filter-type").addEventListener("change", renderEmbyScanResults);
  $("#emby-filter-keyword").addEventListener("input", renderEmbyScanResults);
  $("#btn-emby-sel-safe").addEventListener("click", () => {
    for (const item of getFilteredEmbyItems()) {
      if (item.can_process && !item.is_hardlink) state.embySelectedPaths.add(item.local_path);
    }
    renderEmbyScanResults();
  });
  $("#btn-emby-sel-all").addEventListener("click", () => {
    for (const item of getFilteredEmbyItems()) {
      if (item.can_process) state.embySelectedPaths.add(item.local_path);
    }
    renderEmbyScanResults();
  });
  $("#btn-emby-sel-none").addEventListener("click", () => {
    state.embySelectedPaths.clear();
    renderEmbyScanResults();
  });
  $("#btn-emby-import-scan").addEventListener("click", handleEmbyImportToScan);
  $("#btn-emby-direct-analyze").addEventListener("click", handleEmbyDirectAnalyze);

  // 初始化基础数据
  try {
    const langData = await api.getLanguagePresets();
    state.languages = langData.items || [];
  } catch (_) {}

  await Promise.all([
    loadSystemStatus(),
    loadSettings(),
    loadProfiles(),
    browsePath(""),
    loadTasksList(),
  ]);
}

init();
