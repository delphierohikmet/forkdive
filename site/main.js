// Questions open and close smoothly. Without this script they still open, just at once.
const calm = matchMedia('(prefers-reduced-motion: reduce)')
const timing = { duration: 380, easing: 'cubic-bezier(.16, 1, .3, 1)' }

for (const item of document.querySelectorAll('.faq details')) {
  const summary = item.querySelector('summary')
  let moving

  summary.addEventListener('click', e => {
    if (calm.matches) return
    e.preventDefault()
    const from = item.offsetHeight
    const opening = !item.open || item.classList.contains('closing')
    moving?.cancel()                         // a second click turns it around from where it is
    item.classList.toggle('closing', !opening)
    item.open = true
    const edge = item.offsetHeight - item.clientHeight
    const to = opening ? item.offsetHeight : summary.offsetHeight + edge
    moving = item.animate({ height: [`${from}px`, `${to}px`] }, timing)
    moving.onfinish = () => {
      moving = undefined
      if (!opening) item.open = false
      item.classList.remove('closing')
    }
  })
}

// Language menu: remember the choice, close on Escape or a click elsewhere.
const menu = document.getElementById('lang')
menu.addEventListener('click', e => {
  const link = e.target.closest('[data-lang]')
  if (link) try { localStorage.setItem('lang', link.dataset.lang) } catch {}
})
addEventListener('click', e => { if (!menu.contains(e.target)) menu.open = false })
addEventListener('keydown', e => {
  if (e.key !== 'Escape' || !menu.open) return
  menu.open = false
  menu.firstElementChild.focus()
})
