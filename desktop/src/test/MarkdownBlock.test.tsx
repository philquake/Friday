import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { MarkdownBlock } from '../components/chat/MarkdownBlock'

describe('MarkdownBlock', () => {
  it('does not turn untrusted text into scripts, handlers or remote images', () => {
    const content = [
      '<img src=x onerror="alert(1)">',
      '<script>alert(1)</script>',
      'text <b onclick=alert(1)>inline</b>',
      '[run](javascript:alert(1))',
      '![leak](https://evil.example/?q=secret)',
    ].join('\n\n')
    const { container } = render(<MarkdownBlock content={content} />)
    expect(container.querySelector('img, script, b, [onclick], [onerror]')).toBeNull()
    const hrefs = [...container.querySelectorAll('a')].map(a => a.getAttribute('href'))
    expect(hrefs).toEqual(['https://evil.example/?q=secret'])
  })

  it('keeps ordinary formatting and links', () => {
    const { container } = render(<MarkdownBlock content={'**bold** [site](https://example.com)'} />)
    expect(container.querySelector('strong')).not.toBeNull()
    expect(container.querySelector('a')?.getAttribute('href')).toBe('https://example.com')
  })
})
