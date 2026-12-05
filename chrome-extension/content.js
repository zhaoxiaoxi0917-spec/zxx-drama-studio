chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === 'EXTRACT_PAGE_SUMMARY') {
    const imgs = [...document.querySelectorAll('img')]
      .map((i) => i.src)
      .filter((s) => s && (s.startsWith('http://') || s.startsWith('https://')))
      .slice(0, 12);
    sendResponse({
      title: document.title || '',
      url: location.href || '',
      text: (document.body ? document.body.innerText : '').slice(0, 12000),
      images: [...new Set(imgs)],
    });
    return true;
  }

  if (msg?.type === 'FILL_PROMPT_DRAFT') {
    const promptText = msg.prompt || '';
    const selectors = ["textarea[placeholder*='prompt' i]", 'textarea', "[contenteditable='true']"];
    let target = null;
    for (const sel of selectors) {
      const els = [...document.querySelectorAll(sel)].filter((el) => el.offsetParent !== null);
      if (els.length) {
        target = els[0];
        break;
      }
    }
    if (!target) {
      sendResponse({ ok: false, reason: '未检测到可见输入框（已保留在剪贴板）' });
      return true;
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
      target.innerText = promptText;
      target.dispatchEvent(new Event('input', { bubbles: true }));
    }
    sendResponse({ ok: true, chars: promptText.length });
    return true;
  }
});
