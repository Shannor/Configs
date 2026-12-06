---
name: test-best-practices
description: React Testing Library best practices for writing maintainable and realistic tests. This skill should be used when writing, reviewing, or refactoring test files to ensure proper testing patterns. Triggers on tasks involving test creation, test updates, or test reviews.
license: MIT
metadata:
  author: Shannor Trotty
  version: "1.0.0"
---

# Testing Best Practices

Best practices for writing tests with React Testing Library, focusing on realistic user interactions and maintainable test patterns.

## When to Apply

Reference these guidelines when:
- Writing new test files for React components
- Reviewing existing tests for improvements
- Refactoring test code
- Debugging failing tests
- Implementing user interaction tests

## Rule Categories by Priority

| Priority | Category          | Impact | Focus                     |
|----------|-------------------|--------|---------------------------|
| 1        | User Interactions | MEDIUM | Realistic user simulation |
| 2        | Query Patterns    | MEDIUM | Resilient element queries |
| 3        | API Mocking       | MEDIUM | Realistic API behavior    |

## Quick Reference

### 1. User Interactions (MEDIUM)

- `user-over-fireevents` - Use user-event instead of fireEvent for realistic interactions

### 2. Query Patterns (MEDIUM)

- `regex-over-string-literal` - Use case-insensitive regex for text queries

### 3. API Mocking (MEDIUM)

- `prefer-msw-over-mock` - Use MSW handlers instead of mocking fetch/axios directly

## How to Use

Read individual rule files for detailed explanations and code examples:

```
rules/user-over-fireevents.md
rules/regex-over-string-literal.md
rules/prefer-msw-over-mock.md
```

Each rule file contains:
- Brief explanation of why it matters
- Incorrect code example with explanation
- Correct code example with explanation
- Impact level and tags for categorization