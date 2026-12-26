/* Screens of this group: 我 (the fourth tab), 通知 (notifs, the bell on 我), 找人 (csearch), profiles (mine and others'), follows
   (关注 / 粉丝 / 互相关注), my QR code, and the profile
   editors (资料, 三板块, 「Tiros 眼中的你」). Each entry: route name → component (see core/nav.tsx ScreenDef). */
import { defineScreens } from "../../core/nav"
import { CalendarScreen } from "./Calendar"
import { ContactSearchScreen, ContactsScreen } from "./Contacts"
import { EditMeScreen } from "./EditMe"
import { FollowsScreen } from "./Follows"
import { InsightsScreen } from "./Insights"
import { NotifsScreen } from "./Notifs"
import { PersonScreen } from "./Profile"
import { QrScreen } from "./Qr"
import { ContactRequestsScreen } from "./Requests"

defineScreens({
  contacts: { C: ContactsScreen, cls: () => "contacts-scr" },
  csearch: { C: ContactSearchScreen, cls: () => "srch-scr" },
  person: { C: PersonScreen, cls: () => "prof" },
  /* my own page is the one I edit */
  me: { C: EditMeScreen },
  editme: { C: EditMeScreen },
  calendar: { C: CalendarScreen, cls: () => "set-scr night" },
  insights: { C: InsightsScreen, cls: () => "set-scr" },
  follows: { C: FollowsScreen, cls: () => "follows-scr" },
  qr: { C: QrScreen },
  /* 12-12: 联系人 = 互相关注; nothing opens these two any more, kept for pages restored after an update */
  contactreqs: { C: ContactRequestsScreen, cls: () => "contacts-scr" },
  notifs: { C: NotifsScreen, cls: () => "notifs-scr" },
})
