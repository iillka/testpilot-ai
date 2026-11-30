import type { CSSProperties } from 'react'


export type IconName =
  | 'ai-pulse' | 'alert' | 'braces' | 'check-circle' | 'chevron-down' | 'collection' | 'command'
  | 'copy' | 'dashboard' | 'edit' | 'filter' | 'globe' | 'history' | 'key' | 'menu' | 'moon'
  | 'play' | 'plus' | 'results' | 'search' | 'send' | 'settings' | 'sun' | 'timer' | 'trash'
  | 'workspace' | 'x-circle'

const SPRITE_URL = `${import.meta.env.BASE_URL}sprite.svg`

interface IconProps {
  name: IconName
  className?: string
  style?: CSSProperties
}

export function Icon({ name, className = 'icon', style }: IconProps) {
  return (
    <svg className={className} style={style} aria-hidden="true" focusable="false" data-icon={name}>
      <use href={`${SPRITE_URL}#i-${name}`} />
    </svg>
  )
}
