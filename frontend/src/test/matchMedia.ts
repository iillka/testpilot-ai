type Listener = () => void

const matches = new Map<string, boolean>()
const listeners = new Map<string, Set<Listener>>()

export function setMediaQuery(query: string, value: boolean): void {
  matches.set(query, value)
  listeners.get(query)?.forEach((listener) => listener())
}

export function resetMediaQueries(): void {
  matches.clear()
  listeners.clear()
}

export function installMatchMedia(): void {
  window.matchMedia = (query: string) =>
    ({
      get matches() { return matches.get(query) ?? false },
      media: query,
      onchange: null,
      addEventListener: (_type: string, listener: Listener) => {
        if (!listeners.has(query)) listeners.set(query, new Set())
        listeners.get(query)!.add(listener)
      },
      removeEventListener: (_type: string, listener: Listener) => listeners.get(query)?.delete(listener),
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }) as unknown as MediaQueryList
}
