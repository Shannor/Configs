---
title: Use Regex Over String Literals in Queries
impact: MEDIUM
impactDescription: makes tests more resilient to case and whitespace changes
description: makes tests more resilient to case and whitespace changes
tags: testing, queries, regex, getByRole, getByText, query, text-matching
---

## Use Regex Over String Literals in Queries

When querying elements by text in React Testing Library, use case-insensitive regex patterns (e.g., `/submit/i`) instead of exact string literals. This makes tests more resilient to text case changes and reduces brittle test failures.

**Incorrect (using string literals):**

```tsx
import { render } from '@/test/test-utils'

test('submits form', async () => {
  const { user, getByRole, getByText } = render(<LoginForm />)

  await user.type(getByRole('textbox', { name: 'Username' }), 'testuser')
  await user.click(getByRole('button', { name: 'Submit' }))

  expect(getByText('Login successful')).toBeInTheDocument()
})
```

**Correct (using regex):**

```tsx
import { render } from '@/test/test-utils'

test('submits form', async () => {
  const { user, getByRole, getByText } = render(<LoginForm />)

  await user.type(getByRole('textbox', { name: /username/i }), 'testuser')
  await user.click(getByRole('button', { name: /submit/i }))

  expect(getByText(/login successful/i)).toBeInTheDocument()
})
```
