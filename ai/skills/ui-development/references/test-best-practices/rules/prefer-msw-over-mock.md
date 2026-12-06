---
title: Prefer MSW Over Mocking API Calls
impact: MEDIUM
impactDescription: ensures realistic API behavior and more maintainable test mocking
description: ensures realistic API behavior and more maintainable test mocking, testing, msw, mocking, api, http, fetch, axios, network
tags: testing, msw, mocking, api, http, fetch, axios, network
---

## Prefer MSW Over Mocking API Calls

When testing components that make API REST calls, use Mock Service Worker (MSW) handlers instead of mocking fetch, axios, or other HTTP libraries directly. MSW intercepts requests at the network level, providing more realistic API behavior and avoiding brittle implementation-specific mocks.

**Incorrect (mocking fetch or axios directly):**

```tsx
import { render } from '@/test/test-utils'
import { vi } from 'vitest'

test('uploads image successfully', async () => {
  const mockFetch = vi.spyOn(global, 'fetch').mockResolvedValue({
    ok: true,
    json: async () => ({ url: 'https://example.com/image.jpg' }),
  } as Response)

  const { user, getByRole } = render(<UploadImageForm />)

  await user.click(getByRole('button', { name: /upload/i }))

  expect(mockFetch).toHaveBeenCalledWith('/api/v1/me/img-upload', expect.any(Object))
})
```

**Correct (using MSW handlers):**

```tsx
import { render } from '@/test/test-utils'
import { http, HttpResponse } from 'msw'
import { server } from '@/test/setup'

// For reusable handlers, add to your global MSW setup
// For test-specific handlers, use server.use() in the test file
server.use(
  http.post('http://localhost:3000/api/v1/me/img-upload', () => {
    return HttpResponse.json({ url: 'https://example.com/image.jpg' })
  })
)

test('uploads image successfully', async () => {
  const { user, getByRole } = render(<UploadImageForm />)

  await user.click(getByRole('button', { name: /upload/i }))

  // Assertions based on UI updates rather than mock calls
  expect(await screen.findByText(/upload successful/i)).toBeInTheDocument()
})
```
