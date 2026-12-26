/* Hold to talk, like WeChat: let go sends, slide left throws it away, slide right puts the words in the field to be
   changed first. Shown only while the server can listen (GET /voice) and this browser can record; else there is only
   typing. The recording is sent once and kept nowhere. */
import { useQuery } from "@tanstack/react-query"
import { type PointerEvent, useEffect, useRef, useState } from "react"
import { authFetch } from "../api/base"
import { Ico } from "./icons"
import { toast } from "./layers"

const MAX_MS = 60_000
const SLIDE = 64

const canRecord = () =>
  typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia

export function useVoice(want: boolean) {
  return !!useQuery({
    queryKey: ["tiros", "voice"],
    enabled: want && canRecord(),
    staleTime: 10 * 60_000,
    queryFn: async () => {
      const r = await authFetch("/voice")
      return r.ok && ((await r.json()) as { on: boolean }).on
    },
  }).data
}

type Way = "send" | "drop" | "edit"
const SAY: Record<Way, string> = {
  send: "松手就发，左滑取消，右滑改字",
  drop: "松手取消",
  edit: "松手后先改文字",
}

export function HoldTalk({
  onText,
}: {
  onText: (text: string, edit: boolean) => void
}) {
  const [way, setWay] = useState<Way | null>(null)
  const [wait, setWait] = useState(false)
  const x0 = useRef(0)
  const held = useRef(false)
  const now = useRef<Way>("send")
  const rec = useRef<{ r: MediaRecorder; t: number; stop: number } | null>(null)

  const start = async () => {
    let mic: MediaStream
    try {
      mic = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch {
      held.current = false
      setWay(null)
      toast("没有拿到麦克风权限，先打字吧")
      return
    }
    const off = () => {
      for (const t of mic.getTracks()) t.stop()
    }
    /* the finger left while the phone was asking for permission */
    if (!held.current) {
      off()
      toast("可以用了，按住说话")
      return
    }
    const mime = MediaRecorder.isTypeSupported("audio/webm")
      ? "audio/webm"
      : "audio/mp4"
    const r = new MediaRecorder(mic, {
      mimeType: mime,
      audioBitsPerSecond: 32_000,
    })
    const parts: Blob[] = []
    r.ondataavailable = (e) => parts.push(e.data)
    const t = performance.now()
    r.onstop = async () => {
      off()
      const how = now.current
      if (how === "drop") return
      if (performance.now() - t < 500) {
        toast("说得太短，按住再说一次")
        return
      }
      setWait(true)
      try {
        const res = await authFetch("/voice", {
          method: "POST",
          headers: { "Content-Type": mime },
          body: new Blob(parts, { type: mime }),
        })
        const j = (await res.json()) as { text?: string; detail?: string }
        if (res.ok && j.text) onText(j.text, how === "edit")
        else toast(j.detail || "没听清，再说一次，或者打字")
      } catch {
        toast("没连上，再说一次，或者打字")
      } finally {
        setWait(false)
      }
    }
    r.start()
    rec.current = { r, t, stop: window.setTimeout(end, MAX_MS) }
  }
  const end = () => {
    held.current = false
    setWay(null)
    const c = rec.current
    rec.current = null
    if (!c) return
    window.clearTimeout(c.stop)
    if (c.r.state !== "inactive") c.r.stop()
  }
  const cancel = () => {
    now.current = "drop"
    end()
  }
  const bye = useRef(cancel)
  bye.current = cancel
  useEffect(() => () => bye.current(), [])

  const down = (e: PointerEvent<HTMLButtonElement>) => {
    if (!e.isPrimary || wait || held.current) return
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    x0.current = e.clientX
    held.current = true
    now.current = "send"
    setWay("send")
    void start()
  }
  const move = (e: PointerEvent) => {
    if (!held.current) return
    const d = e.clientX - x0.current
    /* the button is at the right edge: there is less room that way */
    const next: Way = d < -SLIDE ? "drop" : d > SLIDE / 3 ? "edit" : "send"
    if (next !== now.current) {
      now.current = next
      setWay(next)
    }
  }
  return (
    <>
      {way || wait ? (
        <div className={`talk-tip ${way ?? "wait"}`} role="status">
          <i aria-hidden="true" />
          {way ? SAY[way] : "正在听写…"}
        </div>
      ) : null}
      <button
        type="button"
        className={`send mic${way ? " on" : ""}`}
        aria-label="按住说话"
        disabled={wait}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={end}
        onPointerCancel={cancel}
        onContextMenu={(e) => e.preventDefault()}
      >
        <Ico n="mic" />
      </button>
    </>
  )
}
