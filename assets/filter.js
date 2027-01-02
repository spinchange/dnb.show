{
  const tools = document.querySelector('.tools');
  const search = document.getElementById('search');
  const buttons = [...tools.querySelectorAll('button')];
  const none = document.getElementById('none');
  const items = [...document.querySelectorAll('li[data-styles]')];
  // Read the searchable text before the star and share buttons are added to it.
  const texts = new Map(items.map(item => [item, item.textContent.toLowerCase()]));
  const KEY = 'dnb.show stars';
  const fresh = document.getElementById('new');
  let style = '';

  const load = () => {
    try { return new Set(JSON.parse(localStorage.getItem(KEY)) || []); } catch { return new Set(); }
  };
  const save = () => {
    // Private windows can refuse storage. Stars then last until the page closes.
    try {
      if (stars.size) localStorage.setItem(KEY, JSON.stringify([...stars]));
      else localStorage.removeItem(KEY);
    } catch {}
  };
  let stars = load();

  const apply = () => {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const section of document.querySelectorAll('section:not(#new)')) {
      let here = 0;
      for (const item of section.querySelectorAll('li')) {
        const inStyle = !style || (style === 'starred' ? stars.has(item.id) : item.dataset.styles.split(' ').includes(style));
        const fits = inStyle && words.every(w => texts.get(item).includes(w));
        item.hidden = !fits;
        here += fits;
      }
      section.hidden = !here;
      shown += here;
    }
    if (fresh) fresh.hidden = Boolean(style || words.length);
    none.hidden = shown > 0;
    none.textContent = shown ? '' : style === 'starred' && !words.length
      ? 'Nothing starred yet. Star anything in the list and it will be listed here.'
      : 'Nothing matches. Try a different word or style.';
  };

  const share = async (button, title, url) => {
    if (navigator.share) {
      try { await navigator.share({ title, url }); return; } catch (error) { if (error.name === 'AbortError') return; }
    }
    const label = button.dataset.label ||= button.textContent;
    try { await navigator.clipboard.writeText(url); button.textContent = 'Link copied'; }
    catch { button.textContent = 'Could not copy'; }
    setTimeout(() => { button.textContent = label; }, 2000);
  };

  const make = (text, label) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = text;
    button.setAttribute('aria-label', label);
    return button;
  };
  const home = location.origin + location.pathname;
  const painters = items.map(item => {
    const name = item.querySelector('h3').textContent;
    const star = make('', `Star ${name}`);
    const send = make('Share', `Share ${name}`);
    const paint = () => {
      const on = stars.has(item.id);
      star.textContent = on ? '★ Starred' : '☆ Star';
      star.setAttribute('aria-pressed', on);
    };
    star.addEventListener('click', () => {
      if (!stars.delete(item.id)) stars.add(item.id);
      save();
      paint();
      if (style === 'starred') apply();
    });
    send.addEventListener('click', () => share(send, `${name} on dnb.show`, `${home}#${item.id}`));
    const row = document.createElement('div');
    row.className = 'act';
    row.append(star, send);
    item.querySelector('.side').append(row);
    paint();
    return paint;
  });
  // Keep two open tabs in step.
  addEventListener('storage', () => { stars = load(); painters.forEach(paint => paint()); apply(); });

  const shareAll = document.getElementById('share');
  shareAll.addEventListener('click', () => share(shareAll, document.title, home));
  shareAll.hidden = false;
  search.addEventListener('input', apply);
  for (const button of buttons) button.addEventListener('click', () => {
    style = button.dataset.style;
    for (const b of buttons) b.setAttribute('aria-pressed', b === button);
    apply();
  });
  tools.hidden = false;
  // The buttons above change the page height, so go back to a shared entry.
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
}
