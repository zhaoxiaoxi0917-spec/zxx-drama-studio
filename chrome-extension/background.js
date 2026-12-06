const STUDIO_FALLBACK_URLS = [
  'http://127.0.0.1:8765',
  'http://zxxdrama:8765',
  'http://zxxdrama.local:8765',
];

const TRACKED_DOMAIN_RE = /(xiaoice\.com|higgsfield\.ai|liblib\.tv|liblib\.art|gemini\.google\.com|feishu\.cn)/i;

const PLATFORM_DEFAULT_URLS = {
  xiaoice: 'https://aigc-api-tool.xiaoice.com/model-call/call',
  higgsfield: 'https://higgsfield.ai/?fpr=dankieft&fp_sid=aifilm',
  liblib: 'https://www.liblib.tv/',
  google_gemini: 'https://gemini.google.com/app',
};

async function getConfiguredStudioUrls() {
  const res = await chrome.storage.local.get(['studioUrl', 'autoSyncEnabled']);
  const primary = (res.studioUrl || STUDIO_FALLBACK_URLS[0]).replace(/\/+$/, '');
  const list = [primary, ...STUDIO_FALLBACK_URLS.filter((u) => u !== primary)];
  return { primary, candidates: list, autoSyncEnabled: res.autoSyncEnabled !== false };
}

async function postHeartbeatToStudio(payload) {
  const { candidates } = await getConfiguredStudioUrls();
  let lastErr = null;
  for (const base of candidates) {
    try {
      const resp = await fetch(`${base}/api/bridge/extension/heartbeat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version: '3.1.0',
          ...payload,
        }),
      });
      if (resp.ok) {
        const data = await resp.json();
        return { ok: true, studioBase: base, data };
      }
      lastErr = `HTTP ${resp.status}`;
    } catch (err) {
      lastErr = String(err);
    }
  }
  return { ok: false, error: lastErr || '无法连接 ZXX Drama Studio (127.0.0.1:8765 / zxxdrama:8765)' };
}

async function ensureContentScriptAndSend(tabId, message) {
  try {
    return await chrome.tabs.sendMessage(tabId, message);
  } catch (_) {
    try {
      await chrome.scripting.executeScript({
        target: { tabId },
        files: ['content.js'],
      });
      return await chrome.tabs.sendMessage(tabId, message);
    } catch (err) {
      return { ok: false, error: String(err) };
    }
  }
}

async function collectTrackedOpenTabs() {
  const allTabs = await chrome.tabs.query({});
  const tracked = [];
  for (const t of allTabs) {
    const url = t.url || '';
    if (!url.startsWith('http') || !TRACKED_DOMAIN_RE.test(url)) continue;
    let domInfo = null;
    if (t.id) {
      try {
        domInfo = await chrome.tabs.sendMessage(t.id, { type: 'INSPECT_PLATFORM_DOM' });
      } catch (_) {
        domInfo = null;
      }
    }
    tracked.push({
      tabId: t.id,
      title: t.title || '',
      url,
      active: Boolean(t.active),
      logged_in: domInfo ? Boolean(domInfo.logged_in) : true,
      likely_needs_login: domInfo ? Boolean(domInfo.likely_needs_login) : false,
      has_prompt_box: domInfo ? Boolean(domInfo.has_prompt_box) : true,
      prompt_input_count: domInfo?.prompt_input_count ?? 1,
      supports_image_upload: Boolean(domInfo?.supports_image_upload),
    });
  }
  return tracked;
}

function matchTabForPlatform(tabs, platformId, targetUrl) {
  const pid = (platformId || '').toLowerCase();
  return tabs.find((t) => {
    const u = (t.url || '').toLowerCase();
    if (pid === 'xiaoice') return u.includes('xiaoice.com');
    if (pid === 'higgsfield') return u.includes('higgsfield.ai');
    if (pid === 'liblib') return u.includes('liblib.tv') || u.includes('liblib.art');
    if (pid === 'google_gemini') return u.includes('gemini.google.com');
    if (targetUrl) {
      try {
        const host = new URL(targetUrl).hostname.replace(/^www\./, '').toLowerCase();
        return host && u.includes(host);
      } catch (_) {
        return false;
      }
    }
    return Boolean(t.active);
  });
}

async function executeQueuedCommands(commands) {
  if (!Array.isArray(commands) || commands.length === 0) return [];
  const receipts = [];
  const allTabs = await chrome.tabs.query({});

  for (const cmd of commands) {
    const cname = cmd?.command;
    const p = cmd?.payload || {};
    try {
      if (cname === 'open_tab') {
        const desiredUrl = p.url || PLATFORM_DEFAULT_URLS[p.platform_id] || '';
        const existing = matchTabForPlatform(allTabs, p.platform_id, desiredUrl);
        if (existing?.id) {
          await chrome.tabs.update(existing.id, { active: true });
          receipts.push({ id: cmd.id, command: cname, ok: true, action: 'focused_existing', tabId: existing.id, url: existing.url });
        } else if (desiredUrl) {
          const created = await chrome.tabs.create({ url: desiredUrl, active: true });
          receipts.push({ id: cmd.id, command: cname, ok: true, action: 'opened_new', tabId: created.id, url: desiredUrl });
        }
      } else if (cname === 'fill_prompt') {
        const targetTab = matchTabForPlatform(allTabs, p.platform_id, p.url) || allTabs.find((t) => t.active);
        if (!targetTab?.id) {
          receipts.push({ id: cmd.id, command: cname, ok: false, error: '未找到可填入的目标标签页' });
          continue;
        }
        const res = await ensureContentScriptAndSend(targetTab.id, {
          type: 'FILL_PROMPT_DRAFT',
          prompt: p.prompt || '',
          confirmSubmit: Boolean(p.confirm_submit),
        });
        receipts.push({ id: cmd.id, command: cname, ok: Boolean(res?.ok), detail: res, url: targetTab.url });
      } else if (cname === 'xiaoice_clipboard_fill') {
        const targetTab = matchTabForPlatform(allTabs, 'xiaoice', PLATFORM_DEFAULT_URLS.xiaoice);
        if (!targetTab?.id) {
          receipts.push({ id: cmd.id, command: cname, ok: false, error: '未找到已打开的小冰标签页' });
          continue;
        }
        const res = await ensureContentScriptAndSend(targetTab.id, {
          type: 'XIAOICE_CLIPBOARD_FILL',
          payload: p.payload || {},
          confirmSubmit: false,
        });
        receipts.push({ id: cmd.id, command: cname, ok: Boolean(res?.ok), detail: res, url: targetTab.url });
      } else {
        receipts.push({ id: cmd.id, command: cname, ok: true, note: 'acknowledged' });
      }
    } catch (err) {
      receipts.push({ id: cmd?.id, command: cname, ok: false, error: String(err) });
    }
  }
  return receipts;
}

async function runSyncCycle(extraTabInfo = null) {
  const tabs = await collectTrackedOpenTabs();
  const hb = await postHeartbeatToStudio({
    tab: extraTabInfo || tabs[0] || null,
    tabs,
  });
  if (hb.ok && hb.data?.commands?.length) {
    const receipts = await executeQueuedCommands(hb.data.commands);
    if (receipts.length) {
      await postHeartbeatToStudio({ receipts });
    }
    return { ...hb, executedReceipts: receipts };
  }
  return hb;
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create('zxxStudioBridgeHeartbeat', { periodInMinutes: 0.5 });
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name !== 'zxxStudioBridgeHeartbeat') return;
  const { autoSyncEnabled } = await getConfiguredStudioUrls();
  if (autoSyncEnabled) {
    await runSyncCycle();
  }
});

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === 'SYNC_ACTIVE_TAB') {
    (async () => {
      const res = await runSyncCycle(msg.tab || null);
      sendResponse(res);
    })();
    return true;
  }

  if (msg?.type === 'INSPECT_AND_SYNC_TAB') {
    (async () => {
      const tabId = msg.tabId;
      let domInfo = null;
      if (tabId) {
        domInfo = await ensureContentScriptAndSend(tabId, { type: 'EXTRACT_PAGE_SUMMARY' });
      }
      const res = await runSyncCycle(domInfo);
      sendResponse({ ...res, domInfo });
    })();
    return true;
  }

  if (msg?.type === 'PULL_PENDING_PROMPT') {
    (async () => {
      const hb = await postHeartbeatToStudio({ tab: msg.tab || {} });
      if (!hb.ok) {
        sendResponse(hb);
        return;
      }
      const cmds = hb.data?.commands || [];
      const fillCmd = cmds.find(
        (c) => (c.command === 'fill_prompt' && c.payload?.prompt) || c.command === 'xiaoice_clipboard_fill'
      );
      sendResponse({
        ok: true,
        studioBase: hb.studioBase,
        data: {
          command: fillCmd || null,
          item: fillCmd ? fillCmd.payload : null,
        },
      });
    })();
    return true;
  }
});
