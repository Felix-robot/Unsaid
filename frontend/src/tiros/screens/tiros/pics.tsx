/* Images in the private chat with Tiro: picked from the + button, uploaded at once (purpose
   MESSAGE_ATTACHMENT, never bound to a message, so only the sender can open them), sent as the run's
   media_ids; the server describes them (app.vision) and Tiro answers from the description. */
import { useState } from "react"
import { MEDIA_PX, uploadMedia, useMediaUrl } from "../../api/base"
import { Ico } from "../../core/icons"
import { openMenu, toast } from "../../core/layers"
import { pickFile } from "../msgs/qr"
import { openViewer } from "../msgs/ui"

export const MAX_PICS = 4

interface Pic {
  key: string
  url: string
  mediaId?: string
  prog?: number
  error?: string
}

export function usePics() {
  const [pics, setPics] = useState<Pic[]>([])
  const put = (key: string, p: Partial<Pic>) =>
    setPics((old) => old.map((x) => (x.key === key ? { ...x, ...p } : x)))
  const add = async (file: File) => {
    const key = `${Date.now()}-${Math.random()}`
    setPics((old) =>
      old.length >= MAX_PICS
        ? old
        : [...old, { key, url: URL.createObjectURL(file), prog: 0 }],
    )
    try {
      const mediaId = await uploadMedia(file, "MESSAGE_ATTACHMENT", {
        onProgress: (f) => put(key, { prog: f }),
      })
      put(key, { mediaId, prog: undefined })
    } catch (e) {
      const msg = e instanceof Error ? e.message : "图片上传失败"
      put(key, { error: msg, prog: undefined })
      toast(msg)
    }
  }
  const remove = (key: string) =>
    setPics((old) => {
      const gone = old.find((x) => x.key === key)
      if (gone) URL.revokeObjectURL(gone.url)
      return old.filter((x) => x.key !== key)
    })
  const clear = () =>
    setPics((old) => {
      for (const x of old) URL.revokeObjectURL(x.url)
      return []
    })
  const ok = pics.filter((p) => p.mediaId)
  return {
    pics,
    add,
    remove,
    clear,
    full: pics.length >= MAX_PICS,
    busy: pics.some((p) => p.prog !== undefined),
    mediaIds: ok.map((p) => p.mediaId as string),
  }
}

/** the + button's menu: 照片 / 拍摄 */
export function picMenu(el: HTMLButtonElement, onFile: (f: File) => void) {
  const pick = (accept: string, capture?: string) => () =>
    void pickFile(accept, capture).then((f) => {
      if (f) onFile(f)
    })
  openMenu(
    el,
    [
      {
        icon: "image",
        label: "照片",
        onClick: pick("image/png,image/jpeg,image/webp,image/heic,image/heif"),
      },
      {
        icon: "camera",
        label: "拍摄",
        onClick: pick("image/*", "environment"),
      },
    ],
    { label: "发图片给 Tiro" },
  )
}

/** thumbnails above the field while composing */
export function PicStrip({
  pics,
  onRemove,
}: {
  pics: Pic[]
  onRemove: (key: string) => void
}) {
  if (!pics.length) return null
  return (
    <div className="pa-pics">
      {pics.map((p) => (
        <div key={p.key} className={`pa-pic${p.error ? " err" : ""}`}>
          <img src={p.url} alt="待发送的图片" />
          {p.prog !== undefined ? (
            <span className="pa-pic-prog">{Math.round(p.prog * 100)}%</span>
          ) : null}
          <button
            type="button"
            className="pa-pic-x"
            aria-label="移除这张图片"
            onClick={() => onRemove(p.key)}
          >
            <Ico n="close" />
          </button>
        </div>
      ))}
    </div>
  )
}

function SentPic({ id }: { id: string }) {
  const url = useMediaUrl(id, MEDIA_PX.chat)
  const full = useMediaUrl(id)
  return (
    <button
      type="button"
      className="pa-sent-pic"
      aria-label="查看图片"
      onClick={() => full && openViewer(full, "image", "图片", id)}
    >
      {url ? <img src={url} alt="发给 Tiro 的图片" /> : <Ico n="image" />}
    </button>
  )
}

/** images the user sent, shown above their text */
export function SentPics({ ids }: { ids: string[] }) {
  if (!ids.length) return null
  return (
    <div className="pa-sent-pics">
      {ids.map((id) => (
        <SentPic key={id} id={id} />
      ))}
    </div>
  )
}

/** the user's own message: images from content_json, text as typed (without the 「[图片：…]」 added for the model) */
/** the mark that tells the server what a line is for stays out of the bubble */
export const plainAsk = (text: string) => text.replace(/^【生成我的名片】/, "")

export function userParts(m: {
  content: string
  content_json?: Record<string, unknown> | null
}): { ids: string[]; text: string } {
  const cj = (m.content_json ?? {}) as { images?: unknown; text?: unknown }
  const ids = Array.isArray(cj.images) ? cj.images.map(String) : []
  if (!ids.length) return { ids, text: m.content }
  const text = typeof cj.text === "string" ? cj.text : ""
  return { ids, text: text === "[图片]" ? "" : text }
}
