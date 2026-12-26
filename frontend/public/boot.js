/* Runs before the app (a plain script in index.html's head, so it is allowed by the CSP):
   1. the colour scheme of the loading screen follows the user's theme setting (core/prefs.ts "tiros-ui");
   2. preload the chunks this first screen needs (the list is written into index.html at build time by
      vite.config.ts routePreload): the app for a signed-in visit to /, the welcome or sign-in page otherwise;
   3. live builds (TIROS_ASSET_BASE): the hashed files come from a bucket in mainland China ("base" in the list).
      About one connection in fifty to it never opens or stops half way (measured 12-26), and a browser puts no
      time limit on a script it is loading: one such file left the loading screen up for good. So the files of the
      first screen are fetched here first, six at a time, each with a limit on silence: no new byte for a while ->
      that connection is dropped and the file asked for again on a new one. The app starts once all are in the
      browser's cache, so it never waits on the network itself.
      - a file fails three times -> this load uses our own server in Hong Kong (same files, same paths; from the
        mainland it is far slower, so only for LOCAL_FOR, localStorage tiros-asset-local);
      - a chunk fails later (vite:preloadError) -> reload once, and only if that happens again with ?asset=local;
      - then, with the first screen up, the next ones are fetched the same way (the app itself while someone is
        still on 注册);
      - ?asset=local forces our server, ?asset=cdn goes back to the CDN.
      Built files refer to each other by relative URLs, so everything follows where the entry script came from. */
;(() => {
  try {
    const t = JSON.parse(localStorage.getItem("tiros-ui") || "{}").theme
    if (
      t === "dark" ||
      (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches)
    )
      document.documentElement.classList.add("dk")
  } catch {}
  let m = {}
  try {
    const el = document.getElementById("tiros-preload")
    if (el) m = JSON.parse(el.textContent)
  } catch {}
  const KEY = "tiros-asset-local"
  const LOCAL_FOR = 10 * 60 * 1000
  const stayLocal = () => {
    try {
      localStorage.setItem(KEY, String(Date.now()))
    } catch {}
  }
  let base = m.base || ""
  if (base) {
    try {
      const u = new URL(location.href)
      const q = u.searchParams.get("asset")
      if (q) {
        if (q === "local") stayLocal()
        else localStorage.removeItem(KEY)
        if (q === "local") base = ""
        u.searchParams.delete("asset")
        history.replaceState(history.state, "", u.pathname + u.search + u.hash)
      }
      if (Date.now() - Number(localStorage.getItem(KEY) || 0) < LOCAL_FOR)
        base = ""
    } catch {}
  }
  const add = (href, kind, from) => {
    const el = document.createElement(kind === "js" ? "script" : "link")
    el.crossOrigin = ""
    if (kind === "js") {
      el.type = "module"
      el.src = from + href
    } else {
      el.rel = kind
      if (kind === "preload") el.as = "style"
      el.href = from + href
    }
    document.head.appendChild(el)
  }
  /* one file into the browser's cache; gives up after `quiet` ms without a new byte */
  const once = async (url, quiet) => {
    const stop = new AbortController()
    let t = 0
    const wait = () => {
      clearTimeout(t)
      t = setTimeout(() => stop.abort(), quiet)
    }
    wait()
    try {
      const r = await fetch(url, {
        credentials: "same-origin",
        signal: stop.signal,
      })
      if (!r.ok) throw new Error(String(r.status))
      const from = r.body?.getReader?.()
      if (!from) await r.arrayBuffer()
      else while (!(await from.read()).done) wait()
    } finally {
      clearTimeout(t)
    }
  }
  const QUIET = [2500, 4000, 6000]
  const get = async (url) => {
    for (let i = 0; ; i++)
      try {
        return await once(url, QUIET[i])
      } catch (e) {
        if (i === QUIET.length - 1) throw e
      }
  }
  /* six at a time: that is all a browser opens to one HTTP/1.1 server, and waiting in line is not silence */
  const all = async (files, from) => {
    const left = [...new Set(files)]
    const next = async () => {
      for (let h = left.shift(); h; h = left.shift()) await get(from + h)
    }
    await Promise.all([1, 2, 3, 4, 5, 6].map(next))
  }
  try {
    const p = location.pathname
    const signedIn = !!localStorage.getItem("access_token")
    const joining = p.startsWith("/join/")
    const k =
      p === "/" || joining
        ? signedIn
          ? "app"
          : joining
            ? "signup"
            : "welcome"
        : { "/welcome": "welcome", "/login": "login", "/signup": "signup" }[p]
    const e = m.entry
    const first = m[k] || []
    if (!e)
      for (const h of first)
        add(h, h.endsWith(".css") ? "preload" : "modulepreload", base)
    else {
      const parsed = new Promise((ok) => {
        if (document.readyState === "loading")
          document.addEventListener("DOMContentLoaded", ok, { once: true })
        else ok()
      })
      const go = async () => {
        if (base)
          await all([e.js, ...e.css, ...e.pre, ...first], base).catch(() => {
            stayLocal()
            base = ""
          })
        await parsed
        for (const h of e.css) add(h, "stylesheet", base)
        add(e.js, "js", base)
        if (!base) return
        await new Promise((ok) => setTimeout(ok, 1500))
        await all(
          [...(k === "app" ? [] : m.app || []), ...(m.groups || [])],
          base,
        )
      }
      go().catch(() => {})
    }
  } catch {}
  /* last resort, should something else keep the loading screen up: load the page again, once */
  if (base)
    setTimeout(() => {
      try {
        if (!document.querySelector("#root > .boot")) return
        if (sessionStorage.getItem("tiros-boot-again")) return
        sessionStorage.setItem("tiros-boot-again", "1")
        location.reload()
      } catch {}
    }, 30000)
  addEventListener("vite:preloadError", (ev) => {
    if (!base) return
    ev.preventDefault()
    const u = new URL(location.href)
    try {
      if (sessionStorage.getItem("tiros-chunk-again")) {
        stayLocal()
        u.searchParams.set("asset", "local")
      }
      sessionStorage.setItem("tiros-chunk-again", "1")
    } catch {}
    location.replace(u.href)
  })
})()
