import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { RichText } from '../components/RichText'

describe('RichText', () => {
  it('renders **bold** and `code`', () => {
    const { container } = render(<RichText text="Use **8 tests** for `GET /users`." />)
    expect(container.querySelector('b')).toHaveTextContent('8 tests')
    expect(container.querySelector('code')).toHaveTextContent('GET /users')
    expect(container).toHaveTextContent('Use 8 tests for GET /users.')
  })

  it('shows HTML in the text as plain text instead of running it', () => {
    const { container } = render(<RichText text={'<img src=x onerror="alert(1)"> **hi**'} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container).toHaveTextContent('<img src=x onerror="alert(1)"> hi')
  })

  it('leaves unmatched markers alone', () => {
    const { container } = render(<RichText text="a ** b ` c" />)
    expect(container.querySelector('b, code')).toBeNull()
    expect(container).toHaveTextContent('a ** b ` c')
  })
})
