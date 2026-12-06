const statusEl = document.getElementById('status');
const tabSummaryEl = document.getElementById('tabSummary');
const connBadgeEl = document.getElementById('connBadge');
const urlInput = document.getElementById('studioUrl');
const presetSelect = document.getElementById('presetSelect');

function showStatus(text, isError = false) {
  statusEl.style.display = 'block';
  statusEl.style.color = isError ? '#be123c' : '#0f766e';
  statusEl.style.background = isError ? '#fff1f2' : '#f0fdfa';
  statusEl.style.borderColor = isError ? '#fecdd3' : '#99f6e4';
  statusEl.textContent = text;
}

chrome.storage.local.get(['studioUrl'], (res) => {
  if (res.studioUrl) {
    urlInput.value = res.studioUrl;
    presetSelect.value = res.studioUrl;
  }
});

function persistUrl(val) {
  const clean = (val || 'http://127.0.0.1:8765').trim().replace(/\/+$/, '');
  urlInput.value = clean;
  chrome.storage.local.set({ studioUrl: clean });
  return clean;
}

urlInput.addEventListener('change', () => persistUrl(urlInput.value));
presetSelect.addEventListener('change', () => persistUrl(presetSelect.value));

// Inspect active tab immediately when popup opens
(async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id || !(tab.url || '').startsWith('http')) {
    tabSummaryEl.textContent = '当前为浏览器系统页；请切换到小冰、Higgsfield、Liblib 或任意目标网站标签页。';
    return;
  }
  chrome.runtime.sendMessage({ type: 'INSPECT_AND_SYNC_TAB', tabId: tab.id }, (resp) => {
    const d = resp?.domInfo;
    if (resp?.ok) {
      connBadgeEl.textContent = '已连工作台';
      connBadgeEl.style.background = '#dcfce7';
      connBadgeEl.style.color = '#15803d';
    }
    if (d && d.url) {
      const loginTxt = d.logged_in ? '已登录就绪' : '待登录';
      tabSummaryEl.textContent = `当前页：${(d.title || tab.title || '').slice(0, 26)} · ${loginTxt} · 输入框 ${d.prompt_input_count || 0} 个`;
    } else {
      tabSummaryEl.textContent = `当前页：${(tab.title || '').slice(0, 32)}`;
    }
  });
})();

document.getElementById('btnSync').addEventListener('click', async () => {
  persistUrl(urlInput.value);
  showStatus('正在同步当前已登录标签页及开放会话至 zxxdrama...');
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) {
    showStatus('未检测到活动标签页', true);
    return;
  }
  chrome.runtime.sendMessage({ type: 'INSPECT_AND_SYNC_TAB', tabId: tab.id }, (resp) => {
    if (resp?.ok) {
      connBadgeEl.textContent = '已连工作台';
      showStatus(
        `同步成功 (${resp.studioBase})\n已托管连接 ${resp.data?.synced_count || 1} 个页面，可在工作台直接调用 Skill！`
      );
    } else {
      showStatus(`连接失败：${resp?.error || '请确认 ZXX Drama Studio 已启动'}`, true);
    }
  });
});

document.getElementById('btnFill').addEventListener('click', async () => {
  persistUrl(urlInput.value);
  showStatus('正在从 zxxdrama 拉取待填提示词或小冰 JSON...');
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  chrome.runtime.sendMessage(
    { type: 'PULL_PENDING_PROMPT', tab: tab ? { tabId: tab.id, title: tab.title, url: tab.url } : {} },
    async (resp) => {
      if (!resp?.ok) {
        showStatus(`无法连接工作台：${resp?.error || ''}`, true);
        return;
      }
      const cmd = resp?.data?.command;
      const item = resp?.data?.item;
      if (!cmd || !item) {
        showStatus('工作台队列暂无待填入内容，请先在工作台点击「执行 Skill」或「推送提示词」');
        return;
      }
      if (!tab?.id) return;
      try {
        await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['content.js'] });
      } catch (_) {}

      if (cmd.command === 'xiaoice_clipboard_fill') {
        chrome.tabs.sendMessage(tab.id, { type: 'XIAOICE_CLIPBOARD_FILL', payload: item.payload }, (fillRes) => {
          if (fillRes?.ok) showStatus(fillRes.note || '已导入小冰 JSON 草稿');
          else showStatus(fillRes?.reason || '导入小冰草稿失败', true);
        });
      } else {
        navigator.clipboard?.writeText(item.prompt || '').catch(() => {});
        chrome.tabs.sendMessage(
          tab.id,
          { type: 'FILL_PROMPT_DRAFT', prompt: item.prompt || '', confirmSubmit: false },
          (fillRes) => {
            if (fillRes?.ok) {
              showStatus(`已安全填入 ${fillRes.chars} 字草稿（未自动提交扣费）`);
            } else {
              showStatus(`${fillRes?.reason || '已复制到剪贴板，请按 Cmd+V 粘贴'}`, true);
            }
          }
        );
      }
    }
  );
});

for (const btn of document.querySelectorAll('[data-open]')) {
  btn.addEventListener('click', () => {
    chrome.tabs.create({ url: btn.getAttribute('data-open') });
  });
}

document.getElementById('btnOpenStudio').addEventListener('click', () => {
  const base = persistUrl(urlInput.value);
  chrome.tabs.create({ url: base });
});
