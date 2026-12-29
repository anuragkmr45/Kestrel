// K05 compilation probe for the typed workspace. K09 supplies the thread view.
import type { TurnStatus } from "../lib/api/generated/client"
const status: TurnStatus = "queued"
export default function Home() {
  return <main><h1>Kestrel</h1><p>Synthetic workspace · {status}</p></main>
}
