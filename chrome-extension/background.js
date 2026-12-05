const DEFAULT_STUDIO_URL = 'http://127.0.0.1:8765';

async function getStudioBaseUrl() {
  const res = await chrome.storage.local.get(['studioUrl']);
  return (res.studioUrl || DEFAULT_STUDIO_URL).replace(/\/+$/, '');
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === 'SYNC_ACTIVE_TAB') {
    (async () => {
      try {
        const base = await getStudioBaseUrl();
        const resp = await fetch(`${base}/api/bridge/extension/heartbeat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            version: '3.0.0',
            tab: msg.tab,
          }),
        });
        const data = await resp.json();
        sendResponse({ ok: resp.ok, data });
      } catch (err) {
        sendResponse({ ok: false, error: String(err) });
      }
    })();
    return true;
  }

  if (msg?.type === 'PULL_PENDING_PROMPT') {
    (async () => {
      try {
        const base = await getStudioBaseUrl();
        const resp = await fetch(`${base}/api/bridge/extension/heartbeat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ version: '3.0.0', tab: {} }),
        });
        const data = await resp.json();
        const cmds = data?.commands || [];
        const fillCmd = cmds.find((c) => c.command === 'fill_prompt' && c.payload?.prompt);
        sendResponse({ ok: resp.ok, data: { item: fillCmd ? fillCmd.payload : null } });
      } catch (err) {
        sendResponse({ ok: false, error: String(err) });
      }
    })();
    return true;
  }
});
