{
  const tools = document.querySelector('.tools');
  const search = document.getElementById('search');
  const buttons = [...tools.querySelectorAll('button')];
  const none = document.getElementById('none');
  let style = '';
  const apply = () => {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const section of document.querySelectorAll('section')) {
      let here = 0;
      for (const item of section.querySelectorAll('li')) {
        const text = item.textContent.toLowerCase();
        const fits = (!style || item.dataset.styles.split(' ').includes(style)) && words.every(w => text.includes(w));
        item.hidden = !fits;
        here += fits;
      }
      section.hidden = !here;
      shown += here;
    }
    none.hidden = shown > 0;
  };
  search.addEventListener('input', apply);
  for (const button of buttons) button.addEventListener('click', () => {
    style = button.dataset.style;
    for (const b of buttons) b.setAttribute('aria-pressed', b === button);
    apply();
  });
  tools.hidden = false;
}
