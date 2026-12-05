/-
  Client.lean: the Python client (`clients/python`): the token check, `require` and `can` with lists, signing in,
  the session on every request, renewals and sign-out over a shared store, and the in-memory store.

  Three kinds of model, each written from the code:
    * pure functions for one call, in the code's own order, returning the outcome and the calls made on the way
      (`verify`, `user`, `finish`, `signOut`, `asked`, `askMany`, `canMany`, `requireMany`, `memSet`);
    * one session's record in a store shared by any number of event loops (processes), with renewals and sign-outs
      as threads: every `await` on the store or on Keycloak is one step, and steps interleave freely. Each event
      loop has its own lock for the session (`Sessions._renewals` is keyed by the running loop); the store has
      `get`, `set`, `delete` and `replace` (`stores.py` · `Store`): `replace` keeps a value only if the key still
      holds one, in one step, and a renewal writes its tokens back with it (since 2026-12-05).

  Code modelled (file · function):
    clients/python/src/doorman_client/keys.py · Keys.verify
    clients/python/src/doorman_client/sessions.py · Sessions.user, finish, end, _renew, _one_at_a_time, _tokens,
      _keep, _record, _kept, _end_at_keycloak, _session_key
    clients/python/src/doorman_client/stores.py · Store (get, set, delete, replace), MemoryStore.set, _drop_expired
    clients/python/src/doorman_client/client.py · Doorman.require
    clients/python/src/doorman_client/items.py · Items.can, Items.ask, Permissions.__bool__, permissions_asked

  Not here: `MemoryStore.replace` itself and the refusal, at construction, of a store without `replace` (tests);
  strings (cookie names and attributes, the 16 KiB cap, origins as text, digests, `repr`, what is
  logged), randomness (a session ID is "a value never used before"), real time (ten minutes, five minutes, the
  store's expiry is a step that may happen at any moment), PKCE and one-time codes (Keycloak's), the signing keys
  and their refetching (a token is "signed by the realm, or not").
  Core Lean 4 only. No `sorry`, no axioms beyond Lean's own (see `#print axioms` at the end).
-/

namespace Client

set_option linter.unusedSimpArgs false
set_option linter.unusedVariables false

/-- The safeguards. `real` has them all; each mutant drops one. -/
structure Cfg where
  /-- `user` tests the `Origin` of a change before it reads the session. -/
  originFirst : Bool
  /-- `finish` verifies the access token before it keeps the session. -/
  verifyFirst : Bool
  /-- `Permissions.__bool__`: true only when every answer is true (not the truth of a plain dict). -/
  allHeld : Bool
  /-- `permissions_asked`: at least one permission. -/
  nonEmpty : Bool
  /-- A renewal and a sign-out take the session's lock of their event loop. -/
  lock : Bool
  /-- Once Keycloak has answered with tokens, a renewal keeps them only if the session is still in the store. -/
  reread : Bool
  /-- A refused renewal reads the store again, and leaves alone tokens with another refresh token. -/
  compare : Bool
  /-- That test and the write are one step of the store (`replace`), not a `get` followed by a `set`. -/
  atomic : Bool
  /-- `end` catches the issuer not being known and gives another address. -/
  endCatches : Bool

def Cfg.real : Cfg := ⟨true, true, true, true, true, true, true, true, true⟩

/-! ## The token check (`Keys.verify`): A9 -/

abbrev ClientId := Nat
def member : Nat := 0

/-- What `verify` reads of a token. `signed`: the RS256 signature verifies with a key of the realm and `exp`, `iss`,
`aud`, `sub` are present. -/
structure Token where
  signed : Bool
  issuerOk : Bool
  aud : List ClientId
  exp : Nat
  bearer : Bool
  azp : ClientId
  /-- `resource_access`: (client, role). -/
  roles : List (ClientId × Nat)
  sub : Nat
  deriving DecidableEq

inductive Verdict where
  | ok (sub : Nat) | unauthenticated | noAccess
  deriving DecidableEq

/-- `Keys.verify` for the app `me` at second `now`. -/
def verify (me : ClientId) (now : Nat) (t : Token) : Verdict :=
  if !(t.signed && t.issuerOk && t.aud.contains me && decide (now < t.exp)) then .unauthenticated
  else if !(t.bearer && t.azp == me) then .unauthenticated
  else if !t.roles.contains (me, member) then .noAccess
  else .ok t.sub

/-- **A9, INV-17 (client).** A token passes only if it is signed by the realm, names the issuer, is not expired, is
for this app (audience and `azp`), is an access token, and carries this app's `member` role. -/
theorem verify_ok {me now : Nat} {t : Token} {u : Nat} (h : verify me now t = .ok u) :
    t.signed = true ∧ t.issuerOk = true ∧ me ∈ t.aud ∧ now < t.exp ∧ t.bearer = true ∧ t.azp = me ∧
      (me, member) ∈ t.roles ∧ u = t.sub := by
  unfold verify at h
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  simp_all

/-- **INV-17 (client).** Without `member` the token is refused, whatever else it carries. -/
theorem verify_non_member (me now : Nat) (t : Token) (h : (me, member) ∉ t.roles) : ∀ u, verify me now t ≠ .ok u := by
  intro u hv; exact h (verify_ok hv).2.2.2.2.2.2.1

/-! ## `user`: the session on a request -/

abbrev Key := Nat

inductive Eff where
  | get (k : Key) | renew (k : Key) | exchange (code verifier redirect : Nat) | check | set (k : Key)
  | delete (k : Key) | logout (refresh : Nat)
  deriving DecidableEq

inductive Out where
  | principal (sub : Nat) | session (k : Key) | redirect
  | valueError | unauthenticated | noAccess | notAllowed | failed
  deriving DecidableEq

/-- What the store holds for a session: the access token, and whether it is about to expire. -/
structure Kept where
  access : Token
  due : Bool

/-- What `_renew` comes back with. -/
inductive Renewal where
  | tokens (access : Token) | ended | failed

/-- The `Origin` test of a change: the app has an origin, exactly one header was sent, and it is that origin.
An origin is `none` when the text is no valid origin. -/
def originOk (app : Option Nat) (origins : List (Option Nat)) : Bool :=
  app.isSome && (match origins with | [o] => o == app | _ => false)

def ofVerdict : Verdict → Out
  | .ok u => .principal u | .unauthenticated => .unauthenticated | .noAccess => .noAccess

/-- The rest of `user`, from the cookie on. -/
def userSession (me now : Nat) (cookie : Option Key) (store : Key → Option Kept) (renewal : Renewal) : Out × List Eff :=
  match cookie with
  | none => (.unauthenticated, [])
  | some k =>
    match store k with
    | none => (.unauthenticated, [.get k])
    | some r =>
      if r.due then
        match renewal with
        | .tokens t => (ofVerdict (verify me now t), [.get k, .renew k, .check])
        | .ended => (.unauthenticated, [.get k, .renew k])
        | .failed => (.failed, [.get k, .renew k])
      else (ofVerdict (verify me now r.access), [.get k, .check])

/-- `Sessions.user`. `safe`: the method is `GET`, `HEAD` or `OPTIONS`. `cookie`: the session key, when exactly one
well-formed session cookie was sent. -/
def user (c : Cfg) (me now : Nat) (app : Option Nat) (safe : Bool) (origins : List (Option Nat)) (cookie : Option Key)
    (store : Key → Option Kept) (renewal : Renewal) : Out × List Eff :=
  if c.originFirst then
    if !safe && !originOk app origins then (.notAllowed, []) else userSession me now cookie store renewal
  else
    let r := userSession me now cookie store renewal
    if !safe && !originOk app origins then (.notAllowed, r.2) else r

/-- **P-28.** A change without exactly one `Origin` equal to the app's is refused, and nothing was read: not the
store, not Keycloak; with or without a session. -/
theorem p28 (me now : Nat) (app : Option Nat) (origins : List (Option Nat)) (cookie : Option Key)
    (store : Key → Option Kept) (renewal : Renewal) (h : originOk app origins = false) :
    user .real me now app false origins cookie store renewal = (.notAllowed, []) := by
  simp [user, Cfg.real, h]

/-- **P-28.** A change that gets past the test carried one `Origin` header, the app's own. -/
theorem p28_origin {app : Option Nat} {origins : List (Option Nat)} (h : originOk app origins = true) :
    ∃ o, app = some o ∧ origins = [some o] := by
  unfold originOk at h
  cases app with
  | none => simp at h
  | some o =>
    refine ⟨o, rfl, ?_⟩
    match origins, h with
    | [x], h => simp at h; simp [h]

/-- **P-28.** Safe methods are not tested. -/
theorem p28_safe (c : Cfg) (me now : Nat) (app : Option Nat) (origins : List (Option Nat)) (cookie : Option Key)
    (store : Key → Option Kept) (renewal : Renewal) :
    (user c me now app true origins cookie store renewal).1 = (userSession me now cookie store renewal).1 := by
  unfold user; split <;> simp

theorem ofVerdict_principal {v : Verdict} {u : Nat} (h : ofVerdict v = .principal u) : v = .ok u := by
  cases v <;> simp_all [ofVerdict]

/-- **P-27, INV-17 (client).** `user` answers with a person only on a token that passes the client's check at that
moment: the one in the store, or the one a renewal just brought. So a token without `member` never answers. -/
theorem p27_user {c : Cfg} {me now : Nat} {app : Option Nat} {safe : Bool} {origins : List (Option Nat)}
    {cookie : Option Key} {store : Key → Option Kept} {renewal : Renewal} {u : Nat}
    (h : (user c me now app safe origins cookie store renewal).1 = .principal u) :
    ∃ k r, cookie = some k ∧ store k = some r ∧
      ((r.due = false ∧ verify me now r.access = .ok u) ∨
       (r.due = true ∧ ∃ t, renewal = .tokens t ∧ verify me now t = .ok u)) := by
  have h' : (userSession me now cookie store renewal).1 = .principal u := by
    unfold user at h
    split at h
    · split at h
      · simp at h
      · exact h
    · simp only at h
      split at h
      · simp at h
      · exact h
  unfold userSession at h'
  split at h'; · simp at h'
  rename_i k
  split at h'; · simp at h'
  rename_i r hr
  refine ⟨k, r, rfl, hr, ?_⟩
  split at h'
  · rename_i hdue
    split at h'
    · rename_i t; exact Or.inr ⟨hdue, t, rfl, ofVerdict_principal h'⟩
    · simp at h'
    · simp at h'
  · rename_i hdue
    exact Or.inl ⟨by simpa using hdue, ofVerdict_principal h'⟩

/-- **X3 (client), P-27.** Once the tokens Keycloak gives carry no `member` (the person was removed), the session
answers "no access" at the renewal: never a person. -/
theorem x3_renewal_after_removal (c : Cfg) (me now : Nat) (app : Option Nat) (safe : Bool) (origins : List (Option Nat))
    (k : Key) (store : Key → Option Kept) (r : Kept) (t : Token) (hs : store k = some r) (hd : r.due = true)
    (ht : (me, member) ∉ t.roles) :
    ∀ u, (user c me now app safe origins (some k) store (.tokens t)).1 ≠ .principal u := by
  intro u h
  obtain ⟨k', r', hk, hr, hcase⟩ := p27_user h
  cases hk
  rw [hs] at hr; cases hr
  rcases hcase with ⟨h1, _⟩ | ⟨_, t', ht', hv⟩
  · simp [hd] at h1
  · cases ht'; exact verify_non_member me now t ht u hv

/-! ## `finish`: making a session -/

/-- The sign-in cookie `start` set: the state, the verifier and the redirect address. -/
structure SignIn where
  state : Nat
  verifier : Nat
  redirect : Nat

/-- The query Keycloak sent the browser back with. `twice`: some parameter is given twice. -/
structure Answer where
  twice : Bool
  error : Bool
  state : Option Nat
  code : Option Nat

/-- Keycloak's answer to the code. -/
inductive Exchange where
  | tokens (access : Token) | refused | appRefused | notTokens

/-- `Sessions.finish`. `fresh` is the new session ID. -/
def finish (c : Cfg) (me now : Nat) (redirectSet : Bool) (ans : Answer) (cookie : Option SignIn)
    (kc : Nat → Nat → Nat → Exchange) (fresh : Key) : Out × List Eff :=
  if !redirectSet then (.valueError, [])
  else if ans.twice then (.unauthenticated, [])
  else match cookie with
    | none => (.unauthenticated, [])
    | some s =>
      if ans.error then (.unauthenticated, [])
      else if ans.state != some s.state then (.unauthenticated, [])
      else match ans.code with
        | none => (.unauthenticated, [])
        | some code =>
          match kc code s.verifier s.redirect with
          | .refused => (.unauthenticated, [.exchange code s.verifier s.redirect])
          | .appRefused => (.failed, [.exchange code s.verifier s.redirect])
          | .notTokens => (.failed, [.exchange code s.verifier s.redirect])
          | .tokens t =>
            if c.verifyFirst then
              match verify me now t with
              | .ok _ => (.session fresh, [.exchange code s.verifier s.redirect, .check, .set fresh])
              | .unauthenticated => (.unauthenticated, [.exchange code s.verifier s.redirect, .check])
              | .noAccess => (.noAccess, [.exchange code s.verifier s.redirect, .check])
            else (.session fresh, [.exchange code s.verifier s.redirect, .set fresh])

/-- **P-26, P-27.** Whenever `finish` keeps anything in the store, the browser carried the sign-in cookie, no
parameter came twice, Keycloak sent no error, the state is the cookie's, there was a code, Keycloak exchanged it with
the cookie's verifier and redirect address, the access token passed the client's check (so the person is a member),
and the session is the new ID. -/
theorem p26 {me now : Nat} {redirectSet : Bool} {ans : Answer} {cookie : Option SignIn}
    {kc : Nat → Nat → Nat → Exchange} {fresh k : Key}
    (h : Eff.set k ∈ (finish .real me now redirectSet ans cookie kc fresh).2) :
    redirectSet = true ∧ ans.twice = false ∧ ans.error = false ∧
      ∃ s code t u, cookie = some s ∧ ans.state = some s.state ∧ ans.code = some code ∧
        kc code s.verifier s.redirect = .tokens t ∧ verify me now t = .ok u ∧ k = fresh ∧
        (finish .real me now redirectSet ans cookie kc fresh).1 = .session fresh := by
  unfold finish at h ⊢
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  rename_i s
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  rename_i code hcode
  split at h
  · simp at h
  · simp at h
  · simp at h
  · rename_i t ht
    simp only [Cfg.real, ite_true] at h
    split at h
    · rename_i u hv
      simp at h
      simp_all [Cfg.real]
    · simp at h
    · simp at h

/-- **P-26.** A callback without the sign-in cookie (a replay after the session cookie replaced it, another
browser, or more than ten minutes later in a browser that drops the cookie) is refused before Keycloak is asked. -/
theorem p26_no_cookie (c : Cfg) (me now : Nat) (redirectSet : Bool) (ans : Answer) (kc : Nat → Nat → Nat → Exchange)
    (fresh : Key) : (finish c me now redirectSet ans none kc fresh).2 = [] ∧
      ∀ k, (finish c me now redirectSet ans none kc fresh).1 ≠ .session k := by
  unfold finish; constructor <;> (repeat' split) <;> simp_all

/-- **P-27, INV-17 (client).** A person whose token does not carry `member` gets no session: nothing is kept. -/
theorem p27_finish (me now : Nat) (redirectSet : Bool) (ans : Answer) (cookie : Option SignIn)
    (kc : Nat → Nat → Nat → Exchange) (fresh : Key) (h : ∀ a b d t, kc a b d = .tokens t → (me, member) ∉ t.roles) :
    ∀ k, Eff.set k ∉ (finish .real me now redirectSet ans cookie kc fresh).2 := by
  intro k hk
  obtain ⟨_, _, _, s, code, t, u, _, _, _, ht, hv, _⟩ := p26 hk
  exact verify_non_member me now t (h _ _ _ t ht) u hv

/-- A session is answered only when it was kept. -/
theorem finish_session {c : Cfg} {me now : Nat} {redirectSet : Bool} {ans : Answer} {cookie : Option SignIn}
    {kc : Nat → Nat → Nat → Exchange} {fresh k : Key}
    (h : (finish c me now redirectSet ans cookie kc fresh).1 = .session k) :
    k = fresh ∧ Eff.set fresh ∈ (finish c me now redirectSet ans cookie kc fresh).2 := by
  unfold finish at h ⊢
  (repeat' split) <;> simp_all

/-! ## `end`: signing out -/

inductive Logout where
  | ended | refused | unreachable

/-- `Sessions.end`. `kept`: what the store holds for the cookie's key, with its refresh token (`none` when it is
empty). `issuerKnown`: the issuer was given (`DOORMAN_ISSUER`) or already asked for in this process; `issuerAnswers`:
Keycloak answers when asked for it. The sign-out at Keycloak may fail in any way: it is only logged. When the issuer
cannot be had, the error is caught and another address is given (`signOutTo`). -/
def signOut (c : Cfg) (cookie : Option Key) (kept : Key → Option (Option Nat)) (logout : Logout)
    (issuerKnown issuerAnswers : Bool) : Out × List Eff :=
  let effs : List Eff :=
    match cookie with
    | none => []
    | some k =>
      match kept k with
      | some (some r) => [.get k, .delete k, .logout r]
      | _ => [.get k, .delete k]
  if issuerKnown || issuerAnswers || c.endCatches then (.redirect, effs) else (.failed, effs)

/-- Where `end` sends the browser. -/
inductive Address where
  | keycloak | home | originRoot | root
  deriving DecidableEq

/-- Keycloak's sign-out page when the issuer is known or can be asked for; else `home_url`, else the root of the
app's own origin, else `/`. -/
def signOutTo (issuerKnown issuerAnswers hasHome hasOrigin : Bool) : Address :=
  if issuerKnown || issuerAnswers then .keycloak else if hasHome then .home else if hasOrigin then .originRoot else .root

/-- **P-30.** `end` always gives an address and the cookie that clears the session's: with or without a session,
whatever Keycloak does with the sign-out, and whether or not Keycloak's issuer is known or can be asked for. -/
theorem p30 (cookie : Option Key) (kept : Key → Option (Option Nat)) (logout : Logout) (known answers : Bool) :
    (signOut .real cookie kept logout known answers).1 = .redirect := by
  simp [signOut, Cfg.real]

/-- **P-30.** The session is forgotten whatever follows. -/
theorem p30_forgets (c : Cfg) (k : Key) (kept : Key → Option (Option Nat)) (logout : Logout) (known answers : Bool) :
    Eff.delete k ∈ (signOut c (some k) kept logout known answers).2 := by
  unfold signOut
  cases known <;> cases answers <;> cases c.endCatches <;> simp <;> split <;> simp

/-- **P-30.** The address is Keycloak's sign-out page unless the issuer is neither known nor to be had. -/
theorem p30_address (known answers hasHome hasOrigin : Bool) (h : signOutTo known answers hasHome hasOrigin ≠ .keycloak) :
    known = false ∧ answers = false := by
  cases known <;> cases answers <;> simp_all [signOutTo]

/-- The case that failed until 2026-12-05: a process that was not given the issuer and has not yet asked for it, with
Keycloak out of reach. `end` forgets the session and still answers. -/
theorem p30_issuer_unknown_and_keycloak_down :
    signOut .real (some 1) (fun _ => some (some 5)) .unreachable false false = (.redirect, [.get 1, .delete 1, .logout 5]) ∧
    signOutTo false false false true = .originRoot := by
  decide

/-- Without the catch, that case fails after the session was forgotten (P-30 fails). -/
theorem mutant_end_needs_the_issuer :
    signOut { Cfg.real with endCatches := false } (some 1) (fun _ => some (some 5)) .unreachable false false =
      (.failed, [.get 1, .delete 1, .logout 5]) := by
  decide

/-! ## `require` and `can` with a list (P-33) -/

/-- A permission: (item type, action). That it is written `type:action` is not modelled. -/
abbrev Perm := Nat × Nat

/-- `dict.fromkeys`: each once, in the order given. -/
def dedupe (l : List Perm) : List Perm := l.foldl (fun acc p => if acc.contains p then acc else acc ++ [p]) []

theorem mem_foldl_dedupe (l : List Perm) : ∀ (acc : List Perm) (p : Perm),
    p ∈ l.foldl (fun acc p => if acc.contains p then acc else acc ++ [p]) acc ↔ p ∈ acc ∨ p ∈ l := by
  induction l with
  | nil => intro acc p; simp
  | cons a l ih =>
    intro acc p
    simp only [List.foldl_cons]
    rw [ih]
    by_cases h : a ∈ acc
    · by_cases e : p = a
      · subst e; simp [h]
      · simp [h, e]
    · by_cases e : p = a
      · subst e; simp [h]
      · simp [h, e]

theorem mem_dedupe {l : List Perm} {p : Perm} : p ∈ dedupe l ↔ p ∈ l := by
  unfold dedupe
  rw [mem_foldl_dedupe]
  simp

theorem dedupe_nil {l : List Perm} (h : dedupe l = []) : l = [] := by
  cases l with
  | nil => rfl
  | cons a l =>
    have : a ∈ dedupe (a :: l) := mem_dedupe.mpr (by simp)
    simp [h] at this

/-- `permissions_asked`: each once, 1 to 20 of them, all of one item type; `none` is the `ValueError`. -/
def asked (c : Cfg) (ps : List Perm) : Option (List Perm) :=
  let a := dedupe ps
  if (c.nonEmpty = true → 1 ≤ a.length) ∧ a.length ≤ 20 ∧ a.all (fun p => p.1 == (a.headD (0, 0)).1) = true then some a
  else none

/-- What doorman's answer holds under `allowed`. A value of the dictionary that is not a boolean reads as absent. -/
inductive Val where
  | bool (b : Bool) | dict (ans : List (Perm × Bool)) | other

/-- doorman's answer to `POST /check`: a failure (with its status, when there is one), or a body. -/
inductive Reply where
  | fail (status : Option Nat) | allowed (v : Val)

abbrev Held := List (Perm × Bool)

/-- `Items.ask` with one permission: `.get("allowed") is True`. -/
def askOne : Reply → Except (Option Nat) Bool
  | .fail st => .error st
  | .allowed (.bool b) => .ok b
  | .allowed _ => .ok false

/-- `Items.ask` with a list: every permission asked must be answered with a boolean. -/
def askMany (a : List Perm) : Reply → Except (Option Nat) Held
  | .fail st => .error st
  | .allowed (.dict ans) =>
    if a.all (fun p => (ans.lookup p).isSome) then .ok (a.map (fun p => (p, ans.lookup p == some true))) else .error none
  | .allowed _ => .error none

/-- `Permissions.__bool__`. -/
def truth (c : Cfg) (m : Held) : Bool := if c.allHeld then !m.isEmpty && m.all (fun x => x.2) else !m.isEmpty

inductive CanOut where
  | valueError | answers (m : Held)

/-- `Items.can` with a list. -/
def canMany (c : Cfg) (ps : List Perm) (r : Reply) : CanOut :=
  match asked c ps with
  | none => .valueError
  | some a =>
    match askMany a r with
    | .ok m => .answers m
    | .error _ => .answers (a.map (fun p => (p, false)))

/-- `Doorman.require` with a list. `tok`: what `verify` said of the token (a `Principal` given instead was verified
before; a user ID in place of a token is `unauthenticated`). The second part: whether doorman was asked. -/
def requireMany (c : Cfg) (ps : List Perm) (tok : Verdict) (r : Reply) : Out × Bool :=
  match asked c ps with
  | none => (.valueError, false)
  | some a =>
    match tok with
    | .unauthenticated => (.unauthenticated, false)
    | .noAccess => (.noAccess, false)
    | .ok u =>
      match askMany a r with
      | .error st => (if st = some 422 then .notAllowed else .failed, true)
      | .ok m => if a.all (fun p => m.lookup p == some true) then (.principal u, true) else (.notAllowed, true)

/-- `Doorman.require` with one permission. -/
def requireOne (tok : Verdict) (r : Reply) : Out × Bool :=
  match tok with
  | .unauthenticated => (.unauthenticated, false)
  | .noAccess => (.noAccess, false)
  | .ok u =>
    match askOne r with
    | .error st => (if st = some 422 then .notAllowed else .failed, true)
    | .ok b => if b then (.principal u, true) else (.notAllowed, true)

theorem lookup_map_self (f : Perm → Bool) (a : List Perm) {p : Perm} (h : p ∈ a) :
    (a.map (fun q => (q, f q))).lookup p = some (f p) := by
  induction a with
  | nil => simp at h
  | cons x a ih =>
    simp only [List.map_cons, List.lookup_cons]
    by_cases e : p = x
    · subst e; simp
    · have : (p == x) = false := by simpa using e
      simp only [this]
      exact ih (by simpa [e] using h)

theorem asked_some {c : Cfg} {ps a : List Perm} (h : asked c ps = some a) : a = dedupe ps := by
  unfold asked at h; simp only at h; split at h <;> simp_all

theorem asked_nonempty {ps a : List Perm} (h : asked .real ps = some a) : ps ≠ [] := by
  unfold asked at h; simp only at h
  split at h
  · rename_i hc
    intro e; subst e
    have := hc.1 rfl
    simp [dedupe] at this
  · simp at h

/-- **P-33.** `require` with a list passes only when the list is not empty, the token was verified, and doorman
answered `true` for every permission given. -/
theorem p33_require {ps : List Perm} {tok : Verdict} {r : Reply} {u : Nat} {b : Bool}
    (h : requireMany .real ps tok r = (.principal u, b)) :
    ps ≠ [] ∧ tok = .ok u ∧ ∃ ans, r = .allowed (.dict ans) ∧ ∀ p, p ∈ ps → ans.lookup p = some true := by
  unfold requireMany at h
  split at h; · simp at h
  rename_i a ha
  refine ⟨asked_nonempty ha, ?_⟩
  have hd := asked_some ha
  split at h
  · simp at h
  · simp at h
  · rename_i u'
    split at h
    · split at h <;> simp at h
    · rename_i m hm
      split at h
      · rename_i hall
        simp at h
        refine ⟨by rw [h.1], ?_⟩
        unfold askMany at hm
        split at hm
        · simp at hm
        · rename_i ans
          split at hm
          · simp at hm
            refine ⟨ans, rfl, ?_⟩
            intro p hp
            have hpa : p ∈ a := by rw [hd]; exact mem_dedupe.mpr hp
            have h1 := List.all_eq_true.mp hall p hpa
            rw [← hm, lookup_map_self (fun q => ans.lookup q == some true) a hpa] at h1
            simpa using h1
          · simp at hm
        · simp at hm
      · simp at h

/-- **P-33.** An empty list is an error, never a pass, and nothing is asked. -/
theorem p33_empty (tok : Verdict) (r : Reply) :
    requireMany .real [] tok r = (.valueError, false) ∧ canMany .real [] r = .valueError := by
  constructor <;> simp [requireMany, canMany, asked, dedupe, Cfg.real]

/-- **P-33.** The token is verified before doorman is asked: a token that fails is never asked about. -/
theorem p33_verify_first (c : Cfg) (ps : List Perm) (tok : Verdict) (r : Reply) (h : ∀ u, tok ≠ .ok u) :
    (requireMany c ps tok r).2 = false := by
  unfold requireMany
  split
  · rfl
  · split
    · rfl
    · rfl
    · rename_i u; exact absurd rfl (h u)

/-- `require` with one permission passes only on a verified token and a clear yes. -/
theorem require_one {tok : Verdict} {r : Reply} {u : Nat} {b : Bool} (h : requireOne tok r = (.principal u, b)) :
    tok = .ok u ∧ r = .allowed (.bool true) := by
  unfold requireOne at h
  split at h
  · simp at h
  · simp at h
  · rename_i u'
    split at h
    · split at h <;> simp at h
    · rename_i bb hb
      split at h
      · simp at h
        refine ⟨by rw [h.1], ?_⟩
        unfold askOne at hb
        split at hb <;> simp_all
      · simp at h

/-- **P-33.** The list answer of `can` is true exactly when something was asked and every answer is true. -/
theorem p33_truth (m : Held) : truth .real m = true ↔ m ≠ [] ∧ ∀ x, x ∈ m → x.2 = true := by
  cases m with
  | nil => simp [truth, Cfg.real]
  | cons a m => simp [truth, Cfg.real]

/-- **P-33.** When the list answer of `can` is true, doorman answered `true` for every permission given. -/
theorem p33_can {ps : List Perm} {r : Reply} {m : Held} (h : canMany .real ps r = .answers m)
    (ht : truth .real m = true) :
    ps ≠ [] ∧ ∃ ans, r = .allowed (.dict ans) ∧ ∀ p, p ∈ ps → ans.lookup p = some true := by
  unfold canMany at h
  split at h; · simp at h
  rename_i a ha
  have hne := asked_nonempty ha
  have hd := asked_some ha
  have hane : a ≠ [] := by
    intro e; rw [e] at hd; exact hne (dedupe_nil hd.symm)
  refine ⟨hne, ?_⟩
  obtain ⟨_, hall⟩ := (p33_truth m).mp ht
  split at h
  · rename_i m' hm
    simp at h; subst h
    unfold askMany at hm
    split at hm
    · simp at hm
    · rename_i ans
      split at hm
      · simp at hm
        refine ⟨ans, rfl, ?_⟩
        intro p hp
        have hpa : p ∈ a := by rw [hd]; exact mem_dedupe.mpr hp
        have : (p, ans.lookup p == some true) ∈ m' := by
          rw [← hm]; exact List.mem_map.mpr ⟨p, hpa, rfl⟩
        simpa using hall _ this
      · simp at hm
    · simp at hm
  · simp at h; subst h
    cases a with
    | nil => exact absurd rfl hane
    | cons x a => simpa using hall (x, false) (by simp)

/-- **P-33, INV-16 (client).** A failure makes the list answer of `can` false, with every permission false. -/
theorem p33_can_failure {ps a : List Perm} (st : Option Nat) (h : asked .real ps = some a) :
    canMany .real ps (.fail st) = .answers (a.map (fun p => (p, false))) ∧
      truth .real (a.map (fun p => (p, false))) = false := by
  refine ⟨by simp [canMany, h, askMany], ?_⟩
  cases hv : truth .real (a.map (fun p => (p, false))) with
  | false => rfl
  | true =>
    obtain ⟨hne, hall⟩ := (p33_truth _).mp hv
    cases a with
    | nil => simp at hne
    | cons x a => simpa using hall (x, false) (by simp)

/-- **P-33.** An answer that leaves out a permission asked is an error, not a partial answer. -/
theorem p33_ask_missing {a : List Perm} {ans : List (Perm × Bool)} {p : Perm} (hp : p ∈ a) (hm : ans.lookup p = none) :
    askMany a (.allowed (.dict ans)) = .error none := by
  simp only [askMany]
  split
  · rename_i hall
    have := List.all_eq_true.mp hall p hp
    simp [hm] at this
  · rfl

/-! ## The in-memory store (`MemoryStore.set`): P-32 -/

/-- A kept value: key, value, the moment it expires. In the order they were set, oldest first (a `dict`). -/
abbrev Entry := Key × Nat × Nat

/-- `while len(self._kept) >= self._most: del self._kept[next(iter(self._kept))]`. -/
def dropOldest (most : Nat) : List Entry → List Entry
  | [] => []
  | a :: t => if most ≤ (a :: t).length then dropOldest most t else a :: t

/-- `MemoryStore.set` at moment `now`. -/
def memSet (most now : Nat) (kept : List Entry) (key value seconds : Nat) : List Entry :=
  let l1 := kept.filter (fun e => e.1 != key)
  let l2 := if most ≤ l1.length then l1.filter (fun e => decide (now < e.2.2)) else l1
  dropOldest most l2 ++ [(key, value, now + seconds)]

theorem dropOldest_lt {most : Nat} (h : 1 ≤ most) (l : List Entry) : (dropOldest most l).length < most := by
  induction l with
  | nil => simp [dropOldest]; omega
  | cons a t ih =>
    simp only [dropOldest]
    split
    · exact ih
    · rename_i hlt; omega

theorem dropOldest_small {most : Nat} {l : List Entry} (h : l.length < most) : dropOldest most l = l := by
  cases l with
  | nil => rfl
  | cons a t =>
    simp only [dropOldest]
    split
    · rename_i hle; omega
    · rfl

/-- **P-32.** After every `set` the store holds at most its size, whatever it held before. -/
theorem p32 {most : Nat} (h : 1 ≤ most) (now : Nat) (kept : List Entry) (key value seconds : Nat) :
    (memSet most now kept key value seconds).length ≤ most := by
  simp only [memSet, List.length_append, List.length_singleton]
  have := dropOldest_lt h (if most ≤ (kept.filter (fun e => e.1 != key)).length
    then (kept.filter (fun e => e.1 != key)).filter (fun e => decide (now < e.2.2)) else kept.filter (fun e => e.1 != key))
  omega

/-- **P-32.** What expired goes before anything still good: when the values still good (of other keys) are fewer
than the size, every one of them is kept. -/
theorem p32_expired_first {most now : Nat} {kept : List Entry} {key value seconds : Nat} {e : Entry}
    (hroom : ((kept.filter (fun e => e.1 != key)).filter (fun e => decide (now < e.2.2))).length < most)
    (he : e ∈ kept) (hk : e.1 ≠ key) (hgood : now < e.2.2) : e ∈ memSet most now kept key value seconds := by
  simp only [memSet]
  refine List.mem_append.mpr (Or.inl ?_)
  have h1 : e ∈ kept.filter (fun e => e.1 != key) := List.mem_filter.mpr ⟨he, by simpa using hk⟩
  split
  · rw [dropOldest_small hroom]
    exact List.mem_filter.mpr ⟨h1, by simpa using hgood⟩
  · rename_i hlt
    rw [dropOldest_small (by omega)]
    exact h1

/-- The value just set is there. -/
theorem memSet_has (most now : Nat) (kept : List Entry) (key value seconds : Nat) :
    (key, value, now + seconds) ∈ memSet most now kept key value seconds := by
  simp [memSet]

/-! ## One session in a shared store: renewals and sign-outs at once (P-29) -/

/-- A request: (event loop, number). Each process has its own event loops; each loop its own lock for the session. -/
abbrev Th := Nat × Nat

/-- The session's record: its refresh token and its access token, by serial number. -/
structure Rec where
  rt : Nat
  acc : Nat
  deriving DecidableEq

/-- Where a request is: about to make the call named. -/
inductive Pc where
  | idle
  -- `_renew`: the lock; `_record`; Keycloak; after a refusal `_kept` then `delete`; after tokens `_kept` then `set`
  | rWait | rRead | rAsk (old : Rec) | rRefused (old : Rec) | rDelete
  | rCheck (old : Rec) (acc : Nat) (rt : Option Nat) | rSet (new : Rec)
  -- `end`: the lock; `_kept`; `delete`; then, outside the lock, Keycloak's sign-out
  | eWait | eRead | eDelete (rec : Option Rec) | eLogout (rec : Rec)
  deriving DecidableEq

/-- The steps taken while holding the session's lock of the loop. -/
def holds : Pc → Bool
  | .rRead | .rAsk .. | .rRefused .. | .rDelete | .rCheck .. | .rSet .. | .eRead | .eDelete .. => true
  | _ => false

/-- A renewal that has read the session and not yet finished. -/
def mid : Pc → Bool
  | .rAsk .. | .rRefused .. | .rDelete | .rCheck .. | .rSet .. => true
  | _ => false

structure State where
  /-- The shared store, for this session's key. -/
  store : Option Rec
  /-- Keycloak's own session. -/
  alive : Bool
  /-- The next token's serial number. -/
  serial : Nat
  /-- Each event loop's lock for this session: who holds it. -/
  lock : Nat → Option Th
  procs : Th → Pc
  /-- Ghost: the session was ended, by `end` or by a renewal Keycloak refused. -/
  ended : Bool

/-- A session just made by `finish`. A later sign-in has another key, so nothing else ever sets this one. -/
def init : State := ⟨some ⟨0, 0⟩, true, 1, fun _ => none, fun _ => .idle, false⟩

def upd (f : Th → Pc) (t : Th) (p : Pc) : Th → Pc := fun x => if x = t then p else f x

@[simp] theorem upd_same (f : Th → Pc) (t : Th) (p : Pc) : upd f t p t = p := by simp [upd]
@[simp] theorem upd_other (f : Th → Pc) {t x : Th} (p : Pc) (h : x ≠ t) : upd f t p x = f x := by simp [upd, h]

/-- Taking and leaving the loop's lock. -/
def take (c : Cfg) (s : State) (t : Th) : Nat → Option Th := fun l => if c.lock = true ∧ l = t.1 then some t else s.lock l
def leave (c : Cfg) (s : State) (t : Th) : Nat → Option Th := fun l => if c.lock = true ∧ l = t.1 then none else s.lock l

def guard (p : Prop) [Decidable p] (s : State) : Option State := if p then some s else none

@[simp] theorem guard_eq_some {p : Prop} [Decidable p] {s s' : State} : guard p s = some s' ↔ p ∧ s = s' := by
  unfold guard; split <;> simp_all

/-- The store holds tokens with another refresh token than the one this renewal sent. -/
def newer (s : State) (old : Rec) : Bool :=
  match s.store with
  | some now => now.rt != old.rt
  | none => false

inductive TAct where
  | abort
  | rStart | rLock | rReadGone | rReadFresh | rReadDue (r : Rec)
  | rKcOk (old : Rec) (newRt : Bool) | rKcRefused (old : Rec) | rKcFailed (old : Rec)
  | rRefusedNewer (old : Rec) | rRefusedSame (old : Rec) | rDelete
  | rCheckGone (old : Rec) (acc : Nat) (rt : Option Nat) | rCheckKept (old : Rec) (acc : Nat) (rt : Option Nat)
  | rSet (new : Rec)
  | eStart | eLock | eRead | eDelete (rec : Option Rec) | eLogout (rec : Rec) (ok : Bool)

inductive Act where
  /-- The store drops the record: its time is up. -/
  | expire
  /-- Keycloak's session ends for another reason (an administrator, its own time limit). -/
  | kcEnd
  | th (t : Th) (a : TAct)

/-- One step. -/
def next (c : Cfg) (s : State) : Act → Option State
  | .expire => some { s with store := none }
  | .kcEnd => some { s with alive := false }
  -- A request stops at any point (the store failed, the task was cancelled); `async with` leaves the lock.
  | .th t .abort => guard (s.procs t ≠ .idle)
      { s with procs := upd s.procs t .idle, lock := if holds (s.procs t) = true then leave c s t else s.lock }
  -- RENEWAL. `user` found the access token about to expire and calls `_renew`.
  | .th t .rStart => guard (s.procs t = .idle) { s with procs := upd s.procs t .rWait }
  | .th t .rLock => guard (s.procs t = .rWait ∧ (c.lock = true → s.lock t.1 = none))
      { s with lock := take c s t, procs := upd s.procs t .rRead }
  -- `record = await self._record(key)`: gone (Unauthenticated), renewed meanwhile by another, or still due.
  | .th t .rReadGone => guard (s.procs t = .rRead ∧ s.store = none) { s with lock := leave c s t, procs := upd s.procs t .idle }
  | .th t .rReadFresh => guard (s.procs t = .rRead ∧ s.store ≠ none) { s with lock := leave c s t, procs := upd s.procs t .idle }
  | .th t (.rReadDue r) => guard (s.procs t = .rRead ∧ s.store = some r) { s with procs := upd s.procs t (.rAsk r) }
  -- Keycloak renews (only a session that is alive), with a new refresh token or without one.
  | .th t (.rKcOk old newRt) => guard (s.procs t = .rAsk old ∧ s.alive = true)
      { s with serial := s.serial + 1, procs := upd s.procs t (.rCheck old s.serial (if newRt then some s.serial else none)) }
  -- Keycloak refuses the refresh token (400 or 401, not about the app's credentials).
  | .th t (.rKcRefused old) => guard (s.procs t = .rAsk old) { s with procs := upd s.procs t (.rRefused old) }
  -- Keycloak cannot be reached, refuses the app's credentials, or answers no tokens: a `DoormanError` leaves `_renew`.
  | .th t (.rKcFailed old) => guard (s.procs t = .rAsk old) { s with lock := leave c s t, procs := upd s.procs t .idle }
  -- `now = await self._kept(key)`: tokens another process renewed are returned and left alone.
  | .th t (.rRefusedNewer old) => guard (s.procs t = .rRefused old ∧ c.compare = true ∧ newer s old = true)
      { s with lock := leave c s t, procs := upd s.procs t .idle }
  | .th t (.rRefusedSame old) => guard (s.procs t = .rRefused old ∧ ¬(c.compare = true ∧ newer s old = true))
      { s with procs := upd s.procs t .rDelete }
  -- `await self._store.delete(key)`.
  | .th t .rDelete => guard (s.procs t = .rDelete)
      { s with store := none, ended := true, lock := leave c s t, procs := upd s.procs t .idle }
  -- `renewed = await self._keep(key, tokens, only_if_kept=True)`: the store's `replace` finds no session, keeps
  -- nothing, and the renewal raises Unauthenticated.
  | .th t (.rCheckGone old acc rt) => guard (s.procs t = .rCheck old acc rt ∧ c.reread = true ∧ s.store = none)
      { s with lock := leave c s t, procs := upd s.procs t .idle }
  -- `replace` finds the session and keeps the new tokens, in the same step. (Without `atomic`, the code before
  -- 2026-12-05: a `get` here, and the `set` as the step `rSet`.)
  | .th t (.rCheckKept old acc rt) => guard (s.procs t = .rCheck old acc rt ∧ (c.reread = true → s.store ≠ none))
      { s with store := if c.atomic then some ⟨rt.getD old.rt, acc⟩ else s.store,
               lock := if c.atomic then leave c s t else s.lock,
               procs := upd s.procs t (if c.atomic then .idle else .rSet ⟨rt.getD old.rt, acc⟩) }
  -- Only without `atomic`: `await self._store.set(...)`.
  | .th t (.rSet new) => guard (s.procs t = .rSet new)
      { s with store := some new, lock := leave c s t, procs := upd s.procs t .idle }
  -- SIGN-OUT (`end`).
  | .th t .eStart => guard (s.procs t = .idle) { s with procs := upd s.procs t .eWait }
  | .th t .eLock => guard (s.procs t = .eWait ∧ (c.lock = true → s.lock t.1 = none))
      { s with lock := take c s t, procs := upd s.procs t .eRead }
  | .th t .eRead => guard (s.procs t = .eRead) { s with procs := upd s.procs t (.eDelete s.store) }
  | .th t (.eDelete rec) => guard (s.procs t = .eDelete rec)
      { s with store := none, ended := true, lock := leave c s t,
               procs := upd s.procs t (match rec with | some r => .eLogout r | none => .idle) }
  -- Keycloak ends its session (`ok`), or the call fails or is refused: only logged.
  | .th t (.eLogout rec ok) => guard (s.procs t = .eLogout rec) { s with alive := s.alive && !ok, procs := upd s.procs t .idle }

inductive Reach (c : Cfg) : State → Prop
  | init : Reach c init
  | step {s s' : State} (a : Act) : Reach c s → next c s a = some s' → Reach c s'

def run (c : Cfg) (s : State) : List Act → Option State
  | [] => some s
  | a :: as => (next c s a).bind (fun s' => run c s' as)

theorem reach_run {c : Cfg} {s s' : State} (as : List Act) (h : Reach c s) (hr : run c s as = some s') : Reach c s' := by
  induction as generalizing s with
  | nil => simp [run] at hr; exact hr ▸ h
  | cons a as ih =>
    simp only [run] at hr
    cases hn : next c s a with
    | none => simp [hn] at hr
    | some s1 => simp [hn] at hr; exact ih (Reach.step a h hn) hr

theorem witness (c : Cfg) (as : List Act) (p : State → Bool) (h : (run c init as).any p = true) :
    ∃ s, Reach c s ∧ p s = true := by
  cases hr : run c init as with
  | none => simp [hr] at h
  | some s => exact ⟨s, reach_run as Reach.init hr, by simpa [hr] using h⟩

/-! ### One renewal or sign-out at a time in each event loop -/

def LockInv (s : State) : Prop := ∀ t, holds (s.procs t) = true → s.lock t.1 = some t

theorem lockInv_step {s s' : State} {a : Act} (I : LockInv s) (h : next .real s a = some s') : LockInv s' := by
  cases a with
  | expire => simp [next] at h; subst h; exact I
  | kcEnd => simp [next] at h; subst h; exact I
  | th t a =>
    cases a <;> simp only [next, guard_eq_some] at h <;> obtain ⟨hg, rfl⟩ := h
    all_goals intro u hu
    case abort =>
      by_cases e : u = t
      · rw [e] at hu; simp [holds] at hu
      · simp only [upd_other _ _ e] at hu
        have hI := I u hu
        show (if holds (s.procs t) = true then leave .real s t else s.lock) u.1 = some u
        split
        · rename_i ht
          have h2 := I t ht
          have hne : u.1 ≠ t.1 := by
            intro e1; rw [← e1, hI] at h2; exact e (Option.some.inj h2)
          simp [leave, hne, hI]
        · exact hI
    all_goals (
      by_cases e : u = t
      · rw [e] at hu ⊢
        first
          | (simp_all [holds, take, leave, Cfg.real]; done)
          | (have ht : holds (s.procs t) = true := by first | (simp [hg, holds]; done) | (simp [hg.1, holds]; done)
             have h2 := I t ht
             simpa [holds, take, leave, Cfg.real] using h2)
          | (simp only [upd_same] at hu; split at hu <;> simp_all [holds, take, leave, Cfg.real]; done)
      · simp only [upd_other _ _ e] at hu
        have hI := I u hu
        first
          | (simp_all [holds, take, leave, Cfg.real]; done)
          | (have ht : holds (s.procs t) = true := by first | (simp [hg, holds]; done) | (simp [hg.1, holds]; done)
             have h2 := I t ht
             have hne : u.1 ≠ t.1 := by
               intro e1; rw [← e1, hI] at h2; exact e (Option.some.inj h2)
             simp_all [holds, take, leave, Cfg.real]; done)
          | (have h2 : s.lock t.1 = none := hg.2 rfl
             have hne : u.1 ≠ t.1 := by
               intro e1
               have h3 : s.lock u.1 = none := by rw [e1]; exact h2
               rw [hI] at h3; cases h3
             simp_all [holds, take, leave, Cfg.real]; done))

theorem lockInv {s : State} (h : Reach .real s) : LockInv s := by
  induction h with
  | init => intro t ht; simp [init, holds] at ht
  | step a _ hn ih => exact lockInv_step ih hn

/-- **P-29.** In one event loop, at most one request at a time is inside a renewal or a sign-out of the session. -/
theorem p29_one_at_a_time {s : State} (h : Reach .real s) {t t' : Th} (hl : t.1 = t'.1)
    (ht : holds (s.procs t) = true) (ht' : holds (s.procs t') = true) : t = t' := by
  have h1 := lockInv h t ht
  have h2 := lockInv h t' ht'
  rw [hl, h2] at h1
  exact (Option.some.inj h1).symm

/-! ### Any number of event loops and processes: a session that ended never comes back -/

structure EndInv (s : State) : Prop where
  /-- No renewal is between a read and a `set`: the write-back is one step. -/
  noSet : ∀ t new, s.procs t ≠ .rSet new
  gone : s.ended = true → s.store = none

theorem endInv_step {s s' : State} {a : Act} (I : EndInv s) (h : next .real s a = some s') : EndInv s' := by
  obtain ⟨I1, I2⟩ := I
  cases a with
  | expire => simp [next] at h; subst h; exact ⟨I1, fun _ => rfl⟩
  | kcEnd => simp [next] at h; subst h; exact ⟨I1, I2⟩
  | th t a =>
    cases a <;> simp only [next, guard_eq_some] at h <;> obtain ⟨hg, rfl⟩ := h
    case rSet new => exact absurd hg (I1 t new)
    all_goals constructor
    all_goals first
      | (intro u new hu
         by_cases e : u = t
         · subst e
           first
             | (simp [Cfg.real] at hu; done)
             | (simp only [upd_same] at hu; split at hu <;> simp at hu; done)
         · simp only [upd_other _ _ e] at hu; exact I1 u new hu)
      | (intro he; exact rfl)
      | (intro he; exact absurd (I2 he) (hg.2 rfl))
      | (intro he; exact I2 he)

theorem endInv {s : State} (h : Reach .real s) : EndInv s := by
  induction h with
  | init => exact ⟨by simp [init], by simp [init]⟩
  | step a _ hn ih => exact endInv_step ih hn

/-- **P-29, with any number of processes on one store.** Once the session was ended, by `end` or by a renewal
Keycloak refused, in any event loop of any process, the store never holds it again: a renewal that was under way
writes nothing back, because its write is the store's `replace`. -/
theorem p29_never_comes_back {s : State} (h : Reach .real s) (he : s.ended = true) : s.store = none :=
  (endInv h).gone he

/-- **P-29.** The write-back is one step: no renewal is ever between having found the session and writing it. -/
theorem p29_write_back_is_one_step {s : State} (h : Reach .real s) (t : Th) (new : Rec) : s.procs t ≠ .rSet new :=
  (endInv h).noSet t new

/-! ### The steps of a renewal, in any number of loops -/

/-- **P-29.** A renewal Keycloak refuses, with no other tokens in the store, deletes the session. -/
theorem p29_refused_ends {s s1 s2 : State} {t : Th} {old : Rec}
    (h1 : next .real s (.th t (.rRefusedSame old)) = some s1) (h2 : next .real s1 (.th t .rDelete) = some s2) :
    s2.store = none ∧ s2.ended = true := by
  simp only [next, guard_eq_some] at h2
  obtain ⟨_, rfl⟩ := h2
  exact ⟨rfl, rfl⟩

/-- **P-29.** Keycloak out of reach, or the app's own credentials refused: the session is kept as it was. -/
theorem p29_failure_keeps {s s' : State} {t : Th} {old : Rec} (h : next .real s (.th t (.rKcFailed old)) = some s') :
    s'.store = s.store ∧ s'.ended = s.ended := by
  simp only [next, guard_eq_some] at h
  obtain ⟨_, rfl⟩ := h
  exact ⟨rfl, rfl⟩

/-- **P-29.** A refused renewal that finds, on reading again, tokens with another refresh token leaves them. -/
theorem p29_refused_leaves_newer {s s' : State} {t : Th} {old : Rec}
    (h : next .real s (.th t (.rRefusedNewer old)) = some s') :
    s'.store = s.store ∧ ∃ now, s.store = some now ∧ now.rt ≠ old.rt := by
  simp only [next, guard_eq_some] at h
  obtain ⟨⟨_, _, hn⟩, rfl⟩ := h
  refine ⟨rfl, ?_⟩
  unfold newer at hn
  split at hn
  · rename_i now hs; exact ⟨now, hs, by simpa using hn⟩
  · simp at hn

/-- **P-29.** A renewal writes its tokens only if the store still holds the session at that step; found gone, it
writes nothing. -/
theorem p29_reread {s s' : State} {t : Th} {old : Rec} {acc : Nat} {rt : Option Nat}
    (h : next .real s (.th t (.rCheckKept old acc rt)) = some s') : s.store ≠ none := by
  simp only [next, guard_eq_some] at h
  exact h.1.2 rfl

theorem p29_reread_gone {s s' : State} {t : Th} {old : Rec} {acc : Nat} {rt : Option Nat}
    (h : next .real s (.th t (.rCheckGone old acc rt)) = some s') : s'.store = none := by
  simp only [next, guard_eq_some] at h
  obtain ⟨⟨_, _, hs⟩, rfl⟩ := h
  exact hs

/-! ### The states the theorems speak of are reached -/

open Act TAct in
/-- A renewal runs to its end: the store holds the new tokens. -/
theorem reach_renewed : ∃ s, Reach .real s ∧ (s.store == some ⟨1, 1⟩ && !s.ended) = true :=
  witness .real [th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩), th (0, 0) (rKcOk ⟨0, 0⟩ true),
    th (0, 0) (rCheckKept ⟨0, 0⟩ 1 (some 1))] _ (by decide)

open Act TAct in
/-- A sign-out runs to its end. -/
theorem reach_signed_out : ∃ s, Reach .real s ∧ (s.store == none && s.ended && !s.alive) = true :=
  witness .real [th (0, 0) eStart, th (0, 0) eLock, th (0, 0) eRead, th (0, 0) (eDelete (some ⟨0, 0⟩)),
    th (0, 0) (eLogout ⟨0, 0⟩ true)] _ (by decide)

open Act TAct in
/-- A renewal Keycloak refuses ends the session. -/
theorem reach_refused_ends : ∃ s, Reach .real s ∧ (s.store == none && s.ended) = true :=
  witness .real [kcEnd, th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩), th (0, 0) (rKcRefused ⟨0, 0⟩),
    th (0, 0) (rRefusedSame ⟨0, 0⟩), th (0, 0) rDelete] _ (by decide)

open Act TAct in
/-- In one loop, a sign-out asked during a renewal waits for it: it cannot take the lock. -/
theorem end_waits_for_a_renewal_in_its_loop :
    (run .real init [th (0, 0) rStart, th (0, 0) rLock, th (0, 1) eStart, th (0, 1) eLock]).isNone = true := by decide

open Act TAct in
/-- A refused renewal leaves the tokens another process stored before it read again. -/
theorem reach_refused_uses_newer : ∃ s, Reach .real s ∧ (s.store == some ⟨1, 1⟩ && !s.ended) = true :=
  witness .real [th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩),
    th (1, 0) rStart, th (1, 0) rLock, th (1, 0) (rReadDue ⟨0, 0⟩), th (1, 0) (rKcOk ⟨0, 0⟩ true),
    th (1, 0) (rCheckKept ⟨0, 0⟩ 1 (some 1)),
    th (0, 0) (rKcRefused ⟨0, 0⟩), th (0, 0) (rRefusedNewer ⟨0, 0⟩)] _ (by decide)

/-! ### Several processes on one store -/

open Act TAct in
/-- Two processes share the store. Keycloak has answered a renewal in one; `end` in the other deletes the session and
ends Keycloak's; the renewal's `replace` then finds nothing and writes nothing. (Until 2026-12-05 the renewal read,
then wrote, and the session came back: `mutant_read_then_set`.) -/
theorem end_in_another_process_stays_ended : ∃ s, Reach .real s ∧
    (s.ended && s.store == none && !s.alive && decide (s.procs (0, 0) = .idle)) = true :=
  witness .real [th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩), th (0, 0) (rKcOk ⟨0, 0⟩ true),
    th (1, 0) eStart, th (1, 0) eLock, th (1, 0) eRead, th (1, 0) (eDelete (some ⟨0, 0⟩)), th (1, 0) (eLogout ⟨0, 0⟩ true),
    th (0, 0) (rCheckGone ⟨0, 0⟩ 1 (some 1))] _ (by decide)

open Act TAct in
/-- **A known limit, left open by the owner (2026-12-05).** A refused renewal in one process has read the store again
and is about to delete; another process stores the tokens it just renewed; the delete then removes them. The person
is signed out though Keycloak's session is alive: it lets nobody in. -/
theorem p29_refused_renewal_deletes_tokens_just_stored : ∃ s, Reach .real s ∧
    (s.store == none && s.alive && decide (s.serial = 2)) = true :=
  witness .real [th (1, 0) rStart, th (1, 0) rLock, th (1, 0) (rReadDue ⟨0, 0⟩), th (1, 0) (rKcOk ⟨0, 0⟩ true),
    th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩), th (0, 0) (rKcRefused ⟨0, 0⟩),
    th (0, 0) (rRefusedSame ⟨0, 0⟩),
    th (1, 0) (rCheckKept ⟨0, 0⟩ 1 (some 1)), th (0, 0) rDelete] _ (by decide)

/-! ## Each safeguard is needed -/

/-- Without the origin test first, a forged change reads the session before it is refused. -/
theorem mutant_origin_not_first :
    (user { Cfg.real with originFirst := false } 1 0 (some 7) false [some 8] (some 3)
      (fun _ => some ⟨⟨true, true, [1], 9, true, 1, [(1, member)], 4⟩, false⟩) .ended).2 = [.get 3, .check] := by decide

/-- Without the check before keeping, someone who is not a member gets a session. -/
theorem mutant_keep_before_verify :
    (finish { Cfg.real with verifyFirst := false } 1 0 true ⟨false, false, some 5, some 6⟩ (some ⟨5, 2, 3⟩)
      (fun _ _ _ => .tokens ⟨true, true, [1], 9, true, 1, [], 4⟩) 11).1 = .session 11 := by decide

/-- With the truth of a plain dict, a partial answer passes `if may:`. -/
theorem mutant_plain_dict_truth : truth { Cfg.real with allHeld := false } [((0, 0), true), ((0, 1), false)] = true := by
  decide

/-- With an empty list let through, `require` passes without any permission held. -/
theorem mutant_empty_list_passes :
    requireMany { Cfg.real with nonEmpty := false } [] (.ok 7) (.allowed (.dict [])) = (.principal 7, true) := by decide

open Act TAct in
/-- Without the session's lock, two requests of one event loop renew the session at once. -/
theorem mutant_no_lock : ∃ s, Reach { Cfg.real with lock := false } s ∧
    (decide (s.procs (0, 0) = .rAsk ⟨0, 0⟩) && decide (s.procs (0, 1) = .rAsk ⟨0, 0⟩)) = true :=
  witness _ [th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩),
    th (0, 1) rStart, th (0, 1) rLock, th (0, 1) (rReadDue ⟨0, 0⟩)] _ (by decide)

open Act TAct in
/-- With a `get` and then a `set` in place of the store's `replace` (the code before 2026-12-05): `end` in another
process comes between the two, and the renewal writes the session back. P-29 fails. -/
theorem mutant_read_then_set : ∃ s, Reach { Cfg.real with atomic := false } s ∧
    (s.ended && s.store == some ⟨1, 1⟩ && !s.alive) = true :=
  witness _ [th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩), th (0, 0) (rKcOk ⟨0, 0⟩ true),
    th (0, 0) (rCheckKept ⟨0, 0⟩ 1 (some 1)),
    th (1, 0) eStart, th (1, 0) eLock, th (1, 0) eRead, th (1, 0) (eDelete (some ⟨0, 0⟩)), th (1, 0) (eLogout ⟨0, 0⟩ true),
    th (0, 0) (rSet ⟨1, 1⟩)] _ (by decide)

open Act TAct in
/-- The same when Keycloak could not be told of the sign-out: the session written back is one Keycloak still renews. -/
theorem mutant_read_then_set_still_renews : ∃ s, Reach { Cfg.real with atomic := false } s ∧
    (s.ended && s.store == some ⟨1, 1⟩ && s.alive) = true :=
  witness _ [th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩), th (0, 0) (rKcOk ⟨0, 0⟩ true),
    th (0, 0) (rCheckKept ⟨0, 0⟩ 1 (some 1)),
    th (1, 0) eStart, th (1, 0) eLock, th (1, 0) eRead, th (1, 0) (eDelete (some ⟨0, 0⟩)), th (1, 0) (eLogout ⟨0, 0⟩ false),
    th (0, 0) (rSet ⟨1, 1⟩)] _ (by decide)

open Act TAct in
/-- With a write that does not look whether the session is still there (a plain `set`), a session another process
ended while Keycloak was being asked is written back. -/
theorem mutant_no_reread : ∃ s, Reach { Cfg.real with reread := false } s ∧ (s.ended && s.store == some ⟨1, 1⟩) = true :=
  witness _ [th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩),
    th (1, 0) eStart, th (1, 0) eLock, th (1, 0) eRead, th (1, 0) (eDelete (some ⟨0, 0⟩)), th (1, 0) (eLogout ⟨0, 0⟩ false),
    th (0, 0) (rKcOk ⟨0, 0⟩ true), th (0, 0) (rCheckKept ⟨0, 0⟩ 1 (some 1))] _ (by decide)

open Act TAct in
/-- The same run is not one of the real client: `replace` finds the session gone. -/
theorem real_reread_stops_it :
    (run .real init [th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩),
      th (1, 0) eStart, th (1, 0) eLock, th (1, 0) eRead, th (1, 0) (eDelete (some ⟨0, 0⟩)), th (1, 0) (eLogout ⟨0, 0⟩ false),
      th (0, 0) (rKcOk ⟨0, 0⟩ true), th (0, 0) (rCheckKept ⟨0, 0⟩ 1 (some 1))]).isNone = true := by decide

open Act TAct in
/-- Without comparing refresh tokens, a refused renewal deletes the tokens another process had already stored. -/
theorem mutant_no_compare : ∃ s, Reach { Cfg.real with compare := false } s ∧ (s.store == none && s.alive) = true :=
  witness _ [th (0, 0) rStart, th (0, 0) rLock, th (0, 0) (rReadDue ⟨0, 0⟩),
    th (1, 0) rStart, th (1, 0) rLock, th (1, 0) (rReadDue ⟨0, 0⟩), th (1, 0) (rKcOk ⟨0, 0⟩ true),
    th (1, 0) (rCheckKept ⟨0, 0⟩ 1 (some 1)),
    th (0, 0) (rKcRefused ⟨0, 0⟩), th (0, 0) (rRefusedSame ⟨0, 0⟩), th (0, 0) rDelete] _ (by decide)

/-! ## What the proofs rest on -/

#print axioms verify_ok
#print axioms verify_non_member
#print axioms p26
#print axioms p26_no_cookie
#print axioms p27_finish
#print axioms p27_user
#print axioms x3_renewal_after_removal
#print axioms p28
#print axioms p28_origin
#print axioms p29_one_at_a_time
#print axioms p29_never_comes_back
#print axioms p29_refused_ends
#print axioms p29_failure_keeps
#print axioms p29_refused_leaves_newer
#print axioms p29_reread
#print axioms p29_write_back_is_one_step
#print axioms end_in_another_process_stays_ended
#print axioms p29_refused_renewal_deletes_tokens_just_stored
#print axioms p30
#print axioms p30_forgets
#print axioms p30_address
#print axioms p30_issuer_unknown_and_keycloak_down
#print axioms mutant_end_needs_the_issuer
#print axioms p32
#print axioms p32_expired_first
#print axioms p33_require
#print axioms p33_empty
#print axioms p33_verify_first
#print axioms p33_truth
#print axioms p33_can
#print axioms p33_can_failure
#print axioms p33_ask_missing
#print axioms require_one
#print axioms reach_renewed
#print axioms reach_signed_out
#print axioms reach_refused_ends
#print axioms reach_refused_uses_newer
#print axioms end_waits_for_a_renewal_in_its_loop
#print axioms mutant_origin_not_first
#print axioms mutant_keep_before_verify
#print axioms mutant_plain_dict_truth
#print axioms mutant_empty_list_passes
#print axioms mutant_no_lock
#print axioms mutant_read_then_set
#print axioms mutant_read_then_set_still_renews
#print axioms mutant_no_reread
#print axioms real_reread_stops_it
#print axioms mutant_no_compare

end Client
