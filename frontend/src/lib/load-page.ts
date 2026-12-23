/** A full load instead of a change of route: nothing of the page before stays in memory. */
export function loadPage(path: string): void {
  window.location.assign(path)
}
