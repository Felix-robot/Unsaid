import { createFileRoute } from "@tanstack/react-router"
import { OrgReturnPage } from "@/tiros/auth/AuthPages"

// The organization's sign-in page sends people back here with ?code&state (also to bind an account while
// signed in, so no redirect for signed-in people).
export const Route = createFileRoute("/oauth/$key")({
  component: OrgReturnRoute,
  head: () => ({ meta: [{ title: "登录 - Tiros" }] }),
})

function OrgReturnRoute() {
  const { key } = Route.useParams()
  return <OrgReturnPage orgKey={key} />
}
