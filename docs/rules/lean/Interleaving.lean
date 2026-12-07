/-
  Interleaving.lean: one app, any number of requests at once.

  Operations of one app that can race: disable, enable, secret renewal, a change (any access change or a
  definition update), a log push; plus the clock, and Keycloak issuing access tokens.
  Every request is a thread; every external call is one step; steps of different threads interleave freely.
  Any number of threads may run at once (threads are numbered by `Nat`, and a thread that finished can start again).

  Code modelled (file · function):
    app/modules/apps/application/services/operations_service.py · set_enabled, renew_secret, _cut_off
    app/modules/apps/adapters/db_app_repo.py · disable, enable, set_cut_off
    app/modules/apps/domain/app.py · admit, require_current
    app/kernel/logic/cut_off.py · issued_after_cut_off
    app/modules/apps/application/services/gate_service.py · authenticate
    app/modules/apps/application/services/registration_service.py · update, _apply (as "a change")
    app/modules/access/application/logic/catalogs.py · open_to (as "a change")
    app/modules/access/application/services/{grants,membership}_service.py · every method under `locks.hold` (as "a change")
    …/grants_service.py · register_each (_turn), grant_each;  …/membership_service.py · invite_each, remove_each: a call
      with lists takes the lock once for each entry, on the one token it was admitted on (the step `cNext`), and reads
      the flag and the cut-off again under every hold (P-06). What each entry writes is in Lists.lean.
    app/modules/logs/application/services/intake_service.py · push;  app/modules/logs/domain/sender.py · require_current
    app/platform/sql/locks.py · DbLocks.hold (mutual exclusion only; waiting, the queue of 10 and the 30 s timeout
      appear as the step `abort`, which a thread may take at any point)

  Core Lean 4 only. No `sorry`, no axioms beyond Lean's own (see `#print axioms` at the end).
-/

namespace Interleaving

set_option linter.unusedSimpArgs false
set_option linter.unusedVariables false

/-! ## Cut-offs -/

/-- `issued_after_cut_off(issued_at, cut_off)`: no cut-off, or issued strictly after it. -/
def newer (iat : Nat) : Option Nat → Bool
  | none => true
  | some c => decide (c < iat)

/-- `set_cut_off(id, at)`: one statement, which writes only if there is no cut-off or it is earlier than `at`. -/
def raise : Option Nat → Nat → Option Nat
  | none, t => some t
  | some v, t => if v < t then some t else some v

/-- Order on cut-offs: "none" is the earliest. -/
def cutLe : Option Nat → Option Nat → Prop
  | none, _ => True
  | some _, none => False
  | some a, some b => a ≤ b

theorem cutLe_refl (a : Option Nat) : cutLe a a := by cases a <;> simp [cutLe]

theorem cutLe_trans {a b c : Option Nat} (h1 : cutLe a b) (h2 : cutLe b c) : cutLe a c := by
  cases a <;> cases b <;> cases c <;> simp_all [cutLe] <;> omega

theorem cutLe_raise (a : Option Nat) (t : Nat) : cutLe a (raise a t) := by
  cases a with
  | none => simp [cutLe]
  | some v => by_cases h : v < t <;> simp [raise, cutLe, h] <;> omega

theorem raise_ge (a : Option Nat) (t : Nat) : ∃ c, raise a t = some c ∧ t ≤ c := by
  cases a with
  | none => exact ⟨t, rfl, Nat.le_refl t⟩
  | some v => by_cases h : v < t <;> simp [raise, h] <;> omega

theorem newer_of_cutLe {iat : Nat} {a b : Option Nat} (h : cutLe a b) (hb : newer iat b = true) : newer iat a = true := by
  cases a <;> cases b <;> simp_all [cutLe, newer] <;> omega

theorem not_newer_of_le {iat c : Nat} {a : Option Nat} (h : a = some c) (hle : iat ≤ c) : newer iat a = false := by
  subst h; simp [newer]; omega

theorem cutLe_some {a : Option Nat} {v c : Nat} (h : cutLe a (some c)) (ha : a = some v) : v ≤ c := by
  subst ha; simpa [cutLe] using h

theorem some_of_cutLe {a : Option Nat} {v : Nat} (h : cutLe (some v) a) : ∃ c, a = some c ∧ v ≤ c := by
  cases a with
  | none => simp [cutLe] at h
  | some c => exact ⟨c, rfl, by simpa [cutLe] using h⟩

/-! ## State -/

/-- Where a request is. The names follow the code's steps; the numbers a step carries are what the request read. -/
inductive Pc where
  | idle
  -- disable: the flag is written when it starts; then the lock, Keycloak, the flag again. `w` is the stamp of
  -- its first write (ghost)
  | dLock (w : Nat) | dKc (w : Nat) | dMark (w : Nat)
  -- enable: `b` is the count of disables read when it began, `a` its stamp (ghost), `wd` whether the app was
  -- disabled when read under the lock, `tk` the second Keycloak answered
  | eLock (b a : Nat) | eLoad (b a : Nat) | eKc (b a : Nat) (wd : Bool) | eCut (b a : Nat) (wd : Bool) (tk : Nat)
  | eCas (b a : Nat) (wd : Bool) (tk : Nat) | eOff
  -- renewal: `t0` the second it began, `tk` the second Keycloak answered
  | rCut1 (t0 : Nat) | rLock | rKc | rCut2 (tk : Nat)
  -- a change admitted on a token issued at `iat`
  | cLock (iat : Nat) | cCheck (iat : Nat) | cWrite (iat : Nat)
  -- a log push admitted on a token issued at `iat`; `v` is the count of flag and cut-off writes when it was checked (ghost)
  | pCheck (iat : Nat) | pSend (iat v : Nat)
  deriving DecidableEq

/-- The steps a request takes while it holds the app's lock. -/
def holds : Pc → Bool
  | .dKc .. | .dMark .. | .eLoad .. | .eKc .. | .eCut .. | .eCas .. | .eOff | .rKc | .rCut2 .. | .cCheck .. | .cWrite .. => true
  | _ => false

@[simp] theorem holds_idle : holds (.idle) = false := rfl
@[simp] theorem holds_dLock {w : Nat} : holds (.dLock w) = false := rfl
@[simp] theorem holds_dKc {w : Nat} : holds (.dKc w) = true := rfl
@[simp] theorem holds_dMark {w : Nat} : holds (.dMark w) = true := rfl
@[simp] theorem holds_eLock {b a : Nat} : holds (.eLock b a) = false := rfl
@[simp] theorem holds_eLoad {b a : Nat} : holds (.eLoad b a) = true := rfl
@[simp] theorem holds_eKc {b a : Nat} {wd : Bool} : holds (.eKc b a wd) = true := rfl
@[simp] theorem holds_eCut {b a : Nat} {wd : Bool} {tk : Nat} : holds (.eCut b a wd tk) = true := rfl
@[simp] theorem holds_eCas {b a : Nat} {wd : Bool} {tk : Nat} : holds (.eCas b a wd tk) = true := rfl
@[simp] theorem holds_eOff : holds (.eOff) = true := rfl
@[simp] theorem holds_rCut1 {t0 : Nat} : holds (.rCut1 t0) = false := rfl
@[simp] theorem holds_rLock : holds (.rLock) = false := rfl
@[simp] theorem holds_rKc : holds (.rKc) = true := rfl
@[simp] theorem holds_rCut2 {tk : Nat} : holds (.rCut2 tk) = true := rfl
@[simp] theorem holds_cLock {iat : Nat} : holds (.cLock iat) = false := rfl
@[simp] theorem holds_cCheck {iat : Nat} : holds (.cCheck iat) = true := rfl
@[simp] theorem holds_cWrite {iat : Nat} : holds (.cWrite iat) = true := rfl
@[simp] theorem holds_pCheck {iat : Nat} : holds (.pCheck iat) = false := rfl
@[simp] theorem holds_pSend {iat v : Nat} : holds (.pSend iat v) = false := rfl

/-- The app's row (`AppRow`): what `disable`, `enable` and `set_cut_off` write. -/
structure Db where
  disabled : Bool
  disables : Nat
  cutOff : Option Nat

structure State where
  /-- The clock, in seconds. Keycloak's and doorman's are the same one (A3), and it only grows. -/
  now : Nat
  db : Db
  /-- Keycloak: is the client on, and which secret is current. -/
  kcOn : Bool
  secret : Nat
  /-- Access tokens Keycloak has issued: (issued-at, secret version). Nothing else is a token (A1). -/
  tokens : List (Nat × Nat)
  /-- The app's advisory lock: who holds it. -/
  lock : Option Nat
  procs : Nat → Pc
  -- Ghost fields: written, never read by a guard. They let the theorems speak about the past.
  /-- A counter that grows each time a stamp is taken, so stamps are distinct and ordered in time. -/
  ev : Nat
  /-- Stamp of the latest write of the disabled flag by a disable. -/
  lastDisable : Option Nat
  /-- Stamp at which the enable that last marked the app enabled was asked. -/
  lastEnable : Option Nat
  /-- The cut-off, and `lastDisable`, as they were when the lock was last released. A disable, enable or renewal
  that took the lock releases it when it returns, so these cover every one that has returned. -/
  retCut : Option Nat
  retDisable : Option Nat
  /-- The second Keycloak last changed the secret. -/
  secretSince : Nat
  /-- Set when a renewal ends by its final cut-off: the secret version then, and the second it read for that cut-off. -/
  renewed : Option Nat
  renewedAt : Option Nat
  /-- Count of writes of the flag or the cut-off. -/
  dbVer : Nat
  /-- Counts of what was done, to show the steps do happen. -/
  writes : Nat
  sends : Nat

def init : State where
  now := 0
  db := { disabled := false, disables := 0, cutOff := none }
  kcOn := true
  secret := 0
  tokens := []
  lock := none
  procs := fun _ => .idle
  ev := 0
  lastDisable := none
  lastEnable := none
  retCut := none
  retDisable := none
  secretSince := 0
  renewed := none
  renewedAt := none
  dbVer := 0
  writes := 0
  sends := 0

def upd (f : Nat → Pc) (t : Nat) (p : Pc) : Nat → Pc := fun x => if x = t then p else f x

@[simp] theorem upd_same (f : Nat → Pc) (t : Nat) (p : Pc) : upd f t p t = p := by simp [upd]
@[simp] theorem upd_other (f : Nat → Pc) {t x : Nat} (p : Pc) (h : x ≠ t) : upd f t p x = f x := by simp [upd, h]

/-- The safeguards. `real` has them all; each mutant drops one. -/
structure Cfg where
  /-- An enable stops if the count of disables changed, and marks the app enabled only if it is still the same. -/
  cas : Bool
  /-- A change re-reads the flag and the cut-off once it holds the lock. -/
  recheck : Bool
  /-- A change takes the app's lock. -/
  lock : Bool
  /-- A push re-reads the flag and the cut-off just before Loki is called. -/
  pushRecheck : Bool
  /-- The cut-off is written by a statement that never moves it back. -/
  cutMono : Bool
  /-- An enable of a disabled app sets the cut-off before it marks the app enabled. -/
  enableCut : Bool
  /-- A renewal sets the cut-off again once Keycloak has answered. -/
  finalCut : Bool
  /-- A call with lists re-reads the flag and the cut-off under every hold of the lock, not only the first. -/
  listRecheck : Bool

def Cfg.real : Cfg := ⟨true, true, true, true, true, true, true, true⟩

def setCut (c : Cfg) (cur : Option Nat) (t : Nat) : Option Nat := if c.cutMono then raise cur t else some t

/-- Releasing the lock. -/
def rel (s : State) : State := { s with lock := none, retCut := s.db.cutOff, retDisable := s.lastDisable }

/-- Releasing the lock if `b` holds: for a request that may or may not hold it. -/
def relIf (b : Prop) [Decidable b] (s : State) : State :=
  { s with lock := if b then none else s.lock, retCut := if b then s.db.cutOff else s.retCut,
           retDisable := if b then s.lastDisable else s.retDisable }

/-- What `require_current` tests: the app is enabled and the token is newer than the cut-off. -/
abbrev current (s : State) (iat : Nat) : Prop := s.db.disabled = false ∧ newer iat s.db.cutOff = true

def guard (p : Prop) [Decidable p] (s : State) : Option State := if p then some s else none

@[simp] theorem guard_eq_some {p : Prop} [Decidable p] {s s' : State} : guard p s = some s' ↔ p ∧ s = s' := by
  unfold guard; split <;> simp_all

/-- What one request can do next. -/
inductive TAct where
  | abort
  | dStart | dLock (w : Nat) | dKcOk (w : Nat) | dKcFail (w : Nat) (eff : Bool) | dMark (w : Nat)
  | eStart | eLock (b a : Nat) | eLoadOk (b a : Nat) | eLoadStale (b a : Nat)
  | eKcOk (b a : Nat) (wd : Bool) | eKcFail (b a : Nat) (wd : Bool) (eff : Bool)
  | eCutSet (b a : Nat) (tk at' : Nat) | eCutSkip (b a : Nat) (wd : Bool) (tk : Nat)
  | eCasOk (b a : Nat) (wd : Bool) (tk : Nat) | eCasFail (b a : Nat) (wd : Bool) (tk : Nat) | eOff (eff : Bool)
  | rStart | rCut1 (t0 at' : Nat) | rLock | rKc (eff : Bool) | rCut2 (tk at' : Nat)
  | cStart (iat ver : Nat) | cLock (iat : Nat) | cCheckOk (iat : Nat) | cCheckNo (iat : Nat)
  | cWrite (iat : Nat) | cDone (iat : Nat) | cNext (iat : Nat) | cLockSkip (iat : Nat)
  | pStart (iat ver : Nat) | pCheckOk (iat : Nat) | pCheckNo (iat : Nat) | pSend (iat v : Nat)

/-- A step: a second passes, Keycloak issues a token, or request `t` takes its next step. -/
inductive Act where
  | tick
  | issue
  | th (t : Nat) (a : TAct)

/-- One step. `none` means the step cannot be taken in this state. -/
def next (c : Cfg) (s : State) : Act → Option State
  -- A second passes.
  | .tick => some { s with now := s.now + 1 }
  -- Keycloak issues a token: only to a client that is on, on the current secret, dated now (A2, A3).
  | .issue => guard (s.kcOn = true) { s with tokens := (s.now, s.secret) :: s.tokens }
  -- A request ends early at any point: the lock could not be had, Postgres failed, or the process died.
  -- Its lock, if it holds it, is released (the lock's connection closes).
  | .th t .abort => guard (s.procs t ≠ .idle)
      (relIf (s.lock = some t) { s with procs := upd s.procs t .idle })
  -- DISABLE (set_enabled(id, False)). First step: `apps.disable`, before the lock.
  | .th t .dStart => guard (s.procs t = .idle)
      { s with db := { s.db with disabled := true, disables := s.db.disables + 1 }, lastDisable := some s.ev,
               ev := s.ev + 1, dbVer := s.dbVer + 1, procs := upd s.procs t (.dLock s.ev) }
  | .th t (.dLock w) => guard (s.procs t = .dLock w ∧ s.lock = none) { s with lock := some t, procs := upd s.procs t (.dKc w) }
  -- Keycloak turns the client off and answers.
  | .th t (.dKcOk w) => guard (s.procs t = .dKc w) { s with kcOn := false, procs := upd s.procs t (.dMark w) }
  -- Keycloak fails, having turned the client off (`eff`) or not (A7): the disable answers 503.
  | .th t (.dKcFail w eff) => guard (s.procs t = .dKc w) (rel { s with kcOn := s.kcOn && !eff, procs := upd s.procs t .idle })
  -- `apps.disable` again, and the disable returns.
  | .th t (.dMark w) => guard (s.procs t = .dMark w)
      (rel { s with db := { s.db with disabled := true, disables := s.db.disables + 1 }, lastDisable := some s.ev,
                    ev := s.ev + 1, dbVer := s.dbVer + 1, procs := upd s.procs t .idle })
  -- ENABLE (set_enabled(id, True)). `began = self._load(id)`: the count of disables is read before the lock.
  | .th t .eStart => guard (s.procs t = .idle) { s with ev := s.ev + 1, procs := upd s.procs t (.eLock s.db.disables s.ev) }
  | .th t (.eLock b a) => guard (s.procs t = .eLock b a ∧ s.lock = none) { s with lock := some t, procs := upd s.procs t (.eLoad b a) }
  -- `now = self._load(id)` under the lock; go on only if no disable was asked since the enable began.
  | .th t (.eLoadOk b a) => guard (s.procs t = .eLoad b a ∧ (c.cas = true → s.db.disables = b))
      { s with procs := upd s.procs t (.eKc b a s.db.disabled) }
  | .th t (.eLoadStale b a) => guard (s.procs t = .eLoad b a ∧ c.cas = true ∧ s.db.disables ≠ b)
      (rel { s with procs := upd s.procs t .idle })
  -- Keycloak turns the client on and answers.
  | .th t (.eKcOk b a wd) => guard (s.procs t = .eKc b a wd) { s with kcOn := true, procs := upd s.procs t (.eCut b a wd s.now) }
  | .th t (.eKcFail b a wd eff) => guard (s.procs t = .eKc b a wd) (rel { s with kcOn := s.kcOn || eff, procs := upd s.procs t .idle })
  -- `if now.disabled: self._cut_off(id)`. The clock was read at `at'`, some time after Keycloak answered.
  | .th t (.eCutSet b a tk at') => guard (s.procs t = .eCut b a true tk ∧ c.enableCut = true ∧ tk ≤ at' ∧ at' ≤ s.now)
      { s with db := { s.db with cutOff := setCut c s.db.cutOff at' }, dbVer := s.dbVer + 1,
               procs := upd s.procs t (.eCas b a true tk) }
  | .th t (.eCutSkip b a wd tk) => guard (s.procs t = .eCut b a wd tk ∧ (wd = false ∨ c.enableCut = false))
      { s with procs := upd s.procs t (.eCas b a wd tk) }
  -- `apps.enable(id, began.disables)`: marks the app enabled only if the count is unchanged. Then it returns true.
  | .th t (.eCasOk b a wd tk) => guard (s.procs t = .eCas b a wd tk ∧ (c.cas = true → s.db.disables = b))
      (rel { s with db := { s.db with disabled := false }, lastEnable := some a, dbVer := s.dbVer + 1,
                    procs := upd s.procs t .idle })
  | .th t (.eCasFail b a wd tk) => guard (s.procs t = .eCas b a wd tk ∧ c.cas = true ∧ s.db.disables ≠ b)
      { s with procs := upd s.procs t .eOff }
  -- The losing enable turns the client off again (it may fail, with or without effect), and returns false.
  | .th t (.eOff eff) => guard (s.procs t = .eOff) (rel { s with kcOn := s.kcOn && !eff, procs := upd s.procs t .idle })
  -- RENEWAL (renew_secret). The cut-off is set before the lock, from a clock read at `at'` since the request began.
  | .th t .rStart => guard (s.procs t = .idle) { s with procs := upd s.procs t (.rCut1 s.now) }
  | .th t (.rCut1 t0 at') => guard (s.procs t = .rCut1 t0 ∧ t0 ≤ at' ∧ at' ≤ s.now)
      { s with db := { s.db with cutOff := setCut c s.db.cutOff at' }, dbVer := s.dbVer + 1, procs := upd s.procs t .rLock }
  | .th t .rLock => guard (s.procs t = .rLock ∧ s.lock = none) { s with lock := some t, procs := upd s.procs t .rKc }
  -- Keycloak renews the secret (`eff`) or fails without doing so; either way the `finally` runs next.
  -- A renewal Keycloak did but whose answer was lost is `eff = true` as well.
  | .th t (.rKc eff) => guard (s.procs t = .rKc)
      { s with secret := if eff then s.secret + 1 else s.secret, secretSince := if eff then s.now else s.secretSince,
               procs := upd s.procs t (.rCut2 s.now) }
  -- `finally: self._cut_off(id)`, from a clock read at `at'` after Keycloak answered; then the renewal returns.
  | .th t (.rCut2 tk at') => guard (s.procs t = .rCut2 tk ∧ tk ≤ at' ∧ at' ≤ s.now)
      (rel { s with db := { s.db with cutOff := if c.finalCut then setCut c s.db.cutOff at' else s.db.cutOff },
                    dbVer := s.dbVer + 1, renewed := some s.secret, renewedAt := some at',
                    procs := upd s.procs t .idle })
  -- A CHANGE. The gate admits a token Keycloak issued, if the app is enabled and the token newer than the cut-off.
  | .th t (.cStart iat ver) => guard (s.procs t = .idle ∧ (iat, ver) ∈ s.tokens ∧ current s iat) { s with procs := upd s.procs t (.cLock iat) }
  | .th t (.cLock iat) => guard (s.procs t = .cLock iat ∧ (c.lock = true → s.lock = none))
      { s with lock := if c.lock then some t else s.lock, procs := upd s.procs t (.cCheck iat) }
  -- `open_to` / `require_current`, read while holding the lock.
  | .th t (.cCheckOk iat) => guard (s.procs t = .cCheck iat ∧ (c.recheck = true → current s iat)) { s with procs := upd s.procs t (.cWrite iat) }
  | .th t (.cCheckNo iat) => guard (s.procs t = .cCheck iat ∧ c.recheck = true ∧ ¬ current s iat)
      (relIf (c.lock = true) { s with procs := upd s.procs t .idle })
  -- One write of the change (to Keycloak, OpenFGA or Postgres). A change makes any number of them.
  | .th t (.cWrite iat) => guard (s.procs t = .cWrite iat) { s with writes := s.writes + 1 }
  | .th t (.cDone iat) => guard (s.procs t = .cWrite iat)
      (relIf (c.lock = true) { s with procs := upd s.procs t .idle })
  -- A call with lists (`register_each`, `grant_each`, `invite_each`, `remove_each`): one entry's writes are made, the
  -- lock is released, and the same request, on the same token, asks for the lock again for its next entry.
  | .th t (.cNext iat) => guard (s.procs t = .cWrite iat)
      (relIf (c.lock = true) { s with procs := upd s.procs t (.cLock iat) })
  -- Only with the safeguard off: a later entry takes the lock and writes without reading the flag and the cut-off again.
  | .th t (.cLockSkip iat) => guard (s.procs t = .cLock iat ∧ c.listRecheck = false ∧ (c.lock = true → s.lock = none))
      { s with lock := if c.lock then some t else s.lock, procs := upd s.procs t (.cWrite iat) }
  -- A LOG PUSH. The gate, as for a change.
  | .th t (.pStart iat ver) => guard (s.procs t = .idle ∧ (iat, ver) ∈ s.tokens ∧ current s iat) { s with procs := upd s.procs t (.pCheck iat) }
  -- `senders.get(app)` and `sender.require_current(issued_at)`, after the body was read. No lock.
  | .th t (.pCheckOk iat) => guard (s.procs t = .pCheck iat ∧ (c.pushRecheck = true → current s iat))
      { s with procs := upd s.procs t (.pSend iat s.dbVer) }
  | .th t (.pCheckNo iat) => guard (s.procs t = .pCheck iat ∧ c.pushRecheck = true ∧ ¬ current s iat) { s with procs := upd s.procs t .idle }
  -- `store.write`: the one call to Loki.
  | .th t (.pSend iat v) => guard (s.procs t = .pSend iat v) { s with sends := s.sends + 1, procs := upd s.procs t .idle }

/-- Every state some interleaving can reach. -/
inductive Reach (c : Cfg) : State → Prop
  | init : Reach c init
  | step {s s' : State} (a : Act) : Reach c s → next c s a = some s' → Reach c s'

/-- Running a list of steps. -/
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

/-- A property that some run from the start reaches. -/
theorem witness (c : Cfg) (as : List Act) (p : State → Bool) (h : (run c init as).any p = true) :
    ∃ s, Reach c s ∧ p s = true := by
  cases hr : run c init as with
  | none => simp [hr] at h
  | some s => exact ⟨s, reach_run as Reach.init hr, by simpa [hr] using h⟩

/-! ## The lock: one holder at a time -/

/-- A request at a step taken under the lock is the lock's holder. -/
def LockInv (s : State) : Prop := ∀ t, holds (s.procs t) = true → s.lock = some t

theorem lockInv_step {s s' : State} {a : Act} (I : LockInv s) (h : next .real s a = some s') : LockInv s' := by
  unfold LockInv at *
  cases a with
  | tick => simp only [next, Option.some.injEq] at h; subst h; exact I
  | issue => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact I
  | th t a =>
    cases a <;> simp only [next, guard_eq_some] at h <;> obtain ⟨hg, rfl⟩ := h
    all_goals intro t' ht'
    all_goals have It := I t
    all_goals have It' := I t'
    all_goals by_cases e : t' = t
    all_goals (try split at ht') <;> (try split) <;> simp_all [Cfg.real, rel, relIf]

theorem lockInv {s : State} (h : Reach .real s) : LockInv s := by
  induction h with
  | init => intro t ht; simp [init] at ht
  | step a _ hn ih => exact lockInv_step ih hn

/-- Mutual exclusion: two requests are never both at a step taken under the lock. -/
theorem mutual_exclusion {s : State} (h : Reach .real s) {t t' : Nat}
    (ht : holds (s.procs t) = true) (ht' : holds (s.procs t') = true) : t = t' := by
  have h1 := lockInv h t ht
  have h2 := lockInv h t' ht'
  rw [h1] at h2; exact Option.some.inj h2

/-! ## INV-09: a disable wins over every enable that began before it -/

/-- An enable in flight: the count of disables it read when it began, and the stamp of that moment. -/
def enOf : Pc → Option (Nat × Nat)
  | .eLock b a | .eLoad b a | .eKc b a _ | .eCut b a _ _ | .eCas b a _ _ => some (b, a)
  | _ => none

@[simp] theorem enOf_idle : enOf (.idle) = none := rfl
@[simp] theorem enOf_dLock {w : Nat} : enOf (.dLock w) = none := rfl
@[simp] theorem enOf_dKc {w : Nat} : enOf (.dKc w) = none := rfl
@[simp] theorem enOf_dMark {w : Nat} : enOf (.dMark w) = none := rfl
@[simp] theorem enOf_eLock {b : Nat} {a : Nat} : enOf (.eLock b a) = some (b, a) := rfl
@[simp] theorem enOf_eLoad {b : Nat} {a : Nat} : enOf (.eLoad b a) = some (b, a) := rfl
@[simp] theorem enOf_eKc {b : Nat} {a : Nat} {wd : Bool} : enOf (.eKc b a wd) = some (b, a) := rfl
@[simp] theorem enOf_eCut {b : Nat} {a : Nat} {wd : Bool} {tk : Nat} : enOf (.eCut b a wd tk) = some (b, a) := rfl
@[simp] theorem enOf_eCas {b : Nat} {a : Nat} {wd : Bool} {tk : Nat} : enOf (.eCas b a wd tk) = some (b, a) := rfl
@[simp] theorem enOf_eOff : enOf (.eOff) = none := rfl
@[simp] theorem enOf_rCut1 {t0 : Nat} : enOf (.rCut1 t0) = none := rfl
@[simp] theorem enOf_rLock : enOf (.rLock) = none := rfl
@[simp] theorem enOf_rKc : enOf (.rKc) = none := rfl
@[simp] theorem enOf_rCut2 {tk : Nat} : enOf (.rCut2 tk) = none := rfl
@[simp] theorem enOf_cLock {iat : Nat} : enOf (.cLock iat) = none := rfl
@[simp] theorem enOf_cCheck {iat : Nat} : enOf (.cCheck iat) = none := rfl
@[simp] theorem enOf_cWrite {iat : Nat} : enOf (.cWrite iat) = none := rfl
@[simp] theorem enOf_pCheck {iat : Nat} : enOf (.pCheck iat) = none := rfl
@[simp] theorem enOf_pSend {iat : Nat} {v : Nat} : enOf (.pSend iat v) = none := rfl

macro "th_cases " h:ident : tactic => `(tactic| (
  cases ‹TAct› <;> simp only [next, guard_eq_some] at $h:ident <;> obtain ⟨hg, hs⟩ := $h:ident <;> subst hs))

structure EnInv (s : State) : Prop where
  /-- Stamps already given are below the counter. -/
  stamp : ∀ w, s.lastDisable = some w → w < s.ev
  /-- An enable in flight read a count no larger than the current one; and if a disable has written since the enable
  began, the count has moved on from what the enable read. -/
  began : ∀ t b a, enOf (s.procs t) = some (b, a) →
    b ≤ s.db.disables ∧ (∀ w, s.lastDisable = some w → a ≤ w → b < s.db.disables)
  /-- If the app is enabled, the enable that last marked it so was asked after the last write of any disable. -/
  held : s.db.disabled = false → ∀ w, s.lastDisable = some w → ∃ a, s.lastEnable = some a ∧ w < a

theorem enInv_step {s s' : State} {a : Act} (I : EnInv s) (h : next .real s a = some s') : EnInv s' := by
  obtain ⟨I1, I2, I3⟩ := I
  cases a with
  | tick => simp only [next, Option.some.injEq] at h; subst h; exact ⟨I1, I2, I3⟩
  | issue => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact ⟨I1, I2, I3⟩
  | th t a =>
    have I2t := I2 t
    refine ⟨?_, ?_, ?_⟩
    · th_cases h
      all_goals intro w hw
      all_goals have I1w := I1 w
      all_goals (try split at hw) <;> simp_all [Cfg.real, rel, relIf] <;> omega
    · th_cases h
      all_goals intro t' b' a' ht'
      all_goals have I2t' := I2 t' b' a'
      all_goals by_cases e : t' = t
      all_goals (try split at ht') <;> (try split) <;> simp_all [Cfg.real, rel, relIf] <;> omega
    · th_cases h
      all_goals (try split) <;> simp_all [Cfg.real, rel, relIf] <;> omega

theorem enInv {s : State} (h : Reach .real s) : EnInv s := by
  induction h with
  | init => exact ⟨by simp [init], by simp [init], by simp [init]⟩
  | step a _ hn ih => exact enInv_step ih hn

/-! ## INV-13: what an enable knows when it marks the app enabled -/

theorem cutLe_raise_of {x c : Option Nat} (t : Nat) (h : cutLe x c) : cutLe x (raise c t) :=
  cutLe_trans h (cutLe_raise c t)

theorem cutLe_some_raise {tk t : Nat} (c : Option Nat) (h : tk ≤ t) : cutLe (some tk) (raise c t) := by
  obtain ⟨v, hv, hle⟩ := raise_ge c t
  rw [hv]; simp [cutLe]; omega

structure FlagInv (s : State) : Prop where
  /-- Between an enable's read under the lock and its last write, the flag is what it read, unless the count moved. -/
  kc : ∀ t b a wd, s.procs t = .eKc b a wd → s.db.disables = b → s.db.disabled = wd
  cut : ∀ t b a wd tk, s.procs t = .eCut b a wd tk → (s.db.disables = b → s.db.disabled = wd) ∧ s.kcOn = true ∧ tk ≤ s.now
  cas : ∀ t b a wd tk, s.procs t = .eCas b a wd tk →
    (s.db.disables = b → s.db.disabled = wd) ∧ s.kcOn = true ∧ tk ≤ s.now ∧ (wd = true → cutLe (some tk) s.db.cutOff)

set_option maxHeartbeats 4000000 in
theorem flagInv_step {s s' : State} {a : Act} (L : LockInv s) (E : EnInv s) (I : FlagInv s)
    (h : next .real s a = some s') : FlagInv s' := by
  obtain ⟨I1, I2, I3⟩ := I
  cases a with
  | tick =>
    simp only [next, Option.some.injEq] at h; subst h
    refine ⟨I1, ?_, ?_⟩
    · intro t b a wd tk ht; have := I2 t b a wd tk ht; simp_all; omega
    · intro t b a wd tk ht; have := I3 t b a wd tk ht; simp_all; omega
  | issue => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact ⟨I1, I2, I3⟩
  | th t a =>
    have Lt := L t
    refine ⟨?_, ?_, ?_⟩
    · th_cases h
      all_goals intro t' b' a' wd' ht'
      all_goals have I1t' := I1 t' b' a' wd'
      all_goals have Lt' := L t'
      all_goals have Et' := E.began t' b' a'
      all_goals by_cases e : t' = t
      all_goals (try split at ht') <;> (try split) <;> simp_all [Cfg.real, rel, relIf] <;> omega
    · th_cases h
      all_goals intro t' b' a' wd' tk' ht'
      all_goals have I1t' := I1 t' b' a' wd'
      all_goals have I2t' := I2 t' b' a' wd' tk'
      all_goals have Lt' := L t'
      all_goals have Et' := E.began t' b' a'
      all_goals by_cases e : t' = t
      all_goals (try split at ht') <;> (try split) <;> simp_all [Cfg.real, rel, relIf] <;> omega
    · th_cases h
      all_goals intro t' b' a' wd' tk' ht'
      all_goals have I2t' := I2 t' b' a' wd' tk'
      all_goals have I3t' := I3 t' b' a' wd' tk'
      all_goals have Lt' := L t'
      all_goals have Et' := E.began t' b' a'
      all_goals by_cases e : t' = t
      all_goals (try split at ht') <;> (try split) <;>
        simp_all [Cfg.real, rel, relIf, setCut, cutLe_raise_of, cutLe_some_raise] <;> omega

theorem flagInv {s : State} (h : Reach .real s) : FlagInv s := by
  induction h with
  | init => exact ⟨by simp [init], by simp [init], by simp [init]⟩
  | step a hr hn ih => exact flagInv_step (lockInv hr) (enInv hr) ih hn

/-! ## INV-10: a change writes only if nothing has cut it off

This is INV-10's promise for roles, memberships, items, grants and the definition, which the rewording of 2026-12-06
keeps as it was. The queue's own, weaker promises (a claimed delivery whose sender or receiver is disabled before
the read made just before the post is not posted) are in Deliveries.lean. -/

attribute [simp] cutLe_refl

structure WInv (s : State) : Prop where
  /-- A change that is writing is on a token newer than the cut-off as of the last release of the lock, and every
  disable written before that release has been answered by a later enable. -/
  writing : ∀ t iat, s.procs t = .cWrite iat →
    newer iat s.retCut = true ∧ (∀ r, s.retDisable = some r → ∃ a, s.lastEnable = some a ∧ r < a)
  cut : cutLe s.retCut s.db.cutOff
  dis : ∀ r, s.retDisable = some r → ∃ w, s.lastDisable = some w ∧ r ≤ w
  /-- A disable in flight wrote the flag at its stamp, so the latest write is no older. -/
  own : ∀ t w, (s.procs t = .dLock w ∨ s.procs t = .dKc w ∨ s.procs t = .dMark w) → ∃ w', s.lastDisable = some w' ∧ w ≤ w'

set_option maxRecDepth 4000 in
set_option maxHeartbeats 4000000 in
theorem wInv_step {s s' : State} {a : Act} (L : LockInv s) (E : EnInv s) (I : WInv s)
    (h : next .real s a = some s') : WInv s' := by
  obtain ⟨I1, I2, I3, I4⟩ := I
  cases a with
  | tick => simp only [next, Option.some.injEq] at h; subst h; exact ⟨I1, I2, I3, I4⟩
  | issue => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact ⟨I1, I2, I3, I4⟩
  | th t a =>
    have Lt := L t
    have E1 := E.stamp
    have E3 := E.held
    refine ⟨?_, ?_, ?_, ?_⟩
    · th_cases h
      all_goals intro t' iat' ht'
      all_goals have I1t' := I1 t' iat'
      all_goals have Lt' := L t'
      all_goals by_cases e : t' = t
      all_goals simp_all [Cfg.real, rel, relIf]
      -- left: the change passes its check while holding the lock
      obtain ⟨hd, hn⟩ := ‹current s _›
      refine ⟨newer_of_cutLe I2 hn, ?_⟩
      intro r hr
      obtain ⟨w, hw, hle⟩ := I3 r hr
      obtain ⟨a, ha, hlt⟩ := E3 w hw
      exact ⟨a, ha, by omega⟩
    · th_cases h
      all_goals (try simp only [Cfg.real, rel, relIf]) <;> (try split) <;> simp_all [Cfg.real, rel, relIf, setCut, cutLe_raise_of]
    · th_cases h
      all_goals intro r hr
      all_goals have I3r := I3 r
      all_goals (try simp only [Cfg.real, rel, relIf] at hr ⊢) <;> (try split at hr) <;> simp_all [Cfg.real, rel, relIf]
      obtain ⟨w, hw, hle⟩ := I3r
      have := E1 w hw
      omega
    · th_cases h
      all_goals intro t' w' ht'
      all_goals have I4t' := I4 t' w'
      all_goals by_cases e : t' = t
      all_goals (try simp only [Cfg.real, rel, relIf] at ht' ⊢) <;> (try split at ht') <;> (try split) <;> simp_all [Cfg.real, rel, relIf]
      all_goals (obtain ⟨w1, hw, hle⟩ := I4t'; have := E1 w1 hw; omega)

theorem wInv {s : State} (h : Reach .real s) : WInv s := by
  induction h with
  | init => exact ⟨by simp [init], by simp [init, cutLe], by simp [init], by simp [init]⟩
  | step a hr hn ih => exact wInv_step (lockInv hr) (enInv hr) ih hn

/-! ## INV-11: a push is sent only if it was checked after the last write of the flag or the cut-off -/

def PushInv (s : State) : Prop :=
  ∀ t iat v, s.procs t = .pSend iat v → v ≤ s.dbVer ∧ (v = s.dbVer → current s iat)

set_option maxHeartbeats 4000000 in
theorem pushInv_step {s s' : State} {a : Act} (I : PushInv s) (h : next .real s a = some s') : PushInv s' := by
  unfold PushInv at *
  cases a with
  | tick => simp only [next, Option.some.injEq] at h; subst h; exact I
  | issue => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact I
  | th t a =>
    th_cases h
    all_goals intro t' iat' v' ht'
    all_goals have It' := I t' iat' v'
    all_goals by_cases e : t' = t
    all_goals (try split at ht') <;> (try split) <;> simp_all [Cfg.real, rel, relIf, current, setCut]
    -- left: a write of the flag or the cut-off moves the count past every push already checked
    all_goals (have h1 := (I t' iat' v' (by assumption)).1; constructor <;> (try intro) <;> first | omega | (exfalso; omega))

theorem pushInv {s : State} (h : Reach .real s) : PushInv s := by
  induction h with
  | init => intro t iat v ht; simp [init] at ht
  | step a _ hn ih => exact pushInv_step ih hn

/-! ## INV-12: after a renewal, no token on an older secret is admitted -/

structure RenewInv (s : State) : Prop where
  since : s.secretSince ≤ s.now
  /-- Every token is dated no later than now, on a secret no newer than the current one; and one on an older secret
  was issued no later than the second the secret changed. -/
  toks : ∀ tok, tok ∈ s.tokens → tok.2 ≤ s.secret ∧ tok.1 ≤ s.now ∧ (tok.2 < s.secret → tok.1 ≤ s.secretSince)
  /-- Between Keycloak's answer and the final cut-off, the secret has not changed again. -/
  fin : ∀ t tk, s.procs t = .rCut2 tk → s.secretSince ≤ tk ∧ tk ≤ s.now
  done : ∀ v, s.renewed = some v →
    v ≤ s.secret ∧ ∃ c, s.db.cutOff = some c ∧ ∀ tok, tok ∈ s.tokens → tok.2 < v → tok.1 ≤ c
  doneAt : ∀ T, s.renewedAt = some T → cutLe (some T) s.db.cutOff

theorem done_mono {v sec sec' : Nat} {c c' : Option Nat} {toks : List (Nat × Nat)}
    (h : v ≤ sec ∧ ∃ c0, c = some c0 ∧ ∀ tok, tok ∈ toks → tok.2 < v → tok.1 ≤ c0) (hs : sec ≤ sec') (hc : cutLe c c') :
    v ≤ sec' ∧ ∃ c0, c' = some c0 ∧ ∀ tok, tok ∈ toks → tok.2 < v → tok.1 ≤ c0 := by
  obtain ⟨h1, c0, rfl, h2⟩ := h
  obtain ⟨c1, rfl, hle⟩ := some_of_cutLe hc
  exact ⟨by omega, c1, rfl, fun tok ht hlt => Nat.le_trans (h2 tok ht hlt) hle⟩

set_option maxHeartbeats 4000000 in
theorem renewInv_step {s s' : State} {a : Act} (L : LockInv s) (I : RenewInv s)
    (h : next .real s a = some s') : RenewInv s' := by
  obtain ⟨I1, I2, I3, I4, I5⟩ := I
  cases a with
  | tick =>
    simp only [next, Option.some.injEq] at h; subst h
    refine ⟨by simp; omega, ?_, ?_, I4, I5⟩
    · intro tok htok; have := I2 tok htok; simp_all; omega
    · intro t tk ht; have := I3 t tk ht; simp_all; omega
  | issue =>
    simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
    refine ⟨I1, ?_, I3, ?_, I5⟩
    · intro tok htok
      simp only [List.mem_cons] at htok
      rcases htok with rfl | htok
      · simp
      · exact I2 tok htok
    · intro v hv
      obtain ⟨h1, c, hc, h2⟩ := I4 v hv
      refine ⟨h1, c, hc, ?_⟩
      intro tok htok hlt
      simp only [List.mem_cons] at htok
      rcases htok with rfl | htok
      · simp at hlt; omega
      · exact h2 tok htok hlt
  | th t a =>
    have Lt := L t
    refine ⟨?_, ?_, ?_, ?_, ?_⟩
    · th_cases h
      all_goals (try split) <;> simp_all [Cfg.real, rel, relIf]
    · th_cases h
      all_goals intro tok htok
      all_goals have I2tok := I2 tok
      all_goals (try split at htok) <;> simp_all [Cfg.real, rel, relIf]
      all_goals omega
    · th_cases h
      all_goals intro t' tk' ht'
      all_goals have I3t' := I3 t' tk'
      all_goals have Lt' := L t'
      all_goals by_cases e : t' = t
      all_goals (try split at ht') <;> (try split) <;> simp_all [Cfg.real, rel, relIf]
    · th_cases h
      case rCut2 tk at' hg =>
        intro v hv
        simp only [rel, Option.some.injEq] at hv
        obtain ⟨c, hc, hle⟩ := raise_ge s.db.cutOff at'
        refine ⟨by simp only [rel]; omega, c, by simpa [rel, Cfg.real, setCut] using hc, ?_⟩
        intro tok htok hlt
        have h2 := (I2 tok htok).2.2
        have h3 := I3 t _ hg.1
        try simp only [rel] at hlt
        omega
      all_goals intro v hv
      all_goals (try split at hv)
      all_goals (refine done_mono (I4 v hv) ?_ ?_ <;> simp [rel, relIf, Cfg.real, setCut, cutLe_raise] <;> (try split) <;> omega)
    · th_cases h
      case rCut2 tk at' hg =>
        intro T hT
        simp only [rel, Option.some.injEq] at hT
        subst hT
        simpa [rel, Cfg.real, setCut] using cutLe_some_raise s.db.cutOff (Nat.le_refl _)
      all_goals intro T hT
      all_goals (try split at hT)
      all_goals exact cutLe_trans (I5 T hT) (by simp [rel, relIf, Cfg.real, setCut, cutLe_raise])

theorem renewInv {s : State} (h : Reach .real s) : RenewInv s := by
  induction h with
  | init => exact ⟨by simp [init], by simp [init], by simp [init], by simp [init], by simp [init]⟩
  | step a hr hn ih => exact renewInv_step (lockInv hr) ih hn

/-! ## What only grows -/

/-- Any number of steps. -/
inductive Steps (c : Cfg) : State → State → Prop
  | refl (s : State) : Steps c s s
  | step {s s1 s2 : State} (a : Act) : Steps c s s1 → next c s1 a = some s2 → Steps c s s2

theorem reach_steps {c : Cfg} {s s' : State} (h : Reach c s) (hs : Steps c s s') : Reach c s' := by
  induction hs with
  | refl => exact h
  | step a _ hn ih => exact Reach.step a ih hn

/-- INV-14, one step: the cut-off never moves back. It holds in any state, reachable or not. -/
theorem cut_mono_step {s s' : State} {a : Act} (h : next .real s a = some s') : cutLe s.db.cutOff s'.db.cutOff := by
  cases a with
  | tick => simp only [next, Option.some.injEq] at h; subst h; simp
  | issue => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; simp
  | th t a => th_cases h <;> simp [rel, relIf, Cfg.real, setCut, cutLe_raise]

/-- What only grows from one state to a later one. -/
structure Le (s s' : State) : Prop where
  cut : cutLe s.db.cutOff s'.db.cutOff
  retCut : cutLe s.retCut s'.retCut
  ev : s.ev ≤ s'.ev
  now : s.now ≤ s'.now
  disables : s.db.disables ≤ s'.db.disables
  lastDisable : ∀ w, s.lastDisable = some w → ∃ w', s'.lastDisable = some w' ∧ w ≤ w'
  retDisable : ∀ r, s.retDisable = some r → ∃ r', s'.retDisable = some r' ∧ r ≤ r'

theorem le_refl (s : State) : Le s s :=
  ⟨cutLe_refl _, cutLe_refl _, Nat.le_refl _, Nat.le_refl _, Nat.le_refl _,
   fun w h => ⟨w, h, Nat.le_refl _⟩, fun r h => ⟨r, h, Nat.le_refl _⟩⟩

theorem le_trans {s1 s2 s3 : State} (h : Le s1 s2) (h' : Le s2 s3) : Le s1 s3 := by
  refine ⟨cutLe_trans h.cut h'.cut, cutLe_trans h.retCut h'.retCut, Nat.le_trans h.ev h'.ev, Nat.le_trans h.now h'.now,
    Nat.le_trans h.disables h'.disables, ?_, ?_⟩
  · intro w hw
    obtain ⟨w1, h1, l1⟩ := h.lastDisable w hw
    obtain ⟨w2, h2, l2⟩ := h'.lastDisable w1 h1
    exact ⟨w2, h2, Nat.le_trans l1 l2⟩
  · intro r hr
    obtain ⟨r1, h1, l1⟩ := h.retDisable r hr
    obtain ⟨r2, h2, l2⟩ := h'.retDisable r1 h1
    exact ⟨r2, h2, Nat.le_trans l1 l2⟩

set_option maxHeartbeats 4000000 in
theorem le_step {s s' : State} {a : Act} (hr : Reach .real s) (h : next .real s a = some s') : Le s s' := by
  have E1 := (enInv hr).stamp
  have W2 := (wInv hr).cut
  have W3 := (wInv hr).dis
  cases a with
  | tick =>
    simp only [next, Option.some.injEq] at h; subst h
    exact ⟨by simp, by simp, by simp, by simp, by simp, fun w h => ⟨w, h, Nat.le_refl _⟩, fun r h => ⟨r, h, Nat.le_refl _⟩⟩
  | issue =>
    simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
    exact ⟨by simp, by simp, by simp, by simp, by simp, fun w h => ⟨w, h, Nat.le_refl _⟩, fun r h => ⟨r, h, Nat.le_refl _⟩⟩
  | th t a =>
    refine ⟨cut_mono_step h, ?_, ?_, ?_, ?_, ?_, ?_⟩
    · th_cases h <;> simp only [rel, relIf, Cfg.real] <;> (try split) <;> simp_all [setCut, cutLe_raise_of]
    · th_cases h <;> simp [rel, relIf]
    · th_cases h <;> simp [rel, relIf]
    · th_cases h <;> simp [rel, relIf]
    · th_cases h
      all_goals intro w hw
      all_goals have := E1 w hw
      all_goals simp_all [rel, relIf]
      all_goals omega
    · th_cases h
      all_goals intro r hr'
      all_goals have := W3 r hr'
      all_goals simp only [rel, relIf, Cfg.real]
      all_goals (try split) <;> simp_all
      obtain ⟨w, hw, hle⟩ := this
      have := E1 w hw
      omega

theorem le_steps {s s' : State} (hr : Reach .real s) (hs : Steps .real s s') : Le s s' := by
  induction hs with
  | refl => exact le_refl _
  | step a hs' hn ih => exact le_trans ih (le_step (reach_steps hr hs') hn)

/-- INV-14: after any number of steps the cut-off is where it was or later. -/
theorem inv14 {s s' : State} (hs : Steps .real s s') : cutLe s.db.cutOff s'.db.cutOff := by
  induction hs with
  | refl => exact cutLe_refl _
  | step a _ hn ih => exact cutLe_trans ih (cut_mono_step hn)

/-! ## The theorems, one per rule -/

/-- **INV-09.** Once a disable has written its flag (its first step, stamped `s.ev`), the app is disabled in every
later state, unless an enable asked after that write (a larger stamp) has since marked it enabled. Whether the disable
went on, failed in Keycloak, could not take the lock or died makes no difference: `hs` is any continuation. -/
theorem inv09 {s s1 s2 : State} {t : Nat} (h : Reach .real s) (hd : next .real s (.th t .dStart) = some s1)
    (hs : Steps .real s1 s2) (he : s2.db.disabled = false) : ∃ a, s2.lastEnable = some a ∧ s.ev < a := by
  have h1 : Reach .real s1 := Reach.step _ h hd
  have hl : s1.lastDisable = some s.ev := by
    simp only [next, guard_eq_some] at hd; obtain ⟨_, rfl⟩ := hd; rfl
  obtain ⟨w', hw', hle⟩ := (le_steps h1 hs).lastDisable _ hl
  obtain ⟨a, ha, hlt⟩ := (enInv (reach_steps h1 hs)).held he w' hw'
  exact ⟨a, ha, by omega⟩

/-- The stamp an enable carries is the counter's value when it began, and the counter only grows: so an enable with
a larger stamp than a disable's write began after that write. -/
theorem enable_stamp {s s1 : State} {t : Nat} (hd : next .real s (.th t .eStart) = some s1) :
    s1.procs t = .eLock s.db.disables s.ev ∧ s1.ev = s.ev + 1 := by
  simp only [next, guard_eq_some] at hd; obtain ⟨_, rfl⟩ := hd; simp

/-- While the app is disabled the gate admits nothing, no change passes its test under the lock, and no push passes
its test before Loki. -/
theorem refused_while_disabled {s : State} (hd : s.db.disabled = true) (t iat ver : Nat) :
    next .real s (.th t (.cStart iat ver)) = none ∧ next .real s (.th t (.pStart iat ver)) = none ∧
    next .real s (.th t (.cCheckOk iat)) = none ∧ next .real s (.th t (.pCheckOk iat)) = none := by
  simp [next, guard, current, hd, Cfg.real]

/-- **INV-10**, as a fact about the moment of a write: a change writes only on a token newer than the cut-off as it
was when the lock was last released, and only if every disable written before that release has been answered by an
enable asked after it. -/
theorem inv10 {s s' : State} {t iat : Nat} (h : Reach .real s) (hw : next .real s (.th t (.cWrite iat)) = some s') :
    newer iat s.retCut = true ∧ ∀ r, s.retDisable = some r → ∃ a, s.lastEnable = some a ∧ r < a := by
  simp only [next, guard_eq_some] at hw
  exact (wInv h).writing t iat hw.1

/-- **INV-10, renewal.** After a renewal has returned (its final cut-off was read at second `at'`), no change writes
on a token issued at or before `at'`, however long it had been waiting. -/
theorem inv10_renewal {s s1 s2 s3 : State} {t tk at' u iat : Nat} (h : Reach .real s)
    (hr : next .real s (.th t (.rCut2 tk at')) = some s1) (hs : Steps .real s1 s2)
    (hw : next .real s2 (.th u (.cWrite iat)) = some s3) : at' < iat := by
  have h1 : Reach .real s1 := Reach.step _ h hr
  have hc : cutLe (some at') s1.retCut := by
    simp only [next, guard_eq_some] at hr; obtain ⟨_, rfl⟩ := hr
    simpa [rel, Cfg.real, setCut] using cutLe_some_raise s.db.cutOff (Nat.le_refl at')
  obtain ⟨c, hc', hle⟩ := some_of_cutLe (cutLe_trans hc (le_steps h1 hs).retCut)
  have hn := (inv10 (reach_steps h1 hs) hw).1
  rw [hc'] at hn; simp [newer] at hn; omega

/-- **INV-10, re-enable.** After an enable has marked a disabled app enabled (Keycloak had answered at second `tk`),
no change writes on a token issued at or before `tk`. -/
theorem inv10_enable {s s1 s2 s3 : State} {t b a tk u iat : Nat} (h : Reach .real s)
    (hr : next .real s (.th t (.eCasOk b a true tk)) = some s1) (hs : Steps .real s1 s2)
    (hw : next .real s2 (.th u (.cWrite iat)) = some s3) : tk < iat := by
  have h1 : Reach .real s1 := Reach.step _ h hr
  have hc : cutLe (some tk) s1.retCut := by
    simp only [next, guard_eq_some] at hr; obtain ⟨hg, rfl⟩ := hr
    simpa [rel] using ((flagInv h).cas t b a true tk hg.1).2.2.2 rfl
  obtain ⟨c, hc', hle⟩ := some_of_cutLe (cutLe_trans hc (le_steps h1 hs).retCut)
  have hn := (inv10 (reach_steps h1 hs) hw).1
  rw [hc'] at hn; simp [newer] at hn; omega

/-- **INV-10, disable.** After a disable has returned having held the lock (by its second write, or by Keycloak
failing), no change writes unless an enable asked after the disable's first write (stamp `w`) has marked the app
enabled. -/
theorem inv10_disable {s s1 s2 s3 : State} {t w u iat : Nat} {eff : Bool} (h : Reach .real s)
    (hr : next .real s (.th t (.dMark w)) = some s1 ∨ next .real s (.th t (.dKcFail w eff)) = some s1)
    (hs : Steps .real s1 s2) (hw : next .real s2 (.th u (.cWrite iat)) = some s3) :
    ∃ a, s2.lastEnable = some a ∧ w < a := by
  have h1 : Reach .real s1 := by rcases hr with hr | hr <;> exact Reach.step _ h hr
  have hc : ∃ r, s1.retDisable = some r ∧ w ≤ r := by
    rcases hr with hr | hr
    · simp only [next, guard_eq_some] at hr; obtain ⟨hg, rfl⟩ := hr
      obtain ⟨w', hw', hle⟩ := (wInv h).own t w (Or.inr (Or.inr hg))
      have := (enInv h).stamp w' hw'
      exact ⟨s.ev, by simp [rel], by omega⟩
    · simp only [next, guard_eq_some] at hr; obtain ⟨hg, rfl⟩ := hr
      obtain ⟨w', hw', hle⟩ := (wInv h).own t w (Or.inr (Or.inl hg))
      exact ⟨w', by simpa [rel] using hw', hle⟩
  obtain ⟨r, hr1, hle⟩ := hc
  obtain ⟨r', hr', hle'⟩ := (le_steps h1 hs).retDisable r hr1
  obtain ⟨a, ha, hlt⟩ := (inv10 (reach_steps h1 hs) hw).2 r' hr'
  exact ⟨a, ha, by omega⟩

/-- A change's steps leave the app's row alone: the flag, the count and the cut-off. -/
theorem change_keeps_row {s s' : State} {t iat : Nat} (hw : next .real s (.th t (.cWrite iat)) = some s') : s'.db = s.db := by
  simp only [next, guard_eq_some] at hw; obtain ⟨_, rfl⟩ := hw; rfl

/-- **INV-11.** When a push's lines go to Loki, either the app is enabled and the push's token is newer than the
cut-off at that very moment, or the flag or the cut-off was written after this push was last checked (X9). The push
is the app's own, as INV-11 now says ("no push by the app"): doorman's own lines about deliveries are written
whatever the app's state, and are not modelled. -/
theorem inv11 {s s' : State} {t iat v : Nat} (h : Reach .real s) (hp : next .real s (.th t (.pSend iat v)) = some s') :
    (s.db.disabled = false ∧ newer iat s.db.cutOff = true) ∨ v < s.dbVer := by
  simp only [next, guard_eq_some] at hp
  have := pushInv h t iat v hp.1
  by_cases hv : v = s.dbVer
  · exact Or.inl (this.2 hv)
  · exact Or.inr (by omega)

/-- The count that INV-11 speaks of moves only when the flag or the cut-off is written: a step that leaves the count
alone leaves both alone. -/
theorem dbVer_tracks {s s' : State} {a : Act} (h : next .real s a = some s') (hv : s'.dbVer = s.dbVer) :
    s'.db.disabled = s.db.disabled ∧ s'.db.cutOff = s.db.cutOff := by
  cases a with
  | tick => simp only [next, Option.some.injEq] at h; subst h; simp
  | issue => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; simp
  | th t a => th_cases h <;> simp_all [rel, relIf]

/-- **INV-12.** Once a renewal has ended by its final cut-off, the gate admits no token on a secret older than the
one Keycloak held then (A1: only issued tokens exist; A2: a token carries the secret current when issued; A3: one clock). -/
theorem inv12 {s : State} {v iat ver : Nat} (h : Reach .real s) (hv : s.renewed = some v) (htok : (iat, ver) ∈ s.tokens)
    (hadm : current s iat) : v ≤ ver := by
  obtain ⟨_, c, hc, htoks⟩ := (renewInv h).done v hv
  have hn := hadm.2
  rw [hc] at hn; simp [newer] at hn
  by_cases hlt : ver < v
  · have := htoks (iat, ver) htok hlt; simp at this; omega
  · omega

/-- **INV-12**, by the clock: once a renewal has ended by its final cut-off, read at second `T`, the gate admits no
token issued at or before `T`. -/
theorem inv12_time {s : State} {T iat : Nat} (h : Reach .real s) (hT : s.renewedAt = some T) (hadm : current s iat) : T < iat := by
  obtain ⟨c, hc, hle⟩ := some_of_cutLe ((renewInv h).doneAt T hT)
  have hn := hadm.2
  rw [hc] at hn; simp [newer] at hn; omega

/-- What the renewal's last step records, for the two theorems above. -/
theorem renewal_records {s s1 : State} {t tk at' : Nat} (hr : next .real s (.th t (.rCut2 tk at')) = some s1) :
    s1.renewed = some s.secret ∧ s1.renewedAt = some at' ∧ tk ≤ at' ∧ at' ≤ s.now := by
  simp only [next, guard_eq_some] at hr; obtain ⟨hg, rfl⟩ := hr; simp [rel, hg.2]

/-- **INV-13.** When an enable marks a disabled app enabled: it had read the app as disabled under the lock, Keycloak
had turned the client on (at second `tk`) and still has it on, and the cut-off is already at `tk` or later. So every
token issued up to `tk` is refused from then on. -/
theorem inv13 {s s' : State} {t b a tk : Nat} {wd : Bool} (h : Reach .real s)
    (he : next .real s (.th t (.eCasOk b a wd tk)) = some s') (hd : s.db.disabled = true) :
    wd = true ∧ s.kcOn = true ∧ tk ≤ s.now ∧ ∃ c, s'.db.cutOff = some c ∧ tk ≤ c := by
  simp only [next, guard_eq_some] at he; obtain ⟨hg, rfl⟩ := he
  obtain ⟨h1, h2, h3, h4⟩ := (flagInv h).cas t b a wd tk hg.1
  have hwd : wd = true := by rw [← h1 (by simpa [Cfg.real] using hg.2)]; exact hd
  exact ⟨hwd, h2, h3, by simpa [rel] using some_of_cutLe (h4 hwd)⟩

/-! ## INV-10 again: what holds from the moment the lock is next taken

The theorems above speak of the cut-off and the flag as they were when the lock was last **released**. A disable or a
renewal that cannot take the lock (EN-2, RS-2) never releases it. For those, what counts is the flag and the cut-off
as they were when the writing change **took** the lock. `G` records them; it is defined from the steps, outside the
model, so nothing above changes. -/

/-- The cut-off and the latest disable's stamp, as they were when the lock was last taken. -/
structure G where
  cut : Option Nat
  dis : Option Nat

/-- `G` after a step from `s` to `s'`: refreshed if the step took the lock. -/
def gNext (g : G) (s s' : State) : G := if s.lock = none ∧ s'.lock.isSome = true then ⟨s.db.cutOff, s.lastDisable⟩ else g

inductive ReachG : State → G → Prop
  | init : ReachG init ⟨none, none⟩
  | step {s s' : State} {g : G} (a : Act) : ReachG s g → next .real s a = some s' → ReachG s' (gNext g s s')

theorem reachG_reach {s : State} {g : G} (h : ReachG s g) : Reach .real s := by
  induction h with
  | init => exact Reach.init
  | step a _ hn ih => exact Reach.step a ih hn

theorem reach_reachG {s : State} (h : Reach .real s) : ∃ g, ReachG s g := by
  induction h with
  | init => exact ⟨_, ReachG.init⟩
  | step a _ hn ih => obtain ⟨g, hg⟩ := ih; exact ⟨_, ReachG.step a hg hn⟩

theorem gNext_same (g : G) {s s' : State} (h : s'.lock = s.lock) : gNext g s s' = g := by
  unfold gNext; rw [h]; cases s.lock <;> simp

structure GInv (s : State) (g : G) : Prop where
  cut : cutLe g.cut s.db.cutOff
  dis : ∀ w, g.dis = some w → ∃ w', s.lastDisable = some w' ∧ w ≤ w'
  /-- A change that is writing passed its test after the lock was taken: on a token newer than the cut-off as it was
  then, and with every disable written by then answered by a later enable. -/
  writing : ∀ t iat, s.procs t = .cWrite iat →
    newer iat g.cut = true ∧ ∀ w, g.dis = some w → ∃ a, s.lastEnable = some a ∧ w < a

set_option maxRecDepth 4000 in
set_option maxHeartbeats 4000000 in
theorem gInv_step {s s' : State} {g : G} {a : Act} (R : Reach .real s) (I : GInv s g)
    (h : next .real s a = some s') : GInv s' (gNext g s s') := by
  have L := lockInv R
  have E := enInv R
  have M := le_step R h
  obtain ⟨I1, I2, I3⟩ := I
  refine ⟨?_, ?_, ?_⟩
  · unfold gNext; split
    · exact M.cut
    · exact cutLe_trans I1 M.cut
  · unfold gNext; split
    · exact M.lastDisable
    · intro w hw
      obtain ⟨w1, h1, l1⟩ := I2 w hw
      obtain ⟨w2, h2, l2⟩ := M.lastDisable w1 h1
      exact ⟨w2, h2, Nat.le_trans l1 l2⟩
  · have E3 := E.held
    cases a with
    | tick =>
      simp only [next, Option.some.injEq] at h; subst h
      have e : gNext g s { s with now := s.now + 1 } = g := gNext_same g rfl
      rw [e]; exact I3
    | issue =>
      simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      have e : gNext g s { s with tokens := (s.now, s.secret) :: s.tokens } = g := gNext_same g rfl
      rw [e]; exact I3
    | th t a =>
      have Lt := L t
      th_cases h
      all_goals intro t' iat' ht'
      all_goals have I3t' := I3 t' iat'
      all_goals have Lt' := L t'
      all_goals by_cases e : t' = t
      all_goals simp_all [Cfg.real, rel, relIf, gNext]
      obtain ⟨hd, hn⟩ := ‹current s _›
      refine ⟨newer_of_cutLe I1 hn, ?_⟩
      intro w hw
      obtain ⟨w1, h1, l1⟩ := I2 w hw
      obtain ⟨a, ha, hlt⟩ := E3 w1 h1
      exact ⟨a, ha, by omega⟩

theorem gInv {s : State} {g : G} (h : ReachG s g) : GInv s g := by
  induction h with
  | init => exact ⟨by simp [cutLe], by simp, by simp [init]⟩
  | step a hr hn ih => exact gInv_step (reachG_reach hr) ih hn

/-- From a moment when the lock is free: in every later state where someone holds the lock, the cut-off and the
disable stamp recorded when it was taken are no older than they were at that moment. -/
theorem taken_after {s s' : State} (h : Reach .real s) (hfree : s.lock = none) (hs : Steps .real s s') :
    ∃ g, ReachG s' g ∧ (s'.lock = none ∨
      (cutLe s.db.cutOff g.cut ∧ ∀ w, s.lastDisable = some w → ∃ w', g.dis = some w' ∧ w ≤ w')) := by
  induction hs with
  | refl => obtain ⟨g, hg⟩ := reach_reachG h; exact ⟨g, hg, Or.inl hfree⟩
  | step a hs' hn ih =>
    rename_i s1 s2
    obtain ⟨g, hg, hor⟩ := ih
    refine ⟨_, ReachG.step a hg hn, ?_⟩
    have M := le_steps h hs'
    cases hl2 : s2.lock with
    | none => exact Or.inl rfl
    | some t2 =>
      refine Or.inr ?_
      cases hl1 : s1.lock with
      | none => simp [gNext, hl1, hl2]; exact ⟨M.cut, M.lastDisable⟩
      | some t1 =>
        rcases hor with hnone | hok
        · simp [hl1] at hnone
        · simpa [gNext, hl1] using hok

/-- **INV-10, from the moment the lock is free.** Take any moment at which nobody holds the app's lock. Every write a
change makes after it is on a token newer than the cut-off as it was at that moment; and if a disable had written its
flag by then, an enable asked after that write has marked the app enabled. -/
theorem inv10_lock_free {s s2 s3 : State} {u iat : Nat} (h : Reach .real s) (hfree : s.lock = none)
    (hs : Steps .real s s2) (hw : next .real s2 (.th u (.cWrite iat)) = some s3) :
    newer iat s.db.cutOff = true ∧ ∀ w, s.lastDisable = some w → ∃ a, s2.lastEnable = some a ∧ w < a := by
  obtain ⟨g, hg, hor⟩ := taken_after h hfree hs
  simp only [next, guard_eq_some] at hw
  have hlock := lockInv (reach_steps h hs) u (by simp [hw.1])
  rcases hor with hnone | ⟨hc, hd⟩
  · simp [hlock] at hnone
  · obtain ⟨hn, hen⟩ := (gInv hg).writing u iat hw.1
    refine ⟨newer_of_cutLe hc hn, ?_⟩
    intro w hw'
    obtain ⟨w', h1, l1⟩ := hd w hw'
    obtain ⟨a, ha, hlt⟩ := hen w' h1
    exact ⟨a, ha, by omega⟩

/-- **INV-10, a disable that answers 503 for want of the lock (EN-2), or however else it ends.** Once a disable has
written its flag (stamp `s.ev`), every change that takes the lock afterwards (so: every write after a moment at which
the lock is free) writes only if an enable asked after that write has marked the app enabled. -/
theorem inv10_disable_written {s s1 s2 s3 s4 : State} {t u iat : Nat} (h : Reach .real s)
    (hd : next .real s (.th t .dStart) = some s1) (hs : Steps .real s1 s2) (hfree : s2.lock = none)
    (hs' : Steps .real s2 s3) (hw : next .real s3 (.th u (.cWrite iat)) = some s4) :
    ∃ a, s3.lastEnable = some a ∧ s.ev < a := by
  have h1 : Reach .real s1 := Reach.step _ h hd
  have hl : s1.lastDisable = some s.ev := by
    simp only [next, guard_eq_some] at hd; obtain ⟨_, rfl⟩ := hd; rfl
  obtain ⟨w', hw', hle⟩ := (le_steps h1 hs).lastDisable _ hl
  obtain ⟨a, ha, hlt⟩ := (inv10_lock_free (reach_steps h1 hs) hfree hs' hw).2 w' hw'
  exact ⟨a, ha, by omega⟩

/-- **INV-10, a renewal that answers 503 for want of the lock (RS-2), or however else it ends.** Once a renewal has
written its first cut-off (clock read at `at'`), every change that takes the lock afterwards writes only on a token
issued after `at'`. -/
theorem inv10_renewal_written {s s1 s2 s3 s4 : State} {t t0 at' u iat : Nat} (h : Reach .real s)
    (hr : next .real s (.th t (.rCut1 t0 at')) = some s1) (hs : Steps .real s1 s2) (hfree : s2.lock = none)
    (hs' : Steps .real s2 s3) (hw : next .real s3 (.th u (.cWrite iat)) = some s4) : at' < iat := by
  have h1 : Reach .real s1 := Reach.step _ h hr
  have hc : cutLe (some at') s1.db.cutOff := by
    simp only [next, guard_eq_some] at hr; obtain ⟨_, rfl⟩ := hr
    simpa [Cfg.real, setCut] using cutLe_some_raise s.db.cutOff (Nat.le_refl at')
  obtain ⟨c, hc', hle⟩ := some_of_cutLe (cutLe_trans hc (le_steps h1 hs).cut)
  have hn := (inv10_lock_free (reach_steps h1 hs) hfree hs' hw).1
  rw [hc'] at hn; simp [newer] at hn; omega

/-- Releasing the lock records the cut-off and the latest disable as they are at that moment. -/
theorem release_records {s s1 : State} {a : Act} (hn : next .real s a = some s1) (hheld : s.lock.isSome = true)
    (hfree : s1.lock = none) : s1.retCut = s1.db.cutOff ∧ s1.retDisable = s1.lastDisable := by
  cases a with
  | tick => simp only [next, Option.some.injEq] at hn; subst hn; simp [show s.lock = none from hfree] at hheld
  | issue => simp only [next, guard_eq_some] at hn; obtain ⟨_, rfl⟩ := hn; simp [show s.lock = none from hfree] at hheld
  | th t a =>
    th_cases hn
    all_goals (try simp only [Cfg.real, rel, relIf] at hfree ⊢)
    all_goals (try split at hfree) <;> (try split) <;> simp_all [Cfg.real, rel, relIf]

/-- **INV-10, for every return after holding the lock.** Whatever step releases the app's lock (a disable, an enable
or a renewal answering 200; any of them answering 503 for a failure past the lock, Postgres included), every write a
change makes afterwards is on a token newer than the cut-off as it was at that return; and if a disable had written
its flag by then, an enable asked after that write has marked the app enabled. -/
theorem inv10_returned {s s1 s2 s3 : State} {a : Act} {u iat : Nat} (h : Reach .real s)
    (hn : next .real s a = some s1) (hheld : s.lock.isSome = true) (hfree : s1.lock = none)
    (hs : Steps .real s1 s2) (hw : next .real s2 (.th u (.cWrite iat)) = some s3) :
    newer iat s1.db.cutOff = true ∧ ∀ w, s1.lastDisable = some w → ∃ a, s2.lastEnable = some a ∧ w < a :=
  inv10_lock_free (Reach.step a h hn) hfree hs hw

/-- **INV-10, disable, every way it can return after holding the lock**: by its second write (200), by Keycloak
failing, or by Postgres failing at the second write (503). No change writes afterwards unless an enable asked after
the disable's first write (stamp `w`) has marked the app enabled. -/
theorem inv10_disable_returned {s s1 s2 s3 : State} {t w u iat : Nat} {a : TAct} (h : Reach .real s)
    (hpc : s.procs t = .dKc w ∨ s.procs t = .dMark w) (hn : next .real s (.th t a) = some s1) (hfree : s1.lock = none)
    (hs : Steps .real s1 s2) (hw : next .real s2 (.th u (.cWrite iat)) = some s3) :
    ∃ a, s2.lastEnable = some a ∧ w < a := by
  obtain ⟨w0, hw0, hle0⟩ := (wInv h).own t w (Or.inr hpc)
  obtain ⟨w1, hw1, hle1⟩ := (le_step h hn).lastDisable w0 hw0
  obtain ⟨a, ha, hlt⟩ := (inv10_lock_free (Reach.step _ h hn) hfree hs hw).2 w1 hw1
  exact ⟨a, ha, by omega⟩

/-- **INV-12, as the rule puts it.** After a renewal has made its final cut-off (it answers 200, or 503 when Keycloak
failed, RS-3; the clock was read at second `at'`, "the second of its last cut-off"), the gate admits no token issued
at or before `at'`: not for a change, not for a push, however much later. -/
theorem inv12_returned {s s1 s2 : State} {t tk at' iat : Nat} (hr : next .real s (.th t (.rCut2 tk at')) = some s1)
    (hs : Steps .real s1 s2) (hadm : current s2 iat) : at' < iat := by
  have hc : cutLe (some at') s1.db.cutOff := by
    simp only [next, guard_eq_some] at hr; obtain ⟨_, rfl⟩ := hr
    simpa [rel, Cfg.real, setCut] using cutLe_some_raise s.db.cutOff (Nat.le_refl at')
  obtain ⟨c, hc', hle⟩ := some_of_cutLe (cutLe_trans hc (inv14 hs))
  have hn := hadm.2
  rw [hc'] at hn; simp [newer] at hn; omega

/-- The gate admits a change or a push only on a token that passes that test. -/
theorem admitted_current {s s' : State} {t iat ver : Nat}
    (h : next .real s (.th t (.cStart iat ver)) = some s' ∨ next .real s (.th t (.pStart iat ver)) = some s') :
    current s iat := by
  rcases h with h | h <;> (simp only [next, guard_eq_some] at h; exact h.1.2.2)

/-- **INV-13, "no token issued at or before the cut-off works again".** After an enable has marked a disabled app
enabled, with the cut-off then at `c`, the gate admits no token issued at or before `c`. -/
theorem inv13_old_tokens {s s1 s2 : State} {t b a tk c iat : Nat} {wd : Bool}
    (he : next .real s (.th t (.eCasOk b a wd tk)) = some s1) (hc : s1.db.cutOff = some c)
    (hs : Steps .real s1 s2) (hadm : current s2 iat) : c < iat := by
  have := inv14 hs
  rw [hc] at this
  obtain ⟨c', hc', hle⟩ := some_of_cutLe this
  have hn := hadm.2
  rw [hc'] at hn; simp [newer] at hn; omega

/-! ## The states the theorems speak of are reached

Each line runs a list of steps from the start and checks, by computation, that the run is possible and ends in a state
with the property. So the theorems above are not true for lack of cases. -/

open Act TAct

/-- A run from the start, then one more step, with a property of the two states around that step. -/
theorem witness2 (c : Cfg) (as : List Act) (a : Act) (p : State → State → Bool)
    (h : ((run c init as).bind (fun s => (next c s a).map (p s))) = some true) :
    ∃ s s', Reach c s ∧ next c s a = some s' ∧ p s s' = true := by
  cases hr : run c init as with
  | none => simp [hr] at h
  | some s =>
    cases hn : next c s a with
    | none => simp [hr, hn] at h
    | some s' => exact ⟨s, s', reach_run as Reach.init hr, hn, by simpa [hr, hn] using h⟩

/-- A token is issued, then an operator disables the app: the whole disable. -/
def disableRun : List Act := [issue, th 0 dStart, th 0 (dLock 0), th 0 (dKcOk 0), th 0 (dMark 0)]

/-- Then an enable, asked afterwards, brings it back: it read 2 disables, took stamp 2, found the app disabled. -/
def enableRun : List Act :=
  [th 1 eStart, th 1 (eLock 2 2), th 1 (eLoadOk 2 2), th 1 (eKcOk 2 2 true), th 1 (eCutSet 2 2 0 0), th 1 (eCasOk 2 2 true 0)]

/-- A renewal, from start to end, with Keycloak changing the secret. -/
def renewRun : List Act := [th 0 rStart, th 0 (rCut1 0 0), th 0 rLock, th 0 (rKc true), th 0 (rCut2 0 0)]

/-- A change on the token issued at second `iat`: gate, lock, test, two writes, done. -/
def changeRun (t iat ver : Nat) : List Act :=
  [th t (cStart iat ver), th t (cLock iat), th t (cCheckOk iat), th t (cWrite iat), th t (cWrite iat), th t (cDone iat)]

/-- INV-09's case: an app disabled, with Keycloak off and both writes made. -/
theorem reach_disabled : ∃ s, Reach .real s ∧
    (s.db.disabled && !s.kcOn && s.db.disables == 2 && s.lastDisable == some 1) = true :=
  witness .real disableRun _ (by decide)

/-- INV-09's and INV-13's case: a later enable marks it enabled, with the cut-off set. -/
theorem reach_reenabled : ∃ s, Reach .real s ∧
    (!s.db.disabled && s.kcOn && s.lastDisable == some 1 && s.lastEnable == some 2 && s.db.cutOff == some 0) = true :=
  witness .real (disableRun ++ enableRun) _ (by decide)

/-- INV-10's and INV-12's case: after a renewal has returned, a change on a token issued later, on the new secret,
is admitted and writes. -/
theorem reach_change_after_renewal : ∃ s, Reach .real s ∧
    (s.writes == 2 && s.retCut == some 0 && s.renewed == some 1 && s.renewedAt == some 0 && s.tokens == [(1, 1)]) = true :=
  witness .real (renewRun ++ [tick, issue] ++ changeRun 1 1 1) _ (by decide)

/-- INV-10's case for a disable: after a disable has returned and a later enable has succeeded, a change on a token
issued after the re-enable writes. -/
theorem reach_change_after_reenable : ∃ s, Reach .real s ∧
    (s.writes == 2 && s.retDisable == some 1 && s.lastEnable == some 2) = true :=
  witness .real (disableRun ++ enableRun ++ [tick, issue] ++ changeRun 2 1 0) _ (by decide)

/-- INV-11's case: a push is checked and sent with no write of the flag or cut-off in between, while other things
happen (a second passes, another token is issued). -/
theorem reach_push : ∃ s, Reach .real s ∧ (s.sends == 1 && s.dbVer == 0) = true :=
  witness .real [issue, th 0 (pStart 0 0), th 0 (pCheckOk 0), tick, issue, th 0 (pSend 0 0)] _ (by decide)

/-- Two requests do wait for one lock: the second cannot take it while the first holds it. -/
theorem lock_excludes : (run .real init [issue, th 0 (cStart 0 0), th 1 (cStart 0 0), th 0 (cLock 0), th 1 (cLock 0)]).isNone = true := by
  decide

/-! ## What the rules leave open, shown as runs of the real model

These are not failures of the proofs: they are the exclusions the rules name (X1, X9, RS-2), and the cases the rules'
wording sets apart (see the README, "What is still open, and what was closed by rewording"). -/

/-- **X9.** A push checked just before a disable lands still sends its lines. -/
theorem x9_push_in_flight : ∃ s, Reach .real s ∧ (s.sends == 1 && s.db.disabled) = true :=
  witness .real [issue, th 0 (pStart 0 0), th 0 (pCheckOk 0), th 1 dStart, th 0 (pSend 0 0)] _ (by decide)

/-- **X1.** A change that holds the lock when a disable is asked makes its writes after the flag is written. -/
theorem x1_change_holding_lock : ∃ s, Reach .real s ∧ (s.writes == 1 && s.db.disabled && decide (s.procs 1 = .dLock 0)) = true :=
  witness .real [issue, th 0 (cStart 0 0), th 0 (cLock 0), th 0 (cCheckOk 0), th 1 dStart, th 0 (cWrite 0)] _ (by decide)

/-- **X1, a disable that cannot take the lock (EN-2).** It answers 503 (`abort`) while the change that holds the lock
is still writing: a write is made after the disable has returned, with no enable. This is why INV-10 is stated for a
return after holding the lock, with `inv10_disable_written` for the rest. -/
theorem x1_disable_503_while_change_writes : ∃ s, Reach .real s ∧
    (s.writes == 1 && s.db.disabled && decide (s.procs 1 = .idle) && s.lastEnable == none) = true :=
  witness .real [issue, th 0 (cStart 0 0), th 0 (cLock 0), th 0 (cCheckOk 0), th 1 dStart, th 1 abort, th 0 (cWrite 0)] _ (by decide)

/-- **X1, a renewal that cannot take the lock (RS-2).** The same: the change writes on a token issued at second 0
after the renewal, which set the cut-off to 0, has answered 503. `inv10_renewal_written` covers every change that
takes the lock later. -/
theorem x1_renewal_503_while_change_writes : ∃ s, Reach .real s ∧
    (s.writes == 1 && s.db.cutOff == some 0 && decide (s.procs 1 = .idle)) = true :=
  witness .real [issue, th 0 (cStart 0 0), th 0 (cLock 0), th 0 (cCheckOk 0), th 1 rStart, th 1 (rCut1 0 0), th 1 abort,
    th 0 (cWrite 0)] _ (by decide)

/-- **INV-12's exclusion RS-2.** A renewal sets the cut-off (second 0), waits for the lock, gives up at second 1 and
answers 503: the secret is unchanged and there is no second cut-off. A token issued at second 1, during the wait, is
admitted afterwards. This is why INV-12 is stated for a renewal that took the lock. -/
theorem rs2_renewal_without_lock_admits_token : ∃ s, Reach .real s ∧
    (decide (s.procs 2 = .cLock 1) && decide (s.procs 1 = .idle) && s.now == 1 && s.secret == 0) = true :=
  witness .real [issue, th 0 (cStart 0 0), th 0 (cLock 0), th 1 rStart, th 1 (rCut1 0 0), tick, issue, th 1 abort,
    th 2 (cStart 1 0)] _ (by decide)

/-- **INV-12, a 503 of RS-3 where Keycloak did not renew.** The renewal takes the lock, Keycloak fails without
changing the secret, and the final cut-off is written (second 0). A token issued at second 1 on the old secret is
admitted afterwards: the old secret still works, and what is refused is every token issued up to the cut-off. This is
why the rule speaks of tokens, not of the secret: the operator renews again. -/
theorem rs3_old_secret_still_works : ∃ s, Reach .real s ∧
    (decide (s.procs 1 = .cLock 1) && s.renewed == some 0 && s.renewedAt == some 0 && s.secret == 0 &&
      s.tokens == [(1, 0)]) = true :=
  witness .real [th 0 rStart, th 0 (rCut1 0 0), th 0 rLock, th 0 (rKc false), th 0 (rCut2 0 0), tick, issue,
    th 1 (cStart 1 0)] _ (by decide)

/-- **INV-12, "the second of its last cut-off".** The renewal reads the clock at second 0 for its last cut-off; a
second passes before the write lands, and Keycloak issues a token at second 1, on the new secret. That token is
admitted after the renewal has returned: the rule counts from the second read for the cut-off, not from the second
the renewal finished. -/
theorem late_cut_off_write_admits_new_second : ∃ s, Reach .real s ∧
    (decide (s.procs 1 = .cLock 1) && s.renewed == some 1 && s.renewedAt == some 0 && s.tokens == [(1, 1)]) = true :=
  witness .real [th 0 rStart, th 0 (rCut1 0 0), th 0 rLock, th 0 (rKc true), tick, issue, th 0 (rCut2 0 0),
    th 1 (cStart 1 1)] _ (by decide)

/-- `inv10_disable_written` is not empty: a disable answers 503 for want of the lock; later an enable asked after it
succeeds, and a change on a token issued after that writes. -/
theorem reach_change_after_disable_503 : ∃ s, Reach .real s ∧
    (s.writes == 1 && s.lastDisable == some 0 && s.lastEnable == some 1 && decide (s.procs 1 = .idle)) = true :=
  witness .real [issue, th 1 dStart, th 1 abort, th 2 eStart, th 2 (eLock 1 1), th 2 (eLoadOk 1 1), th 2 (eKcOk 1 1 true),
    th 2 (eCutSet 1 1 0 0), th 2 (eCasOk 1 1 true 0), tick, issue, th 3 (cStart 1 0), th 3 (cLock 1), th 3 (cCheckOk 1),
    th 3 (cWrite 1)] _ (by decide)

/-- **INV-13's last sentence, reached.** While an enable is between its cut-off (second 0) and marking the app
enabled, a second passes and Keycloak, already on, issues a token. Once the app is marked enabled that token is
admitted; the one issued at second 0 is not. -/
theorem reenable_admits_token_issued_after_cut_off : ∃ s, Reach .real s ∧
    (decide (s.procs 2 = .cLock 1) && s.db.cutOff == some 0 && (next .real s (th 3 (cStart 0 0))).isNone) = true :=
  witness .real (disableRun ++ [th 1 eStart, th 1 (eLock 2 2), th 1 (eLoadOk 2 2), th 1 (eKcOk 2 2 true),
    th 1 (eCutSet 2 2 0 0), tick, issue, th 1 (eCasOk 2 2 true 0), th 2 (cStart 1 0)]) _ (by decide)

/-! ## X11: Keycloak issues tokens while doorman refuses the app

Three runs, one per case X11 names. In each the app is disabled in doorman, the Keycloak client is on and issues a
token, and the gate refuses it (`refused_while_disabled`). -/

/-- **X11, EN-2.** The disable wrote its flag and could not take the lock: it never called Keycloak. -/
theorem x11_disable_without_lock : ∃ s, Reach .real s ∧
    (s.db.disabled && s.kcOn && s.tokens == [(0, 0)] && decide (s.procs 1 = .idle) &&
      (next .real s (th 2 (cStart 0 0))).isNone && (next .real s (th 2 (pStart 0 0))).isNone) = true :=
  witness .real [th 1 dStart, th 1 abort, issue] _ (by decide)

/-- **X11, EN-3.** The disable held the lock and Keycloak failed without turning the client off. -/
theorem x11_disable_keycloak_fails : ∃ s, Reach .real s ∧
    (s.db.disabled && s.kcOn && s.tokens == [(0, 0)] && decide (s.procs 1 = .idle) &&
      (next .real s (th 2 (cStart 0 0))).isNone && (next .real s (th 2 (pStart 0 0))).isNone) = true :=
  witness .real [th 1 dStart, th 1 (dLock 0), th 1 (dKcFail 0 false), issue] _ (by decide)

/-- **X11, EN-13.** An enable lost to a disable asked while it called Keycloak, and failed to turn the client off
again. (The disable, still waiting for the lock, will turn it off if it gets there.) -/
theorem x11_losing_enable_leaves_client_on : ∃ s, Reach .real s ∧
    (s.db.disabled && s.kcOn && s.tokens == [(0, 0)] && decide (s.procs 0 = .idle) &&
      (next .real s (th 2 (cStart 0 0))).isNone && (next .real s (th 2 (pStart 0 0))).isNone) = true :=
  witness .real [th 0 eStart, th 0 (eLock 0 0), th 0 (eLoadOk 0 0), th 0 (eKcOk 0 0 false), th 0 (eCutSkip 0 0 false 0),
    th 1 dStart, th 0 (eCasFail 0 0 false 0), th 0 (eOff false), issue] _ (by decide)

/-! ## Each safeguard is needed

For each safeguard, the model without it reaches a state that breaks the theorem the safeguard carries. -/

/-- Without the count of disables (compare-and-set): an enable that began before a disable marks the app enabled
after it. INV-09 fails: the last enable's stamp (0) is not after the last disable's (1). -/
theorem mutant_no_count : ∃ s, Reach { Cfg.real with cas := false } s ∧
    (!s.db.disabled && s.lastDisable == some 1 && s.lastEnable == some 0) = true :=
  witness _ [th 0 eStart, th 0 (eLock 0 0), th 0 (eLoadOk 0 0), th 0 (eKcOk 0 0 false), th 0 (eCutSkip 0 0 false 0),
    th 1 dStart, th 0 (eCasOk 0 0 false 0)] _ (by decide)

/-- Without the test under the lock: a change admitted before a renewal writes after the renewal has returned, on a
token issued at the cut-off's second. INV-10 fails. -/
theorem mutant_no_recheck : ∃ s, Reach { Cfg.real with recheck := false } s ∧
    (s.writes == 1 && s.retCut == some 0 && decide (s.procs 1 = .cWrite 0)) = true :=
  witness _ ([issue, th 1 (cStart 0 0)] ++ renewRun ++ [th 1 (cLock 0), th 1 (cCheckOk 0), th 1 (cWrite 0)]) _ (by decide)

/-- Without the test under the lock, after a disable: a change admitted before the disable writes after the disable
has returned, with no enable. INV-10 fails. -/
theorem mutant_no_recheck_disable : ∃ s, Reach { Cfg.real with recheck := false } s ∧
    (s.writes == 1 && s.retDisable == some 1 && s.lastEnable == none && s.db.disabled) = true :=
  witness _ ([issue, th 1 (cStart 0 0)] ++ disableRun.tail ++ [th 1 (cLock 0), th 1 (cCheckOk 0), th 1 (cWrite 0)]) _ (by decide)

/-- **P-06**: a call with lists writes its first entry; a renewal runs to its end between two entries; under its
next hold the call reads the cut-off again and is refused. The first entry's write stays. -/
theorem reach_list_stopped_by_renewal : ∃ s, Reach .real s ∧
    (s.writes == 1 && s.retCut == some 0 && decide (s.procs 1 = .idle) && s.lock.isNone) = true :=
  witness .real ([issue, th 1 (cStart 0 0), th 1 (cLock 0), th 1 (cCheckOk 0), th 1 (cWrite 0), th 1 (cNext 0)] ++
    renewRun ++ [th 1 (cLock 0), th 1 (cCheckNo 0)]) _ (by decide)

/-- The same for a disable between two entries. -/
theorem reach_list_stopped_by_disable : ∃ s, Reach .real s ∧
    (s.writes == 1 && s.retDisable == some 1 && decide (s.procs 1 = .idle) && s.lock.isNone) = true :=
  witness .real ([issue, th 1 (cStart 0 0), th 1 (cLock 0), th 1 (cCheckOk 0), th 1 (cWrite 0), th 1 (cNext 0)] ++
    disableRun.tail ++ [th 1 (cLock 0), th 1 (cCheckNo 0)]) _ (by decide)

/-- A list whose later entries did not read the app again (only the first hold tests): the second entry writes after
a renewal has returned, on a token issued at the cut-off's second. INV-10 fails for lists (P-06). -/
theorem mutant_list_checks_once : ∃ s, Reach { Cfg.real with listRecheck := false } s ∧
    (s.writes == 2 && s.retCut == some 0 && decide (s.procs 1 = .cWrite 0)) = true :=
  witness _ ([issue, th 1 (cStart 0 0), th 1 (cLock 0), th 1 (cCheckOk 0), th 1 (cWrite 0), th 1 (cNext 0)] ++
    renewRun ++ [th 1 (cLockSkip 0), th 1 (cWrite 0)]) _ (by decide)

/-- Without the lock for changes: a change tests, a whole renewal runs, and the change then writes. INV-10 fails. -/
theorem mutant_no_lock : ∃ s, Reach { Cfg.real with lock := false } s ∧
    (s.writes == 1 && s.retCut == some 0 && decide (s.procs 1 = .cWrite 0)) = true :=
  witness _ ([issue, th 1 (cStart 0 0), th 1 (cLock 0), th 1 (cCheckOk 0)] ++ renewRun ++ [th 1 (cWrite 0)]) _ (by decide)

/-- Without the test before Loki: a push admitted before a disable sends its lines after it, though nothing was
written between its last step and the send. INV-11 fails. -/
theorem mutant_no_push_recheck : ∃ s, Reach { Cfg.real with pushRecheck := false } s ∧
    (decide (s.procs 1 = .pSend 0 1) && s.dbVer == 1 && s.db.disabled) = true :=
  witness _ [issue, th 1 (pStart 0 0), th 0 dStart, th 1 (pCheckOk 0)] _ (by decide)

/-- Without the conditional write: two renewals whose clock readings and writes cross move the cut-off back, from 1
to 0, in one step. INV-14 fails. -/
theorem mutant_cut_off_moves_back : ∃ s s', Reach { Cfg.real with cutMono := false } s ∧
    next { Cfg.real with cutMono := false } s (th 0 (rCut1 0 0)) = some s' ∧
    (s.db.cutOff == some 1 && s'.db.cutOff == some 0) = true :=
  witness2 _ [th 0 rStart, tick, th 1 rStart, th 1 (rCut1 1 1)] _ _ (by decide)

/-- Without the cut-off at enable: a disabled app comes back with no cut-off. INV-13 fails. -/
theorem mutant_enable_without_cut_off : ∃ s, Reach { Cfg.real with enableCut := false } s ∧
    (!s.db.disabled && s.db.cutOff == none && s.lastDisable == some 1 && s.tokens == [(0, 0)]) = true :=
  witness _ (disableRun ++ [th 1 eStart, th 1 (eLock 2 2), th 1 (eLoadOk 2 2), th 1 (eKcOk 2 2 true),
    th 1 (eCutSkip 2 2 true 0), th 1 (eCasOk 2 2 true 0)]) _ (by decide)

/-- Without the cut-off after Keycloak answered: a token issued on the old secret while the renewal waited for the
lock is admitted after the renewal has returned. INV-12 fails. -/
theorem mutant_no_final_cut_off : ∃ s, Reach { Cfg.real with finalCut := false } s ∧
    (decide (s.procs 1 = .cLock 1) && s.renewed == some 1 && s.tokens == [(1, 0)]) = true :=
  witness _ [th 0 rStart, th 0 (rCut1 0 0), th 0 rLock, tick, issue, th 0 (rKc true), th 0 (rCut2 1 1), th 1 (cStart 1 0)] _ (by decide)

/-! ## What the proofs rest on -/

#print axioms mutual_exclusion
#print axioms inv09
#print axioms inv10
#print axioms inv10_renewal
#print axioms inv10_enable
#print axioms inv10_disable
#print axioms inv10_returned
#print axioms inv10_disable_returned
#print axioms inv10_lock_free
#print axioms inv10_disable_written
#print axioms inv10_renewal_written
#print axioms inv11
#print axioms inv12
#print axioms inv12_time
#print axioms inv12_returned
#print axioms inv13
#print axioms inv13_old_tokens
#print axioms inv14
#print axioms reach_reenabled
#print axioms reach_change_after_renewal
#print axioms reach_change_after_disable_503
#print axioms reenable_admits_token_issued_after_cut_off
#print axioms x1_renewal_503_while_change_writes
#print axioms x11_disable_without_lock
#print axioms x11_disable_keycloak_fails
#print axioms x11_losing_enable_leaves_client_on
#print axioms x1_disable_503_while_change_writes
#print axioms rs2_renewal_without_lock_admits_token
#print axioms rs3_old_secret_still_works
#print axioms late_cut_off_write_admits_new_second
#print axioms reach_list_stopped_by_renewal
#print axioms reach_list_stopped_by_disable
#print axioms mutant_list_checks_once
#print axioms mutant_no_count
#print axioms mutant_no_recheck
#print axioms mutant_no_lock
#print axioms mutant_no_push_recheck
#print axioms mutant_cut_off_moves_back
#print axioms mutant_enable_without_cut_off
#print axioms mutant_no_final_cut_off

end Interleaving
