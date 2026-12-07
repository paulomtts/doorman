/-
  Registration.lean: the gate, registration tokens, and what a failed registration leaves.

  Three parts.
  1. The gate as two pure functions: who is admitted as an app, who as the operator.
  2. Registration tokens with any number of registrations at once: each use of a token is a thread; claiming the
     token is one atomic step; a thread may fail at any later step, or die.
  3. One registration, step by step, with every way each external call can fail.

  Code modelled (file · function):
    app/modules/apps/application/services/gate_service.py · authenticate, authenticate_operator, _verify
    app/modules/apps/domain/app.py · admit, require_current
    app/modules/apps/adapters/jwt_token_verifier.py · verify (as "the claims, or none")
    app/modules/apps/application/services/registration_service.py · issue_token, register, _create, _undo
    app/modules/apps/adapters/db_token_repo.py · add, claim, release
    app/modules/apps/adapters/keycloak_identity.py · create, delete, add_callback_scope, remove_callback_scope
    app/modules/apps/adapters/openfga_permission_model.py · create, delete
    app/modules/apps/domain/published.py · check_name (as the predicate `reserved`)

  Core Lean 4 only. No `sorry`, no axioms beyond Lean's own.
-/

namespace Registration

set_option linter.unusedSimpArgs false
set_option linter.unusedVariables false

abbrev Name := Nat
abbrev Tok := Nat

/-! ## 1. The gate -/

/-- `issued_after_cut_off`. -/
def newer (iat : Nat) : Option Nat → Bool
  | none => true
  | some c => decide (c < iat)

/-- What a verified token says (A1: nobody can forge these). `admin`: it carries the realm role `doorman-admin`. -/
structure Claims where
  sub : Nat
  azp : Name
  iat : Nat
  admin : Bool

/-- An app as the gate reads it. -/
structure GApp where
  serviceAccount : Nat
  disabled : Bool
  cutOff : Option Nat

inductive Verdict where
  | admitted (app : Name) (iat : Nat)
  | refused
  | unreachable
  deriving DecidableEq

/-- `GateService.authenticate`. `claims = none`: the token did not verify (bad signature, expired, wrong audience,
no `azp`). `keysDown`: the signing keys cannot be fetched. -/
def authenticate (keysDown : Bool) (claims : Option Claims) (apps : Name → Option GApp) : Verdict :=
  if keysDown then .unreachable else
  match claims with
  | none => .refused
  | some c =>
    match apps c.azp with
    | none => .refused
    | some app =>
      if c.sub ≠ app.serviceAccount then .refused
      else if app.disabled = true ∨ newer c.iat app.cutOff = false then .refused
      else .admitted c.azp c.iat

inductive OpVerdict where
  | allowed | refused | unreachable
  deriving DecidableEq

/-- `GateService.authenticate_operator`, for the operator client `op`. -/
def authenticateOperator (keysDown : Bool) (claims : Option Claims) (op : Name) : OpVerdict :=
  if keysDown then .unreachable else
  match claims with
  | none => .refused
  | some c => if c.azp ≠ op ∨ c.admin = false then .refused else .allowed

/-- **INV-01, INV-07.** Whoever is admitted as app `A` sent a verified token whose client is `A`; `A` is registered
and not disabled; the token's subject is `A`'s own service account; and the token was issued after `A`'s cut-off.
The app and the issue time handed on are the token's own: nothing else in the request names the app that acts. (A
request may name a target app or a publisher, INV-07 as reworded 2026-12-06; the gate reads neither.) -/
theorem inv01 {keysDown : Bool} {claims : Option Claims} {apps : Name → Option GApp} {A : Name} {iat : Nat}
    (h : authenticate keysDown claims apps = .admitted A iat) :
    keysDown = false ∧ ∃ c app, claims = some c ∧ c.azp = A ∧ c.iat = iat ∧ apps A = some app ∧
      c.sub = app.serviceAccount ∧ app.disabled = false ∧ newer iat app.cutOff = true := by
  unfold authenticate at h
  split at h; · simp at h
  split at h; · simp at h
  rename_i c
  split at h; · simp at h
  rename_i app happ
  split at h; · simp at h
  split at h; · simp at h
  rename_i h1 h2
  simp only [Verdict.admitted.injEq] at h
  obtain ⟨rfl, rfl⟩ := h
  refine ⟨by simp_all, c, app, rfl, rfl, rfl, happ, by simpa using h1, ?_, ?_⟩
  · cases hd : app.disabled <;> simp_all
  · cases hn : newer c.iat app.cutOff <;> simp_all

/-- **INV-02**, app routes: a token whose subject is not the service account of its client (a person signed in to
the app) is never admitted. -/
theorem inv02 (keysDown : Bool) (c : Claims) (apps : Name → Option GApp)
    (hperson : ∀ app, apps c.azp = some app → c.sub ≠ app.serviceAccount) (A : Name) (iat : Nat) :
    authenticate keysDown (some c) apps ≠ .admitted A iat := by
  intro h
  obtain ⟨_, c', app, hc, hA, _, happ, hsub, _⟩ := inv01 h
  cases hc
  exact hperson app (hA ▸ happ) hsub

/-- **INV-03.** Whoever is allowed as the operator sent a verified token issued through the operator client and
carrying `doorman-admin`. -/
theorem inv03 {keysDown : Bool} {claims : Option Claims} {op : Name} (h : authenticateOperator keysDown claims op = .allowed) :
    keysDown = false ∧ ∃ c, claims = some c ∧ c.azp = op ∧ c.admin = true := by
  unfold authenticateOperator at h
  split at h; · simp at h
  split at h; · simp at h
  rename_i c
  split at h; · simp at h
  rename_i h1
  refine ⟨by simp_all, c, rfl, ?_, ?_⟩
  · exact Classical.byContradiction (fun e => h1 (Or.inl e))
  · cases hx : c.admin <;> simp_all

/-- **INV-02, INV-03**, operator routes: a token issued through any client but the operator's (an app's own token, or
an operator signed in through an app) is refused, whatever roles it carries. -/
theorem inv03_other_client (keysDown : Bool) (c : Claims) (op : Name) (h : c.azp ≠ op) :
    authenticateOperator keysDown (some c) op ≠ .allowed := by
  intro hall
  obtain ⟨_, c', hc, hazp, _⟩ := inv03 hall
  cases hc; exact h hazp

/-- **INV-04**, at the gate: a request without a token that verifies is admitted by neither. -/
theorem inv04 (keysDown : Bool) (apps : Name → Option GApp) (op A iat : Nat) :
    authenticate keysDown none apps ≠ .admitted A iat ∧ authenticateOperator keysDown none op ≠ .allowed := by
  unfold authenticate authenticateOperator
  constructor <;> split <;> simp

/-- **INV-16**, at the gate: if the signing keys cannot be reached, nobody is admitted. -/
theorem inv16_gate (claims : Option Claims) (apps : Name → Option GApp) (op : Name) :
    authenticate true claims apps = .unreachable ∧ authenticateOperator true claims op = .unreachable := by
  simp [authenticate, authenticateOperator]

/-- The gate does admit: an enabled app's own token, issued after its cut-off. -/
theorem gate_admits : authenticate false (some ⟨10, 3, 8, false⟩) (fun n => if n = 3 then some ⟨10, false, some 7⟩ else none)
    = .admitted 3 8 := by decide

/-- And refuses the same token from the cut-off's own second (AU-6). -/
theorem gate_refuses_cut_off : authenticate false (some ⟨10, 3, 7, false⟩) (fun n => if n = 3 then some ⟨10, false, some 7⟩ else none)
    = .refused := by decide

/-- A person's token for the same app (same client, another subject) is refused (AU-5). -/
theorem person_token_shape : authenticate false (some ⟨99, 3, 8, false⟩) (fun n => if n = 3 then some ⟨10, false, some 7⟩ else none)
    = .refused := by decide

/-! ## 2. Registration, with any number of attempts at once -/

abbrev Thread := Nat

/-- A registration token as stored. `holder` is a ghost: which attempt claimed it and has not let go. -/
structure TokRow where
  name : Name
  used : Bool
  expired : Bool
  holder : Option Thread
  deriving DecidableEq

/-- Where one attempt (one call of `RegistrationService.register`) stands. -/
inductive Pc where
  | idle
  | claimed (t : Tok) (n : Name)   -- `tokens.claim` answered true
  | got (t : Tok) (n : Name)       -- `apps.get` found no app of that name
  | made (t : Tok) (n : Name)      -- `identity.create` returned the new client
  | scoped (t : Tok) (n : Name)    -- `identity.add_callback_scope` made the scope `callback-<name>`
  | unscope (t : Tok) (n : Name)   -- `_undo` is to remove the callback scope
  | undo (t : Tok) (n : Name)      -- `_undo` is to delete the client
  | rel (t : Tok) (n : Name)       -- `tokens.release` is to run
  | dead                           -- the process died here
  deriving DecidableEq

structure State where
  /-- Postgres, `registration_tokens`. -/
  tokens : Tok → Option TokRow
  /-- Postgres, `apps`: the name, and (ghost) the token that registered it. -/
  apps : Name → Option Tok
  /-- Keycloak: is there a client with this client ID. -/
  kc : Name → Bool
  procs : Thread → Pc
  /-- Ghost: the attempt that made the Keycloak client and has neither stored the app nor given up. -/
  maker : Name → Option Thread
  /-- Ghost: how many times an app was stored with this token. -/
  regs : Tok → Nat
  /-- Ghost: how many times an app row was written for this name. -/
  saves : Name → Nat
  /-- Keycloak: is there a client scope `callback-<name>`. -/
  scope : Name → Bool

def init : State :=
  ⟨fun _ => none, fun _ => none, fun _ => false, fun _ => .idle, fun _ => none, fun _ => 0, fun _ => 0, fun _ => false⟩

/-- The safeguards. `reserved`: `Definition.check_name` refuses the name. -/
structure Cfg where
  reserved : Name → Bool
  /-- `claim` matches the name the token was issued for. -/
  nameBound : Bool
  /-- `claim` tests "unused" and sets "used" in one statement. -/
  atomicClaim : Bool
  /-- Keycloak refuses a second client with the same client ID. -/
  kcUnique : Bool

def Cfg.real (res : Name → Bool) : Cfg := ⟨res, true, true, true⟩

def upd {α : Type} (f : Nat → α) (k : Nat) (v : α) : Nat → α := fun x => if x = k then v else f x

@[simp] theorem upd_same {α : Type} (f : Nat → α) (k : Nat) (v : α) : upd f k v k = v := by simp [upd]
theorem upd_other {α : Type} (f : Nat → α) {k x : Nat} (v : α) (h : x ≠ k) : upd f k v x = f x := by simp [upd, h]

def guard (p : Prop) [Decidable p] (r : State) : Option State := if p then some r else none

@[simp] theorem guard_eq_some {p : Prop} [Decidable p] {r r' : State} : guard p r = some r' ↔ p ∧ r = r' := by
  unfold guard; split <;> simp_all

/-- The steps of one attempt. Every external call has its ways to fail. -/
inductive TAct where
  | claim (t : Tok) (n : Name) (row : TokRow)   -- the definition is valid and the token is claimed
  | getFree (t : Tok) (n : Name)                -- no app of that name
  | getTaken (t : Tok) (n : Name)               -- RG-3
  | getFail (t : Tok) (n : Name)                -- Postgres fails, or the name or title is refused (RG-10; Names.lean)
  | kcCreate (t : Tok) (n : Name)               -- the client is made
  | kcConflict (t : Tok) (n : Name)             -- RG-4
  | kcFail (t : Tok) (n : Name)                 -- RG-5: nothing made, or made and removed again
  | kcLost (t : Tok) (n : Name)                 -- A7: the client is made, and doorman is told it failed
  | scopeOk (t : Tok) (n : Name)                -- the callback scope is made; one left over is deleted and made again
  | scopeFail (t : Tok) (n : Name)              -- the scope cannot be made: Keycloak is as it was
  | scopeHalf (t : Tok) (n : Name)              -- the scope is made, and linking it to `doorman-callbacks` fails
  | scopeGone (t : Tok) (n : Name)              -- one left over is deleted, and the new one cannot be made
  | fgaFail (t : Tok) (n : Name)                -- RG-6
  | save (t : Tok) (n : Name)                   -- RG-9
  | saveFail (t : Tok) (n : Name)               -- RG-7; or the shared lock is not had, or RG-10 under it (Names.lean)
  | unscopeOk (t : Tok) (n : Name)              -- the callback scope is removed
  | unscopeFail (t : Tok) (n : Name)            -- it cannot be removed: the clean-up goes on
  | undoOk (t : Tok) (n : Name)                 -- the client is deleted
  | undoFail (t : Tok) (n : Name)               -- RG-8
  | release (t : Tok) (n : Name)
  | releaseFail (t : Tok) (n : Name)            -- Postgres fails
  | die

inductive Act where
  | issue (t : Tok) (n : Name)      -- `issue_token`
  | expire (t : Tok)                -- 24 hours have passed
  | th (x : Thread) (a : TAct)

def next (c : Cfg) (s : State) : Act → Option State
  -- `issue_token`: none for a reserved name, nor for a name doorman already has an app for (IT-4). That no app holds
  -- the name as its title (IT-6) is in Names.lean.
  | .issue t n => guard (s.tokens t = none ∧ c.reserved n = false ∧ s.apps n = none)
      { s with tokens := upd s.tokens t (some ⟨n, false, false, none⟩) }
  | .expire t => some { s with tokens := upd s.tokens t ((s.tokens t).map (fun r => { r with expired := true })) }
  | .th x a =>
    match a with
    | .claim t n row =>
      guard (s.procs x = .idle ∧ s.tokens t = some row ∧ (c.nameBound = true → row.name = n) ∧
          (c.atomicClaim = true → row.used = false) ∧ row.expired = false ∧ c.reserved n = false)
        { s with tokens := upd s.tokens t (some { row with used := true, holder := some x }), procs := upd s.procs x (.claimed t n) }
    | .getFree t n => guard (s.procs x = .claimed t n ∧ s.apps n = none) { s with procs := upd s.procs x (.got t n) }
    | .getTaken t n => guard (s.procs x = .claimed t n ∧ (s.apps n).isSome = true) { s with procs := upd s.procs x (.rel t n) }
    | .getFail t n => guard (s.procs x = .claimed t n) { s with procs := upd s.procs x (.rel t n) }
    | .kcCreate t n =>
      guard (s.procs x = .got t n ∧ (c.kcUnique = true → s.kc n = false))
        { s with kc := upd s.kc n true, maker := upd s.maker n (some x), procs := upd s.procs x (.made t n) }
    | .kcConflict t n => guard (s.procs x = .got t n ∧ s.kc n = true) { s with procs := upd s.procs x (.rel t n) }
    | .kcFail t n => guard (s.procs x = .got t n) { s with procs := upd s.procs x (.rel t n) }
    | .kcLost t n =>
      guard (s.procs x = .got t n ∧ s.kc n = false) { s with kc := upd s.kc n true, procs := upd s.procs x (.rel t n) }
    | .scopeOk t n => guard (s.procs x = .made t n) { s with scope := upd s.scope n true, procs := upd s.procs x (.scoped t n) }
    | .scopeFail t n => guard (s.procs x = .made t n) { s with procs := upd s.procs x (.unscope t n) }
    | .scopeHalf t n =>
      guard (s.procs x = .made t n) { s with scope := upd s.scope n true, procs := upd s.procs x (.unscope t n) }
    | .scopeGone t n =>
      guard (s.procs x = .made t n) { s with scope := upd s.scope n false, procs := upd s.procs x (.unscope t n) }
    | .fgaFail t n => guard (s.procs x = .scoped t n) { s with procs := upd s.procs x (.unscope t n) }
    | .save t n =>
      guard (s.procs x = .scoped t n)
        { s with apps := upd s.apps n (some t), maker := upd s.maker n none, regs := upd s.regs t (s.regs t + 1),
                 saves := upd s.saves n (s.saves n + 1),
                 tokens := upd s.tokens t ((s.tokens t).map (fun r => { r with holder := none })),
                 procs := upd s.procs x .idle }
    | .saveFail t n => guard (s.procs x = .scoped t n) { s with procs := upd s.procs x (.unscope t n) }
    | .unscopeOk t n =>
      guard (s.procs x = .unscope t n) { s with scope := upd s.scope n false, procs := upd s.procs x (.undo t n) }
    | .unscopeFail t n => guard (s.procs x = .unscope t n) { s with procs := upd s.procs x (.undo t n) }
    | .undoOk t n =>
      guard (s.procs x = .undo t n) { s with kc := upd s.kc n false, maker := upd s.maker n none, procs := upd s.procs x (.rel t n) }
    | .undoFail t n => guard (s.procs x = .undo t n) { s with maker := upd s.maker n none, procs := upd s.procs x (.rel t n) }
    | .release t n =>
      guard (s.procs x = .rel t n)
        { s with tokens := upd s.tokens t ((s.tokens t).map (fun r => { r with used := false, holder := none })),
                 procs := upd s.procs x .idle }
    | .releaseFail t n => guard (s.procs x = .rel t n) { s with procs := upd s.procs x .idle }
    | .die => some { s with procs := upd s.procs x .dead }

inductive Reach (c : Cfg) : State → Prop
  | init : Reach c init
  | step {s s' : State} (a : Act) : Reach c s → next c s a = some s' → Reach c s'

def run (c : Cfg) (s : State) : List Act → Option State
  | [] => some s
  | x :: xs => (next c s x).bind (fun s' => run c s' xs)

theorem reach_run {c : Cfg} {s s' : State} (xs : List Act) (h : Reach c s) (hr : run c s xs = some s') : Reach c s' := by
  induction xs generalizing s with
  | nil => simp [run] at hr; exact hr ▸ h
  | cons x xs ih =>
    simp only [run] at hr
    cases hn : next c s x with
    | none => simp [hn] at hr
    | some s1 => simp [hn] at hr; exact ih (Reach.step x h hn) hr

theorem witness (c : Cfg) (xs : List Act) (p : State → Bool) (h : (run c init xs).any p = true) :
    ∃ s, Reach c s ∧ p s = true := by
  cases hr : run c init xs with
  | none => simp [hr] at h
  | some s => exact ⟨s, reach_run xs Reach.init hr, by simpa [hr] using h⟩

/-- The attempt is between its claim and its release, for token `t` and name `n`. -/
def holds (pc : Pc) (t : Tok) (n : Name) : Prop :=
  pc = .claimed t n ∨ pc = .got t n ∨ pc = .made t n ∨ pc = .scoped t n ∨ pc = .unscope t n ∨ pc = .undo t n ∨
    pc = .rel t n

/-- The attempt has made the Keycloak client and not yet stored the app or deleted the client. -/
def making (pc : Pc) (t : Tok) (n : Name) : Prop :=
  pc = .made t n ∨ pc = .scoped t n ∨ pc = .unscope t n ∨ pc = .undo t n

/-- What a token's row says, if there is one. -/
def nameOf (s : State) (t : Tok) : Option Name := (s.tokens t).map (·.name)
def usedOf (s : State) (t : Tok) : Option Bool := (s.tokens t).map (·.used)
def holderOf (s : State) (t : Tok) : Option (Option Thread) := (s.tokens t).map (·.holder)

structure Inv (res : Name → Bool) (s : State) : Prop where
  /-- An attempt in progress holds a token issued for its name, marked used, and it is the only one holding it. -/
  held : ∀ x t n, holds (s.procs x) t n →
    nameOf s t = some n ∧ usedOf s t = some true ∧ holderOf s t = some (some x) ∧ res n = false
  /-- A token has stored at most one app, and then it is used and nobody holds it. -/
  reg : ∀ t, s.regs t ≤ 1 ∧ (s.regs t = 1 → usedOf s t = some true ∧ holderOf s t = some none)
  /-- An app was stored once, with a token issued for its name, and the name is not reserved. -/
  app : ∀ n t, s.apps n = some t → nameOf s t = some n ∧ res n = false ∧ s.regs t = 1 ∧ s.saves n = 1
  /-- The attempt that made the Keycloak client is the only one that did, for that name. -/
  client : ∀ x t n, making (s.procs x) t n → s.kc n = true ∧ s.maker n = some x
  /-- A name has been stored at most once, and then its client exists and no attempt is still making it. -/
  saved : ∀ n, s.saves n ≤ 1 ∧ (s.saves n = 1 → s.kc n = true ∧ s.maker n = none)

theorem inv_init (res : Name → Bool) : Inv res init := by
  constructor <;> simp [init, holds, making, nameOf, usedOf, holderOf]


set_option maxHeartbeats 4000000 in
theorem inv_step {res : Name → Bool} {s s' : State} {a : Act} (I : Inv res s) (h : next (.real res) s a = some s') :
    Inv res s' := by
  obtain ⟨J1, J2, J3, J4, J5⟩ := I
  cases a with
  | issue t n =>
    simp only [next, guard_eq_some] at h
    obtain ⟨hg, rfl⟩ := h
    refine ⟨?_, ?_, ?_, J4, J5⟩
    · intro y t' n' hh
      have A := J1 y t' n' hh
      by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
    · intro t'
      have A := J2 t'
      by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
    · intro n' t' hh
      have A := J3 n' t' hh
      by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
  | expire t =>
    simp only [next, Option.some.injEq] at h
    subst h
    refine ⟨?_, ?_, ?_, J4, J5⟩
    · intro y t' n' hh
      have A := J1 y t' n' hh
      by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
    · intro t'
      have A := J2 t'
      by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
    · intro n' t' hh
      have A := J3 n' t' hh
      by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
  | th x a =>
    cases a with
    | die =>
      simp only [next, Option.some.injEq] at h
      subst h
      refine ⟨?_, J2, J3, ?_, J5⟩
      · intro y t' n' hh
        have A := J1 y t' n'
        by_cases ey : y = x <;> (simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
      · intro y t' n' hh
        have A := J4 y t' n'
        by_cases ey : y = x <;> (simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
    | claim t n row =>
      simp only [next, guard_eq_some] at h
      obtain ⟨hg, rfl⟩ := h
      refine ⟨?_, ?_, ?_, ?_, J5⟩
      · intro y t' n' hh
        have A := J1 y t' n'
        by_cases ey : y = x <;> by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
      · intro t'
        have A := J2 t'
        by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
      · intro n' t' hh
        have A := J3 n' t' hh
        by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
      · intro y t' n' hh
        have A := J4 y t' n'
        by_cases ey : y = x <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
    | _ =>
      rename_i t n
      simp only [next, guard_eq_some] at h
      obtain ⟨hg, rfl⟩ := h
      have B1 := J1 x t n
      have B4 := J4 x t n
      have B2 := J2 t
      have B5 := J5 n
      refine ⟨?_, ?_, ?_, ?_, ?_⟩
      · intro y t' n' hh
        have A := J1 y t' n'
        by_cases ey : y = x <;> by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
      · intro t'
        have A := J2 t'
        by_cases et : t' = t <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
      · intro n' t' hh
        have A := J3 n' t'
        by_cases et : t' = t <;> by_cases en : n' = n <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
      · intro y t' n' hh
        have A := J4 y t' n'
        by_cases ey : y = x <;> by_cases en : n' = n <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))
      · intro n'
        have A := J5 n'
        by_cases en : n' = n <;> (clear J1 J2 J3 J4 J5; cases hrow : s.tokens t <;> simp_all [Cfg.real, upd, holds, making, nameOf, usedOf, holderOf, Option.map_map, Function.comp_def] <;> (try omega))

theorem inv {res : Name → Bool} {s : State} (h : Reach (.real res) s) : Inv res s := by
  induction h with
  | init => exact inv_init res
  | step a _ hn ih => exact inv_step ih hn

/-- `regs t` counts the apps stored with token `t`: only a `save` with `t` changes it, by one. -/
theorem regs_counts {c : Cfg} {s s' : State} {a : Act} (h : next c s a = some s') (t : Tok) :
    s'.regs t = s.regs t ∨ (∃ x n, a = .th x (.save t n) ∧ s'.regs t = s.regs t + 1 ∧ s'.apps n = some t) := by
  cases a with
  | issue t0 n => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact Or.inl rfl
  | expire t0 => simp only [next, Option.some.injEq] at h; subst h; exact Or.inl rfl
  | th x a =>
    cases a <;> (first | (simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h) | (simp only [next, Option.some.injEq] at h; subst h))
    all_goals (try (exact Or.inl rfl))
    case save t0 n hg =>
      by_cases e : t = t0
      · subst e; exact Or.inr ⟨x, n, rfl, by simp, by simp⟩
      · exact Or.inl (by simp [upd, e])

/-- **INV-05.** However a token is used, by however many attempts at once, with whatever failures and with attempts
dying at any step: at most one app is ever stored with it, and that app has the name the token was issued for. -/
theorem inv05 {res : Name → Bool} {s : State} (h : Reach (.real res) s) (t : Tok) :
    s.regs t ≤ 1 ∧ ∀ n, s.apps n = some t → nameOf s t = some n :=
  ⟨((inv h).reg t).1, fun n hn => ((inv h).app n t hn).1⟩

/-- **INV-05, the claim.** A claim succeeds only for the name the token was issued for, on a token that is unused and
has not expired. So a use for another name is not a step at all: it changes nothing, and the token stays unused. -/
theorem inv05_claim {res : Name → Bool} {s s' : State} {x : Thread} {t : Tok} {n : Name} {row : TokRow}
    (h : next (.real res) s (.th x (.claim t n row)) = some s') :
    s.tokens t = some row ∧ row.name = n ∧ row.used = false ∧ row.expired = false := by
  simp only [next, guard_eq_some] at h
  obtain ⟨⟨_, h1, h2, h3, h4, _⟩, _⟩ := h
  exact ⟨h1, h2 rfl, h3 rfl, h4⟩

theorem inv05_other_name (res : Name → Bool) (s : State) (x : Thread) (t : Tok) (n : Name) (row : TokRow)
    (hrow : s.tokens t = some row) (hn : row.name ≠ n) : next (.real res) s (.th x (.claim t n row)) = none := by
  cases h : next (.real res) s (.th x (.claim t n row)) with
  | none => rfl
  | some s' => exact absurd (inv05_claim h).2.1 hn

/-- **INV-28.** An app row is written at most once for a name (so no two registrations share a name, and none
replaces another), and no app has a reserved name. -/
theorem inv28 {res : Name → Bool} {s : State} (h : Reach (.real res) s) (n : Name) :
    s.saves n ≤ 1 ∧ ((s.apps n).isSome = true → res n = false) := by
  refine ⟨((inv h).saved n).1, fun hn => ?_⟩
  cases ha : s.apps n with
  | none => simp [ha] at hn
  | some t => exact ((inv h).app n t ha).2.1

/-- **INV-28**, tokens: none is issued for a reserved name. -/
theorem inv28_issue {res : Name → Bool} {s s' : State} {t : Tok} {n : Name} (h : next (.real res) s (.issue t n) = some s') :
    res n = false := by
  simp only [next, guard_eq_some] at h
  exact h.1.2.1

/-- **INV-05**, tokens: none is issued for a name doorman already has an app for. A name taken later is still found
taken at registration (`name_taken_happens`). -/
theorem inv05_issue {c : Cfg} {s s' : State} {t : Tok} {n : Name} (h : next c s (.issue t n) = some s') : s.apps n = none := by
  simp only [next, guard_eq_some] at h
  exact h.1.2.2

/-! ## 3. One registration that fails, taken alone -/

/-- The ways one attempt can fail when the clean-up works: every row RG-3 to RG-7, and the callback scope that
cannot be made, in each of its three ways. -/
def cleanFailures (t : Tok) (n : Name) : List (List TAct) :=
  [[.getTaken t n, .release t n],                                             -- RG-3
   [.getFail t n, .release t n],                                              -- Postgres fails at the first read
   [.getFree t n, .kcConflict t n, .release t n],                             -- RG-4
   [.getFree t n, .kcFail t n, .release t n],                                 -- RG-5
   [.getFree t n, .kcCreate t n, .scopeFail t n, .unscopeOk t n, .undoOk t n, .release t n],
   [.getFree t n, .kcCreate t n, .scopeHalf t n, .unscopeOk t n, .undoOk t n, .release t n],
   [.getFree t n, .kcCreate t n, .scopeGone t n, .unscopeOk t n, .undoOk t n, .release t n],
   [.getFree t n, .kcCreate t n, .scopeOk t n, .fgaFail t n, .unscopeOk t n, .undoOk t n, .release t n],    -- RG-6
   [.getFree t n, .kcCreate t n, .scopeOk t n, .saveFail t n, .unscopeOk t n, .undoOk t n, .release t n]]   -- RG-7

/-- What the gate and a later registration can see: the app rows, the Keycloak clients, and each token's row less
the ghost. -/
def sameVisible (s s' : State) : Prop :=
  s'.apps = s.apps ∧ s'.kc = s.kc ∧ s'.procs = s.procs ∧
  ∀ t, nameOf s' t = nameOf s t ∧ usedOf s' t = usedOf s t ∧ (s'.tokens t).map (·.expired) = (s.tokens t).map (·.expired)

theorem upd_upd {α : Type} (f : Nat → α) (k : Nat) (v w : α) : upd (upd f k v) k w = upd f k w := by
  funext x; simp [upd]; split <;> rfl

theorem upd_self {α : Type} (f : Nat → α) (k : Nat) (v : α) (h : f k = v) : upd f k v = f := by
  funext x; simp [upd]; intro e; subst e; exact h.symm

set_option maxHeartbeats 4000000 in
/-- **INV-06.** An attempt that claims a token and then fails in any of the ways RG-3 to RG-7, or because its
callback scope cannot be made, with the clean-up and the release working, and nothing else happening meanwhile,
leaves doorman, Keycloak's clients and the token as they were before it began: the same app rows (it stored no app;
where the name was taken, RG-3, the app that holds it is still there), the same Keycloak clients (a client it made
is deleted; where the name was held, RG-4, that client is still there), and the token unused again. Of the callback
scopes, every other name's is as it was; the scope of this name is as it was, or there is none. It is "none" where
it was there before: see `inv06_scope` and `leftover_scope_removed_by_a_failed_registration`. -/
theorem inv06 {res : Name → Bool} {s s' : State} {x : Thread} {t : Tok} {n : Name} {row : TokRow} {path : List TAct}
    (hp : path ∈ cleanFailures t n)
    (hr : run (.real res) s ((.claim t n row :: path).map (.th x)) = some s') :
    sameVisible s s' ∧ (∀ m, m ≠ n → s'.scope m = s.scope m) ∧ (s'.scope n = s.scope n ∨ s'.scope n = false) := by
  simp only [cleanFailures, List.mem_cons, List.mem_nil_iff, or_false] at hp
  rcases hp with rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl
  all_goals
    simp only [List.map, run, Option.bind_eq_some_iff] at hr
    repeat (obtain ⟨_, hstep, hr⟩ := hr; simp only [next, guard_eq_some] at hstep; obtain ⟨hg, rfl⟩ := hstep)
    simp only [Option.some.injEq] at hr
    subst hr
    refine ⟨⟨?_, ?_, ?_, ?_⟩, ?_, ?_⟩
    · rfl
    · funext m; by_cases em : m = n <;> simp_all [upd, Cfg.real]
    · funext y; by_cases ey : y = x <;> simp_all [upd, Cfg.real]
    · intro t'; by_cases et : t' = t <;> simp_all [upd, nameOf, usedOf, Cfg.real]
    · intro m em; simp [upd, em]
    · simp [upd]

/-- **INV-06, the callback scope.** The same, for a name that had no callback scope before the attempt began, which
is every name but one whose scope an earlier clean-up could not remove: the callback scopes are exactly as they
were, so a scope the attempt made is removed. -/
theorem inv06_scope {res : Name → Bool} {s s' : State} {x : Thread} {t : Tok} {n : Name} {row : TokRow} {path : List TAct}
    (hp : path ∈ cleanFailures t n)
    (hr : run (.real res) s ((.claim t n row :: path).map (.th x)) = some s') (hnone : s.scope n = false) :
    s'.scope = s.scope := by
  obtain ⟨_, h1, h2⟩ := inv06 hp hr
  funext m
  by_cases em : m = n
  · subst em; rcases h2 with e | e
    · exact e
    · rw [e, hnone]
  · exact h1 m em

/-- **INV-06, the callback scope, with anything else going on.** When the clean-up removes the scope, Keycloak holds
no callback scope of that name. -/
theorem inv06_scope_removed {c : Cfg} {s s' : State} {x : Thread} {t : Tok} {n : Name}
    (hn : next c s (.th x (.unscopeOk t n)) = some s') : s'.scope n = false := by
  simp only [next, guard_eq_some] at hn
  obtain ⟨_, rfl⟩ := hn
  simp

/-- **INV-06, the token, with anything else going on.** When a failed attempt releases its token, the token is unused
again, nobody holds it, and it has registered nothing. -/
theorem inv06_token {res : Name → Bool} {s s' : State} {x : Thread} {t : Tok} {n : Name} (h : Reach (.real res) s)
    (hn : next (.real res) s (.th x (.release t n)) = some s') :
    usedOf s' t = some false ∧ holderOf s' t = some none ∧ s'.regs t = 0 := by
  have I := inv h
  simp only [next, guard_eq_some] at hn
  obtain ⟨hg, rfl⟩ := hn
  obtain ⟨h1, h2, h3, _⟩ := I.held x t n (Or.inr (Or.inr (Or.inr (Or.inr (Or.inr (Or.inr hg))))))
  have hr := I.reg t
  cases hrow : s.tokens t <;> simp_all [usedOf, holderOf, nameOf, upd] <;> omega

/-- **INV-06, the name, with anything else going on.** When the clean-up deletes the client an attempt made, Keycloak
holds no client of that name and doorman has no app of that name: the name is free, as it was when the attempt found
it free (`getFree`, then `kcCreate`). -/
theorem inv06_name {res : Name → Bool} {s s' : State} {x : Thread} {t : Tok} {n : Name} (h : Reach (.real res) s)
    (hn : next (.real res) s (.th x (.undoOk t n)) = some s') : s'.kc n = false ∧ s'.apps n = none := by
  have I := inv h
  simp only [next, guard_eq_some] at hn
  obtain ⟨hg, rfl⟩ := hn
  obtain ⟨_, hmk⟩ := I.client x t n (Or.inr (Or.inr (Or.inr hg)))
  refine ⟨by simp, ?_⟩
  cases ha : s.apps n with
  | none => rfl
  | some t' =>
    have h1 := (I.app n t' ha).2.2.2
    have h2 := ((I.saved n).2 h1).2
    simp [hmk] at h2

/-- **INV-06, the gate.** With no app row for a client, the gate admits no token of that client. -/
theorem inv06_gate (keysDown : Bool) (c : Claims) (apps : Name → Option GApp) (hno : apps c.azp = none) (A : Name) (iat : Nat) :
    authenticate keysDown (some c) apps ≠ .admitted A iat := by
  intro h
  obtain ⟨_, c', app, hc, hA, _, happ, _⟩ := inv01 h
  cases hc
  rw [← hA, hno] at happ
  cases happ

/-! ## The states the theorems speak of are reached -/

open Act TAct

/-- Name 0 stands for the reserved names. -/
def res0 : Name → Bool := fun n => n == 0

/-- A fresh token row for name 3. -/
def row3 : TokRow := ⟨3, false, false, none⟩

def registerRun (x : Thread) (t : Tok) : List Act :=
  [th x (claim t 3 row3), th x (getFree t 3), th x (kcCreate t 3), th x (scopeOk t 3), th x (save t 3)]

/-- A registration succeeds; afterwards the same token is refused, and so is a token issued for a reserved name. -/
theorem reach_registered : ∃ s, Reach (.real res0) s ∧
    (s.apps 3 == some 1 && s.regs 1 == 1 && s.kc 3 && usedOf s 1 == some true &&
      (next (.real res0) s (th 5 (claim 1 3 ⟨3, true, false, none⟩))).isNone &&
      (next (.real res0) s (issue 2 0)).isNone) = true :=
  witness _ (issue 1 3 :: registerRun 0 1) _ (by decide)

/-- INV-06's case: a registration fails at OpenFGA (RG-6), is cleaned up, and the same token then registers. -/
theorem reach_failed_then_registered : ∃ s, Reach (.real res0) s ∧ (s.apps 3 == some 1 && s.regs 1 == 1) = true :=
  witness _ ([issue 1 3, th 0 (claim 1 3 row3), th 0 (getFree 1 3), th 0 (kcCreate 1 3), th 0 (scopeOk 1 3),
    th 0 (fgaFail 1 3), th 0 (unscopeOk 1 3), th 0 (undoOk 1 3), th 0 (release 1 3)] ++ registerRun 7 1) _ (by decide)

/-- Every failure `inv06` speaks of can happen: the four that need nothing in place, from a fresh token; -/
theorem clean_failures_happen :
    (((cleanFailures 1 3).eraseIdx 2).tail.all
      (fun p => (run (.real res0) init (issue 1 3 :: (claim 1 3 row3 :: p).map (th 0))).isSome)) = true := by
  decide

/-- RG-4, when Keycloak already holds a client of that name; -/
theorem name_held_by_keycloak_happens : ∃ s, Reach (.real res0) s ∧ (s.kc 3 && usedOf s 1 == some false) = true :=
  witness _ [issue 1 3, th 0 (claim 1 3 row3), th 0 (getFree 1 3), th 0 (kcLost 1 3), th 0 (release 1 3),
    th 0 (claim 1 3 row3), th 0 (getFree 1 3), th 0 (kcConflict 1 3), th 0 (release 1 3)] _ (by decide)

/-- and RG-3, with a second token issued before the name was taken; once it is taken, no further token is issued for
it (IT-4). -/
theorem name_taken_happens : ∃ s, Reach (.real res0) s ∧
    (s.apps 3 == some 1 && usedOf s 2 == some false && (next (.real res0) s (issue 5 3)).isNone) = true :=
  witness _ (issue 1 3 :: issue 2 3 :: registerRun 0 1 ++ [th 4 (claim 2 3 row3), th 4 (getTaken 2 3), th 4 (release 2 3)]) _ (by decide)

/-- INV-05's and INV-28's case: two tokens for one name, used at once. Keycloak lets one through; the other ends
unused, and the app row is written once. -/
theorem reach_two_at_once : ∃ s, Reach (.real res0) s ∧
    (s.apps 3 == some 1 && s.saves 3 == 1 && usedOf s 2 == some false) = true :=
  witness _ [issue 1 3, issue 2 3, th 0 (claim 1 3 row3), th 1 (claim 2 3 row3), th 0 (getFree 1 3), th 1 (getFree 2 3),
    th 0 (kcCreate 1 3), th 1 (kcConflict 2 3), th 1 (release 2 3), th 0 (scopeOk 1 3), th 0 (save 1 3)] _ (by decide)

/-- INV-05 with a death: the attempt dies after its claim; the token stays used and registers nothing. -/
theorem reach_died : ∃ s, Reach (.real res0) s ∧
    (usedOf s 1 == some true && s.regs 1 == 0 && (next (.real res0) s (th 5 (claim 1 3 ⟨3, true, false, none⟩))).isNone) = true :=
  witness _ [issue 1 3, th 0 (claim 1 3 row3), th 0 die] _ (by decide)

/-! ## The three cases INV-06 sets apart, shown as runs of the real model

These are the rule's own exceptions ("Needs: ... that Keycloak answers the clean-up call and the create, and that
Postgres answers the release"). Each run shows why the exception is needed. -/

/-- **RG-8: the clean-up fails.** The token is free, no app exists, and the orphan client keeps the name taken: the
next attempt can only end in RG-4. -/
theorem rg8_orphan_client : ∃ s, Reach (.real res0) s ∧
    (s.kc 3 && (s.apps 3).isNone && usedOf s 1 == some false &&
      (run (.real res0) s [th 0 (claim 1 3 row3), th 0 (getFree 1 3), th 0 (kcCreate 1 3)]).isNone) = true :=
  witness _ [issue 1 3, th 0 (claim 1 3 row3), th 0 (getFree 1 3), th 0 (kcCreate 1 3), th 0 (scopeOk 1 3),
    th 0 (saveFail 1 3), th 0 (unscopeOk 1 3), th 0 (undoFail 1 3), th 0 (release 1 3)] _ (by decide)

/-- **Keycloak does not answer the create.** Keycloak makes the client and the answer is lost (A7 allows it; so does
a failure of the delete inside `KeycloakIdentity.create`). doorman never learns the client's ID, makes no clean-up
call, and releases the token: the name stays taken. -/
theorem lost_create_answer_keeps_name : ∃ s, Reach (.real res0) s ∧
    (s.kc 3 && (s.apps 3).isNone && usedOf s 1 == some false &&
      (run (.real res0) s [th 0 (claim 1 3 row3), th 0 (getFree 1 3), th 0 (kcCreate 1 3)]).isNone) = true :=
  witness _ [issue 1 3, th 0 (claim 1 3 row3), th 0 (getFree 1 3), th 0 (kcLost 1 3), th 0 (release 1 3)] _ (by decide)

/-- **Postgres does not answer the release.** Postgres fails at the save and again at the release: the client is
deleted, no app exists, the name is free, and the token stays used. -/
theorem failed_release_keeps_token : ∃ s, Reach (.real res0) s ∧
    (!s.kc 3 && (s.apps 3).isNone && usedOf s 1 == some true && decide (s.procs 0 = .idle) &&
      (next (.real res0) s (th 0 (claim 1 3 ⟨3, true, false, none⟩))).isNone) = true :=
  witness _ [issue 1 3, th 0 (claim 1 3 row3), th 0 (getFree 1 3), th 0 (kcCreate 1 3), th 0 (scopeOk 1 3),
    th 0 (saveFail 1 3), th 0 (unscopeOk 1 3), th 0 (undoOk 1 3), th 0 (releaseFail 1 3)] _ (by decide)

/-- **The callback scope cannot be removed.** The clean-up goes on: the client is deleted, no app exists, the token
is unused and the name is free. The scope stays in Keycloak. -/
def scopeLeft : List Act :=
  [issue 1 3, th 0 (claim 1 3 row3), th 0 (getFree 1 3), th 0 (kcCreate 1 3), th 0 (scopeOk 1 3), th 0 (saveFail 1 3),
    th 0 (unscopeFail 1 3), th 0 (undoOk 1 3), th 0 (release 1 3)]

theorem scope_left_when_it_cannot_be_removed : ∃ s, Reach (.real res0) s ∧
    (s.scope 3 && !s.kc 3 && (s.apps 3).isNone && usedOf s 1 == some false) = true :=
  witness _ scopeLeft _ (by decide)

/-- The next registration of that name makes the scope again, and registers. -/
theorem leftover_scope_is_made_again : ∃ s, Reach (.real res0) s ∧ (s.apps 3 == some 1 && s.scope 3 && s.kc 3) = true :=
  witness _ (scopeLeft ++ registerRun 7 1) _ (by decide)

/-- **A leftover scope may be gone (INV-06, as reworded 2026-12-07).** With that scope left over, a second
registration of the name fails at OpenFGA and is cleaned up, every clean-up call working. Before it began Keycloak
held the scope; after it, Keycloak holds none. It removed a scope that was there before it began (`proposed.md`,
H-37, decided by the owner: the rule now says such a scope may be gone). -/
theorem leftover_scope_removed_by_a_failed_registration : ∃ s, Reach (.real res0) s ∧
    (s.scope 3 && (run (.real res0) s [th 0 (claim 1 3 row3), th 0 (getFree 1 3), th 0 (kcCreate 1 3), th 0 (scopeOk 1 3),
      th 0 (fgaFail 1 3), th 0 (unscopeOk 1 3), th 0 (undoOk 1 3), th 0 (release 1 3)]).any
        (fun s' => !s'.scope 3 && !s'.kc 3 && usedOf s' 1 == some false)) = true :=
  witness _ scopeLeft _ (by decide)

/-! ## Each safeguard is needed -/

/-- Without the name in the claim: a token issued for name 3 registers name 4. INV-05 fails. -/
theorem mutant_any_name : ∃ s, Reach { Cfg.real res0 with nameBound := false } s ∧ (s.apps 4 == some 1) = true :=
  witness _ [issue 1 3, th 0 (claim 1 4 row3), th 0 (getFree 1 4), th 0 (kcCreate 1 4), th 0 (scopeOk 1 4), th 0 (save 1 4)] _ (by decide)

/-- Without the atomic claim (and the name still bound): two attempts both claim; one registers, the other finds the
name taken and frees the token. The token has registered an app and is marked unused. The name binding and Keycloak
still keep it to one app; the next mutant shows what the atomic claim adds. -/
theorem mutant_claim_not_atomic : ∃ s, Reach { Cfg.real res0 with atomicClaim := false } s ∧
    (s.regs 1 == 1 && usedOf s 1 == some false) = true :=
  witness _ [issue 1 3, th 0 (claim 1 3 row3), th 1 (claim 1 3 ⟨3, true, false, some 0⟩), th 0 (getFree 1 3), th 0 (kcCreate 1 3),
    th 0 (scopeOk 1 3), th 0 (save 1 3), th 1 (getTaken 1 3), th 1 (release 1 3)] _ (by decide)

/-- Without the atomic claim and without the name: one token registers two apps. INV-05 fails. -/
theorem mutant_claim_not_atomic_any_name : ∃ s, Reach { Cfg.real res0 with atomicClaim := false, nameBound := false } s ∧
    (s.regs 1 == 2 && s.apps 3 == some 1 && s.apps 4 == some 1) = true :=
  witness _ [issue 1 3, th 0 (claim 1 3 row3), th 1 (claim 1 4 ⟨3, true, false, some 0⟩), th 0 (getFree 1 3), th 1 (getFree 1 4),
    th 0 (kcCreate 1 3), th 1 (kcCreate 1 4), th 0 (scopeOk 1 3), th 1 (scopeOk 1 4), th 0 (save 1 3), th 1 (save 1 4)] _ (by decide)

/-- If Keycloak did not refuse a second client of the same ID: two registrations at once for one name both store
the app, the second over the first. INV-28 fails. This is why INV-28 "needs" Keycloak's refusal. -/
theorem mutant_kc_not_unique : ∃ s, Reach { Cfg.real res0 with kcUnique := false } s ∧
    (s.saves 3 == 2 && s.apps 3 == some 2) = true :=
  witness _ [issue 1 3, issue 2 3, th 0 (claim 1 3 row3), th 1 (claim 2 3 row3), th 0 (getFree 1 3), th 1 (getFree 2 3),
    th 0 (kcCreate 1 3), th 1 (kcCreate 2 3), th 0 (scopeOk 1 3), th 1 (scopeOk 2 3), th 0 (save 1 3), th 1 (save 2 3)] _ (by decide)

/-! ## What the proofs rest on -/

#print axioms inv01
#print axioms inv02
#print axioms inv03
#print axioms inv03_other_client
#print axioms inv04
#print axioms inv16_gate
#print axioms inv05
#print axioms inv05_claim
#print axioms inv05_other_name
#print axioms inv05_issue
#print axioms name_taken_happens
#print axioms inv06
#print axioms inv06_scope
#print axioms inv06_scope_removed
#print axioms scope_left_when_it_cannot_be_removed
#print axioms leftover_scope_is_made_again
#print axioms leftover_scope_removed_by_a_failed_registration
#print axioms inv28
#print axioms reach_registered
#print axioms reach_failed_then_registered
#print axioms clean_failures_happen
#print axioms reach_two_at_once
#print axioms inv06_token
#print axioms inv06_name
#print axioms inv06_gate
#print axioms rg8_orphan_client
#print axioms lost_create_answer_keeps_name
#print axioms failed_release_keeps_token
#print axioms mutant_any_name
#print axioms mutant_claim_not_atomic
#print axioms mutant_claim_not_atomic_any_name
#print axioms mutant_kc_not_unique

end Registration
