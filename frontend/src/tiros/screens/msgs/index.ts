/* Screens of the messages group. Each entry: route name → component (see core/nav.tsx ScreenDef).
   Members and invitations of a group are sheets over 群资料 (group.tsx), not pages of their own. */
import { defineScreens } from "../../core/nav"
import { BriefScreen } from "./brief"
import { ChatScreen } from "./chat"
import { ChatInfoScreen, GroupScreen } from "./group"
import { JoinCodeScreen } from "./join"
import { JoinedScreen, MsgsScreen } from "./list"
import { AnnounceScreen } from "./org"
import { PickUsersScreen } from "./pick"
import { ReportScreen } from "./report"
import { MsgSearchScreen } from "./search"

defineScreens({
  msgs: { C: MsgsScreen, cls: () => "msgs-scr map-scr" },
  chat: { C: ChatScreen, cls: () => "chat", bottom: true },
  chatinfo: { C: ChatInfoScreen, cls: () => "set-scr" },
  group: { C: GroupScreen, cls: () => "info" },
  joined: { C: JoinedScreen },
  joincode: { C: JoinCodeScreen, cls: () => "info night" },
  pickusers: { C: PickUsersScreen, cls: () => "pick-scr" },
  report: { C: ReportScreen, cls: () => "set-scr" },
  msearch: { C: MsgSearchScreen },
  brief: { C: BriefScreen, cls: () => "info" },
  announce: { C: AnnounceScreen, cls: () => "set-scr" },
})
