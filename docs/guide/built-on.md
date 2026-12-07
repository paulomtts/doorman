# What doorman is built on

doorman is a small service in front of a few well-known open-source projects. They do the hard, security-critical
work; doorman is what your app registers with and talks to, and it keeps each app to its own accounts, roles, items
and logs.

## The services

| Service | What it does here | Do you touch it? | Local address |
|---|---|---|---|
| [Keycloak](https://www.keycloak.org/) | Holds every account and password, shows the sign-in, password and reset pages (with your app's title and colour), issues the tokens, sends the emails, and refuses anyone who is not your app's member | Your users see its pages. Your code reaches it only through the SDK | <http://localhost:8080> (admin console) |
| [OpenFGA](https://openfga.dev/) | Stores who may do what to which item: your roles, and the grants on single items. Each app has its own store | No. doorman asks it when you call `can`, `require` or `visible_to` | none |
| [PostgreSQL](https://www.postgresql.org/) | The databases of Keycloak, OpenFGA and doorman. doorman's holds the registered apps, the rate limits, the credit balances and the queue of jobs and events | No | none |
| [Grafana Loki](https://grafana.com/oss/loki/) | Stores the log lines of every app, filed under each app's name, for 7 days | No. Your lines reach it through doorman | none |
| [Grafana](https://grafana.com/oss/grafana/) | The shared log viewer: **Explore**, **Loki**, then `{app="<your app>"}` | Yes, to read your logs. "Sign in with Keycloak" | <http://localhost:3000> |
| [Grafana Alloy](https://grafana.com/oss/alloy-opentelemetry-collector/) | Collects container logs and sends them on. The stack runs one for its own containers; each app runs its own next to it, which sends to doorman with the app's secret | Yes: you run your app's Alloy ([Logs](guide/logs.md)) | none |
| [Mailpit](https://mailpit.axllent.org/) | Catches every email the local stack sends, so invitations never leave your machine. Local only: a server uses a real mail provider | Yes, locally, to open invitation emails | <http://localhost:8025> |

In short: you write code against **doorman** only. Your users meet **Keycloak**'s pages, you read logs in **Grafana**,
and you run your own **Alloy**. OpenFGA, PostgreSQL and Loki stay behind doorman.

```mermaid
flowchart LR
    App["Your app + doorman-client"] --> doorman
    App -.->|logs| Alloy["Your Alloy"] -.-> doorman
    doorman --> Keycloak
    doorman --> OpenFGA
    doorman --> Loki
    Keycloak --> Postgres[(PostgreSQL)]
    OpenFGA --> Postgres
    doorman --> Postgres
    Grafana --> Loki
    Keycloak -.->|emails| Mailpit
```

## Why these, and not our own

Sign-in, passwords and tokens are easy to get subtly wrong, so doorman writes none of them: Keycloak does, and it is
widely used and audited. OpenFGA answers "may this person do this to this item?" for single items, which app-wide
roles alone cannot. Loki, Grafana and Alloy are the usual open-source way to collect and read logs.

doorman sits in front of them because an app given Keycloak's or OpenFGA's admin access could change any other app's
people and grants. Through doorman, each app reaches only its own.

The cost is more services to run; the local stack starts them all with one `docker compose up`.

## Versions and licences

The versions are those of the local stack, in `compose.yaml` and `deploy/keycloak/Dockerfile`. Each service runs from
its publisher's image, under its own licence; doorman itself is MIT.

| Service | Version | Licence |
|---|---|---|
| Keycloak | 26.8.2 | Apache-2.0 |
| OpenFGA | 1.23.0 | Apache-2.0 |
| PostgreSQL | 18 | PostgreSQL License |
| Grafana Loki | 3.7.11 | AGPL-3.0 |
| Grafana | 13.3.2 | AGPL-3.0 |
| Grafana Alloy | 1.22.0 | Apache-2.0 |
| Mailpit | 1.34.1 | MIT |

doorman's Keycloak image adds a sign-in theme and one small step that refuses non-members. The theme's two template files
are adapted from Keycloak's and stay under Apache-2.0
([THIRD_PARTY_NOTICES.md](https://github.com/paulomtts/doorman/blob/master/THIRD_PARTY_NOTICES.md)).
