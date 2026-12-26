/* What the world behind the pages shows: shared by the Tiro page (near), 消息 (the map) and the chat in front. */
import { useSyncExternalStore } from "react"

interface W {
  /** the conversation with Tiro is in front, the world is out of focus */
  talk: boolean
  /** 消息 as a plain list instead of the map */
  list: boolean
  /** the planet being flown to before its chat opens */
  to: string | null
  /** what is typed next is for this person: chosen in their chat */
  say: { id: string; name: string } | null
  /** the thing whose own talk is in front; null: the main talk */
  thing: string | null
}
let s: W = { talk: false, list: false, to: null, say: null, thing: null }
const subs = new Set<() => void>()
export const setWorld = (p: Partial<W>) => {
  s = { ...s, ...p }
  /* folded, or something is to be said for someone: the next talk is the main one */
  if (!s.talk || s.say) s.thing = null
  for (const f of subs) f()
}
export const getWorld = () => s
export const useWorld = () =>
  useSyncExternalStore(
    (f) => {
      subs.add(f)
      return () => {
        subs.delete(f)
      }
    },
    () => s,
  )
