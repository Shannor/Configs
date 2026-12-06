---
title: Use Return Values From Custom Render
impact: MEDIUM
impactDescription: reduces reliance on global screen object, improves test clarity and scoping
description: prefer destructuring queries from the render return value over importing screen
tags: testing, render, screen, queries, getByRole, getByText, destructure, custom-render
---

## Use Return Values From Custom Render

When writing tests, always destructure and use the query functions returned from the custom `render` call instead of importing and using the global `screen` object. The custom render in `@/test/test-utils` returns `user`, `store`, and all standard RTL query functions (`getByRole`, `getByText`, `queryByText`, `container`, etc.). Using the return value keeps queries scoped to the rendered output and makes the test easier to follow.

**Incorrect (using global screen):**

```tsx
import { render, screen, within } from '@/test/test-utils'

test('displays subscriber details', async () => {
  render(<SubscriberCard name="Jane" tags={['VIP', 'Speaker']} />)

  expect(screen.getByRole('heading', { name: /jane/i })).toBeInTheDocument()
  expect(screen.getByText(/vip/i)).toBeInTheDocument()

  await screen.findByText(/speaker/i)

  const list = screen.getByTestId('tag-list')
  expect(within(list).getAllByTestId('tag')).toHaveLength(2)
})
```

**Correct (using render return values):**

```tsx
import { render } from '@/test/test-utils'

test('displays subscriber details', async () => {
  const { getByRole, getByText, findByText, getByTestId } = render(
    <SubscriberCard name="Jane" tags={['VIP', 'Speaker']} />,
  )

  expect(getByRole('heading', { name: /jane/i })).toBeInTheDocument()
  expect(getByText(/vip/i)).toBeInTheDocument()

  await findByText(/speaker/i)

  const list = getByTestId('tag-list')
  expect(list.querySelectorAll('[data-testid="tag"]')).toHaveLength(2)
})
```

**Also applies to user and container:**

```tsx
import { render } from '@/test/test-utils'

test('submits the form', async () => {
  const onSubmit = vi.fn()
  const { user, getByRole, container } = render(
    <EditForm onSubmit={onSubmit} />,
  )

  await user.type(getByRole('textbox', { name: /name/i }), 'Jane')
  await user.click(getByRole('button', { name: /save/i }))

  expect(onSubmit).toHaveBeenCalledWith({ name: 'Jane' })

  // container is also available when you need direct DOM access
  const input = container.querySelector('#email') as HTMLInputElement
  expect(input).toBeDisabled()
})
```

### Why

- **Scoping:** Return values are bound to a specific render call. In tests with multiple renders or cleanup cycles, `screen` can reference stale DOM state.
- **Clarity:** Destructuring at the top of a test makes it obvious which queries the test uses.
- **Consistency:** The custom render already bundles `user` and `store` alongside the queries — destructuring them together keeps the pattern uniform.
