const statusEl = document.getElementById('status');
const urlInput = document.getElementById('studioUrl');

chrome.storage.local.get(['studioUrl'], (res) => {
  if (res.studioUrl) urlInput.value = res.studioUrl;
});

urlInput.addEventListener('change', () => {
  chrome.storage.local.set({ studioUrl: urlInput.value.trim() || 'http://127.0.0.1:8765' });
});

document.getElementById('btnSync').addEventListener('click', async () => {
  statusEl.textContent = '正在读取当前标签页...';
  chrome.storage.local.set({ studioUrl: urlInput.value.trim() || 'http://127.0.0.1:8765' });
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) {
    statusEl.textContent = '未检测到活动标签页';
    return;
  }
  chrome.tabs.sendMessage(tab.id, { type: 'EXTRACT_PAGE_SUMMARY' }, (pageInfo) => {
    const payload = pageInfo || { title: tab.title || '', url: tab.url || '', text: '', images: [] };
    chrome.runtime.sendMessage({ type: 'SYNC_ACTIVE_TAB', tab: payload }, (resp) => {
      if (resp?.ok) {
        statusEl.textContent = `已同步：${payload.title}\n当前已同步 ${resp.data?.synced_count || 1} 个已登录页面`;
      } else {
        statusEl.textContent = `同步失败：${resp?.error || '请确认 ZXX Drama Studio 正在运行'}`;
      }
    });
  });
});

document.getElementById('btnFill').addEventListener('click', async () => {
  statusEl.textContent = '正在拉取待填提示词...';
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  chrome.runtime.sendMessage({ type: 'PULL_PENDING_PROMPT' }, (resp) => {
    const item = resp?.data?.item;
    if (!resp?.ok || !item?.prompt) {
      statusEl.textContent = '工作台当前没有待填入的提示词，请先在 ZX Studio 点击「推送/注入提示词」';
      return;
    }
    navigator.clipboard?.writeText(item.prompt).catch(() => {});
    if (!tab?.id) return;
    chrome.tabs.sendMessage(tab.id, { type: 'FILL_PROMPT_DRAFT', prompt: item.prompt }, (fillRes) => {
      if (fillRes?.ok) {
        statusEl.textContent = `已安全填入 ${fillRes.chars} 字提示词草稿（未自动提交）`;
      } else {
        statusEl.textContent = `${fillRes?.reason || '已复制到剪贴板，请按 Cmd+V 粘贴'}`;
      }
    });
  });
});
