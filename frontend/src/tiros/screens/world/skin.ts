/* Whose felt is whose: mothers are the warm knitted planet with the orange Tiro, everyone else the blue patchwork. */
import mom from "../../assets/wool/tiro_mom.webp"
import own from "../../assets/wool/tiro_own.webp"

export const isMom = (name: string | null | undefined) =>
  /^(妈妈?|老妈|娘|母亲)$/.test((name ?? "").trim())
export const feltTiro = (name: string | null | undefined) =>
  isMom(name) ? mom : own
