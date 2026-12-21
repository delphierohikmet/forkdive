// Holds the opening screen until the fonts and the hero photo are ready, 4 s at most.
// Plays on every load. The head script has already set data-ready when motion is unwanted.
(() => {
  const root = document.documentElement, loader = document.getElementById('loader')
  if (root.dataset.ready !== undefined || !loader) return
  const wait = ms => new Promise(done => setTimeout(done, ms))
  const photo = document.querySelector('.water img')
  let ready = false
  Promise.race([
    Promise.allSettled([document.fonts.ready, photo.decode()]),
    wait(3000),
  ]).then(() => { ready = true })

  ;(async () => {
    await wait(620)
    while (!ready) { loader.classList.add('cycling'); await wait(1000) }
    loader.classList.add('leaving')
    await wait(700)
    root.dataset.ready = ''
  })()
})()
