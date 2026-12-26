/* Tiros assistant group: the agent conversation (root tab), the agent page, its look, memory, persona and records. */
import "./tiros-agent.css"
import { defineScreens } from "../../core/nav"
import { AgentScreen, BotEditScreen } from "./AgentScreen"
import { MemoryScreen } from "./MemoryScreen"
import { RecordsScreen } from "./RecordsScreen"
import { TheirTiroScreen } from "./Theirs"
import { TirosScreen } from "./TirosScreen"

defineScreens({
  tiros: { C: TirosScreen, cls: () => "sky-scr", bottom: true },
  theirtiro: {
    C: TheirTiroScreen,
    cls: () => "sky-scr their-scr",
    bottom: true,
  },
  agent: { C: AgentScreen, cls: () => "agent-scr" },
  botedit: { C: BotEditScreen, cls: () => "be-scr" },
  memory: { C: MemoryScreen },
  records: { C: RecordsScreen, cls: () => "records-scr" },
})
