/-
  Names.lean: app names and titles as one space, with any number of registrations and updates at once.

  Every registration and every update that sets a title is a thread; every external call is one step; steps of
  different threads interleave freely. The comparison of names and titles is made twice, as the code makes it: once
  before anything is made (no lock), and again under the one lock shared by all apps (`names and titles`), where the
  comparison and the save are two separate steps (one read and one write in Postgres). A thread may fail at any step
  after Keycloak was changed (`rFail`, `uFail`), the clean-up may fail, and the process may die anywhere (`die`).

  Code modelled (file · function):
    app/modules/apps/application/services/registration_service.py · issue_token, register, _create,
      _require_own_name_and_title, _apply (the title's part), _save_titled, _undo, NAMES_AND_TITLES
    app/modules/apps/domain/published.py · Definition.require_own_title (`titleOk`), require_own_name and
      title_holder (`nameOk`), check_name (the predicate `resName`), Branding.check (the predicate `resTitle`)
    app/modules/apps/adapters/db_app_repo.py · names_and_titles (the list `apps`), save (`put`)
    app/modules/apps/adapters/db_token_repo.py · claim, release
    app/modules/apps/adapters/keycloak_identity.py · create, update, delete (only: is there a client, and which title
      does it show)
    app/platform/sql/locks.py · DbLocks.hold (one holder at a time; not being able to take it is `rFail`, `uFail`)

  Not here:
    - How `Branding.same_words` folds text (NFKC, one case, spaces dropped). A title is its folded form, a number;
      a name is a number too, and a title "is" a name when the numbers are equal. A valid name is lower-case ASCII
      without spaces, so folding leaves it as it is: two names fold alike only if they are the same name.
    - Which words are reserved: `resName` and `resTitle` are any two predicates.
    - The rest of a definition, the token's 24 hours, "one app per token", Keycloak refusing a second client of one
      name, and the gate: Registration.lean. The app's own lock around an update, the disabled flag and the cut-off:
      Interleaving.lean. Here two updates of one app may interleave, which the code does not allow: the theorems hold
      for more runs than the code has.
  Core Lean 4 only. No `sorry`, no axioms beyond Lean's own.
-/

namespace Names

set_option linter.unusedSimpArgs false
set_option linter.unusedVariables false

abbrev Name := Nat
/-- A title, folded as `Branding._folded` folds it. The folded form of the name `n` is `n`. -/
abbrev Key := Nat
abbrev Tok := Nat
abbrev Thread := Nat

/-- `names_and_titles()`: every app's name and title, as Postgres has them. -/
abbrev Apps := List (Name × Option Key)

/-- `Definition.require_own_title(apps)` passes: there is no title, or no other app has it as its name or its title. -/
def titleOk (apps : Apps) (n : Name) : Option Key → Bool
  | none => true
  | some k => apps.all (fun p => p.1 == n || (k != p.1 && p.2 != some k))

/-- `Definition.require_own_name(apps)` passes: `title_holder(name, apps)` is None, no other app's title is this name. -/
def nameOk (apps : Apps) (n : Name) : Bool := apps.all (fun p => p.1 == n || p.2 != some n)

/-- `apps.get(id) is not None`. -/
def known (apps : Apps) (n : Name) : Bool := apps.any (fun p => p.1 == n)

/-- `apps.save(app)`: the row of that name is written, new or over the old one. -/
def put (apps : Apps) (n : Name) (ti : Option Key) : Apps := (n, ti) :: apps.filter (fun p => p.1 != n)

structure TokRow where
  name : Name
  used : Bool
  deriving DecidableEq

/-- Where a request is. A registration carries its token, name and title; an update its app, the new title and the
title the app had when the update read it (`before`). -/
inductive Pc where
  | idle
  | dead
  | rClaimed (t : Tok) (n : Name) (ti : Option Key)   -- `tokens.claim` answered true
  | rChecked (t : Tok) (n : Name) (ti : Option Key)   -- the first comparison passed
  | rGot (t : Tok) (n : Name) (ti : Option Key)       -- `apps.get` found no app of that name
  | rMade (t : Tok) (n : Name) (ti : Option Key)      -- the Keycloak client and the store are made
  | rLocked (t : Tok) (n : Name) (ti : Option Key)    -- it holds the shared lock
  | rSaving (t : Tok) (n : Name) (ti : Option Key)    -- the comparison under the lock passed
  | rUndo (t : Tok) (n : Name) (ti : Option Key)      -- `_undo` is to delete the client
  | rRel (t : Tok) (n : Name) (ti : Option Key)       -- `tokens.release` is to run
  | uChecked (n : Name) (ti b : Option Key)           -- the first comparison passed
  | uMade (n : Name) (ti b : Option Key)              -- Keycloak has the new definition
  | uLocked (n : Name) (ti b : Option Key)
  | uSaving (n : Name) (ti b : Option Key)
  | uBack (n : Name) (ti b : Option Key)              -- Keycloak is to be given back the old definition
  deriving DecidableEq

/-- The steps a request takes while it holds the shared lock. -/
def holds : Pc → Bool
  | .rLocked .. | .rSaving .. | .uLocked .. | .uSaving .. => true
  | _ => false

structure State where
  /-- Postgres: the apps, with their titles. -/
  apps : Apps
  /-- Keycloak: is there a client of this name, and the title its sign-in page shows. -/
  kc : Name → Option (Option Key)
  /-- Postgres: registration tokens. -/
  tokens : Tok → Option TokRow
  /-- The shared lock `names and titles`: who holds it. -/
  lock : Option Thread
  procs : Thread → Pc

def init : State := ⟨[], fun _ => none, fun _ => none, none, fun _ => .idle⟩

/-- The safeguards. `real` has them all; each mutant drops one. -/
structure Cfg where
  /-- `Definition.check_name` refuses the name. -/
  resName : Name → Bool
  /-- `Branding.check` refuses the title: it is a name doorman keeps for itself. -/
  resTitle : Key → Bool
  /-- The comparison under the lock and the save are made while holding the shared lock. -/
  lock : Bool
  /-- Names and titles are compared again just before the save. -/
  recheck : Bool
  /-- A registration claims its token before it compares the name and title with other apps'. -/
  claimFirst : Bool

def Cfg.real (rn : Name → Bool) (rt : Key → Bool) : Cfg := ⟨rn, rt, true, true, true⟩

/-- `Branding.check`, the title's reserved words. -/
def titleValid (c : Cfg) : Option Key → Bool
  | none => true
  | some k => !c.resTitle k

def upd {α : Type} (f : Nat → α) (k : Nat) (v : α) : Nat → α := fun x => if x = k then v else f x

@[simp] theorem upd_same {α : Type} (f : Nat → α) (k : Nat) (v : α) : upd f k v k = v := by simp [upd]
theorem upd_other {α : Type} (f : Nat → α) {k x : Nat} (v : α) (h : x ≠ k) : upd f k v x = f x := by simp [upd, h]

def guard (p : Prop) [Decidable p] (r : State) : Option State := if p then some r else none

@[simp] theorem guard_eq_some {p : Prop} [Decidable p] {r r' : State} : guard p r = some r' ↔ p ∧ r = r' := by
  unfold guard; split <;> simp_all

/-- The shared lock is let go by `x`, if `x` holds it (leaving `with locks.hold(...)`, or its connection closing). -/
def rel (x : Thread) (s : State) : State := { s with lock := if s.lock = some x then none else s.lock }

inductive TAct where
  -- REGISTER
  | claim (t : Tok) (n : Name) (ti : Option Key) (row : TokRow)  -- `definition.check`, then `tokens.claim`
  | rProbe (n : Name) (ti : Option Key)        -- only without `claimFirst`: the comparison refuses, with no token
  | rCmpOk (t : Tok) (n : Name) (ti : Option Key)     -- `_require_own_name_and_title`, before anything is made
  | rCmpNo (t : Tok) (n : Name) (ti : Option Key)     -- RG-10, first time
  | rGetFree (t : Tok) (n : Name) (ti : Option Key)
  | rGetTaken (t : Tok) (n : Name) (ti : Option Key)  -- RG-3
  | rKc (t : Tok) (n : Name) (ti : Option Key)        -- `identity.create`, then `models.create`
  | rKcNo (t : Tok) (n : Name) (ti : Option Key)      -- RG-4, RG-5: no client made, or made and removed again
  | rKcLost (t : Tok) (n : Name) (ti : Option Key)    -- A7: the client is made and doorman is told it failed
  | rLock (t : Tok) (n : Name) (ti : Option Key)      -- `locks.hold(NAMES_AND_TITLES)`
  | rCmpOk2 (t : Tok) (n : Name) (ti : Option Key)    -- the comparison under the lock
  | rCmpNo2 (t : Tok) (n : Name) (ti : Option Key)    -- RG-10, under the lock
  | rSave (t : Tok) (n : Name) (ti : Option Key)      -- `apps.save`, and the lock is let go
  | rFail (t : Tok) (n : Name) (ti : Option Key)      -- OpenFGA fails, the lock cannot be had, or Postgres fails
  | rUndoOk (t : Tok) (n : Name) (ti : Option Key)
  | rUndoFail (t : Tok) (n : Name) (ti : Option Key)  -- RG-8
  | rRelease (t : Tok) (n : Name) (ti : Option Key)
  | rReleaseFail (t : Tok) (n : Name) (ti : Option Key)
  -- UPDATE
  | uStart (n : Name) (ti b : Option Key)             -- `apps.get`, `definition.check`, `require_own_title`
  | uKc (n : Name) (ti b : Option Key)                -- `models.replace`, `identity.update`
  | uKcFail (n : Name) (ti b : Option Key) (eff : Bool)  -- Keycloak fails, having changed the client (`eff`) or not
  | uSavePlain (n : Name) (b : Option Key)            -- no title: saved without the shared lock
  | uLock (n : Name) (ti b : Option Key)
  | uCmpOk2 (n : Name) (ti b : Option Key)
  | uCmpNo2 (n : Name) (ti b : Option Key)            -- UP-13, under the lock
  | uSave (n : Name) (ti b : Option Key)
  | uFail (n : Name) (ti b : Option Key)              -- the lock cannot be had, or Postgres fails
  | uBackOk (n : Name) (ti b : Option Key)            -- `identity.update(client, before)`
  | uBackFail (n : Name) (ti b : Option Key)
  | die

inductive Act where
  | issue (t : Tok) (n : Name)     -- `issue_token`
  | th (x : Thread) (a : TAct)

def next (c : Cfg) (s : State) : Act → Option State
  -- `issue_token`: `check_name`, no app of that name, no other app holds the name as its title.
  | .issue t n => guard (s.tokens t = none ∧ c.resName n = false ∧ known s.apps n = false ∧ nameOk s.apps n = true)
      { s with tokens := upd s.tokens t (some ⟨n, false⟩) }
  | .th x a =>
    match a with
    | .claim t n ti row =>
      guard (s.procs x = .idle ∧ s.tokens t = some row ∧ row.name = n ∧ row.used = false ∧ c.resName n = false ∧
          titleValid c ti = true)
        { s with tokens := upd s.tokens t (some { row with used := true }), procs := upd s.procs x (.rClaimed t n ti) }
    | .rProbe n ti =>
      guard (s.procs x = .idle ∧ c.claimFirst = false ∧ c.resName n = false ∧ titleValid c ti = true ∧
          ¬ (titleOk s.apps n ti = true ∧ nameOk s.apps n = true)) s
    | .rCmpOk t n ti => guard (s.procs x = .rClaimed t n ti ∧ titleOk s.apps n ti = true ∧ nameOk s.apps n = true)
        { s with procs := upd s.procs x (.rChecked t n ti) }
    | .rCmpNo t n ti => guard (s.procs x = .rClaimed t n ti ∧ ¬ (titleOk s.apps n ti = true ∧ nameOk s.apps n = true))
        { s with procs := upd s.procs x (.rRel t n ti) }
    | .rGetFree t n ti => guard (s.procs x = .rChecked t n ti ∧ known s.apps n = false) { s with procs := upd s.procs x (.rGot t n ti) }
    | .rGetTaken t n ti => guard (s.procs x = .rChecked t n ti ∧ known s.apps n = true) { s with procs := upd s.procs x (.rRel t n ti) }
    -- From here Keycloak shows the new client's title.
    | .rKc t n ti => guard (s.procs x = .rGot t n ti ∧ s.kc n = none)
        { s with kc := upd s.kc n (some ti), procs := upd s.procs x (.rMade t n ti) }
    | .rKcNo t n ti => guard (s.procs x = .rGot t n ti) { s with procs := upd s.procs x (.rRel t n ti) }
    | .rKcLost t n ti => guard (s.procs x = .rGot t n ti ∧ s.kc n = none)
        { s with kc := upd s.kc n (some ti), procs := upd s.procs x (.rRel t n ti) }
    | .rLock t n ti => guard (s.procs x = .rMade t n ti ∧ (c.lock = true → s.lock = none))
        { s with lock := if c.lock then some x else s.lock, procs := upd s.procs x (.rLocked t n ti) }
    | .rCmpOk2 t n ti =>
      guard (s.procs x = .rLocked t n ti ∧ (c.recheck = true → titleOk s.apps n ti = true ∧ nameOk s.apps n = true))
        { s with procs := upd s.procs x (.rSaving t n ti) }
    | .rCmpNo2 t n ti =>
      guard (s.procs x = .rLocked t n ti ∧ c.recheck = true ∧ ¬ (titleOk s.apps n ti = true ∧ nameOk s.apps n = true))
        (rel x { s with procs := upd s.procs x (.rUndo t n ti) })
    | .rSave t n ti => guard (s.procs x = .rSaving t n ti)
        (rel x { s with apps := put s.apps n ti, procs := upd s.procs x .idle })
    | .rFail t n ti => guard (s.procs x = .rMade t n ti ∨ s.procs x = .rLocked t n ti ∨ s.procs x = .rSaving t n ti)
        (rel x { s with procs := upd s.procs x (.rUndo t n ti) })
    | .rUndoOk t n ti => guard (s.procs x = .rUndo t n ti) { s with kc := upd s.kc n none, procs := upd s.procs x (.rRel t n ti) }
    | .rUndoFail t n ti => guard (s.procs x = .rUndo t n ti) { s with procs := upd s.procs x (.rRel t n ti) }
    | .rRelease t n ti => guard (s.procs x = .rRel t n ti)
        { s with tokens := upd s.tokens t ((s.tokens t).map (fun r => { r with used := false })), procs := upd s.procs x .idle }
    | .rReleaseFail t n ti => guard (s.procs x = .rRel t n ti) { s with procs := upd s.procs x .idle }
    -- An update, by a registered app, of its own definition: the name stays (`require_same_name`).
    | .uStart n ti b => guard (s.procs x = .idle ∧ (n, b) ∈ s.apps ∧ titleValid c ti = true ∧ titleOk s.apps n ti = true)
        { s with procs := upd s.procs x (.uChecked n ti b) }
    -- From here Keycloak shows the new title.
    | .uKc n ti b => guard (s.procs x = .uChecked n ti b) { s with kc := upd s.kc n (some ti), procs := upd s.procs x (.uMade n ti b) }
    | .uKcFail n ti b eff => guard (s.procs x = .uChecked n ti b)
        { s with kc := if eff then upd s.kc n (some ti) else s.kc, procs := upd s.procs x .idle }
    | .uSavePlain n b => guard (s.procs x = .uMade n none b) { s with apps := put s.apps n none, procs := upd s.procs x .idle }
    | .uLock n ti b => guard (s.procs x = .uMade n ti b ∧ ti ≠ none ∧ (c.lock = true → s.lock = none))
        { s with lock := if c.lock then some x else s.lock, procs := upd s.procs x (.uLocked n ti b) }
    | .uCmpOk2 n ti b => guard (s.procs x = .uLocked n ti b ∧ (c.recheck = true → titleOk s.apps n ti = true))
        { s with procs := upd s.procs x (.uSaving n ti b) }
    | .uCmpNo2 n ti b => guard (s.procs x = .uLocked n ti b ∧ c.recheck = true ∧ titleOk s.apps n ti = false)
        (rel x { s with procs := upd s.procs x (.uBack n ti b) })
    | .uSave n ti b => guard (s.procs x = .uSaving n ti b)
        (rel x { s with apps := put s.apps n ti, procs := upd s.procs x .idle })
    | .uFail n ti b => guard (s.procs x = .uMade n ti b ∨ s.procs x = .uLocked n ti b ∨ s.procs x = .uSaving n ti b)
        (rel x { s with procs := upd s.procs x (.uBack n ti b) })
    | .uBackOk n ti b => guard (s.procs x = .uBack n ti b) { s with kc := upd s.kc n (some b), procs := upd s.procs x .idle }
    | .uBackFail n ti b => guard (s.procs x = .uBack n ti b) { s with procs := upd s.procs x .idle }
    -- The process dies: the lock's connection closes.
    | .die => some (rel x { s with procs := upd s.procs x .dead })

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

/-! ## The comparison and the save, as plain facts about lists -/

theorem titleOk_some {apps : Apps} {n : Name} {k : Key} :
    titleOk apps n (some k) = true ↔ ∀ p, p ∈ apps → p.1 ≠ n → k ≠ p.1 ∧ p.2 ≠ some k := by
  simp only [titleOk, List.all_eq_true, Bool.or_eq_true, Bool.and_eq_true, beq_iff_eq, bne_iff_ne]
  constructor
  · intro h p hp hn
    rcases h p hp with e | e
    · exact absurd e hn
    · exact e
  · intro h p hp
    by_cases e : p.1 = n
    · exact Or.inl e
    · exact Or.inr (h p hp e)

theorem nameOk_iff {apps : Apps} {n : Name} : nameOk apps n = true ↔ ∀ p, p ∈ apps → p.1 ≠ n → p.2 ≠ some n := by
  simp only [nameOk, List.all_eq_true, Bool.or_eq_true, beq_iff_eq, bne_iff_ne]
  constructor
  · intro h p hp hn
    rcases h p hp with e | e
    · exact absurd e hn
    · exact e
  · intro h p hp
    by_cases e : p.1 = n
    · exact Or.inl e
    · exact Or.inr (h p hp e)

theorem known_iff {apps : Apps} {n : Name} : known apps n = true ↔ ∃ b, (n, b) ∈ apps := by
  simp only [known, List.any_eq_true, beq_iff_eq]
  constructor
  · rintro ⟨p, hp, e⟩; exact ⟨p.2, by rw [← e]; exact hp⟩
  · rintro ⟨b, hb⟩; exact ⟨(n, b), hb, rfl⟩

theorem mem_put {apps : Apps} {n : Name} {ti : Option Key} {p : Name × Option Key} :
    p ∈ put apps n ti ↔ p = (n, ti) ∨ (p ∈ apps ∧ p.1 ≠ n) := by
  simp [put, List.mem_filter]

/-- No two apps share a title, and no app's title is another app's name. -/
def Good (apps : Apps) : Prop :=
  ∀ p, p ∈ apps → ∀ q, q ∈ apps → p.1 ≠ q.1 → p.2 ≠ some q.1 ∧ ∀ k, p.2 = some k → q.2 ≠ some k

/-- One row for each name. -/
def Uniq (apps : Apps) : Prop := ∀ p, p ∈ apps → ∀ q, q ∈ apps → p.1 = q.1 → p = q

theorem uniq_put {apps : Apps} (n : Name) (ti : Option Key) (h : Uniq apps) : Uniq (put apps n ti) := by
  intro p hp q hq e
  rcases mem_put.mp hp with rfl | ⟨hp1, hp2⟩ <;> rcases mem_put.mp hq with rfl | ⟨hq1, hq2⟩
  · rfl
  · exact absurd e.symm hq2
  · exact absurd e hp2
  · exact h p hp1 q hq1 e

/-- Saving an app whose title and name passed the comparison keeps `Good`. An app that is already there need not
pass the comparison of its name: `Good` already says no other app's title is that name. -/
theorem good_put {apps : Apps} {n : Name} {ti : Option Key} (h : Good apps) (ht : titleOk apps n ti = true)
    (hn : nameOk apps n = true ∨ known apps n = true) : Good (put apps n ti) := by
  have hname : ∀ q, q ∈ apps → q.1 ≠ n → q.2 ≠ some n := by
    rcases hn with hn | hn
    · exact nameOk_iff.mp hn
    · obtain ⟨b, hb⟩ := known_iff.mp hn
      intro q hq hne
      exact (h q hq (n, b) hb hne).1
  intro p hp q hq hne
  rcases mem_put.mp hp with rfl | ⟨hp1, hp2⟩ <;> rcases mem_put.mp hq with rfl | ⟨hq1, hq2⟩
  · exact absurd rfl hne
  · cases ti with
    | none => simp
    | some k =>
      have := titleOk_some.mp ht q hq1 hq2
      refine ⟨?_, ?_⟩
      · simp; exact this.1
      · intro k' e; simp at e; subst e; exact this.2
  · refine ⟨hname p hp1 hp2, ?_⟩
    intro k e
    cases ti with
    | none => simp
    | some k' =>
      have := titleOk_some.mp ht p hp1 hp2
      simp; intro e'; subst e'; exact this.2 e
  · exact h p hp1 q hq1 hne

/-- An update without a title, saved by another request, does not spoil a comparison that passed. -/
theorem titleOk_put_none {apps : Apps} {n m : Name} {ti : Option Key} (h : titleOk apps n ti = true)
    (hm : known apps m = true) : titleOk (put apps m none) n ti = true := by
  cases ti with
  | none => rfl
  | some k =>
    rw [titleOk_some] at h ⊢
    intro p hp hne
    rcases mem_put.mp hp with rfl | ⟨hp1, _⟩
    · obtain ⟨b, hb⟩ := known_iff.mp hm
      exact ⟨(h (m, b) hb hne).1, by simp⟩
    · exact h p hp1 hne

theorem nameOk_put_none {apps : Apps} {n m : Name} (h : nameOk apps n = true) : nameOk (put apps m none) n = true := by
  rw [nameOk_iff] at h ⊢
  intro p hp hne
  rcases mem_put.mp hp with rfl | ⟨hp1, _⟩
  · simp
  · exact h p hp1 hne

theorem known_put {apps : Apps} {n m : Name} {ti : Option Key} (h : known apps n = true) : known (put apps m ti) n = true := by
  obtain ⟨b, hb⟩ := known_iff.mp h
  rw [known_iff]
  by_cases e : n = m
  · subst e; exact ⟨ti, mem_put.mpr (Or.inl rfl)⟩
  · exact ⟨b, mem_put.mpr (Or.inr ⟨hb, e⟩)⟩

/-! ## What holds in every reachable state -/

/-- The app an update is for. -/
def updApp : Pc → Option Name
  | .uChecked n .. | .uMade n .. | .uLocked n .. | .uSaving n .. | .uBack n .. => some n
  | _ => none

/-- The title an update or a registration would save. -/
def titleOf : Pc → Option (Option Key)
  | .rClaimed _ _ ti | .rChecked _ _ ti | .rGot _ _ ti | .rMade _ _ ti | .rLocked _ _ ti | .rSaving _ _ ti
  | .rUndo _ _ ti | .rRel _ _ ti => some ti
  | .uChecked _ ti _ | .uMade _ ti _ | .uLocked _ ti _ | .uSaving _ ti _ | .uBack _ ti _ => some ti
  | _ => none

/-- The token and the name of a registration in progress. -/
def regOf : Pc → Option (Tok × Name)
  | .rClaimed t n _ | .rChecked t n _ | .rGot t n _ | .rMade t n _ | .rLocked t n _ | .rSaving t n _
  | .rUndo t n _ | .rRel t n _ => some (t, n)
  | _ => none

structure Inv (c : Cfg) (s : State) : Prop where
  good : Good s.apps
  uniq : Uniq s.apps
  /-- No app has a reserved name or a reserved title. -/
  plain : ∀ p, p ∈ s.apps → c.resName p.1 = false ∧ titleValid c p.2 = true
  /-- The shared lock has one holder at a time. -/
  locked : ∀ x, holds (s.procs x) = true → s.lock = some x
  /-- Between the comparison under the lock and the save, the comparison still holds. -/
  rsave : ∀ x t n ti, s.procs x = .rSaving t n ti → titleOk s.apps n ti = true ∧ nameOk s.apps n = true
  usave : ∀ x n ti b, s.procs x = .uSaving n ti b → titleOk s.apps n ti = true
  /-- An update is of an app that exists. -/
  uapp : ∀ x n, updApp (s.procs x) = some n → known s.apps n = true
  /-- What a request would save was checked by `Definition.check`. -/
  valid : ∀ x ti, titleOf (s.procs x) = some ti → titleValid c ti = true
  /-- A registration in progress holds a token issued for its name, and its name is not reserved. -/
  reg : ∀ x t n, regOf (s.procs x) = some (t, n) → c.resName n = false ∧ ∃ row, s.tokens t = some row ∧ row.name = n

theorem inv_init (c : Cfg) : Inv c init := by
  constructor <;> simp [init, Good, Uniq, holds, updApp, titleOf, regOf]

/-- A step of request `x` that leaves the apps as they are keeps `Inv`, if the new place of `x` is in order. -/
theorem inv_frame {c : Cfg} {s : State} (I : Inv c s) (x : Thread) (pc' : Pc) (s' : State)
    (happs : s'.apps = s.apps) (hprocs : s'.procs = upd s.procs x pc')
    (hl1 : holds pc' = true → s'.lock = some x) (hl2 : ∀ y, y ≠ x → s.lock = some y → s'.lock = some y)
    (hrs : ∀ t n ti, pc' = .rSaving t n ti → titleOk s.apps n ti = true ∧ nameOk s.apps n = true)
    (hus : ∀ n ti b, pc' = .uSaving n ti b → titleOk s.apps n ti = true)
    (hua : ∀ n, updApp pc' = some n → known s.apps n = true)
    (hv : ∀ ti, titleOf pc' = some ti → titleValid c ti = true)
    (hr : ∀ t n, regOf pc' = some (t, n) → c.resName n = false ∧ ∃ row, s'.tokens t = some row ∧ row.name = n)
    (htok : ∀ t row, s.tokens t = some row → ∃ row', s'.tokens t = some row' ∧ row'.name = row.name) : Inv c s' := by
  obtain ⟨G, U, P, L, RS, US, UA, V, R⟩ := I
  refine ⟨happs ▸ G, happs ▸ U, happs ▸ P, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · intro y hy
    rw [hprocs] at hy
    by_cases e : y = x
    · subst e; exact hl1 (by simpa using hy)
    · exact hl2 y e (L y (by simpa [upd, e] using hy))
  · intro y t n ti hy
    rw [hprocs] at hy; rw [happs]
    by_cases e : y = x
    · subst e; exact hrs t n ti (by simpa using hy)
    · exact RS y t n ti (by simpa [upd, e] using hy)
  · intro y n ti b hy
    rw [hprocs] at hy; rw [happs]
    by_cases e : y = x
    · subst e; exact hus n ti b (by simpa using hy)
    · exact US y n ti b (by simpa [upd, e] using hy)
  · intro y n hy
    rw [hprocs] at hy; rw [happs]
    by_cases e : y = x
    · subst e; exact hua n (by simpa using hy)
    · exact UA y n (by simpa [upd, e] using hy)
  · intro y ti hy
    rw [hprocs] at hy
    by_cases e : y = x
    · subst e; exact hv ti (by simpa using hy)
    · exact V y ti (by simpa [upd, e] using hy)
  · intro y t n hy
    rw [hprocs] at hy
    by_cases e : y = x
    · subst e; exact hr t n (by simpa using hy)
    · obtain ⟨h1, row, h2, h3⟩ := R y t n (by simpa [upd, e] using hy)
      obtain ⟨row', h4, h5⟩ := htok t row h2
      exact ⟨h1, row', h4, h5 ▸ h3⟩

set_option maxHeartbeats 4000000 in
theorem inv_step {rn : Name → Bool} {rt : Key → Bool} {s s' : State} {a : Act} (I : Inv (.real rn rt) s)
    (h : next (.real rn rt) s a = some s') : Inv (.real rn rt) s' := by
  have I0 := I
  obtain ⟨G, U, P, L, RS, US, UA, V, R⟩ := I
  cases a with
  | issue t n =>
    simp only [next, guard_eq_some] at h
    obtain ⟨hg, rfl⟩ := h
    refine ⟨G, U, P, L, RS, US, UA, V, ?_⟩
    intro y t' n' hh
    obtain ⟨h1, row, h2, h3⟩ := R y t' n' hh
    refine ⟨h1, row, ?_, h3⟩
    by_cases e : t' = t
    · subst e; simp [hg.1] at h2
    · simp [upd, e, h2]
  | th x a =>
    have Lx := L x
    have RSx := RS x
    have USx := US x
    have UAx := UA x
    have Vx := V x
    have Rx := R x
    cases a
    case die =>
      simp only [next, Option.some.injEq] at h
      subst h
      refine inv_frame I0 x .dead _ rfl rfl ?_ ?_ ?_ ?_ ?_ ?_ ?_ ?_ <;>
        (clear I0 G U P L RS US UA V R; simp_all [rel, holds, updApp, titleOf, regOf])
    case claim t n ti row =>
      simp only [next, guard_eq_some] at h
      obtain ⟨hg, rfl⟩ := h
      refine inv_frame I0 x (.rClaimed t n ti) _ rfl rfl ?_ ?_ ?_ ?_ ?_ ?_ ?_ ?_
      · simp [holds]
      · intro y _ hy; exact hy
      · simp
      · simp
      · simp [updApp]
      · simp [titleOf]; exact hg.2.2.2.2.2
      · simp [regOf]; exact ⟨hg.2.2.2.2.1, hg.2.2.1⟩
      · intro t' row' h'
        by_cases e : t' = t
        · subst e; rw [hg.2.1] at h'; cases h'; exact ⟨⟨row.name, true⟩, by simp, rfl⟩
        · exact ⟨row', by simp [upd, e, h'], rfl⟩
    case rRelease t n ti =>
      simp only [next, guard_eq_some] at h
      obtain ⟨hg, rfl⟩ := h
      refine inv_frame I0 x .idle _ rfl rfl ?_ ?_ ?_ ?_ ?_ ?_ ?_ ?_
      · simp [holds]
      · intro y _ hy; exact hy
      · simp
      · simp
      · simp [updApp]
      · simp [titleOf]
      · simp [regOf]
      · intro t' row' h'
        by_cases e : t' = t
        · subst e; exact ⟨⟨row'.name, false⟩, by simp [h'], rfl⟩
        · exact ⟨row', by simp [upd, e, h'], rfl⟩
    -- The three saves change the apps.
    case rSave t n ti =>
      simp only [next, guard_eq_some] at h
      obtain ⟨hg, rfl⟩ := h
      have hlx := L x (by simp [hg, holds])
      obtain ⟨ht, hn⟩ := RS x t n ti hg
      have hv := V x ti (by simp [hg, titleOf])
      have hr := (R x t n (by simp [hg, regOf])).1
      refine ⟨good_put G ht (Or.inl hn), uniq_put n ti U, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
      · intro p hp
        rcases mem_put.mp hp with rfl | ⟨hp1, _⟩
        · exact ⟨hr, hv⟩
        · exact P p hp1
      · intro y hy
        by_cases e : y = x
        · subst e; simp [rel, upd, holds] at hy
        · have hy' : holds (s.procs y) = true := by simpa [rel, upd, e] using hy
          have := L y hy'
          rw [hlx] at this; simp at this; exact absurd this.symm e
      · intro y t' n' ti' hy
        by_cases e : y = x
        · subst e; simp [rel, upd] at hy
        · have hy' : s.procs y = .rSaving t' n' ti' := by simpa [rel, upd, e] using hy
          have := L y (by simp [hy', holds])
          rw [hlx] at this; simp at this; exact absurd this.symm e
      · intro y n' ti' b hy
        by_cases e : y = x
        · subst e; simp [rel, upd] at hy
        · have hy' : s.procs y = .uSaving n' ti' b := by simpa [rel, upd, e] using hy
          have := L y (by simp [hy', holds])
          rw [hlx] at this; simp at this; exact absurd this.symm e
      · intro y n' hy
        by_cases e : y = x
        · subst e; simp [rel, upd, updApp] at hy
        · exact known_put (UA y n' (by simpa [rel, upd, e] using hy))
      · intro y ti' hy
        by_cases e : y = x
        · subst e; simp [rel, upd, titleOf] at hy
        · exact V y ti' (by simpa [rel, upd, e] using hy)
      · intro y t' n' hy
        by_cases e : y = x
        · subst e; simp [rel, upd, regOf] at hy
        · exact R y t' n' (by simpa [rel, upd, e] using hy)
    case uSave n ti b =>
      simp only [next, guard_eq_some] at h
      obtain ⟨hg, rfl⟩ := h
      have hlx := L x (by simp [hg, holds])
      have ht := US x n ti b hg
      have hv := V x ti (by simp [hg, titleOf])
      have hk := UA x n (by simp [hg, updApp])
      refine ⟨good_put G ht (Or.inr hk), uniq_put n ti U, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
      · intro p hp
        rcases mem_put.mp hp with rfl | ⟨hp1, _⟩
        · obtain ⟨b', hb'⟩ := known_iff.mp hk
          exact ⟨(P _ hb').1, hv⟩
        · exact P p hp1
      · intro y hy
        by_cases e : y = x
        · subst e; simp [rel, upd, holds] at hy
        · have hy' : holds (s.procs y) = true := by simpa [rel, upd, e] using hy
          have := L y hy'
          rw [hlx] at this; simp at this; exact absurd this.symm e
      · intro y t' n' ti' hy
        by_cases e : y = x
        · subst e; simp [rel, upd] at hy
        · have hy' : s.procs y = .rSaving t' n' ti' := by simpa [rel, upd, e] using hy
          have := L y (by simp [hy', holds])
          rw [hlx] at this; simp at this; exact absurd this.symm e
      · intro y n' ti' b' hy
        by_cases e : y = x
        · subst e; simp [rel, upd] at hy
        · have hy' : s.procs y = .uSaving n' ti' b' := by simpa [rel, upd, e] using hy
          have := L y (by simp [hy', holds])
          rw [hlx] at this; simp at this; exact absurd this.symm e
      · intro y n' hy
        by_cases e : y = x
        · subst e; simp [rel, upd, updApp] at hy
        · exact known_put (UA y n' (by simpa [rel, upd, e] using hy))
      · intro y ti' hy
        by_cases e : y = x
        · subst e; simp [rel, upd, titleOf] at hy
        · exact V y ti' (by simpa [rel, upd, e] using hy)
      · intro y t' n' hy
        by_cases e : y = x
        · subst e; simp [rel, upd, regOf] at hy
        · exact R y t' n' (by simpa [rel, upd, e] using hy)
    case uSavePlain n b =>
      simp only [next, guard_eq_some] at h
      obtain ⟨hg, rfl⟩ := h
      have hk := UA x n (by simp [hg, updApp])
      refine ⟨good_put G rfl (Or.inr hk), uniq_put n none U, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
      · intro p hp
        rcases mem_put.mp hp with rfl | ⟨hp1, _⟩
        · obtain ⟨b', hb'⟩ := known_iff.mp hk
          exact ⟨(P _ hb').1, rfl⟩
        · exact P p hp1
      · intro y hy
        by_cases e : y = x
        · subst e; simp [upd, holds] at hy
        · exact L y (by simpa [upd, e] using hy)
      · intro y t' n' ti' hy
        by_cases e : y = x
        · subst e; simp [upd] at hy
        · obtain ⟨h1, h2⟩ := RS y t' n' ti' (by simpa [upd, e] using hy)
          exact ⟨titleOk_put_none h1 hk, nameOk_put_none h2⟩
      · intro y n' ti' b' hy
        by_cases e : y = x
        · subst e; simp [upd] at hy
        · exact titleOk_put_none (US y n' ti' b' (by simpa [upd, e] using hy)) hk
      · intro y n' hy
        by_cases e : y = x
        · subst e; simp [upd, updApp] at hy
        · exact known_put (UA y n' (by simpa [upd, e] using hy))
      · intro y ti' hy
        by_cases e : y = x
        · subst e; simp [upd, titleOf] at hy
        · exact V y ti' (by simpa [upd, e] using hy)
      · intro y t' n' hy
        by_cases e : y = x
        · subst e; simp [upd, regOf] at hy
        · exact R y t' n' (by simpa [upd, e] using hy)
    -- Never taken with the token claimed first.
    case rProbe n ti =>
      simp [next, guard, Cfg.real] at h
    -- A failure between the Keycloak call and the save, from any of three places.
    case rFail t n ti =>
      simp only [next, guard_eq_some] at h
      obtain ⟨hg, rfl⟩ := h
      rcases hg with hg | hg | hg <;>
      refine inv_frame I0 x _ _ rfl rfl ?_ ?_ ?_ ?_ ?_ ?_ ?_ (fun t row h' => ⟨row, h', rfl⟩) <;>
        (clear I0 G U P L RS US UA V R; simp_all [Cfg.real, rel, holds, updApp, titleOf, regOf]) <;>
        (try (intro y h1 h2; exact h1 h2.symm))
    case uFail n ti b =>
      simp only [next, guard_eq_some] at h
      obtain ⟨hg, rfl⟩ := h
      rcases hg with hg | hg | hg <;>
      refine inv_frame I0 x _ _ rfl rfl ?_ ?_ ?_ ?_ ?_ ?_ ?_ (fun t row h' => ⟨row, h', rfl⟩) <;>
        (clear I0 G U P L RS US UA V R; simp_all [Cfg.real, rel, holds, updApp, titleOf, regOf]) <;>
        (try (intro y h1 h2; exact h1 h2.symm))
    -- Every other step leaves the apps and the tokens as they are.
    all_goals
      simp only [next, guard_eq_some] at h
      obtain ⟨hg, rfl⟩ := h
      refine inv_frame I0 x _ _ rfl rfl ?_ ?_ ?_ ?_ ?_ ?_ ?_ (fun t row h' => ⟨row, h', rfl⟩) <;>
        (clear I0 G U P L RS US UA V R; simp_all [Cfg.real, rel, holds, updApp, titleOf, regOf]) <;>
        (try (intro y h1 h2; exact h1 h2.symm)) <;>
        (try (exact known_iff.mpr ⟨_, hg.2.1⟩))

theorem inv {rn : Name → Bool} {rt : Key → Bool} {s : State} (h : Reach (.real rn rt) s) : Inv (.real rn rt) s := by
  induction h with
  | init => exact inv_init _
  | step a _ hn ih => exact inv_step ih hn

/-! ## The theorems, one per rule -/

/-- **P-17, INV-28 (titles).** In every reachable state, whatever registrations and updates ran at once and wherever
they failed or died: two different apps never have the same title, and no app's title is another app's name (so a
new app's name is never another app's title either). -/
theorem p17 {rn : Name → Bool} {rt : Key → Bool} {s : State} (h : Reach (.real rn rt) s)
    {n m : Name} {tn tm : Option Key} (hn : (n, tn) ∈ s.apps) (hm : (m, tm) ∈ s.apps) (hne : n ≠ m) :
    tn ≠ some m ∧ tm ≠ some n ∧ ∀ k, tn = some k → tm ≠ some k :=
  ⟨((inv h).good _ hn _ hm hne).1, ((inv h).good _ hm _ hn (Ne.symm hne)).1, ((inv h).good _ hn _ hm hne).2⟩

/-- **P-17, INV-28.** An app has one row, so one title; its name is not reserved and its title is not a name doorman
keeps for itself. -/
theorem p17_one_title {rn : Name → Bool} {rt : Key → Bool} {s : State} (h : Reach (.real rn rt) s)
    {n : Name} {t1 t2 : Option Key} (h1 : (n, t1) ∈ s.apps) (h2 : (n, t2) ∈ s.apps) : t1 = t2 := by
  have := (inv h).uniq _ h1 _ h2 rfl
  exact (Prod.mk.inj this).2

theorem p17_not_reserved {rn : Name → Bool} {rt : Key → Bool} {s : State} (h : Reach (.real rn rt) s)
    {n : Name} {k : Key} (hn : (n, some k) ∈ s.apps) : rn n = false ∧ rt k = false := by
  have := (inv h).plain _ hn
  simpa [Cfg.real, titleValid] using this

/-- Which steps write an app's row. -/
def isSave : TAct → Bool
  | .rSave .. | .uSave .. | .uSavePlain .. => true
  | _ => false

/-- **P-13 (the part held here), P-17.** Only a save writes an app's row: an update or a registration that is refused,
fails or dies before its save leaves every app's stored name and title as they were, so a failed update is never
read back. -/
theorem only_a_save_writes {c : Cfg} {s s' : State} {x : Thread} {a : TAct} (h : next c s (.th x a) = some s')
    (hs : isSave a = false) : s'.apps = s.apps := by
  cases a <;> simp [isSave] at hs <;>
    (first | (simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; (try split) <;> rfl)
           | (simp only [next, Option.some.injEq] at h; subst h; rfl))

/-- **P-17, how it holds at once.** A save of an app with a title is made by the request that holds the shared lock,
and what it saves passed the comparison under that hold and still passes it: no other app has that title as its
name or its title. (A save without a title takes no lock: `untitled_update_takes_no_lock`.) -/
theorem p17_saved_under_the_lock {rn : Name → Bool} {rt : Key → Bool} {s s' : State} {x : Thread} {n : Name} {k b : Option Key}
    (h : Reach (.real rn rt) s) (hn : next (.real rn rt) s (.th x (.uSave n k b)) = some s') :
    s.lock = some x ∧ titleOk s.apps n k = true ∧ s'.lock = none := by
  have I := inv h
  simp only [next, guard_eq_some] at hn
  obtain ⟨hg, rfl⟩ := hn
  have hl := I.locked x (by simp [hg, holds])
  exact ⟨hl, I.usave x n k b hg, by simp [rel, hl]⟩

/-- **P-14, P-17, INV-28.** The same for a registration, which also compares its name: when the app is saved, under
the shared lock, no other app's title is its name, and its title is no other app's name or title. A title set after
the token was issued is therefore still found. -/
theorem p17_registered_under_the_lock {rn : Name → Bool} {rt : Key → Bool} {s s' : State} {x : Thread} {t : Tok} {n : Name}
    {k : Option Key} (h : Reach (.real rn rt) s) (hn : next (.real rn rt) s (.th x (.rSave t n k)) = some s') :
    s.lock = some x ∧ titleOk s.apps n k = true ∧ nameOk s.apps n = true ∧ s'.lock = none := by
  have I := inv h
  simp only [next, guard_eq_some] at hn
  obtain ⟨hg, rfl⟩ := hn
  have hl := I.locked x (by simp [hg, holds])
  obtain ⟨h1, h2⟩ := I.rsave x t n k hg
  exact ⟨hl, h1, h2, by simp [rel, hl]⟩

/-- The shared lock has one holder. -/
theorem mutual_exclusion {rn : Name → Bool} {rt : Key → Bool} {s : State} (h : Reach (.real rn rt) s) {x y : Thread}
    (hx : holds (s.procs x) = true) (hy : holds (s.procs y) = true) : x = y := by
  have h1 := (inv h).locked x hx
  have h2 := (inv h).locked y hy
  rw [h1] at h2; exact Option.some.inj h2

/-- **P-17: no Keycloak call is made under the shared lock.** A step taken by the request that holds it leaves
Keycloak as it is. -/
theorem nothing_slow_under_the_lock {c : Cfg} {s s' : State} {x : Thread} {a : TAct} (hh : holds (s.procs x) = true)
    (h : next c s (.th x a) = some s') : s'.kc = s.kc := by
  cases a <;>
    (first | (simp only [next, guard_eq_some] at h; obtain ⟨hg, rfl⟩ := h; simp_all [holds, rel])
           | (simp only [next, Option.some.injEq] at h; subst h; rfl))

/-- **P-17: a clash found under the lock is undone, for an update.** The refusal lets go of the lock and saves
nothing; the undo gives Keycloak back the title the app had when the update read it. -/
theorem refused_update_is_undone {c : Cfg} {s s1 s2 : State} {x : Thread} {n : Name} {ti b : Option Key}
    (h1 : next c s (.th x (.uCmpNo2 n ti b)) = some s1) (h2 : next c s1 (.th x (.uBackOk n ti b)) = some s2) :
    s2.apps = s.apps ∧ s2.kc n = some b ∧ s2.procs x = .idle := by
  simp only [next, guard_eq_some] at h1 h2
  obtain ⟨_, rfl⟩ := h1
  obtain ⟨_, rfl⟩ := h2
  simp [rel]

/-- **P-14, P-17: a clash found under the lock is undone, for a registration.** The refusal lets go of the lock and
saves nothing; the undo deletes the client; the release leaves the token unused, still for the same name. -/
theorem refused_registration_is_undone {rn : Name → Bool} {rt : Key → Bool} {s s1 s2 s3 : State} {x : Thread} {t : Tok}
    {n : Name} {ti : Option Key} (h : Reach (.real rn rt) s)
    (h1 : next (.real rn rt) s (.th x (.rCmpNo2 t n ti)) = some s1)
    (h2 : next (.real rn rt) s1 (.th x (.rUndoOk t n ti)) = some s2)
    (h3 : next (.real rn rt) s2 (.th x (.rRelease t n ti)) = some s3) :
    s3.apps = s.apps ∧ s3.kc n = none ∧ s3.tokens t = some ⟨n, false⟩ ∧ s3.procs x = .idle := by
  have I := inv h
  simp only [next, guard_eq_some] at h1 h2 h3
  obtain ⟨hg, rfl⟩ := h1
  obtain ⟨_, rfl⟩ := h2
  obtain ⟨_, rfl⟩ := h3
  obtain ⟨_, row, hrow, hname⟩ := I.reg x t n (by simp [hg.1, regOf])
  cases row
  simp_all [rel]

/-- **P-14: the first refusal (RG-10) leaves the token unused.** Refused before anything is made, the registration
only releases its token. -/
theorem refused_first_leaves_token {rn : Name → Bool} {rt : Key → Bool} {s s1 s2 : State} {x : Thread} {t : Tok}
    {n : Name} {ti : Option Key} (h : Reach (.real rn rt) s)
    (h1 : next (.real rn rt) s (.th x (.rCmpNo t n ti)) = some s1)
    (h2 : next (.real rn rt) s1 (.th x (.rRelease t n ti)) = some s2) :
    s2.apps = s.apps ∧ s2.kc = s.kc ∧ s2.tokens t = some ⟨n, false⟩ := by
  have I := inv h
  simp only [next, guard_eq_some] at h1 h2
  obtain ⟨hg, rfl⟩ := h1
  obtain ⟨_, rfl⟩ := h2
  obtain ⟨_, row, hrow, hname⟩ := I.reg x t n (by simp [hg.1, regOf])
  cases row
  simp_all

/-- **P-14, INV-05.** A registration token is issued only for a name that is not reserved, that no app has, and that
no app holds as its title. (A refused request is no step: nothing is stored.) -/
theorem p14_issue {c : Cfg} {s s' : State} {t : Tok} {n : Name} (h : next c s (.issue t n) = some s') :
    c.resName n = false ∧ (∀ b, (n, b) ∉ s.apps) ∧ ∀ m tm, (m, tm) ∈ s.apps → tm ≠ some n := by
  simp only [next, guard_eq_some] at h
  obtain ⟨⟨_, h1, h2, h3⟩, _⟩ := h
  refine ⟨h1, ?_, ?_⟩
  · intro b hb
    have : known s.apps n = true := known_iff.mpr ⟨b, hb⟩
    simp [h2] at this
  · intro m tm hm
    by_cases e : m = n
    · subst e; intro e'; subst e'
      have : known s.apps m = true := known_iff.mpr ⟨_, hm⟩
      simp [h2] at this
    · exact nameOk_iff.mp h3 (m, tm) hm e

/-- The registration steps that come after the claim. -/
def afterClaim : TAct → Bool
  | .rCmpOk .. | .rCmpNo .. | .rGetFree .. | .rGetTaken .. | .rKc .. | .rKcNo .. | .rKcLost .. | .rLock .. | .rCmpOk2 ..
  | .rCmpNo2 .. | .rSave .. | .rFail .. | .rUndoOk .. | .rUndoFail .. | .rRelease .. | .rReleaseFail .. | .rProbe .. => true
  | _ => false

/-- **H-1 closed, first half.** Whether a claim succeeds depends on the request, the token's row and the reserved
words only: two states that agree on those give the same answer, whatever apps, names and titles each holds. -/
theorem claim_reads_no_app {rn : Name → Bool} {rt : Key → Bool} (s1 s2 : State) (x : Thread) (t : Tok) (n : Name)
    (ti : Option Key) (row : TokRow) (hp : s1.procs x = s2.procs x) (ht : s1.tokens t = s2.tokens t) :
    (next (.real rn rt) s1 (.th x (.claim t n ti row))).isSome = (next (.real rn rt) s2 (.th x (.claim t n ti row))).isSome := by
  simp only [next, guard, hp, ht]
  split <;> rfl

/-- **H-1 closed, second half.** A request that has claimed no token can take no other step of a registration: no
comparison with other apps is made for it, so its answer cannot tell which names and titles exist. -/
theorem nothing_before_the_claim {rn : Name → Bool} {rt : Key → Bool} (s : State) (x : Thread) (a : TAct)
    (hidle : s.procs x = .idle) (ha : afterClaim a = true) : next (.real rn rt) s (.th x a) = none := by
  cases a <;> simp [afterClaim] at ha <;> simp [next, guard, hidle, Cfg.real]

/-! ## The states the theorems speak of are reached -/

open Act TAct

/-- Name 0 is reserved; so is title 0. -/
def r0 : Nat → Bool := fun n => n == 0
abbrev real0 : Cfg := .real r0 r0

/-- App `n` registers with token `t` and title `ti`, by request `x`. -/
def registerRun (x : Thread) (t : Tok) (n : Name) (ti : Option Key) : List Act :=
  [issue t n, th x (claim t n ti ⟨n, false⟩), th x (rCmpOk t n ti), th x (rGetFree t n ti), th x (rKc t n ti),
   th x (rLock t n ti), th x (rCmpOk2 t n ti), th x (rSave t n ti)]

/-- App `n` sets the title `ti` (it had `b`), by request `x`. -/
def updateRun (x : Thread) (n : Name) (ti b : Option Key) : List Act :=
  [th x (uStart n ti b), th x (uKc n ti b), th x (uLock n ti b), th x (uCmpOk2 n ti b), th x (uSave n ti b)]

/-- A registration with a title succeeds: the app is saved, Keycloak shows its title, the lock is free. -/
theorem reach_registered : ∃ s, Reach real0 s ∧
    (decide (s.apps = [(3, some 7)]) && s.kc 3 == some (some 7) && s.lock.isNone && s.tokens 1 == some ⟨3, true⟩) = true :=
  witness _ (registerRun 0 1 3 (some 7)) _ (by decide)

/-- An update sets a title, and another drops it without taking the shared lock. -/
theorem reach_updated : ∃ s, Reach real0 s ∧ (decide (s.apps = [(3, some 8)]) && s.kc 3 == some (some 8)) = true :=
  witness _ (registerRun 0 1 3 (some 7) ++ updateRun 0 3 (some 8) (some 7)) _ (by decide)

/-- **P-14, R-INV-05.** With app 3 titled 7 registered: no token is issued for the name 3 (IT-4), nor for the name 7,
which is its title (IT-6), nor for a reserved name; a token for any other name is. -/
theorem p14_no_token_for_a_name_or_title_held : ∃ s, Reach real0 s ∧
    ((next real0 s (issue 2 3)).isNone && (next real0 s (issue 2 7)).isNone && (next real0 s (issue 2 0)).isNone &&
      (next real0 s (issue 2 5)).isSome) = true :=
  witness _ (registerRun 0 1 3 (some 7)) _ (by decide)

/-- **P-14: a title set after the token was issued (RG-10).** A token is issued for the name 7; then app 3 takes 7
as its title. The registration of 7 is refused at the first comparison, nothing is made, and the token is unused
again. -/
theorem p14_title_set_after_the_token : ∃ s, Reach real0 s ∧
    (decide (s.apps = [(3, some 7)]) && s.kc 7 == none && s.tokens 2 == some ⟨7, false⟩ && decide (s.procs 1 = .idle)) = true :=
  witness _ (registerRun 0 1 3 none ++ [issue 2 7] ++ updateRun 0 3 (some 7) none ++
    [th 1 (claim 2 7 none ⟨7, false⟩), th 1 (rCmpNo 2 7 none), th 1 (rRelease 2 7 none)]) _ (by decide)

/-- **P-17, R-INV-08: names and titles are one space.** App 3 holds the title 7. App 4 cannot take the title 7, nor
the title 3 (app 3's name), and keeps its own; all three are told by a refusal, which is what tells an app that
some app holds the name or the title. -/
theorem one_space_for_names_and_titles : ∃ s, Reach real0 s ∧
    ((next real0 s (th 5 (uStart 4 (some 7) (some 9)))).isNone && (next real0 s (th 5 (uStart 4 (some 3) (some 9)))).isNone &&
      (next real0 s (th 5 (uStart 4 (some 9) (some 9)))).isSome && (next real0 s (th 5 (uStart 4 (some 6) (some 9)))).isSome) = true :=
  witness _ (registerRun 0 1 3 (some 7) ++ registerRun 0 2 4 (some 9)) _ (by decide)

/-- **P-17: two updates at once (H-2's scenario).** Apps 3 and 4 both ask for the title 7 and both pass the first
comparison. Whichever saves second finds 7 taken under the lock; Keycloak is given back its old title. -/
theorem two_updates_at_once : ∃ s, Reach real0 s ∧
    (decide (s.apps = [(3, some 7), (4, none)]) && s.kc 4 == some none && s.lock.isNone) = true :=
  witness _ (registerRun 0 1 3 none ++ registerRun 0 2 4 none ++
    [th 0 (uStart 3 (some 7) none), th 1 (uStart 4 (some 7) none), th 0 (uKc 3 (some 7) none), th 1 (uKc 4 (some 7) none),
     th 0 (uLock 3 (some 7) none), th 0 (uCmpOk2 3 (some 7) none), th 0 (uSave 3 (some 7) none),
     th 1 (uLock 4 (some 7) none), th 1 (uCmpNo2 4 (some 7) none), th 1 (uBackOk 4 (some 7) none)]) _ (by decide)

/-- The lock does exclude: while request 0 holds it, request 1 cannot take it. -/
theorem lock_excludes : (run real0 init (registerRun 0 1 3 none ++ registerRun 0 2 4 none ++
    [th 0 (uStart 3 (some 7) none), th 1 (uStart 4 (some 7) none), th 0 (uKc 3 (some 7) none), th 1 (uKc 4 (some 7) none),
     th 0 (uLock 3 (some 7) none), th 1 (uLock 4 (some 7) none)])).isNone = true := by decide

/-- **P-17: a registration that loses under the lock.** The name 7 passes the first comparison and its client is
made; meanwhile app 3 takes 7 as its title. Under the lock the registration is refused: the client is deleted and
the token is unused again. -/
theorem registration_loses_under_the_lock : ∃ s, Reach real0 s ∧
    (decide (s.apps = [(3, some 7)]) && s.kc 7 == none && s.tokens 2 == some ⟨7, false⟩ && s.lock.isNone) = true :=
  witness _ (registerRun 0 1 3 none ++
    [issue 2 7, th 1 (claim 2 7 none ⟨7, false⟩), th 1 (rCmpOk 2 7 none), th 1 (rGetFree 2 7 none), th 1 (rKc 2 7 none)] ++
    updateRun 0 3 (some 7) none ++
    [th 1 (rLock 2 7 none), th 1 (rCmpNo2 2 7 none), th 1 (rUndoOk 2 7 none), th 1 (rRelease 2 7 none)]) _ (by decide)

/-- **P-17: an update without a title takes no shared lock.** Request 1 holds the shared lock (it is about to save a
title); app 3 drops its title meanwhile and is saved. -/
theorem untitled_update_takes_no_lock : ∃ s, Reach real0 s ∧
    (s.lock == some 1 && decide ((3, none) ∈ s.apps)) = true :=
  witness _ (registerRun 0 1 3 (some 7) ++ registerRun 0 2 4 none ++
    [th 1 (uStart 4 (some 8) none), th 1 (uKc 4 (some 8) none), th 1 (uLock 4 (some 8) none),
     th 0 (uStart 3 none (some 7)), th 0 (uKc 3 none (some 7)), th 0 (uSavePlain 3 (some 7))]) _ (by decide)

/-! ## What the rules leave open, shown as runs of the real model -/

/-- **P-17, "Not covered": Keycloak shows a title that will be refused.** Between its Keycloak call and the lock, the
losing update's title is on its sign-in page: here Keycloak shows the title 7 for apps 3 and 4 at once, while
doorman's own record never does. -/
theorem keycloak_shows_a_title_to_be_refused : ∃ s, Reach real0 s ∧
    (s.kc 3 == some (some 7) && s.kc 4 == some (some 7) && decide (s.apps = [(3, some 7), (4, none)])) = true :=
  witness _ (registerRun 0 1 3 none ++ registerRun 0 2 4 none ++
    [th 0 (uStart 3 (some 7) none), th 1 (uStart 4 (some 7) none), th 0 (uKc 3 (some 7) none), th 1 (uKc 4 (some 7) none),
     th 0 (uLock 3 (some 7) none), th 0 (uCmpOk2 3 (some 7) none), th 0 (uSave 3 (some 7) none)]) _ (by decide)

/-- **P-17, "Not covered": the undo fails too.** Keycloak keeps showing the refused title, here also when the shared
lock could not be had at all (`uFail`), until the app's next update succeeds. -/
theorem failed_undo_keeps_the_title_in_keycloak : ∃ s, Reach real0 s ∧
    (s.kc 3 == some (some 7) && s.kc 4 == some (some 7) && decide (s.apps = [(3, some 7), (4, none)]) &&
      decide (s.procs 1 = .idle)) = true :=
  witness _ (registerRun 0 1 3 none ++ registerRun 0 2 4 none ++
    [th 0 (uStart 3 (some 7) none), th 1 (uStart 4 (some 7) none), th 0 (uKc 3 (some 7) none), th 1 (uKc 4 (some 7) none),
     th 0 (uLock 3 (some 7) none), th 0 (uCmpOk2 3 (some 7) none), th 0 (uSave 3 (some 7) none),
     th 1 (uFail 4 (some 7) none), th 1 (uBackFail 4 (some 7) none)]) _ (by decide)

/-- The same for a registration whose clean-up fails (RG-8): an orphan client shows the title 7, which app 3 holds. -/
theorem orphan_client_shows_a_held_title : ∃ s, Reach real0 s ∧
    (s.kc 5 == some (some 7) && decide (s.apps = [(3, some 7)]) && s.tokens 2 == some ⟨5, false⟩) = true :=
  witness _ (registerRun 0 1 3 none ++
    [issue 2 5, th 1 (claim 2 5 (some 7) ⟨5, false⟩), th 1 (rCmpOk 2 5 (some 7)), th 1 (rGetFree 2 5 (some 7)), th 1 (rKc 2 5 (some 7))] ++
    updateRun 0 3 (some 7) none ++
    [th 1 (rLock 2 5 (some 7)), th 1 (rCmpNo2 2 5 (some 7)), th 1 (rUndoFail 2 5 (some 7)), th 1 (rRelease 2 5 (some 7))]) _ (by decide)

/-- **H-3 as decided.** A title blocks a name for as long as it is held: with app 3 titled 7, the name 7 gets no
token, and once app 3 changes its title it does. -/
theorem a_title_blocks_a_name_until_changed : ∃ s, Reach real0 s ∧ (next real0 s (issue 2 7)).isSome = true :=
  witness _ (registerRun 0 1 3 (some 7) ++ updateRun 0 3 (some 8) (some 7)) _ (by decide)

/-- **H-1, what is left.** The holder of a token learns, for its own name, whether the title it sends is held: the
same claim is followed by a refusal when app 3 holds the title 7, and by none when it does not. -/
theorem a_token_holder_learns_a_title_is_held :
    ((run real0 init (registerRun 0 1 3 (some 7) ++ [issue 2 5, th 1 (claim 2 5 (some 7) ⟨5, false⟩), th 1 (rCmpNo 2 5 (some 7))])).isSome &&
     (run real0 init (registerRun 0 1 3 none ++ [issue 2 5, th 1 (claim 2 5 (some 7) ⟨5, false⟩), th 1 (rCmpNo 2 5 (some 7))])).isNone) = true := by
  decide

/-! ## Each safeguard is needed -/

/-- Without the shared lock (H-2 as it was): two updates compare under "their" lock at once and both save. Apps 3 and
4 end with the same title. P-17 fails. -/
theorem mutant_no_shared_lock : ∃ s, Reach { real0 with lock := false } s ∧
    decide (s.apps = [(4, some 7), (3, some 7)]) = true :=
  witness _ (registerRun 0 1 3 none ++ registerRun 0 2 4 none ++
    [th 0 (uStart 3 (some 7) none), th 1 (uStart 4 (some 7) none), th 0 (uKc 3 (some 7) none), th 1 (uKc 4 (some 7) none),
     th 0 (uLock 3 (some 7) none), th 1 (uLock 4 (some 7) none), th 0 (uCmpOk2 3 (some 7) none), th 1 (uCmpOk2 4 (some 7) none),
     th 0 (uSave 3 (some 7) none), th 1 (uSave 4 (some 7) none)]) _ (by decide)

/-- With the lock but without comparing again under it: both passed the first comparison, each saves in its turn.
P-17 fails. -/
theorem mutant_no_second_comparison : ∃ s, Reach { real0 with recheck := false } s ∧
    decide (s.apps = [(4, some 7), (3, some 7)]) = true :=
  witness _ (registerRun 0 1 3 none ++ registerRun 0 2 4 none ++
    [th 0 (uStart 3 (some 7) none), th 1 (uStart 4 (some 7) none), th 0 (uKc 3 (some 7) none), th 1 (uKc 4 (some 7) none)] ++
    [th 0 (uLock 3 (some 7) none), th 0 (uCmpOk2 3 (some 7) none), th 0 (uSave 3 (some 7) none),
     th 1 (uLock 4 (some 7) none), th 1 (uCmpOk2 4 (some 7) none), th 1 (uSave 4 (some 7) none)]) _ (by decide)

/-- Without it, a new app's name can also end as another app's title: the name 7 is registered while app 3 takes the
title 7. INV-28 and P-14 fail. -/
theorem mutant_no_second_comparison_name : ∃ s, Reach { real0 with recheck := false } s ∧
    decide (s.apps = [(7, none), (3, some 7)]) = true :=
  witness _ (registerRun 0 1 3 none ++
    [issue 2 7, th 1 (claim 2 7 none ⟨7, false⟩), th 1 (rCmpOk 2 7 none), th 1 (rGetFree 2 7 none), th 1 (rKc 2 7 none)] ++
    updateRun 0 3 (some 7) none ++
    [th 1 (rLock 2 7 none), th 1 (rCmpOk2 2 7 none), th 1 (rSave 2 7 none)]) _ (by decide)

/-- Comparing before the claim (H-1 as it was): with no token at all, a request is told by a refusal that the title
7 is held when app 3 holds it, and is not when no app does. -/
theorem mutant_compare_before_claim :
    ((run { real0 with claimFirst := false } init (registerRun 0 1 3 (some 7) ++ [th 9 (rProbe 5 (some 7))])).isSome &&
     (run { real0 with claimFirst := false } init (registerRun 0 1 3 none ++ [th 9 (rProbe 5 (some 7))])).isNone) = true := by
  decide

/-! ## What the proofs rest on -/

#print axioms p17
#print axioms p17_one_title
#print axioms p17_not_reserved
#print axioms p17_saved_under_the_lock
#print axioms p17_registered_under_the_lock
#print axioms mutual_exclusion
#print axioms nothing_slow_under_the_lock
#print axioms only_a_save_writes
#print axioms refused_update_is_undone
#print axioms refused_registration_is_undone
#print axioms refused_first_leaves_token
#print axioms p14_issue
#print axioms claim_reads_no_app
#print axioms nothing_before_the_claim
#print axioms reach_registered
#print axioms reach_updated
#print axioms p14_no_token_for_a_name_or_title_held
#print axioms p14_title_set_after_the_token
#print axioms one_space_for_names_and_titles
#print axioms two_updates_at_once
#print axioms lock_excludes
#print axioms registration_loses_under_the_lock
#print axioms untitled_update_takes_no_lock
#print axioms keycloak_shows_a_title_to_be_refused
#print axioms failed_undo_keeps_the_title_in_keycloak
#print axioms orphan_client_shows_a_held_title
#print axioms a_title_blocks_a_name_until_changed
#print axioms a_token_holder_learns_a_title_is_held
#print axioms mutant_no_shared_lock
#print axioms mutant_no_second_comparison
#print axioms mutant_no_second_comparison_name
#print axioms mutant_compare_before_claim

end Names
