import { createFileRoute } from "@tanstack/react-router"
import { lazy, Suspense } from "react"

const StagePage = lazy(() =>
  import("@/tiros/screens/tiros/Stage").then((m) => ({ default: m.StagePage })),
)

// The big screen at an event; works only while the group's code is listed in STAGE_CODES (backend routes/venue.py).
export const Route = createFileRoute("/stage/$code")({
  component: Stage,
  head: () => ({ meta: [{ title: "现场 - Tiros" }] }),
})

function Stage() {
  const { code } = Route.useParams()
  return (
    <Suspense fallback={null}>
      <StagePage code={code} />
    </Suspense>
  )
}
