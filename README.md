# Hermosys

Hermosys is a local web application for managing who can access an
organization. An account can belong to several organizations and have a
different role in each. Registering an account alone grants no access.

## Current state

**The MVP runs locally with synthetic data.** One FastAPI process serves
the Jinja authentication forms, the compiled React workspace and the JSON
API. PostgreSQL stores accounts, sessions, OAuth grants and organization data.

| Area | Available today |
| --- | --- |
| Accounts | Register, sign in and out, manage sessions and disable or enable accounts from the terminal. |
| Organizations | Create an organization from the terminal, switch workspaces, rename an organization and transfer ownership. |
| Membership | Issue, revoke and accept expiring invitations. Change roles, suspend, restore or remove members. |
| Permissions | Inspect the permission matrix. The server checks the actor’s role in the selected organization on each protected operation. |
| OAuth | Register public clients, approve read scopes for one organization and issue short-lived JWT access tokens. |
| Activity | Review organization changes in the activity log. Each change and its log entry commit together. |

### Known limits

- Role definitions are fixed in Python. The directory filters and paginates
  an authorized snapshot in the browser. Open tabs reflect access changes
  on the next protected request.
- The local mailbox stores invitation codes in plaintext. Anyone with a code
  can redeem it while it is valid. The demo does not verify email ownership.
- Use fictional data and keep the demo local. The [deployment plan](docs/mvp.md)
  lists remaining work on email delivery, trusted TLS certificates, secrets,
  backups and access policy review.

## Run locally

Use a non-root Linux account with Bash, Python 3.14, uv, Node 22.12+,
npm, curl, OpenSSL and PostgreSQL server tools (`pg_config`, `initdb`, `pg_ctl`,
`psql`). The first installation downloads dependencies. Start in the
repository root.

```sh
./dev
```

Open [https://localhost:8000/sign-in](https://localhost:8000/sign-in).
The demo redirects page visits from Uvicorn's `127.0.0.1` link to
`localhost` so all session cookies use one host. The launcher generates a
self-signed certificate for this local instance. Your browser may warn that
it is untrusted. No system certificate store is modified.

On a fresh database, use **gonzalo** with password `password` and select
**Open workspace**. The sign-in page shows these credentials when started
with the demo launcher. Only seeded accounts use this short password. New
accounts require a strong password of 15 to 72 characters. Use separate browser profiles to compare roles.

| Username | Role in Juniper Studio | Try this |
| --- | --- | --- |
| `gonzalo` | Owner | Manage admins, transfer ownership, rename the organization or switch to Cedar Works. |
| `marcus` | Admin | Invite, suspend or remove ordinary members and auditors. |
| `eric` | Member | Read the active directory and inspect the permission matrix. |
| `aisha` | Auditor | Read the active directory and the activity log. |

The launcher seeds accounts only when it creates the organization schema.
Existing databases keep their original usernames and membership changes.

![Owner view of the sample organization](docs/screenshots/members.png)

## Try OAuth delegation

Authentication keeps browser sessions. The [authorization service](authorization/README.md)
issues signed access tokens for the active directory and activity log. The
launcher registers no clients by default. Follow the [client setup](authorization/README.md#register-a-public-client)
to configure an HTTPS callback, or run `./dev e2e` to try a disposable client.
The existing workspace requires no tokens in JavaScript.

## Try enrollment and removal

1. As the owner, select **Invite member**. Enter a fictional name and email
   such as `alex@example.org`, choose a role and an expiration.
2. In a second terminal in the project directory run `./dev inbox`. Copy
   the code from the latest message for that address. The mailbox is a
   local simulation. Anyone who can read it can redeem an unused code.
3. In a private browser window, create an account, sign in and open the
   workspace. Paste the code. An existing account can join another
   organization from the organization switcher. Account registration by
   itself gives no organization access.
4. Return to **Members** as owner. Find the new member and open the
   three-dot menu to change role, suspend, restore or remove access.
   After suspension, refresh the other browser to verify denial. Removal
   requires a new invitation to rejoin. The account still exists.
5. Inspect **Activity log**. Organization changes and their activity entries
   commit together. Revocation takes effect on the next protected request.
   No persistent connection pushes changes to already open tabs.

The profile at the bottom of the sidebar opens the existing account and
session controls. The form flows continue working without JavaScript.

## Local data and operator commands

[The launcher](dev) creates a project-private PostgreSQL cluster in
`.local/postgres`. It listens only on a Unix socket in the private
`.local/` directory and trusts the local OS user with access to that socket.
It leaves the machine's PostgreSQL cluster and `authentication/.env` alone.
The launcher supplies generated keys, database settings and a local TLS key.
Keep the entire directory private and out of Git.

| Database | Role | Lifetime |
| --- | --- | --- |
| `dev_database` | `dev_user` | Initialized once. Local changes survive restarts. |
| `test_database` | `test_user` | Separate random schemas per run. The fixtures drop them at teardown. |

Running `./dev` again while this checkout is serving the app prints the
sign-in URL and skips the build. To restart, press Ctrl+C in the original
server terminal and run `./dev` again. To stop the private database after
stopping the web server, run `./dev stop`.
The next launch starts it again. Only the local terminal operator can run
these provisioning commands. Get an account UUID from its account page.

```sh
./dev db
./dev create "Example Co" gonzalo "Gonzalo Bennett" gonzalo@example.org
./dev disable ACCOUNT_UUID
./dev enable ACCOUNT_UUID
```

Global disable blocks all sign-ins and revokes existing sessions. Enabling
the account requires a fresh login. Memberships stay intact. Transfer
ownership before disabling a sole owner or re-enable it from the terminal.

## Develop and test

After the first local launch, run these commands from the repository root.
The backend suite covers authentication, OAuth, organization workflows and HTTP
requests against PostgreSQL. The frontend uses Vitest for component tests
and Playwright for browser journeys.

```sh
./dev test
./dev types
npm --prefix web test
npm --prefix web run build
(cd web && npx playwright install chromium --only-shell)
./dev e2e
```

Run the browser installation once. The browser suite starts a second
disposable instance on port 8100 with its own mailbox and test schemas.
`./dev types` regenerates the JSON contract and TypeScript definitions
offline. For frontend changes, run `npm --prefix web run dev` in a
second terminal and refresh the FastAPI page. Restart the server for
Python changes. During this development stage update the SQL and metadata
together. Startup never drops existing development schemas.

## Trace a request

- [Plan and decisions](docs/mvp.md) and [coding conventions](AGENTS.md)
- [FastAPI composition](application/entrypoint.py), [dependencies](application/dependencies.py)
  and [HTTP models and routes](application/controllers.py)
- [Authentication](authentication/docs/architecture.md) owns credentials,
  cookies, CSRF challenges and session lifetime.
- [Administration](organizations/server/services/administration.py) checks
  the actor against the locked organization and the [role policy](authorization/server/adapters/roles.py).
  The [root adapter](organizations/server/adapters/organizations.py) owns
  the transaction over the [organization schema](organizations/init.sql).
- [React shell](web/src/app/App.tsx), [directory](web/src/features/Directory.tsx)
  and [typed client](web/src/api/client.ts).
