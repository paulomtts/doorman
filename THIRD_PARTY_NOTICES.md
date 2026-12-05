# Third-party notices

doorman is under the MIT License (`LICENSE`). These files in this repository come from, or are adapted from, other
projects, and stay under their own licences:

| Files | From | Licence |
|---|---|---|
| `deploy/keycloak/themes/doorman/login/template.ftl` | Keycloak 26.8.2, `themes/src/main/resources/theme/keycloak.v2/login/template.ftl` (https://github.com/keycloak/keycloak); changed by doorman: five brand hooks (the `brand.ftl` import, page title, style, header, welcome) | Apache-2.0, `LICENSES/Apache-2.0.txt` |
| `deploy/keycloak/themes/doorman/login/doorman-refused.ftl` | Adapted from Keycloak 26.8.2, `themes/src/main/resources/theme/base/login/error.ftl`; changed by doorman | Apache-2.0, `LICENSES/Apache-2.0.txt` |
| `architecture/` | The `web` profile shipped with xarch (https://github.com/paulomtts/xarch), adapted for doorman | MIT, the same text as `LICENSE` |

Keycloak publishes no NOTICE file, and the upstream files carry no copyright header to keep.

Everything else doorman runs is used, not copied: Python packages are installed from their own distributions, and the
services in `compose.yaml` (Keycloak, OpenFGA, PostgreSQL, Grafana, Loki, Alloy, Mailpit) run from their publishers'
unmodified images, each under its own licence.
