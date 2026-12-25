// A PAGE THAT IS CLOSED WRITES NOTHING AND LEADS NOWHERE. A page is closed by a step to
// another address, by a sign-out, and when another person has signed in in the tab: what
// it had asked for is answered later all the same, and by then the address, the drafts and
// the cookie are of whoever came after. So every page asks `closed()` after every `await`,
// before it touches the router, `kept.ts` or the API.

import { onBeforeUnmount } from 'vue'

export function useClosed(): () => boolean {
  let closed = false
  onBeforeUnmount(() => {
    closed = true
  })
  return () => closed
}
