import { useEffect } from "react"

function iconLink(): HTMLLinkElement {
  let link = document.querySelector<HTMLLinkElement>("link[rel=icon]")
  if (!link) {
    link = document.createElement("link")
    link.rel = "icon"
    link.type = "image/svg+xml"
    document.head.appendChild(link)
  }
  return link
}

// While lines need you, the tab says how many and the favicon ring turns signal red with a dot. App is the only caller.
export function useTabAlert(count: number, title: string) {
  useEffect(() => {
    document.title = count > 0 ? `(${count}) Your turn · Workbench` : title
    iconLink().setAttribute("href", count > 0 ? "/favicon-alert.svg" : "/favicon.svg")
  }, [count, title])
}
