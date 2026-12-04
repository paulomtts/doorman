# doorman-client

For apps that use doorman. Python 3.12 or later, async.

```
uv add "doorman-client[fastapi] @ git+<this repository>#subdirectory=clients/python"
```

```python
import os

from doorman_client import Doorman, Principal
from doorman_client.fastapi import signed_in
from fastapi import Depends, FastAPI, HTTPException

app = FastAPI()

doorman = Doorman(
    realm_url="http://localhost:8080/realms/doorman",
    doorman_url="http://localhost:8000",
    client_id="billing",
    client_secret=os.environ["DOORMAN_CLIENT_SECRET"],
)


@app.get("/invoices/{invoice_id}")
async def show(invoice_id: str, user: Principal = Depends(signed_in(doorman))):
    if not await doorman.can(user.user_id, "invoice:view", "invoice", invoice_id):
        raise HTTPException(403)
```

- `verify` refuses a token that was not issued to this app, and a person who is not a member of it.
- `can` answers `True` only on a clear yes. Errors and timeouts are `False`, and the reason is logged by `doorman_client`.
- **Register the item first** (`PUT /resources/invoice/{id}` on doorman): a check on an unregistered item is refused,
  even for someone whose app-wide role would allow it.
- doorman limits each app to 600 requests a minute; past that, `can` answers `False`.
- `JsonFormatter("billing")` formats `logging` records as JSON lines with the verified user's ID.

The sign-in redirect is not part of this package: use a standard OpenID Connect library (authorization code with PKCE).
Registration, invitations and grants are calls to doorman's HTTP API.
