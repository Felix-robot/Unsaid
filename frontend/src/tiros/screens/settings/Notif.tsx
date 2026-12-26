/* 通知: per-event switches (NotificationPreference) for what lands in the in-app notifications. There is no system
   push yet. What Tiro may use (memory, public tags) is set on 我的 Tiro, the only place for it. */
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { NotificationsService } from "@/client"
import { ErrorBlank, Loading, NavBar, TRow } from "../../core/kit"
import { toast } from "../../core/layers"
import { errText, pk } from "../contacts/people"
import "./settings.css"

const NOTIF_ROWS: [label: string, sub: string, events: string[]][] = [
  ["群消息", "开启了免打扰的群按各自的设置提醒", ["message.created"]],
  ["私聊消息", "", ["direct_message.created"]],
  ["新的关注者", "", ["user.followed"]],
  [
    "Tiro 提醒",
    "Tiro 对你有了新的描述，等你看",
    ["profile.insights.generated"],
  ],
]

export function NotifScreen() {
  const qc = useQueryClient()
  const prefs = useQuery({
    queryKey: pk.notif,
    queryFn: async () =>
      (await NotificationsService.listPreferences({ throwOnError: true })).data,
  })
  const enabled = (ev: string) =>
    prefs.data?.find((x) => x.event_type === ev)?.enabled ?? true
  const set = async (events: string[], on: boolean) => {
    const before = prefs.data
    qc.setQueryData(pk.notif, [
      ...(before ?? []).filter((x) => !events.includes(x.event_type)),
      ...events.map((event_type) => ({ event_type, enabled: on, user_id: "" })),
    ])
    try {
      for (const ev of events)
        await NotificationsService.setPreference({
          path: { event_type: ev },
          body: { enabled: on },
          throwOnError: true,
        })
    } catch (e) {
      toast(errText(e))
    }
    void qc.invalidateQueries({ queryKey: pk.notif })
  }
  return (
    <>
      <NavBar t="通知" />
      <div className="scroll set-scroll">
        {prefs.isPending ? (
          <Loading />
        ) : prefs.isError ? (
          <ErrorBlank error={prefs.error} retry={() => void prefs.refetch()} />
        ) : (
          <>
            <div className="glist set">
              {NOTIF_ROWS.map(([label, sub, events]) => (
                <TRow
                  key={label}
                  t={label}
                  sub={sub || undefined}
                  on={events.every(enabled)}
                  onChange={(on) => void set(events, on)}
                />
              ))}
            </div>
            <p className="foot">
              单个群的免打扰在群资料里设。没打开 Tiros 时收不到通知。
            </p>
          </>
        )}
      </div>
    </>
  )
}
