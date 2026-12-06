(() => {
  if (window.__ZXX_DRAMA_BRIDGE_LOADED__) return;
  window.__ZXX_DRAMA_BRIDGE_LOADED__ = true;

  function collectShadowElements(root, selector, out) {
    if (!root || !root.querySelectorAll) return;
    for (const el of root.querySelectorAll(selector)) out.push(el);
    for (const node of root.querySelectorAll('*')) {
      if (node.shadowRoot) collectShadowElements(node.shadowRoot, selector, out);
    }
  }

  function inspectPlatformDom() {
    const url = location.href || '';
    const host = (location.hostname || '').toLowerCase();
    const title = document.title || '';
    const bodyText = (document.body ? document.body.innerText : '').slice(0, 8000);

    const editables = [];
    collectShadowElements(
      document,
      'textarea, [contenteditable="true"], [role="textbox"], rich-textarea div[contenteditable="true"]',
      editables
    );
    const visibleInputs = editables.filter((el) => {
      const r = el.getBoundingClientRect();
      return r.width > 80 && r.height > 20 && !el.disabled && !el.readOnly;
    });

    const fileInputs = [];
    collectShadowElements(document, 'input[type="file"]', fileInputs);

    const hasAvatar = Boolean(
      document.querySelector(
        'img[alt*="avatar" i], img[class*="avatar" i], [class*="user-avatar" i], [aria-label*="Google Account" i], [aria-label*="Google 账号" i]'
      )
    );
    const hasWecomIframe = [...document.querySelectorAll('iframe')].some((f) =>
      (f.src || '').includes('work.weixin.qq.com')
    );
    const explicitLoginPath = /\/(login|signin|sign-in|sso|oauth|auth)(\b|\/|\?)/i.test(url);
    const needsLogin =
      hasWecomIframe ||
      explicitLoginPath ||
      (/sign in|log in|扫码登录|请先登录/i.test(bodyText) && visibleInputs.length === 0 && !hasAvatar);

    let site = 'custom';
    if (host.includes('xiaoice.com')) site = 'xiaoice';
    else if (host.includes('higgsfield.ai')) site = 'higgsfield';
    else if (host.includes('liblib.tv') || host.includes('liblib.art')) site = 'liblib';
    else if (host.includes('gemini.google.com')) site = 'google_gemini';
    else if (host.includes('feishu.cn')) site = 'feishu';

    const wfIds = [...bodyText.matchAll(/WF[a-zA-Z0-9]{16,}/g)].map((m) => m[0]);

    return {
      site,
      title,
      url,
      logged_in: !needsLogin && (hasAvatar || visibleInputs.length > 0 || fileInputs.length > 0),
      likely_needs_login: needsLogin,
      has_prompt_box: visibleInputs.length > 0,
      prompt_input_count: visibleInputs.length,
      file_input_count: fileInputs.length,
      supports_image_upload: fileInputs.length > 0 || /upload|drop image|参考图|上传图片|垫图/i.test(bodyText),
      visible_task_ids: [...new Set(wfIds)].slice(0, 15),
    };
  }

  function pickBestPromptInput() {
    const candidates = [];
    collectShadowElements(
      document,
      'textarea, [contenteditable="true"], [role="textbox"], rich-textarea div[contenteditable="true"]',
      candidates
    );
    const visible = candidates.filter((el) => {
      const r = el.getBoundingClientRect();
      return r.width > 80 && r.height > 20 && !el.disabled && !el.readOnly;
    });
    visible.sort((a, b) => {
      const pa = (a.getAttribute('placeholder') || a.getAttribute('aria-label') || '').toLowerCase();
      const pb = (b.getAttribute('placeholder') || b.getAttribute('aria-label') || '').toLowerCase();
      const sa = /prompt|describe|motion|提示词|描述|输入/.test(pa) ? 100000 : 0;
      const sb = /prompt|describe|motion|提示词|描述|输入/.test(pb) ? 100000 : 0;
      const aa = a.getBoundingClientRect().width * a.getBoundingClientRect().height;
      const ab = b.getBoundingClientRect().width * b.getBoundingClientRect().height;
      return sb + ab - (sa + aa);
    });
    return visible[0] || null;
  }

  function fillPromptElement(target, promptText, confirmSubmit = false) {
    if (!target) {
      return { ok: false, reason: '当前页面未检测到可见提示词输入框（请确认已登录并进入创作页）' };
    }
    target.focus();
    if (target.tagName === 'TEXTAREA' || target.tagName === 'INPUT') {
      const proto = target.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      const desc = Object.getOwnPropertyDescriptor(proto, 'value');
      if (desc && desc.set) desc.set.call(target, promptText);
      else target.value = promptText;
      target.dispatchEvent(new Event('input', { bubbles: true }));
      target.dispatchEvent(new Event('change', { bubbles: true }));
    } else {
      try {
        document.execCommand('selectAll', false, null);
        const ok = document.execCommand('insertText', false, promptText);
        if (!ok) {
          target.innerText = promptText;
          target.dispatchEvent(new InputEvent('input', { bubbles: true, data: promptText }));
        }
      } catch (_) {
        target.innerText = promptText;
        target.dispatchEvent(new InputEvent('input', { bubbles: true, data: promptText }));
      }
    }

    let submitted = false;
    // Strict guardrail: NEVER auto-submit paid generation unless confirmSubmit === true
    if (confirmSubmit === true) {
      const btn = [...document.querySelectorAll('button, [role="button"]')].find((b) => {
        const label = (b.innerText || b.getAttribute('aria-label') || '').trim();
        return /^(generate|create|立即生成|开始生成|生成|提交)$/i.test(label);
      });
      if (btn && !btn.disabled) {
        btn.click();
        submitted = true;
      }
    }

    return {
      ok: true,
      chars: promptText.length,
      submitted,
      tag: target.tagName,
      note: submitted ? '已填入并按确认提交' : '已安全填入草稿框（未自动点击扣费提交）',
    };
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg?.type === 'INSPECT_PLATFORM_DOM') {
      sendResponse(inspectPlatformDom());
      return true;
    }

    if (msg?.type === 'EXTRACT_PAGE_SUMMARY') {
      const dom = inspectPlatformDom();
      const imgs = [...document.querySelectorAll('img')]
        .map((i) => i.currentSrc || i.src)
        .filter((s) => s && (s.startsWith('http://') || s.startsWith('https://')))
        .slice(0, 16);
      sendResponse({
        ...dom,
        text: (document.body ? document.body.innerText : '').slice(0, 12000),
        images: [...new Set(imgs)],
      });
      return true;
    }

    if (msg?.type === 'FILL_PROMPT_DRAFT') {
      const promptText = msg.prompt || '';
      const target = pickBestPromptInput();
      sendResponse(fillPromptElement(target, promptText, Boolean(msg.confirmSubmit)));
      return true;
    }

    if (msg?.type === 'XIAOICE_CLIPBOARD_FILL') {
      (async () => {
        try {
          const serialized = JSON.stringify(msg.payload || {}, null, 2);
          await navigator.clipboard.writeText(serialized);
          const importBtn = [...document.querySelectorAll('button')].find((b) =>
            (b.innerText || '').includes('从剪贴板填入')
          );
          if (importBtn) {
            importBtn.click();
            sendResponse({ ok: true, chars: serialized.length, note: '已通过『从剪贴板填入』导入小冰草稿（未点击提交）' });
            return;
          }
          const ta = pickBestPromptInput();
          sendResponse(fillPromptElement(ta, serialized, false));
        } catch (err) {
          sendResponse({ ok: false, reason: String(err) });
        }
      })();
      return true;
    }

    if (msg?.type === 'STAGE_IMAGE_DATA_URLS') {
      try {
        const items = msg.items || [];
        const dt = new DataTransfer();
        for (const it of items) {
          const parts = (it.dataUrl || '').split(',');
          const b64 = parts[1] || '';
          const bin = atob(b64);
          const arr = new Uint8Array(bin.length);
          for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
          dt.items.add(new File([arr], it.name || 'asset.png', { type: it.mime || 'image/png' }));
        }
        const fileInputs = [];
        collectShadowElements(document, 'input[type="file"]', fileInputs);
        if (fileInputs.length > 0) {
          fileInputs[0].files = dt.files;
          fileInputs[0].dispatchEvent(new Event('input', { bubbles: true }));
          fileInputs[0].dispatchEvent(new Event('change', { bubbles: true }));
          sendResponse({ ok: true, staged: items.length });
        } else {
          sendResponse({ ok: false, reason: '未检测到文件上传控件' });
        }
      } catch (err) {
        sendResponse({ ok: false, reason: String(err) });
      }
      return true;
    }
  });
})();
