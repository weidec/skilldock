/* SkillDock web console — dependency-free ES2020. */
(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const CATEGORY_STYLES = [
    { accent: "#ef6142", tint: "#fbe3d9" },
    { accent: "#1d6a5a", tint: "#d9ebe4" },
    { accent: "#b58420", tint: "#f5e8c7" },
    { accent: "#6653a6", tint: "#e9e3f8" },
    { accent: "#3a7ca5", tint: "#deedf5" },
  ];

  const AGENTS = ["universal", "claude", "codex", "cursor", "gemini"];

  const state = {
    skills: [],
    categories: [],
    query: "",
    category: "",
    totalSkills: 0,
    orderIndex: new Map(),
    activeTab: "mcp",
    detail: null,
    detailRequest: 0,
    lastFocus: null,
    searchSeq: 0,
    searchTimer: null,
  };

  const dom = {};

  /* ---------------------------------------------------------------- helpers */

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => {
      switch (ch) {
        case "&": return "&amp;";
        case "<": return "&lt;";
        case ">": return "&gt;";
        case '"': return "&quot;";
        default: return "&#39;";
      }
    });
  }

  function formatBytes(size) {
    const n = Number(size) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / 1024 / 1024).toFixed(1)} MB`;
  }

  async function api(path) {
    let response;
    try {
      response = await fetch(path, { headers: { Accept: "application/json" } });
    } catch (error) {
      throw new Error("连不上 SkillDock 服务，请确认容器正在运行。");
    }
    if (!response.ok) {
      let detail = "";
      try {
        const payload = await response.json();
        detail = payload.message || payload.error || "";
      } catch (_) { /* ignore */ }
      throw new Error(detail || `服务返回 HTTP ${response.status}`);
    }
    return response.json();
  }

  let toastTimer = null;
  function showToast(message) {
    const toast = dom.toast;
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add("show");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => toast.classList.remove("show"), 2200);
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (_) { /* fall through to legacy copy */ }
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      return ok;
    } catch (_) {
      return false;
    }
  }

  async function copyWithFeedback(button, text) {
    if (!button) return;
    const ok = await copyText(text);
    if (!ok) {
      showToast("复制失败，请手动选择文本复制");
      return;
    }
    showToast("已复制到剪贴板");
    if (!button.dataset.originalLabel) button.dataset.originalLabel = button.textContent;
    button.textContent = "已复制 ✓";
    button.classList.add("copied");
    window.clearTimeout(Number(button.dataset.copyTimer || 0));
    const timer = window.setTimeout(() => {
      button.textContent = button.dataset.originalLabel;
      button.classList.remove("copied");
    }, 1600);
    button.dataset.copyTimer = String(timer);
  }

  /* ------------------------------------------------------------ version + UI */

  function applyVersion(version) {
    if (!version) return;
    dom.brandVersion.textContent = `v${version.split(".").slice(0, 2).join(".")}`;
    dom.footerVersion.textContent = `v${version}`;
  }

  function duplicateRibbon() {
    const track = dom.ribbonTrack;
    if (!track || track.dataset.duplicated === "1") return;
    track.innerHTML += track.innerHTML;
    track.dataset.duplicated = "1";
  }

  /* ---------------------------------------------------------------- library */

  function categoryPalette(category) {
    const index = state.categories.findIndex((item) => item.name === category);
    return CATEGORY_STYLES[(index < 0 ? 0 : index) % CATEGORY_STYLES.length];
  }

  function renderCategoryChips() {
    const total = state.totalSkills || state.categories.reduce((sum, item) => sum + item.count, 0);
    const chips = [
      `<button class="filter-chip" type="button" data-category="" aria-pressed="${state.category === "" ? "true" : "false"}">全部<small>${total}</small></button>`,
      ...state.categories.map((item) =>
        `<button class="filter-chip" type="button" data-category="${esc(item.name)}" aria-pressed="${state.category === item.name ? "true" : "false"}">${esc(item.name)}<small>${item.count}</small></button>`
      ),
    ];
    dom.categoryChips.innerHTML = chips.join("");
  }

  function renderSkills(skills) {
    const total = state.totalSkills || skills.length;
    if (!skills.length) {
      dom.skillGrid.innerHTML = "";
      dom.emptyState.innerHTML = dom.emptyTemplate;
      dom.emptyState.hidden = false;
      dom.libraryCount.textContent = total ? `0 / ${total}` : "0";
      return;
    }
    dom.emptyState.hidden = true;
    dom.libraryCount.textContent = skills.length === total ? String(total) : `${skills.length} / ${total}`;
    dom.skillGrid.innerHTML = skills.map((skill, index) => {
      const palette = categoryPalette(skill.category);
      const order = state.orderIndex.get(skill.name) || index + 1;
      const tags = (skill.tags || []).slice(0, 3)
        .map((tag) => `<span class="tag">${esc(tag)}</span>`)
        .join("");
      const fileMeta = skill.file_count > 0 ? `${skill.file_count} 份参考文件` : "含工作流程与模板";
      return `<button class="skill-card" type="button" data-skill="${esc(skill.name)}" aria-haspopup="dialog"
          style="--card-accent:${palette.accent};--card-tint:${palette.tint};animation-delay:${Math.min(index, 9) * 28}ms">
          <span class="card-top">
            <span class="card-index">${String(order).padStart(2, "0")}</span>
            <span class="card-icon" aria-hidden="true">${esc(skill.icon)}</span>
          </span>
          <span class="card-title">${esc(skill.title)}</span>
          <span class="card-name">${esc(skill.name)}</span>
          <span class="card-desc">${esc(skill.description)}</span>
          <span class="card-tags">${tags}</span>
          <span class="card-footer">
            <span>${esc(skill.category)} <span aria-hidden="true">·</span> ${esc(fileMeta)}</span>
            <span class="arrow" aria-hidden="true">→</span>
          </span>
        </button>`;
    }).join("");
  }

  function renderGridError(error) {
    dom.skillGrid.innerHTML = "";
    dom.emptyState.hidden = false;
    dom.emptyState.innerHTML = `<span class="empty-mark" aria-hidden="true">!</span>
      <h3>技能库暂时打不开</h3>
      <p>${esc(error.message || "未知错误")}</p>
      <button class="btn btn-primary btn-small" type="button" id="retry-skills">重新加载</button>`;
    dom.libraryCount.textContent = "—";
  }

  async function refreshSkills() {
    const seq = ++state.searchSeq;
    const params = new URLSearchParams();
    const query = state.query.trim();
    if (query) params.set("q", query);
    if (state.category) params.set("category", state.category);
    dom.skillGrid.setAttribute("aria-busy", "true");
    try {
      const data = await api(`/api/skills${params.toString() ? `?${params.toString()}` : ""}`);
      if (seq !== state.searchSeq) return;
      state.skills = data.skills || [];
      state.categories = data.categories || [];
      state.totalSkills = data.skill_count || state.skills.length;
      applyVersion(data.version);
      if (!state.orderIndex.size) {
        state.skills.forEach((skill, index) => state.orderIndex.set(skill.name, index + 1));
      }
      renderCategoryChips();
      renderSkills(state.skills);
    } catch (error) {
      if (seq === state.searchSeq) renderGridError(error);
    } finally {
      if (seq === state.searchSeq) dom.skillGrid.setAttribute("aria-busy", "false");
    }
  }

  function resetFilters() {
    state.query = "";
    state.category = "";
    dom.searchInput.value = "";
    refreshSkills();
  }

  function setCategory(category) {
    state.category = category;
    renderCategoryChips();
    refreshSkills();
  }

  /* ----------------------------------------------------------------- connect */

  function connectTabs() {
    const origin = window.location.origin;
    const mcpUrl = `${origin}/mcp`;
    return [
      {
        id: "mcp",
        label: "MCP 通用",
        tag: "推荐",
        title: "一个地址，所有支持 MCP 的 Agent 都能用",
        description: "把 <code>skilldock</code> 加入 MCP 客户端即可。SkillDock 通过 Streamable HTTP 提供四个只读工具和技能资源；没有状态、没有登录、也不需要 API Key。",
        code: JSON.stringify({ mcpServers: { skilldock: { url: mcpUrl } } }, null, 2),
        note: "只支持 stdio 的客户端可以用桥接：<code>python -m skilldock mcp-stdio --url " + origin + "</code>",
      },
      {
        id: "claude",
        label: "Claude Code",
        tag: "CLI",
        title: "Claude Code：一条命令接入",
        description: "在终端运行下面的命令，把 SkillDock 注册为 HTTP MCP 服务器。然后打开 Claude Code 新会话，直接描述你的任务即可。",
        code: `claude mcp add --transport http skilldock ${mcpUrl}`,
        note: "也可以不用 MCP，把技能装进 Claude Code 的目录：<code>python -m skilldock install --all --agent claude</code>",
      },
      {
        id: "codex",
        label: "Codex",
        tag: "TOML",
        title: "Codex：写进 config.toml",
        description: "把下面这段追加到 <code>~/.codex/config.toml</code>（项目级配置同理），重新打开 Codex 即可使用。",
        code: `[mcp_servers.skilldock]\nurl = "${mcpUrl}"`,
        note: "或者安装到本机：<code>python -m skilldock install --all --agent codex</code>，技能会出现在 <code>~/.codex/skills</code>。",
      },
      {
        id: "cursor",
        label: "Cursor",
        tag: "JSON",
        title: "Cursor：写进 .cursor/mcp.json",
        description: "把下面的 JSON 保存为项目根目录的 <code>.cursor/mcp.json</code>，或在 Cursor 的 MCP 设置里添加同一个地址。",
        code: JSON.stringify({ mcpServers: { skilldock: { url: mcpUrl } } }, null, 2),
        note: "或者运行 <code>python -m skilldock install --all --agent cursor</code>，把 SKILL.md 文件夹装入 <code>~/.cursor/skills</code>。",
      },
      {
        id: "cli",
        label: "安装到本机",
        tag: "CLI",
        title: "不用 MCP？把技能直接装进 Agent 的目录",
        description: "SkillDock 自带一个零第三方依赖的 Python CLI。它在当前机器上从运行中的服务下载并解压技能到 Agent 的 skills 目录，支持增量跳过与 <code>--force</code> 更新。",
        code: `python -m skilldock install --all --agent claude --url ${origin}\n\n# 其他目标：\n# universal → ~/.agents/skills（多个 Agent 通用约定）\n# codex     → ~/.codex/skills\n# cursor    → ~/.cursor/skills\n# gemini    → ~/.gemini/skills\n# 也可以：--project 装到当前项目，--dir 指定任意目录`,
        note: "命令在 SkillDock 仓库根目录执行（Python 3.10+）。安装完成后重启 Agent，让它重新扫描技能目录。",
      },
      {
        id: "rest",
        label: "REST API",
        tag: "HTTP",
        title: "脚本和其他语言：直接调用 REST API",
        description: "所有接口只读，返回 UTF-8 JSON 或 ZIP。适合做自己的目录页、同步脚本，或接入不是 MCP 的 Agent 运行时。",
        code: `curl "${origin}/api/skills?q=%E4%BC%9A%E8%AE%AE"\ncurl "${origin}/api/skills/meeting-notes"\ncurl -o meeting-notes.zip "${origin}/api/skills/meeting-notes/download"`,
        note: "完整字段和状态码说明在仓库的 <code>docs/API.md</code>。",
      },
    ];
  }

  function renderConnectTabs() {
    const tabs = connectTabs();
    dom.connectTabs.innerHTML = tabs.map((tab) =>
      `<button class="connect-tab" type="button" role="tab" id="connect-tab-${tab.id}" data-tab="${tab.id}"
          aria-controls="connect-pane" aria-selected="${state.activeTab === tab.id ? "true" : "false"}"
          tabindex="${state.activeTab === tab.id ? "0" : "-1"}">${esc(tab.label)}<span class="tab-tag">${esc(tab.tag)}</span></button>`
    ).join("");
    renderActivePane();
  }

  function renderActivePane() {
    const tabs = connectTabs();
    const active = tabs.find((tab) => tab.id === state.activeTab) || tabs[0];
    dom.connectContent.innerHTML = `<div class="connect-pane" id="connect-pane" role="tabpanel" aria-labelledby="connect-tab-${active.id}" tabindex="0">
        <h3>${esc(active.title)}</h3>
        <p>${active.description}</p>
        <div class="code-block">
          <button class="copy-btn" type="button" data-copy-code>复制</button>
          <pre><code>${esc(active.code)}</code></pre>
        </div>
        <p class="tip-line">${active.note}</p>
      </div>`;
  }

  function selectTab(id) {
    state.activeTab = id;
    $$("[data-tab]", dom.connectTabs).forEach((button) => {
      const active = button.dataset.tab === id;
      button.setAttribute("aria-selected", active ? "true" : "false");
      button.tabIndex = active ? 0 : -1;
    });
    renderActivePane();
  }

  /* ------------------------------------------------------------------ dialog */

  function setDialogHeader(data) {
    dom.dialogTitle.textContent = data.title || data.name || "技能";
    dom.dialogSub.textContent = [data.name, data.version ? `v${data.version}` : "", data.category].filter(Boolean).join(" · ");
    dom.dialogKicker.textContent = `SKILL · ${data.category || "未分类"}`;
    dom.dialogIcon.textContent = data.icon || "◆";
    const palette = categoryPalette(data.category);
    dom.dialogIcon.style.background = palette.tint;
  }

  function showDialogLoading() {
    dom.dialogBody.innerHTML = `<div class="dialog-loading" aria-label="正在加载技能">
        <span class="loading-bar"></span><span class="loading-bar short"></span><span class="loading-bar"></span><span class="loading-bar short"></span>
      </div>`;
  }

  function dialogInstallCommand(name, agent) {
    return `python -m skilldock install ${name} --agent ${agent} --url ${window.location.origin}`;
  }

  function fillDialog(data) {
    dom.dialogBody.innerHTML = "";
    dom.dialogBody.appendChild(dom.dialogTemplate.content.cloneNode(true));
    setDialogHeader(data);

    const desc = $("#dialog-desc", dom.dialogBody);
    desc.textContent = data.description || "";

    const metaRows = [
      ["分类", data.category || "未分类"],
      ["版本", data.version ? `v${data.version}` : "—"],
      ["许可", data.license || "未声明"],
      ["正文", `${Number(data.char_count || 0).toLocaleString("zh-CN")} 字`],
      ["配套文件", data.files && data.files.length ? `${data.files.length} 份` : "无"],
      ["来源", data.source === "custom" ? "自定义目录" : "内置技能库"],
    ];
    $("#dialog-meta", dom.dialogBody).innerHTML = metaRows
      .map(([key, value]) => `<dt>${esc(key)}</dt><dd>${esc(value)}</dd>`).join("");

    const agentSelect = $("#dialog-agent", dom.dialogBody);
    AGENTS.forEach((agent) => {
      if (!agentSelect.querySelector(`option[value="${agent}"]`)) {
        const option = document.createElement("option");
        option.value = agent;
        option.textContent = agent;
        agentSelect.appendChild(option);
      }
    });
    const installCode = $("#install-command", dom.dialogBody);
    const updateInstall = () => {
      installCode.textContent = dialogInstallCommand(data.name, agentSelect.value);
    };
    agentSelect.addEventListener("change", updateInstall);
    updateInstall();

    const copyInstall = $("#copy-install", dom.dialogBody);
    copyInstall.addEventListener("click", () => copyWithFeedback(copyInstall, installCode.textContent));

    const downloadLink = $("#dialog-download", dom.dialogBody);
    downloadLink.href = `/api/skills/${encodeURIComponent(data.name)}/download`;
    downloadLink.setAttribute("download", `${data.name}.zip`);

    const filesWrap = $("#dialog-files-wrap", dom.dialogBody);
    const filesList = $("#dialog-files", dom.dialogBody);
    if (data.files && data.files.length) {
      filesWrap.hidden = false;
      filesList.innerHTML = data.files.map((file) => {
        const href = `/api/skills/${encodeURIComponent(data.name)}/files/${String(file.path).split("/").map(encodeURIComponent).join("/")}`;
        return `<li><a href="${href}" target="_blank" rel="noopener"><span>${esc(file.path)}</span><small>${formatBytes(file.size)}</small></a></li>`;
      }).join("");
    } else {
      filesWrap.hidden = true;
    }

    const copyRaw = $("#copy-raw", dom.dialogBody);
    copyRaw.addEventListener("click", () => copyWithFeedback(copyRaw, data.raw || ""));

    const prose = $("#dialog-prose", dom.dialogBody);
    prose.innerHTML = data.html || "";
    const dialogBody = dom.dialogBody;
    if (dialogBody) dialogBody.scrollTop = 0;
  }

  function renderDialogError(message, name) {
    dom.dialogBody.innerHTML = `<div class="dialog-error">
        <span class="empty-mark" aria-hidden="true">!</span>
        <h3>这个技能没有加载出来</h3>
        <p>${esc(message || "未知错误")}</p>
        <p style="margin-top:14px"><button class="btn btn-primary btn-small" type="button" id="dialog-retry">重试</button></p>
      </div>`;
    const retry = $("#dialog-retry", dom.dialogBody);
    if (retry) retry.addEventListener("click", () => loadDialog(name));
  }

  async function loadDialog(name) {
    const requestId = ++state.detailRequest;
    state.detail = null;
    showDialogLoading();
    dom.dialogTitle.textContent = "加载中…";
    dom.dialogSub.textContent = name;
    dom.dialogKicker.textContent = "SKILL";
    dom.dialogIcon.textContent = "…";
    dom.dialogIcon.style.background = "";
    try {
      const data = await api(`/api/skills/${encodeURIComponent(name)}`);
      if (requestId !== state.detailRequest) return;
      state.detail = data;
      fillDialog(data);
    } catch (error) {
      if (requestId !== state.detailRequest) return;
      dom.dialogTitle.textContent = "加载失败";
      renderDialogError(error.message, name);
    }
  }

  function openSkill(name, opener) {
    state.lastFocus = opener || document.activeElement;
    if (!dom.dialog.open) dom.dialog.showModal();
    document.body.classList.add("modal-open");
    loadDialog(name);
  }

  function closeDialog() {
    if (dom.dialog.open) dom.dialog.close();
  }

  /* -------------------------------------------------------------------- init */

  function bindEvents() {
    dom.searchInput.addEventListener("input", () => {
      state.query = dom.searchInput.value;
      window.clearTimeout(state.searchTimer);
      state.searchTimer = window.setTimeout(refreshSkills, 140);
    });

    dom.categoryChips.addEventListener("click", (event) => {
      const chip = event.target.closest("[data-category]");
      if (!chip) return;
      setCategory(chip.dataset.category);
    });

    dom.skillGrid.addEventListener("click", (event) => {
      const card = event.target.closest("[data-skill]");
      if (card) openSkill(card.dataset.skill, card);
    });

    dom.emptyState.addEventListener("click", (event) => {
      if (event.target.closest("#clear-filters")) resetFilters();
      else if (event.target.closest("#retry-skills")) refreshSkills();
    });

    dom.connectTabs.addEventListener("click", (event) => {
      const tab = event.target.closest("[data-tab]");
      if (tab) selectTab(tab.dataset.tab);
    });
    dom.connectTabs.addEventListener("keydown", (event) => {
      const tabs = $$("[role=tab]", dom.connectTabs);
      const current = tabs.indexOf(document.activeElement);
      if (current < 0) return;
      let next = null;
      if (event.key === "ArrowDown" || event.key === "ArrowRight") next = (current + 1) % tabs.length;
      else if (event.key === "ArrowUp" || event.key === "ArrowLeft") next = (current - 1 + tabs.length) % tabs.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = tabs.length - 1;
      if (next === null) return;
      event.preventDefault();
      tabs[next].focus();
      selectTab(tabs[next].dataset.tab);
    });
    dom.connectContent.addEventListener("click", (event) => {
      const button = event.target.closest("[data-copy-code]");
      if (!button) return;
      const code = button.closest(".code-block")?.querySelector("code")?.textContent || "";
      copyWithFeedback(button, code);
    });

    dom.dialogClose.addEventListener("click", closeDialog);
    dom.dialog.addEventListener("click", (event) => {
      if (event.target === dom.dialog) closeDialog();
    });
    dom.dialog.addEventListener("close", () => {
      document.body.classList.remove("modal-open");
      state.detail = null;
      state.detailRequest += 1;
      if (state.lastFocus && typeof state.lastFocus.focus === "function") state.lastFocus.focus();
    });

    document.addEventListener("keydown", (event) => {
      if (dom.dialog.open) return;
      const target = event.target;
      const typing = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable);
      if (event.key === "/" && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        dom.searchInput.focus();
      }
    });
  }

  async function init() {
    dom.brandVersion = $("#brand-version");
    dom.footerVersion = $("#footer-version");
    dom.ribbonTrack = $("#skill-ribbon-track");
    dom.libraryCount = $("#library-count");
    dom.searchInput = $("#search-input");
    dom.categoryChips = $("#category-chips");
    dom.skillGrid = $("#skill-grid");
    dom.emptyState = $("#empty-state");
    dom.connectTabs = $("#connect-tabs");
    dom.connectContent = $("#connect-content");
    dom.mcpUrlDisplay = $("#mcp-url-display");
    dom.dialog = $("#skill-dialog");
    dom.dialogTitle = $("#dialog-title");
    dom.dialogSub = $("#dialog-sub");
    dom.dialogKicker = $("#dialog-kicker");
    dom.dialogIcon = $("#dialog-icon");
    dom.dialogBody = $("#dialog-body");
    dom.dialogClose = $("#dialog-close");
    dom.dialogTemplate = $("#dialog-template");
    dom.toast = $("#toast");
    dom.emptyTemplate = dom.emptyState.innerHTML;

    duplicateRibbon();
    if (dom.mcpUrlDisplay) dom.mcpUrlDisplay.textContent = `${window.location.origin}/mcp`;
    bindEvents();
    renderConnectTabs();
    await refreshSkills();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
