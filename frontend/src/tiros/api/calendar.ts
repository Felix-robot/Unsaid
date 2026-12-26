/* 日历 (backend app/bump/calendar.py): what I settled with others, and my own lines. Nobody else sees it. */
import { useQuery } from "@tanstack/react-query"
import { orgCall } from "./org"

export interface CalItem {
  id: string
  own: boolean
  title: string
  /** 2026-12-30 */
  date: string
  /** minutes after midnight, null = the whole day */
  s: number | null
  e: number | null
  /** 中午 / 晚上…: said without an hour, s is null then */
  part?: string | null
  peer: { user_id: string; name: string } | null
}
export const calKey = ["tiros", "calendar"] as const
export const useCalendar = () =>
  useQuery({
    queryKey: calKey,
    queryFn: () => orgCall<CalItem[]>("/calendar"),
    staleTime: 10_000,
  })
export const addCal = (title: string, date: string, s: number | null) =>
  orgCall<{ id: string }>("/calendar", {
    method: "POST",
    body: JSON.stringify({ title, date, s }),
  })
export const removeCal = (id: string) =>
  orgCall<{ ok: boolean }>(`/calendar/${id}`, { method: "DELETE" })
