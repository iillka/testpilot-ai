import type { ReactNode } from 'react'

interface TagProps {
  ai?: boolean
  children: ReactNode
}

export function Tag({ ai = false, children }: TagProps) {
  return <span className={ai ? 'tag src-ai' : 'tag'}>{children}</span>
}
