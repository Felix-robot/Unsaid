/* Screens of this group: 设置 and its pages, 帮助中心, 管理后台. Each entry: route name → component
   (see core/nav.tsx ScreenDef). V9's photos and sound pages are left out (nothing on the web to set there), and
   helpsearch is merged into help. */
import { defineScreens } from "../../core/nav"
import { AccountScreen } from "./Account"
import { HelpScreen } from "./Help"
import { LookScreen } from "./Look"
import { NotifScreen } from "./Notif"
import { PrivacyScreen } from "./Privacy"
import { AdminScreen, SettingsScreen } from "./Settings"
import { AboutScreen, StorageScreen } from "./Storage"

const set = () => "set-scr"
const help = () => "help-scr"

defineScreens({
  settings: { C: SettingsScreen, cls: set },
  account: { C: AccountScreen, cls: set },
  look: { C: LookScreen, cls: set },
  privacy: { C: PrivacyScreen, cls: set },
  notif: { C: NotifScreen, cls: set },
  storage: { C: StorageScreen, cls: set },
  about: { C: AboutScreen, cls: set },
  help: { C: HelpScreen, cls: help },
  admin: { C: AdminScreen, cls: set },
})
