import { Field } from '../ui/Field'
import { Input } from '../ui/Input'
import { Select } from '../ui/Select'
import type { AuthType } from '../../types/api'

export interface AuthValues {
  token: string
  prefix: string
  apiKeyHeader: string
  apiKeyValue: string
  username: string
  password: string
}

export const EMPTY_AUTH: AuthValues = { token: '', prefix: 'Bearer', apiKeyHeader: 'X-API-Key', apiKeyValue: '', username: '', password: '' }

interface AuthSettingsProps {
  type: AuthType
  values: AuthValues
  onTypeChange: (type: AuthType) => void
  onChange: (values: AuthValues) => void
}

const TYPES: { value: AuthType; label: string }[] = [
  { value: 'bearer', label: 'Bearer token' },
  { value: 'api_key', label: 'API key' },
  { value: 'basic', label: 'Basic auth' },
  { value: 'oauth2', label: 'OAuth 2.0' },
  { value: 'none', label: 'No auth' },
]

const DESCRIPTION: Record<AuthType, string> = {
  bearer: 'Sent as an Authorization: Bearer … header.',
  api_key: 'Sent as a request header with the name you choose.',
  basic: 'Sent as an Authorization: Basic … header (base64 of username:password).',
  oauth2: 'OAuth 2.0 sign-in is planned after the MVP. Use a bearer token for now.',
  none: 'The request is sent without credentials.',
}

const PRIVACY = 'Never saved to history or sent to AI.'

export function AuthSettings({ type, values, onTypeChange, onChange }: AuthSettingsProps) {
  const set = (patch: Partial<AuthValues>) => onChange({ ...values, ...patch })
  return (
    <div className="auth-grid">
      <div>
        <Field label="Type">
          {({ id }) => <Select id={id} value={type} options={TYPES} onChange={(e) => onTypeChange(e.target.value as AuthType)} />}
        </Field>
        <p className="muted" style={{ fontSize: 12 }}>{DESCRIPTION[type]}</p>
      </div>
      <div>
        {type === 'bearer' && (
          <>
            <Field label="Token" hint={PRIVACY}>
              {({ id, describedBy }) => <Input id={id} aria-describedby={describedBy} mono type="password" autoComplete="off" placeholder="Paste a token"
                value={values.token} onChange={(e) => set({ token: e.target.value })} />}
            </Field>
            <Field label="Header prefix">
              {({ id }) => <Input id={id} mono style={{ maxWidth: 200 }} value={values.prefix} onChange={(e) => set({ prefix: e.target.value })} />}
            </Field>
          </>
        )}
        {type === 'api_key' && (
          <>
            <Field label="Header name">
              {({ id }) => <Input id={id} mono style={{ maxWidth: 260 }} value={values.apiKeyHeader} onChange={(e) => set({ apiKeyHeader: e.target.value })} />}
            </Field>
            <Field label="Key" hint={PRIVACY}>
              {({ id, describedBy }) => <Input id={id} aria-describedby={describedBy} mono type="password" autoComplete="off" placeholder="Paste an API key"
                value={values.apiKeyValue} onChange={(e) => set({ apiKeyValue: e.target.value })} />}
            </Field>
          </>
        )}
        {type === 'basic' && (
          <>
            <Field label="Username">
              {({ id }) => <Input id={id} autoComplete="off" value={values.username} onChange={(e) => set({ username: e.target.value })} />}
            </Field>
            <Field label="Password" hint={PRIVACY}>
              {({ id, describedBy }) => <Input id={id} aria-describedby={describedBy} type="password" autoComplete="off"
                value={values.password} onChange={(e) => set({ password: e.target.value })} />}
            </Field>
          </>
        )}
      </div>
    </div>
  )
}
