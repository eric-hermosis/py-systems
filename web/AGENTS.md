# Browser code conventions

- Keep one React application under this directory. Login, registration,
  session controls and logout remain server-rendered by authentication.
- Use strict TypeScript. After changing a JSON endpoint, run `./dev types`
  at the repository root. Keep the generated contract and client types in
  sync. Never edit `src/api/schema.ts` by hand.
- Send operations through [the client](src/api/client.ts). Keep session
  cookies HttpOnly, CSRF in memory and invitation codes out of URLs.
- Follow [Directory](src/features/Directory.tsx) for read views and
  [Actions](src/features/Actions.tsx) for explicit mutations. Keep sensitive
  search strings and form drafts local. Use React Router for navigation and
  non-sensitive filters, and TanStack Query for server state.
- Reuse shared controls and CSS Modules. Keep assets local and compatible
  with the application's CSP. Verify keyboard operation and narrow screens.
- Run `npm test` and `npm run build` here and `./dev e2e` from the root.
