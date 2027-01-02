// Opens the device's share menu, or copies the link where there is none.
const share = async (button, title, url) => {
  if (navigator.share) {
    try { await navigator.share({ title, url }); return; } catch (error) { if (error.name === 'AbortError') return; }
  }
  const label = button.dataset.label ||= button.textContent;
  try { await navigator.clipboard.writeText(url); button.textContent = 'Link copied'; }
  catch { button.textContent = 'Could not copy'; }
  setTimeout(() => { button.textContent = label; }, 2000);
};
{
  const button = document.getElementById('share');
  const url = document.querySelector('link[rel=canonical]').href;
  button.addEventListener('click', () => share(button, document.title, url));
  button.hidden = false;
}
