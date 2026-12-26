import type { Prefs } from "./prefs"

/** it is always night here: one look, on every page */
const NIGHT = {
  acc: "#f0cfa0",
  text: "#f0cfa0",
  soft: "rgb(240 207 160 / 0.14)",
  tint: "#2b2a3a",
  line: "rgb(240 207 160 / 0.4)",
  on: "#2a2030",
  press: "#dfbd8d",
}
const PAGE = "#131830"

/** Writes the accent variables on the phone element and the page chrome colours (V9 applyTheme). */
export function applyTheme(phone: HTMLElement, p: Prefs, reduced: boolean) {
  const t = NIGHT
  phone.classList.add("dark")
  const map: Record<string, string> = {
    "--acc": t.acc,
    "--acc-text": t.text,
    "--acc-soft": t.soft,
    "--acc-tint": t.tint,
    "--acc-line": t.line,
    "--on-acc": t.on,
    "--acc-press": t.press,
  }
  for (const [k, v] of Object.entries(map)) phone.style.setProperty(k, v)
  phone.classList.toggle("rm", reduced)
  phone.classList.toggle("big-text", p.textSize === 1)
  phone.dataset.theme = "dark"
  /* the page too: what sits outside the phone element took its text colours from the system scheme */
  document.documentElement.dataset.theme = "dark"
  /* index.html has one per system scheme; the app's own setting wins, so both get the same colour */
  const metas = [
    ...document.querySelectorAll<HTMLMetaElement>("meta[name=theme-color]"),
  ]
  if (!metas.length) {
    const meta = document.createElement("meta")
    meta.name = "theme-color"
    document.head.append(meta)
    metas.push(meta)
  }
  for (const meta of metas) meta.content = PAGE
  /* phones: the page behind the app (rubber-band overscroll, the strip under WeChat's title bar) is the app's
     own background; wider screens show the phone frame on a darker backdrop */
  const phoneSized = window.matchMedia("(max-width: 760px)").matches
  document.body.style.background = phoneSized ? PAGE : "#0a0d1a"
}
