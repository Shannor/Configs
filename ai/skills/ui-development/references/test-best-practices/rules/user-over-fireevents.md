---
title: Use user-event Over fireEvent
impact: MEDIUM
impactDescription: ensures realistic user interaction simulation in tests
description: ensures realistic user interaction simulation in tests
tags: testing, user-event, fireEvent, user interaction, user, click, type
---

## Use user-event Over fireEvent

When writing tests with React Testing Library, always use the `user` object returned from the custom `render` function instead of importing and using `fireEvent` directly. The `user` object provides more realistic user interactions that better match how users actually interact with your application.

**Incorrect (using fireEvent):**

```tsx
import { fireEvent } from '@testing-library/react'
import { render } from '@/test/test-utils'

test('submits form', () => {
  const { getByRole } = render(<LoginForm />)

  fireEvent.change(getByRole('textbox', { name: /username/i }), {
    target: { value: 'testuser' }
  })
  fireEvent.click(getByRole('button', { name: /submit/i }))

  // ...
})
```

**Correct (using user from render):**

```tsx
import { render } from '@/test/test-utils'

test('submits form', async () => {
  const { user, getByRole } = render(<LoginForm />)

  await user.type(getByRole('textbox', { name: /username/i }), 'testuser')
  await user.click(getByRole('button', { name: /submit/i }))

  // ...
})
```
