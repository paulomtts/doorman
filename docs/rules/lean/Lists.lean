/-
  Lists.lean: the calls with lists that change things, on one app, with any number of requests at once.

  A call with lists is a thread: its checks before any change (no lock), then one hold of the app's lock for each
  entry (register, grant, remove members) or one hold for the whole list (delete, revoke; none when the list is
  empty), or the one hold of one person's roles with `member` among them (`remove_roles_each`). Under each hold the
  checks are read again, then the writes are made one by one; every external write is one step and a call may stop
  after any of them. Single calls (register, grant, revoke, delete, remove a member) take the lock between the
  entries of a list, and so do updates and role changes. How the call answers is decided by `part_way`, as the code
  decides it.

  Code modelled (file · function):
    app/modules/access/application/services/grants_service.py · register_each, delete_each, grant_each, revoke_each,
      _turn, _registrable, _registered, _member, _write; and the single calls register, grant, revoke, delete_resource
    app/modules/access/application/services/membership_service.py · remove_each, remove_roles (with `member`), _drop_grants
    app/modules/access/application/logic/changes.py · part_way, bounded
    app/modules/access/application/logic/catalogs.py · open_to
    app/modules/access/application/controller.py · _each, _partly, register_resources, remove_members, remove_roles_each
    app/modules/access/adapters/db_records.py · add_resource, add_grant, remove_grant, remove_resource, remove_resources
    app/modules/access/adapters/openfga_relations.py · write, delete
    app/web/responses.py · refuse (which answer is which status)

  Not here:
    - `invite_each`: each address runs `_invite`, the single invitation's own steps under its own hold, which
      Access.lean models (INV-21, 23, 31); its answer is decided by the same `part_way` as the forms here. The caps
      and their give-back are limits, not modelled.
    - `add_roles_each`, and `remove_roles_each` without `member` (the list routes for one person's roles): one hold
      and one write to Keycloak. Their checks, the lock and the read before the write answer plainly; the write sits
      in `part_way(done, writing=True)`, so its failure is answered "may have been made" (503), as `failOutcome`
      answers a failing write here. They have one write and no state of this model, so they are not a form of it.
      `remove_roles` with `member` is the form `removeOne`; that the roles named are declared (`require_roles`) is
      not modelled.
    - A read that fails inside the writes of a removal (`directory.person`, between the grants and the roles) is
      answered as the next write failing without effect is: `fail false`.
    - An invitation, a role change or a hand edit appears only as `setRoles` (any change of the role mappings while
      no hold is in progress); an update as `redefine`. Their own rules are in Access.lean.
    - Other apps (the frame is Access.lean's), accounts, limits, duplicates in a list (dropped before anything else),
      ID syntax, the 30 seconds a lock is waited for. The disabled flag and the cut-off change at any moment here;
      what a disable or a renewal guarantees once it has returned is Interleaving.lean's (INV-10, with `cNext` for
      the entries of a list).
  Core Lean 4 only. No `sorry`, no axioms beyond Lean's own.
-/

namespace Lists

set_option linter.unusedSimpArgs false
set_option linter.unusedVariables false

abbrev User := Nat
abbrev Role := Nat
abbrev Kind := Nat
abbrev Item := Nat

/-- `MEMBER`. -/
def member : Role := 0

structure Grant where
  user : User
  role : Role
  kind : Kind
  item : Item
  deriving DecidableEq

/-- One app's data in the three stores, and what its definition says as far as these calls read it. -/
structure Data where
  /-- The declared resource types. -/
  kinds : List Kind
  /-- `permits_on(roles.get(role, ()), kind)`: the role permits something on the type. -/
  perms : List (Role × Kind)
  /-- Postgres: registered items, and the record of grants. -/
  items : List (Kind × Item)
  recs : List Grant
  /-- OpenFGA: the grants in force. -/
  tuples : List Grant
  /-- Keycloak: who holds which role of the app's client. -/
  roles : List (User × Role)

def onItem (k : Kind) (i : Item) (g : Grant) : Bool := g.kind == k && g.item == i
def onAny (k : Kind) (is : List Item) (g : Grant) : Bool := g.kind == k && is.contains g.item

/-- One external write. -/
inductive W where
  /-- `records.add_resource` -/
  | addItem (k : Kind) (i : Item)
  /-- `records.add_grant` -/
  | addRec (g : Grant)
  /-- `relations.write` -/
  | addTuple (g : Grant)
  /-- `relations.delete`, one tuple of it -/
  | delTuple (g : Grant)
  /-- `records.remove_grant` -/
  | delRec (g : Grant)
  /-- `records.remove_resource` -/
  | delItem (k : Kind) (i : Item)
  /-- `records.remove_resources`: the items and the records of their grants, in one transaction -/
  | delItems (k : Kind) (is : List Item)
  /-- `directory.remove_roles` with every role the person holds -/
  | rmRoles (u : User)
  deriving DecidableEq

def apply (d : Data) : W → Data
  | .addItem k i => { d with items := (k, i) :: d.items }
  | .addRec g => { d with recs := g :: d.recs }
  | .addTuple g => { d with tuples := g :: d.tuples }
  | .delTuple g => { d with tuples := d.tuples.filter (fun x => x != g) }
  | .delRec g => { d with recs := d.recs.filter (fun x => x != g) }
  | .delItem k i => { d with items := d.items.filter (fun x => x != (k, i)) }
  | .delItems k is => { d with recs := d.recs.filter (fun g => !onAny k is g),
                               items := d.items.filter (fun p => !(p.1 == k && is.contains p.2)) }
  | .rmRoles u => { d with roles := d.roles.filter (fun p => p.1 != u) }

def applyAll (d : Data) (ws : List W) : Data := ws.foldl apply d

def isMember (d : Data) (u : User) : Bool := d.roles.contains (u, member)
def permits (d : Data) (r : Role) (k : Kind) : Bool := d.perms.contains (r, k)
def registered (d : Data) (k : Kind) (i : Item) : Bool := d.items.contains (k, i)
/-- `grants and Grant(resource, owner, role) not in grants`: someone holds a role on the item, on record, and the
owner does not hold this one there. -/
def taken (d : Data) (g : Grant) : Bool := d.recs.any (onItem g.kind g.item) && !d.recs.contains g

/-! ## The single calls -/

inductive Single where
  | reg (k : Kind) (i : Item)
  | grant (g : Grant)
  | revoke (g : Grant)
  | del (k : Kind) (i : Item)
  | remove (u : User)

/-- What a single call tests under the lock, besides `open_to`. -/
def singleOk (d : Data) : Single → Bool
  | .reg k _ => d.kinds.contains k
  | .grant g => d.kinds.contains g.kind && registered d g.kind g.item && permits d g.role g.kind && isMember d g.user
  | .revoke g => d.kinds.contains g.kind && registered d g.kind g.item && permits d g.role g.kind
  | .del k i => d.kinds.contains k && registered d k i
  | .remove _ => true

/-- `_write`: the record, then the effect. -/
def grantWs (g : Grant) : List W := [.addRec g, .addTuple g]
/-- The effects go first, then the records. -/
def dropWs (L : List Grant) : List W := L.map .delTuple ++ L.map .delRec
/-- `remove_roles` with `member`: `_drop_grants`, then every role the person holds, if any. -/
def removeWs (d : Data) (u : User) : List W :=
  dropWs (d.recs.filter (fun g => g.user == u)) ++ (if d.roles.any (fun p => p.1 == u) then [.rmRoles u] else [])

def singleWs (d : Data) : Single → List W
  | .reg k i => [.addItem k i]
  | .grant g => grantWs g
  | .revoke g => [.delTuple g, .delRec g]
  | .del k i => dropWs (d.recs.filter (onItem k i)) ++ [.delItem k i]
  | .remove u => removeWs d u

/-! ## The calls with lists -/

inductive Form where
  | regEach (k : Kind) (is : List Item) (owner : Option (User × Role))
  | delEach (k : Kind) (is : List Item)
  | grantEach (k : Kind) (i : Item) (us : List User) (rs : List Role)
  | revokeEach (k : Kind) (i : Item) (us : List User) (rs : List Role)
  | removeEach (us : List User)
  /-- `POST /users/{id}/roles/remove` with `member` among the roles: one person, one hold (`remove_roles_each`). -/
  | removeOne (u : User)

/-- The holds of the lock a call takes: one per item or person, or one for the whole list (delete, revoke); none
for a list with nothing in it. -/
def entries : Form → List Nat
  | .regEach _ is _ => is
  | .delEach _ is => if is.isEmpty then [] else [0]
  | .grantEach _ _ us rs => if us.isEmpty || rs.isEmpty then [] else us
  | .revokeEach _ _ us rs => if us.isEmpty || rs.isEmpty then [] else [0]
  | .removeEach us => us
  | .removeOne u => [u]

/-- What `bounded` counts. -/
def changes : Form → Nat
  | .regEach _ is _ => is.length
  | .delEach _ is => is.length
  | .grantEach _ _ us rs => us.length * rs.length
  | .revokeEach _ _ us rs => us.length * rs.length
  | .removeEach us => us.length
  | .removeOne _ => 1

inductive Refusal where
  /-- A `Rejection`: 422. -/
  | rejected
  /-- `ItemTaken`: 409. -/
  | conflict
  deriving DecidableEq

def need (b : Bool) (r : Refusal) (rest : Option Refusal) : Option Refusal := if b then rest else some r

/-- The safeguards. `real` has them all; each mutant drops one. -/
structure Cfg where
  /-- Under an item's hold, `_registrable` reads again that the item is not taken. -/
  ownerRecheck : Bool
  /-- Under a person's hold, their membership is read again. -/
  memberRecheck : Bool
  /-- A list delete removes the items and their records in one transaction. -/
  oneTx : Bool
  /-- `part_way(done, writing=True)` around the writes of a hold: whatever fails there may come after a write. -/
  writing : Bool

def Cfg.real : Cfg := ⟨true, true, true, true⟩

def pairs (k : Kind) (i : Item) (us : List User) (rs : List Role) : List Grant :=
  us.flatMap (fun u => rs.map (fun r => ⟨u, r, k, i⟩))

/-- `_registrable`, after `open_to` and `require_type`: with an owner, the role permits something on the type, the
owner is a member, and no item is taken (`tk`: whether that last test is made). -/
def ownerCheck (tk : Bool) (d : Data) (k : Kind) (is : List Item) : Option (User × Role) → Option Refusal
  | none => none
  | some (u, r) => need (permits d r k) .rejected (need (isMember d u) .rejected
      (need (!(tk && is.any (fun i => taken d ⟨u, r, k, i⟩))) .conflict none))

def registrable (tk : Bool) (d : Data) (op : Bool) (k : Kind) (is : List Item) (owner : Option (User × Role)) : Option Refusal :=
  need op .rejected (need (d.kinds.contains k) .rejected (ownerCheck tk d k is owner))

/-- The checks before any change, without the lock. `op`: `open_to` passes. `none`: all passed. -/
def preCheck (d : Data) (op : Bool) : Form → Option Refusal
  | .regEach k is owner => need (decide (is.length ≤ 100)) .rejected (registrable true d op k is owner)
  | .delEach _ is => need (decide (is.length ≤ 100)) .rejected (if is.isEmpty then need op .rejected none else none)
  | .grantEach k i us rs => need (decide (us.length * rs.length ≤ 100)) .rejected (need op .rejected
      (need (d.kinds.contains k) .rejected (need (registered d k i) .rejected (need (rs.all (fun r => permits d r k)) .rejected
        (need (us.isEmpty || rs.isEmpty || decide (us.length ≤ 1) || us.all (isMember d)) .rejected none)))))
  | .revokeEach k i us rs => need (decide (us.length * rs.length ≤ 100)) .rejected
      (if us.isEmpty || rs.isEmpty then need op .rejected (need (d.kinds.contains k) .rejected (need (registered d k i) .rejected
        (need (rs.all (fun r => permits d r k)) .rejected none))) else none)
  | .removeEach us => need (decide (us.length ≤ 100)) .rejected (need op .rejected none)
  | .removeOne _ => none

/-- The checks read again under a hold, for entry `e`. -/
def turnCheck (c : Cfg) (d : Data) (op : Bool) : Form → Nat → Option Refusal
  | .regEach k _ owner, i => registrable c.ownerRecheck d op k [i] owner
  | .delEach k is, _ => need op .rejected (need (d.kinds.contains k) .rejected (need (is.all (registered d k)) .rejected none))
  | .grantEach k i _ rs, u => need op .rejected (need (d.kinds.contains k) .rejected (need (registered d k i) .rejected
      (need (rs.all (fun r => permits d r k)) .rejected (need (!c.memberRecheck || isMember d u) .rejected none))))
  | .revokeEach k i _ rs, _ => need op .rejected (need (d.kinds.contains k) .rejected (need (registered d k i) .rejected
      (need (rs.all (fun r => permits d r k)) .rejected none)))
  | .removeEach _, _ => need op .rejected none
  | .removeOne _, _ => need op .rejected none

/-- The writes of one hold, in the order the code makes them. -/
def writes (c : Cfg) (d : Data) : Form → Nat → List W
  | .regEach k _ none, i => [.addItem k i]
  | .regEach k _ (some (u, r)), i => .addItem k i :: grantWs ⟨u, r, k, i⟩
  | .delEach k is, _ => (d.recs.filter (onAny k is)).map .delTuple ++
      (if c.oneTx then [.delItems k is] else is.map (fun i => .delItems k [i]))
  | .grantEach k i _ rs, u => rs.flatMap (fun r => grantWs ⟨u, r, k, i⟩)
  | .revokeEach k i us rs, _ => dropWs (pairs k i us rs)
  | .removeEach _, u => removeWs d u
  | .removeOne _, u => removeWs d u

/-- What the hold in progress is, for the rules that speak of it. -/
inductive Tag where
  | plain
  /-- An item being registered with an owner: the grant the owner gets. -/
  | own (g : Grant)
  /-- A list delete: the type, the items, and the grant records as they were when the hold began (ghost). -/
  | del (k : Kind) (is : List Item) (recs0 : List Grant)

def tagOf (d : Data) : Form → Nat → Tag
  | .regEach k _ (some (u, r)), i => .own ⟨u, r, k, i⟩
  | .delEach k is, _ => .del k is d.recs
  | _, _ => .plain

/-! ## How a call answers -/

inductive Outcome where
  /-- 204 -/
  | done
  /-- 422, the plain refusal -/
  | rejected
  /-- 409 -/
  | conflict
  /-- 503 "A dependency is unavailable." -/
  | unreachable
  /-- `PartlyDone`: "some of its changes may have been made"; 503 if a dependency failed (`dep`), else 422 -/
  | partly (dep : Bool)
  /-- 500: an error no controller catches (Postgres) -/
  | crash
  deriving DecidableEq

/-- Why a call stops. -/
inductive Cause where
  /-- A `Rejection` -/
  | refusal (r : Refusal)
  /-- `Unavailable`: the lock, Keycloak, OpenFGA -/
  | dep
  /-- Any other exception: Postgres -/
  | db

/-- How the controller answers an error that did not pass through `part_way`. -/
def plain : Cause → Outcome
  | .refusal .rejected => .rejected
  | .refusal .conflict => .conflict
  | .dep => .unreachable
  | .db => .crash

/-- `part_way(done)` without `writing`, followed by the controller: it wraps the reads under a hold, before the hold's
first write. `Unavailable` always becomes `Interrupted`; a refusal or any other exception only once an entry is in
`done`. -/
def partWay (done : Nat) : Cause → Outcome
  | .dep => .partly true
  | .refusal r => if done = 0 then plain (.refusal r) else .partly false
  | .db => if done = 0 then .crash else .partly true

/-- The answers with no word of changes made: a refusal, "a dependency is unavailable", and a 500. -/
def isPlain : Outcome → Bool
  | .rejected | .conflict | .unreachable | .crash => true
  | _ => false

/-- Which exception a failing write raises: Postgres raises its own, OpenFGA and Keycloak `Unavailable`. -/
def causeOf : W → Cause
  | .addTuple _ | .delTuple _ | .rmRoles _ => .dep
  | _ => .db

/-- `part_way(done, writing=True)` followed by the controller: a write of a hold fails. Whatever it is, it may come
after a write, so it becomes `Interrupted`, answered as a dependency's failure (503). Without `writing` (the code
before 2026-12-05) it was `partWay`. -/
def failOutcome (c : Cfg) (done : Nat) (w : W) : Outcome := if c.writing then .partly true else partWay done (causeOf w)

/-- The lock sits outside `part_way` for a list delete and revoke, for one person's roles, and for the first item of
a list register (`_turn`); everywhere else inside it. -/
def lockPlain : Form → Bool
  | .regEach .. | .delEach .. | .revokeEach .. | .removeOne .. => true
  | _ => false

def lockOutcome (f : Form) (done : Nat) : Outcome := if lockPlain f && done == 0 then .unreachable else .partly true

/-- `revoke_each` adds to `done` after each record it removes. -/
def countsRec : Form → Bool
  | .revokeEach .. => true
  | _ => false

def isDelRec : W → Bool
  | .delRec _ => true
  | _ => false

/-- Whether the checks under a hold ask Keycloak (the owner's or the person's membership). -/
def asksKeycloak : Form → Bool
  | .regEach _ _ (some _) | .grantEach .. => true
  | _ => false

/-- Whether the checks before any change ask Keycloak. -/
def preAsksKeycloak : Form → Bool
  | .regEach _ _ (some _) => true
  | .grantEach _ _ us rs => !(us.isEmpty || rs.isEmpty || decide (us.length ≤ 1))
  | _ => false

/-! ## State and steps -/

/-- A call with lists that passed its checks. -/
structure Call where
  form : Form
  /-- When the caller's token was issued. -/
  iat : Nat
  /-- The entries still to do. -/
  rest : List Nat
  /-- `done`: how many entries' changes were made. -/
  done : Nat
  /-- Ghost: the writes this call has made. -/
  wrote : Nat

inductive Th where
  | idle
  /-- Passed its checks; does not hold the lock. -/
  | waiting (c : Call)
  /-- Holds the lock: its record is in the hold. -/
  | holding
  /-- Answered. Ghost: the writes it made, the entries it left undone. -/
  | ended (o : Outcome) (wrote : Nat) (left : Nat)

/-- The hold of the app's lock in progress. -/
structure Hold where
  /-- The call with lists it belongs to; `none` for a single call. -/
  owner : Option (Nat × Call)
  /-- The writes still to make. -/
  todo : List W
  tag : Tag

structure State where
  d : Data
  disabled : Bool
  cut : Option Nat
  /-- The app's lock: free, or the hold in progress. -/
  hold : Option Hold
  th : Nat → Th

def init : State := ⟨⟨[], [], [], [], [], []⟩, false, none, none, fun _ => .idle⟩

/-- `issued_after_cut_off`. -/
def newer (iat : Nat) : Option Nat → Bool
  | none => true
  | some c => decide (c < iat)

/-- `open_to`: the app is enabled and the token is newer than the cut-off. -/
def opened (s : State) (iat : Nat) : Bool := !s.disabled && newer iat s.cut

def upd (f : Nat → Th) (t : Nat) (x : Th) : Nat → Th := fun y => if y = t then x else f y

@[simp] theorem upd_same (f : Nat → Th) (t : Nat) (x : Th) : upd f t x t = x := by simp [upd]
@[simp] theorem upd_other (f : Nat → Th) {t y : Nat} (x : Th) (h : y ≠ t) : upd f t x y = f y := by simp [upd, h]

/-- One more write made; for a list revoke, one more record removed. -/
def bump (c : Call) (w : W) : Call :=
  { c with wrote := c.wrote + 1, done := if countsRec c.form && isDelRec w then c.done + 1 else c.done }

/-- What becomes of the call whose hold ends (a single call is no thread here). -/
def answer (th : Nat → Th) (owner : Option (Nat × Call)) (x : Call → Th) : Nat → Th :=
  match owner with
  | some (t, cl) => upd th t (x cl)
  | none => th

inductive Act where
  -- An operator's disable or enable writes the flag, a renewal or an enable the cut-off: at any moment.
  | setDisabled (b : Bool)
  | setCut (n : Nat)
  -- An update (it holds the lock, so only between two holds).
  | redefine (kinds : List Kind) (perms : List (Role × Kind))
  -- An invitation, a role change, a hand edit: the role mappings change between two holds.
  | setRoles (rs : List (User × Role))
  -- A single call takes the lock and passes its checks.
  | single (f : Single) (iat : Nat)
  -- A call with lists, request `t`: its checks before any change.
  | pre (t : Nat) (f : Form) (iat : Nat)
  -- A read of those checks fails: Keycloak (`dep`) or Postgres.
  | preFail (t : Nat) (f : Form) (iat : Nat) (dep : Bool)
  -- The lock cannot be had for the next entry.
  | lockFail (t : Nat)
  -- The lock is taken for the next entry and everything is read again.
  | turn (t : Nat)
  -- The lock is taken and a read under it fails.
  | recheckFail (t : Nat) (dep : Bool)
  -- The lock holder makes its next write.
  | write
  -- Its next write fails, having taken effect (`eff`: the answer was lost) or not.
  | fail (eff : Bool)
  -- Its writes are made: the lock is released.
  | endTurn
  -- The process dies while the lock is held: no answer.
  | die
  -- No entry is left.
  | finish (t : Nat)

def next (c : Cfg) (s : State) : Act → Option State
  | .setDisabled b => some { s with disabled := b }
  | .setCut n => some { s with cut := some n }
  | .redefine ks ps => if s.hold.isNone then some { s with d := { s.d with kinds := ks, perms := ps } } else none
  | .setRoles rs => if s.hold.isNone then some { s with d := { s.d with roles := rs } } else none
  | .single f iat =>
      if s.hold.isNone && opened s iat && singleOk s.d f then some { s with hold := some ⟨none, singleWs s.d f, .plain⟩ } else none
  | .pre t f iat =>
      match s.th t with
      | .idle => some { s with th := upd s.th t (match preCheck s.d (opened s iat) f with
          | some r => .ended (plain (.refusal r)) 0 (entries f).length
          | none => .waiting ⟨f, iat, entries f, 0, 0⟩) }
      | _ => none
  | .preFail t f iat dep =>
      match s.th t with
      | .idle => if dep && !preAsksKeycloak f then none else
          some { s with th := upd s.th t (.ended (plain (if dep then .dep else .db)) 0 (entries f).length) }
      | _ => none
  | .lockFail t =>
      match s.th t with
      | .waiting cl => if cl.rest.isEmpty then none else
          some { s with th := upd s.th t (.ended (lockOutcome cl.form cl.done) cl.wrote cl.rest.length) }
      | _ => none
  | .turn t =>
      match s.th t, s.hold with
      | .waiting cl, none =>
        match cl.rest with
        | [] => none
        | e :: r =>
          match turnCheck c s.d (opened s cl.iat) cl.form e with
          | some rf => some { s with th := upd s.th t (.ended (partWay cl.done (.refusal rf)) cl.wrote cl.rest.length) }
          | none => some { s with hold := some ⟨some (t, { cl with rest := r }), writes c s.d cl.form e, tagOf s.d cl.form e⟩,
                                  th := upd s.th t .holding }
      | _, _ => none
  | .recheckFail t dep =>
      match s.th t, s.hold with
      | .waiting cl, none => if cl.rest.isEmpty || (dep && !asksKeycloak cl.form) then none else
          some { s with th := upd s.th t (.ended (partWay cl.done (if dep then .dep else .db)) cl.wrote cl.rest.length) }
      | _, _ => none
  | .write =>
      match s.hold with
      | some h =>
        match h.todo with
        | w :: r => some { s with d := apply s.d w,
                                  hold := some { h with todo := r, owner := h.owner.map (fun p => (p.1, bump p.2 w)) } }
        | [] => none
      | none => none
  | .fail eff =>
      match s.hold with
      | some h =>
        match h.todo with
        | w :: _ => some { s with d := (if eff then apply s.d w else s.d), hold := none,
                                  th := answer s.th h.owner (fun cl =>
                                    .ended (failOutcome c cl.done w) (cl.wrote + (if eff then 1 else 0)) (cl.rest.length + 1)) }
        | [] => none
      | none => none
  | .endTurn =>
      match s.hold with
      | some h =>
        match h.todo with
        | [] => some { s with hold := none,
                              th := answer s.th h.owner (fun cl =>
                                if cl.rest.isEmpty then .ended .done cl.wrote 0 else .waiting { cl with done := cl.done + 1 }) }
        | _ :: _ => none
      | none => none
  | .die =>
      match s.hold with
      | some h => some { s with hold := none, th := answer s.th h.owner (fun _ => .idle) }
      | none => none
  | .finish t =>
      match s.th t with
      | .waiting cl => if cl.rest.isEmpty then some { s with th := upd s.th t (.ended .done cl.wrote 0) } else none
      | _ => none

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

/-! ## What each write needs, and what holds in every reachable state -/

/-- What must hold when a write is made, for the rules to hold: a grant takes effect only on record, on a registered
item of a declared type, with a role that permits something there, for a member (INV-18); a record goes only once its
effect is gone (INV-20); a person's roles go only once their grants are gone (INV-19). -/
def ok (d : Data) : W → Prop
  | .addTuple g => g ∈ d.recs ∧ (g.kind, g.item) ∈ d.items ∧ g.kind ∈ d.kinds ∧ (g.role, g.kind) ∈ d.perms ∧
      (g.user, member) ∈ d.roles
  | .delRec g => g ∉ d.tuples
  | .delItems k is => ∀ g, g ∈ d.tuples → onAny k is g = false
  | .rmRoles u => (∀ g, g ∈ d.tuples → g.user ≠ u) ∧ (∀ g, g ∈ d.recs → g.user ≠ u)
  | _ => True

/-- Each write of the list, at its turn, meets `ok`. -/
def Safe : Data → List W → Prop
  | _, [] => True
  | d, w :: r => ok d w ∧ Safe (apply d w) r

/-- **INV-20.** Every grant in OpenFGA has its record. -/
def Recorded (d : Data) : Prop := ∀ g, g ∈ d.tuples → g ∈ d.recs

theorem apply_recorded {d : Data} {w : W} (h : Recorded d) (hw : ok d w) : Recorded (apply d w) := by
  cases w <;> simp only [apply, ok, Recorded] at * <;> intro x hx
  · exact h x hx
  · exact List.mem_cons_of_mem _ (h x hx)
  · rcases List.mem_cons.mp hx with e | e
    · subst e; exact hw.1
    · exact h x e
  · exact h x (List.mem_filter.mp hx).1
  · refine List.mem_filter.mpr ⟨h x hx, ?_⟩
    simp; intro e; subst e; exact hw hx
  · exact h x hx
  · refine List.mem_filter.mpr ⟨h x hx, ?_⟩
    simp [hw x hx]
  · exact h x hx

theorem safe_append {d : Data} {a b : List W} : Safe d (a ++ b) ↔ Safe d a ∧ Safe (applyAll d a) b := by
  induction a generalizing d with
  | nil => simp [Safe, applyAll]
  | cons w a ih => simp [Safe, applyAll, ih, and_assoc]

theorem filter_all {α : Type} (l : List α) : l.filter (fun _ => true) = l := by
  induction l with
  | nil => rfl
  | cons a l ih => simp [List.filter_cons, ih]

theorem applyAll_delTuples (d : Data) (L : List Grant) :
    applyAll d (L.map .delTuple) = { d with tuples := d.tuples.filter (fun x => !L.contains x) } := by
  induction L generalizing d with
  | nil => cases d; simp [applyAll, filter_all]
  | cons g L ih =>
    have h := ih (apply d (.delTuple g))
    simp only [applyAll, List.map_cons, List.foldl_cons] at h ⊢
    rw [h]
    simp only [apply, List.filter_filter]
    congr 1
    apply List.filter_congr
    intro a _
    by_cases e : a = g <;> simp [e]

theorem applyAll_delRecs (d : Data) (L : List Grant) :
    applyAll d (L.map .delRec) = { d with recs := d.recs.filter (fun x => !L.contains x) } := by
  induction L generalizing d with
  | nil => cases d; simp [applyAll, filter_all]
  | cons g L ih =>
    have h := ih (apply d (.delRec g))
    simp only [applyAll, List.map_cons, List.foldl_cons] at h ⊢
    rw [h]
    simp only [apply, List.filter_filter]
    congr 1
    apply List.filter_congr
    intro a _
    by_cases e : a = g <;> simp [e]

theorem applyAll_append (d : Data) (a b : List W) : applyAll d (a ++ b) = applyAll (applyAll d a) b := by
  simp [applyAll, List.foldl_append]

theorem applyAll_dropWs (d : Data) (L : List Grant) :
    applyAll d (dropWs L) = { d with tuples := d.tuples.filter (fun x => !L.contains x),
                                     recs := d.recs.filter (fun x => !L.contains x) } := by
  simp [dropWs, applyAll_append, applyAll_delTuples, applyAll_delRecs]

theorem safe_delTuples (d : Data) (L : List Grant) : Safe d (L.map .delTuple) := by
  induction L generalizing d with
  | nil => simp [Safe]
  | cons g L ih => simp [Safe, ok, ih]

theorem safe_delRecs {d : Data} {L : List Grant} (h : ∀ g, g ∈ L → g ∉ d.tuples) : Safe d (L.map .delRec) := by
  induction L generalizing d with
  | nil => simp [Safe]
  | cons g L ih =>
    refine ⟨h g (List.mem_cons_self ..), ih (fun x hx => ?_)⟩
    exact h x (List.mem_cons_of_mem _ hx)

theorem safe_dropWs (d : Data) (L : List Grant) : Safe d (dropWs L) := by
  refine safe_append.mpr ⟨safe_delTuples d L, safe_delRecs (fun g hg => ?_)⟩
  simp [applyAll_delTuples, List.mem_filter, hg]

theorem safe_remove {d : Data} (h : Recorded d) (u : User) : Safe d (removeWs d u) := by
  refine safe_append.mpr ⟨safe_dropWs d _, ?_⟩
  split
  · refine ⟨⟨fun g hg e => ?_, fun g hg e => ?_⟩, trivial⟩
    · simp [applyAll_dropWs, List.mem_filter] at hg
      rcases hg.2 with h1 | h1
      · exact h1 (h g hg.1)
      · exact h1 e
    · simp [applyAll_dropWs, List.mem_filter] at hg
      rcases hg.2 with h1 | h1
      · exact h1 hg.1
      · exact h1 e
  · trivial

theorem safe_grants {d : Data} {u : User} {k : Kind} {i : Item} {rs : List Role} (hi : (k, i) ∈ d.items)
    (hk : k ∈ d.kinds) (hm : (u, member) ∈ d.roles) (hp : ∀ r, r ∈ rs → (r, k) ∈ d.perms) :
    Safe d (rs.flatMap (fun r => grantWs ⟨u, r, k, i⟩)) := by
  induction rs generalizing d with
  | nil => simp [Safe]
  | cons r rs ih =>
    simp only [List.flatMap_cons, grantWs, List.cons_append, List.nil_append]
    refine ⟨trivial, ⟨by simp [apply], hi, hk, hp r (List.mem_cons_self ..), hm⟩, ?_⟩
    exact ih (d := apply (apply d (.addRec ⟨u, r, k, i⟩)) (.addTuple ⟨u, r, k, i⟩)) hi hk hm
      (fun r' hr' => hp r' (List.mem_cons_of_mem _ hr'))

@[simp] theorem need_none {b : Bool} {r : Refusal} {rest : Option Refusal} : need b r rest = none ↔ b = true ∧ rest = none := by
  unfold need; split <;> simp_all

theorem safe_single {d : Data} (h : Recorded d) {f : Single} (hf : singleOk d f = true) : Safe d (singleWs d f) := by
  cases f with
  | reg k i => simp [singleWs, Safe, ok]
  | grant g =>
    simp [singleOk, registered, permits, isMember] at hf
    simp [singleWs, grantWs, Safe, ok, apply, hf]
  | revoke g => simp [singleWs, Safe, ok, apply, List.mem_filter]
  | del k i => exact safe_append.mpr ⟨safe_dropWs d _, ⟨trivial, trivial⟩⟩
  | remove u => exact safe_remove h u

/-- The writes a hold begins with are safe, once the checks under the lock have passed. -/
theorem safe_turn {d : Data} (h : Recorded d) {op : Bool} {f : Form} {e : Nat}
    (hc : turnCheck .real d op f e = none) : Safe d (writes .real d f e) := by
  cases f with
  | regEach k is owner =>
    cases owner with
    | none => simp [writes, Safe, ok]
    | some p =>
      obtain ⟨u, r⟩ := p
      simp [turnCheck, registrable, ownerCheck, permits, isMember] at hc
      simp [writes, grantWs, Safe, ok, apply, hc]
  | delEach k is =>
    simp only [writes, Cfg.real, ite_true]
    refine safe_append.mpr ⟨safe_delTuples d _, ⟨fun g hg => ?_, trivial⟩⟩
    simp [applyAll_delTuples, List.mem_filter] at hg
    rcases hg.2 with h1 | h1
    · exact absurd (h g hg.1) h1
    · exact h1
  | grantEach k i us rs =>
    simp [turnCheck, Cfg.real, registered, permits, isMember] at hc
    exact safe_grants hc.2.2.1 hc.2.1 hc.2.2.2.2 hc.2.2.2.1
  | revokeEach k i us rs => exact safe_dropWs d _
  | removeEach us => exact safe_remove h e
  | removeOne u => exact safe_remove h e

/-- **P-09**, as it stands while an item is registered with an owner: nobody but the owner, with this very role, has a
grant on record for the item, or the owner's grant is on record. -/
def P09 (d : Data) (g : Grant) : Prop := (∀ g', g' ∈ d.recs → onItem g.kind g.item g' = true → g' = g) ∨ g ∈ d.recs

theorem own_turn {d : Data} {op : Bool} {f : Form} {e : Nat} {g : Grant} (hc : turnCheck .real d op f e = none)
    (ht : tagOf d f e = .own g) :
    P09 d g ∧ ∀ w, w ∈ writes .real d f e → w = .addItem g.kind g.item ∨ w = .addRec g ∨ w = .addTuple g := by
  cases f with
  | regEach k is owner =>
    cases owner with
    | none => simp [tagOf] at ht
    | some p =>
      obtain ⟨u, r⟩ := p
      simp only [tagOf, Tag.own.injEq] at ht
      subst ht
      simp [turnCheck, registrable, ownerCheck, Cfg.real, taken] at hc
      refine ⟨?_, by simp [writes, grantWs]⟩
      rcases hc.2.2.2.2 with h1 | h1
      · exact Or.inl (fun g' hg' ho => by simp [h1 g' hg'] at ho)
      · exact Or.inr h1
  | delEach k is => simp [tagOf] at ht
  | grantEach k i us rs => simp [tagOf] at ht
  | revokeEach k i us rs => simp [tagOf] at ht
  | removeEach us => simp [tagOf] at ht
  | removeOne u => simp [tagOf] at ht

theorem del_turn {d : Data} {op : Bool} {f : Form} {e : Nat} {k : Kind} {is : List Item} {r0 : List Grant}
    (hc : turnCheck .real d op f e = none) (ht : tagOf d f e = .del k is r0) :
    d.recs = r0 ∧ (∀ i, i ∈ is → (k, i) ∈ d.items) ∧ ∃ L : List Grant, writes .real d f e = L.map .delTuple ++ [.delItems k is] := by
  cases f with
  | regEach k' is' owner => cases owner with
    | none => simp [tagOf] at ht
    | some p => simp [tagOf] at ht
  | delEach k' is' =>
    simp only [tagOf, Tag.del.injEq] at ht
    obtain ⟨rfl, rfl, rfl⟩ := ht
    simp [turnCheck, registered] at hc
    exact ⟨rfl, hc.2.2, ⟨d.recs.filter (onAny k' is'), by simp [writes, Cfg.real]⟩⟩
  | grantEach k' i us rs => simp [tagOf] at ht
  | revokeEach k' i us rs => simp [tagOf] at ht
  | removeEach us => simp [tagOf] at ht
  | removeOne u => simp [tagOf] at ht

theorem p09_apply {d : Data} {g : Grant} {w : W} (h : P09 d g)
    (hw : w = .addItem g.kind g.item ∨ w = .addRec g ∨ w = .addTuple g) : P09 (apply d w) g := by
  rcases hw with rfl | rfl | rfl
  · exact h
  · exact Or.inr (List.mem_cons_self ..)
  · exact h

theorem partWay_ne_done (n : Nat) (c : Cause) : partWay n c ≠ .done := by
  cases c with
  | refusal r => cases r <;> simp [partWay, plain] <;> split <;> simp
  | dep => simp [partWay]
  | db => simp [partWay]; split <;> simp

theorem partWay_plain {n : Nat} {c : Cause} (h : isPlain (partWay n c) = true) : n = 0 := by
  cases c with
  | refusal r => cases r <;> simp [partWay, plain] at h <;> (by_cases e : n = 0 <;> simp_all [isPlain])
  | dep => simp [partWay, isPlain] at h
  | db => by_cases e : n = 0 <;> simp_all [partWay, isPlain]

theorem failOutcome_real (n : Nat) (w : W) : failOutcome .real n w = .partly true := rfl

structure Inv (s : State) : Prop where
  recorded : Recorded s.d
  safe : ∀ h, s.hold = some h → Safe s.d h.todo
  own : ∀ h g, s.hold = some h → h.tag = .own g →
    P09 s.d g ∧ ∀ w, w ∈ h.todo → w = .addItem g.kind g.item ∨ w = .addRec g ∨ w = .addTuple g
  del : ∀ h k is r0, s.hold = some h → h.tag = .del k is r0 → h.todo ≠ [] →
    s.d.recs = r0 ∧ (∀ i, i ∈ is → (k, i) ∈ s.d.items) ∧ ∃ L : List Grant, h.todo = L.map .delTuple ++ [.delItems k is]
  /-- A call that waits for the lock with no entry done has written nothing. -/
  waiting : ∀ t cl, s.th t = .waiting cl → cl.done = 0 → cl.wrote = 0
  /-- A plain answer was given with nothing written; "done" with no entry left. -/
  answered : ∀ t o w l, s.th t = .ended o w l → (isPlain o = true → w = 0) ∧ (o = .done → l = 0)

theorem inv_init : Inv init := by
  constructor <;> simp [init, Recorded]

/-- The lock is free in the new state. -/
theorem inv_free {s : State} (d' : Data) (th' : Nat → Th) (hr : Recorded d')
    (hw : ∀ t cl, th' t = .waiting cl → cl.done = 0 → cl.wrote = 0)
    (ha : ∀ t o w l, th' t = .ended o w l → (isPlain o = true → w = 0) ∧ (o = .done → l = 0)) :
    Inv ⟨d', s.disabled, s.cut, none, th'⟩ :=
  ⟨hr, fun h hh => by simp at hh, fun h g hh => by simp at hh, fun h k is r0 hh => by simp at hh, hw, ha⟩

/-- Only one request's place changes. -/
theorem inv_upd {s : State} (I : Inv s) (t : Nat) (x : Th)
    (hw : ∀ cl, x = .waiting cl → cl.done = 0 → cl.wrote = 0)
    (ha : ∀ o w l, x = .ended o w l → (isPlain o = true → w = 0) ∧ (o = .done → l = 0)) :
    Inv { s with th := upd s.th t x } := by
  refine ⟨I.recorded, I.safe, I.own, I.del, ?_, ?_⟩
  · intro t' cl ht
    by_cases e : t' = t
    · subst e; simp only [upd_same] at ht; exact hw cl ht
    · simp only [upd_other _ _ e] at ht; exact I.waiting t' cl ht
  · intro t' o w l ht
    by_cases e : t' = t
    · subst e; simp only [upd_same] at ht; exact ha o w l ht
    · simp only [upd_other _ _ e] at ht; exact I.answered t' o w l ht

theorem answer_waiting {s : State} (I : Inv s) (owner : Option (Nat × Call)) (x : Call → Th)
    (hx : ∀ cl cl', x cl = .waiting cl' → cl'.done = 0 → cl'.wrote = 0) :
    ∀ t cl, answer s.th owner x t = .waiting cl → cl.done = 0 → cl.wrote = 0 := by
  intro t cl ht
  cases owner with
  | none => exact I.waiting t cl ht
  | some p =>
    obtain ⟨t0, c0⟩ := p
    simp only [answer] at ht
    by_cases e : t = t0
    · subst e; simp only [upd_same] at ht; exact hx c0 cl ht
    · simp only [upd_other _ _ e] at ht; exact I.waiting t cl ht

theorem answer_ended {s : State} (I : Inv s) (owner : Option (Nat × Call)) (x : Call → Th)
    (hx : ∀ cl o w l, x cl = .ended o w l → (isPlain o = true → w = 0) ∧ (o = .done → l = 0)) :
    ∀ t o w l, answer s.th owner x t = .ended o w l → (isPlain o = true → w = 0) ∧ (o = .done → l = 0) := by
  intro t o w l ht
  cases owner with
  | none => exact I.answered t o w l ht
  | some p =>
    obtain ⟨t0, c0⟩ := p
    simp only [answer] at ht
    by_cases e : t = t0
    · subst e; simp only [upd_same] at ht; exact hx c0 o w l ht
    · simp only [upd_other _ _ e] at ht; exact I.answered t o w l ht

/-- Every step keeps all of the above. -/
theorem inv_step {s s' : State} {a : Act} (I : Inv s) (h : next .real s a = some s') : Inv s' := by
  cases a with
  | setDisabled b => simp only [next, Option.some.injEq] at h; subst h; exact ⟨I.recorded, I.safe, I.own, I.del, I.waiting, I.answered⟩
  | setCut n => simp only [next, Option.some.injEq] at h; subst h; exact ⟨I.recorded, I.safe, I.own, I.del, I.waiting, I.answered⟩
  | redefine ks ps =>
    simp only [next] at h
    split at h
    · rename_i hn
      simp only [Option.some.injEq] at h; subst h
      have hn' : s.hold = none := by simpa using hn
      exact ⟨I.recorded, fun h hh => by simp [hn'] at hh, fun h g hh => by simp [hn'] at hh,
        fun h k is r0 hh => by simp [hn'] at hh, I.waiting, I.answered⟩
    · cases h
  | setRoles rs =>
    simp only [next] at h
    split at h
    · rename_i hn
      simp only [Option.some.injEq] at h; subst h
      have hn' : s.hold = none := by simpa using hn
      exact ⟨I.recorded, fun h hh => by simp [hn'] at hh, fun h g hh => by simp [hn'] at hh,
        fun h k is r0 hh => by simp [hn'] at hh, I.waiting, I.answered⟩
    · cases h
  | single f iat =>
    simp only [next] at h
    split at h
    · rename_i hn
      simp only [Option.some.injEq] at h; subst h
      simp only [Bool.and_eq_true] at hn
      refine ⟨I.recorded, ?_, ?_, ?_, I.waiting, I.answered⟩
      · intro h hh; simp only [Option.some.injEq] at hh; subst hh; exact safe_single I.recorded hn.2
      · intro h g hh ht; simp only [Option.some.injEq] at hh; subst hh; simp at ht
      · intro h k is r0 hh ht; simp only [Option.some.injEq] at hh; subst hh; simp at ht
    · cases h
  | pre t f iat =>
    simp only [next] at h
    split at h
    · simp only [Option.some.injEq] at h; subst h
      apply inv_upd I
      · intro cl hx; split at hx
        · cases hx
        · cases hx; intro _; rfl
      · intro o w l hx; split at hx
        · cases hx; exact ⟨fun _ => rfl, fun hd => by rename_i r _; cases r <;> simp [plain] at hd⟩
        · cases hx
    · cases h
  | preFail t f iat dep =>
    simp only [next] at h
    split at h
    · split at h
      · cases h
      · simp only [Option.some.injEq] at h; subst h
        apply inv_upd I
        · intro cl hx; cases hx
        · intro o w l hx; cases hx; exact ⟨fun _ => rfl, fun hd => by cases dep <;> simp [plain] at hd⟩
    · cases h
  | lockFail t =>
    simp only [next] at h
    split at h
    · rename_i cl hth
      split at h
      · cases h
      · simp only [Option.some.injEq] at h; subst h
        apply inv_upd I
        · intro cl' hx; cases hx
        · intro o w l hx; cases hx
          refine ⟨fun hp => ?_, fun hd => ?_⟩
          · by_cases e : cl.done = 0
            · exact I.waiting t cl hth e
            · simp [lockOutcome, e, isPlain] at hp
          · simp only [lockOutcome] at hd; split at hd <;> cases hd
    · cases h
  | turn t =>
    simp only [next] at h
    split at h
    · rename_i cl hth hhold
      split at h
      · cases h
      · rename_i e r hrest
        split at h
        · rename_i rf hc
          simp only [Option.some.injEq] at h; subst h
          apply inv_upd I
          · intro cl' hx; cases hx
          · intro o w l hx; cases hx
            exact ⟨fun hp => I.waiting t cl hth (partWay_plain hp), fun hd => absurd hd (partWay_ne_done _ _)⟩
        · rename_i hc
          simp only [Option.some.injEq] at h; subst h
          refine ⟨I.recorded, ?_, ?_, ?_, ?_, ?_⟩
          · intro h hh; simp only [Option.some.injEq] at hh; subst hh; exact safe_turn I.recorded hc
          · intro h g hh ht; simp only [Option.some.injEq] at hh; subst hh; exact own_turn hc ht
          · intro h k is r0 hh ht _; simp only [Option.some.injEq] at hh; subst hh; exact del_turn hc ht
          · intro t' cl' ht
            by_cases e' : t' = t
            · subst e'; simp at ht
            · simp only [upd_other _ _ e'] at ht; exact I.waiting t' cl' ht
          · intro t' o w l ht
            by_cases e' : t' = t
            · subst e'; simp at ht
            · simp only [upd_other _ _ e'] at ht; exact I.answered t' o w l ht
    · cases h
  | recheckFail t dep =>
    simp only [next] at h
    split at h
    · rename_i cl hth hhold
      split at h
      · cases h
      · simp only [Option.some.injEq] at h; subst h
        apply inv_upd I
        · intro cl' hx; cases hx
        · intro o w l hx; cases hx
          exact ⟨fun hp => I.waiting t cl hth (partWay_plain hp), fun hd => absurd hd (partWay_ne_done _ _)⟩
    · cases h
  | write =>
    simp only [next] at h
    split at h
    · rename_i h0 hh0
      split at h
      · rename_i w r htodo
        simp only [Option.some.injEq] at h; subst h
        have hs := I.safe h0 hh0
        rw [htodo] at hs
        refine ⟨apply_recorded I.recorded hs.1, ?_, ?_, ?_, I.waiting, I.answered⟩
        · intro h hh; simp only [Option.some.injEq] at hh; subst hh; exact hs.2
        · intro h g hh ht; simp only [Option.some.injEq] at hh; subst hh
          obtain ⟨h1, h2⟩ := I.own h0 g hh0 ht
          rw [htodo] at h2
          exact ⟨p09_apply h1 (h2 w (List.mem_cons_self ..)), fun w' hw' => h2 w' (List.mem_cons_of_mem _ hw')⟩
        · intro h k is r0 hh ht hne; simp only [Option.some.injEq] at hh; subst hh
          obtain ⟨h1, h2, L, h3⟩ := I.del h0 k is r0 hh0 ht (by simp [htodo])
          rw [htodo] at h3
          cases L with
          | nil => simp at h3; exact absurd h3.2 hne
          | cons g L =>
            simp only [List.map_cons, List.cons_append, List.cons.injEq] at h3
            obtain ⟨rfl, rfl⟩ := h3
            exact ⟨h1, h2, L, rfl⟩
      · cases h
    · cases h
  | fail eff =>
    simp only [next] at h
    split at h
    · rename_i h0 hh0
      split at h
      · rename_i w r htodo
        simp only [Option.some.injEq] at h; subst h
        have hs := I.safe h0 hh0
        rw [htodo] at hs
        refine inv_free _ _ ?_ (answer_waiting I _ _ (fun cl cl' hx => by cases hx)) (answer_ended I _ _ ?_)
        · split
          · exact apply_recorded I.recorded hs.1
          · exact I.recorded
        · intro cl o w' l hx; cases hx
          exact ⟨fun hp => by simp [failOutcome_real, isPlain] at hp, fun hd => by simp [failOutcome_real] at hd⟩
      · cases h
    · cases h
  | endTurn =>
    simp only [next] at h
    split at h
    · rename_i h0 hh0
      split at h
      · simp only [Option.some.injEq] at h; subst h
        refine inv_free _ _ I.recorded (answer_waiting I _ _ ?_) (answer_ended I _ _ ?_)
        · intro cl cl' hx; split at hx
          · cases hx
          · cases hx; intro hd; simp at hd
        · intro cl o w l hx; split at hx
          · cases hx; exact ⟨fun hp => by simp [isPlain] at hp, fun _ => rfl⟩
          · cases hx
      · cases h
    · cases h
  | die =>
    simp only [next] at h
    split at h
    · simp only [Option.some.injEq] at h; subst h
      exact inv_free _ _ I.recorded (answer_waiting I _ _ (fun cl cl' hx => by cases hx))
        (answer_ended I _ _ (fun cl o w l hx => by cases hx))
    · cases h
  | finish t =>
    simp only [next] at h
    split at h
    · rename_i cl hth
      split at h
      · simp only [Option.some.injEq] at h; subst h
        apply inv_upd I
        · intro cl' hx; cases hx
        · intro o w l hx; cases hx; exact ⟨fun hp => by simp [isPlain] at hp, fun _ => rfl⟩
      · cases h
    · cases h

theorem inv {s : State} (h : Reach .real s) : Inv s := by
  induction h with
  | init => exact inv_init
  | step a _ hn ih => exact inv_step ih hn

/-! ## The theorems, one per rule -/

/-- **INV-20**, alone or in lists (and **P-10** for the list delete): in every reachable state, in the middle of any
hold too, every grant in OpenFGA has its record. A call may stop after any write, so this covers every failure. -/
theorem inv20 {s : State} (h : Reach .real s) (g : Grant) (hg : g ∈ s.d.tuples) : g ∈ s.d.recs :=
  (inv h).recorded g hg

/-- **INV-18**, for a grant made alone, in a list, or for the owner named when registering: when the lock holder's
next write is a grant's effect in OpenFGA, the grant is on record, the item is registered, its type declared, the
role permits something on that type, and the person holds `member`. -/
theorem inv18 {s : State} {h0 : Hold} {g : Grant} {r : List W} (h : Reach .real s) (hh : s.hold = some h0)
    (ht : h0.todo = .addTuple g :: r) :
    g ∈ s.d.recs ∧ (g.kind, g.item) ∈ s.d.items ∧ g.kind ∈ s.d.kinds ∧ (g.role, g.kind) ∈ s.d.perms ∧
      (g.user, member) ∈ s.d.roles := by
  have hs := (inv h).safe h0 hh
  rw [ht] at hs
  exact hs.1

/-- **INV-19, the order**, alone or in a list of people: when the lock holder's next write removes a person's roles,
the person has no item grant left, on record or in OpenFGA. -/
theorem inv19_order {s : State} {h0 : Hold} {u : User} {r : List W} (h : Reach .real s) (hh : s.hold = some h0)
    (ht : h0.todo = .rmRoles u :: r) :
    (∀ g, g ∈ s.d.tuples → g.user ≠ u) ∧ (∀ g, g ∈ s.d.recs → g.user ≠ u) := by
  have hs := (inv h).safe h0 hh
  rw [ht] at hs
  exact hs.1

/-- **INV-19, the result**: that write leaves the person no role of the app, and touches no grant. -/
theorem inv19_result (d : Data) (u : User) :
    (∀ r, (u, r) ∉ (apply d (.rmRoles u)).roles) ∧ (apply d (.rmRoles u)).recs = d.recs ∧
      (apply d (.rmRoles u)).tuples = d.tuples := by
  refine ⟨fun r hr => ?_, rfl, rfl⟩
  simp [apply, List.mem_filter] at hr

/-- **INV-19, part-way**: a removal's writes are the person's grants, effects then records, and then, last and
alone, their roles. -/
theorem removal_roles_last (d : Data) (u : User) :
    ∃ L, removeWs d u = dropWs L ∨ removeWs d u = dropWs L ++ [.rmRoles u] := by
  refine ⟨d.recs.filter (fun g => g.user == u), ?_⟩
  unfold removeWs
  split
  · exact Or.inr rfl
  · exact Or.inl (by simp)

/-- No write but that last one changes a role mapping: until it is made, the person is as much a member as before. -/
theorem roles_kept (d : Data) (w : W) (hw : ∀ u, w ≠ .rmRoles u) : (apply d w).roles = d.roles := by
  cases w <;> first | rfl | exact absurd rfl (hw _)

theorem drop_writes {L : List Grant} {w : W} (hw : w ∈ dropWs L) : ∀ u, w ≠ .rmRoles u := by
  intro u e
  subst e
  simp [dropWs] at hw

/-- **P-09.** While an item is being registered with an owner (in particular when the owner's record, and then its
effect, are written): either every grant on the item, on record or in OpenFGA, is the owner's own grant of this role,
or the owner's grant of this role is on record. So nobody else holds a role on it unless the owner already held this
one. -/
theorem p09 {s : State} {h0 : Hold} {g : Grant} (h : Reach .real s) (hh : s.hold = some h0) (ht : h0.tag = .own g) :
    (∀ g', (g' ∈ s.d.recs ∨ g' ∈ s.d.tuples) → onItem g.kind g.item g' = true → g' = g) ∨ g ∈ s.d.recs := by
  rcases ((inv h).own h0 g hh ht).1 with h1 | h1
  · refine Or.inl (fun g' hg' ho => ?_)
    rcases hg' with h2 | h2
    · exact h1 g' h2 ho
    · exact h1 g' ((inv h).recorded g' h2) ho
  · exact Or.inr h1

/-- **P-10.** At every moment of a list delete before its last write (the one transaction) is made, every grant
record is as it was when the hold began, and every item of the list is registered. -/
theorem p10 {s : State} {h0 : Hold} {k : Kind} {is : List Item} {r0 : List Grant} (h : Reach .real s)
    (hh : s.hold = some h0) (ht : h0.tag = .del k is r0) (hne : h0.todo ≠ []) :
    s.d.recs = r0 ∧ ∀ i, i ∈ is → (k, i) ∈ s.d.items := by
  obtain ⟨h1, h2, _⟩ := (inv h).del h0 k is r0 hh ht hne
  exact ⟨h1, h2⟩

/-- **P-10, after a failure.** A list delete that fails at any write leaves every record and every item, unless the
failing write is the transaction itself and it took effect (the answer was lost): then the delete was made whole. -/
theorem p10_failure {s s' : State} {h0 : Hold} {k : Kind} {is : List Item} {r0 : List Grant} {w : W} {r : List W}
    {eff : Bool} (h : Reach .real s) (hh : s.hold = some h0) (ht : h0.tag = .del k is r0) (hw : h0.todo = w :: r)
    (hnot : eff = false ∨ w ≠ .delItems k is) (hn : next .real s (.fail eff) = some s') :
    s'.d.recs = r0 ∧ ∀ i, i ∈ is → (k, i) ∈ s'.d.items := by
  obtain ⟨h1, h2, L, h3⟩ := (inv h).del h0 k is r0 hh ht (by simp [hw])
  simp only [next, hh, hw, Option.some.injEq] at hn
  subst hn
  cases eff with
  | false => exact ⟨h1, h2⟩
  | true =>
    rw [hw] at h3
    cases L with
    | nil =>
      simp at h3
      rcases hnot with e | e
      · cases e
      · exact absurd h3.1 e
    | cons g L =>
      simp only [List.map_cons, List.cons_append, List.cons.injEq] at h3
      obtain ⟨rfl, _⟩ := h3
      exact ⟨h1, h2⟩

/-- **P-01 and P-04, nothing changed.** A call with lists that was answered with a plain refusal (422, 409), the plain
"a dependency is unavailable" (503) or a 500 made no write at all: every answer but "done" and "some of its changes
may have been made" says nothing was changed, and is right. -/
theorem p01_nothing_changed {s : State} {t : Nat} {o : Outcome} {w l : Nat} (h : Reach .real s)
    (ht : s.th t = .ended o w l) (hp : isPlain o = true) : w = 0 :=
  ((inv h).answered t o w l ht).1 hp

/-- **P-04, never "done".** A call answered "done" left no entry undone. -/
theorem p04_done {s : State} {t : Nat} {w l : Nat} (h : Reach .real s) (ht : s.th t = .ended .done w l) : l = 0 :=
  ((inv h).answered t .done w l ht).2 rfl

/-- **P-04, part-way.** A failure of a write, once a call with lists holds the lock, is answered "some of its changes
may have been made" (503), whichever store failed and whether or not an entry is in `done`. -/
theorem p04_in_hold {s s' : State} {h0 : Hold} {t : Nat} {cl : Call} {eff : Bool} (hh : s.hold = some h0)
    (ho : h0.owner = some (t, cl)) (hn : next .real s (.fail eff) = some s') :
    ∃ w l, s'.th t = .ended (.partly true) w l := by
  simp only [next, hh] at hn
  split at hn
  · rename_i w r hw
    simp only [Option.some.injEq] at hn
    subst hn
    exact ⟨cl.wrote + (if eff then 1 else 0), cl.rest.length + 1, by simp [answer, ho, failOutcome_real]⟩
  · cases hn

/-- **P-04, a refusal at an entry's turn**: the plain refusal if no entry was done, else "may have been made" (422). -/
theorem p04_refused_at_turn (n : Nat) (r : Refusal) :
    partWay n (.refusal r) = if n = 0 then plain (.refusal r) else .partly false := rfl

theorem turnCheck_open {c : Cfg} {d : Data} {op : Bool} {f : Form} {e : Nat} (hc : turnCheck c d op f e = none) :
    op = true := by
  cases f <;> simp [turnCheck, registrable] at hc <;> first | exact hc.1 | exact hc

/-- **P-06, the lock.** A write is made only by the holder of the app's lock. -/
theorem p06_write_under_lock {c : Cfg} {s s' : State} (hn : next c s .write = some s') : s.hold.isSome = true := by
  simp only [next] at hn
  split at hn
  · rename_i h0 hh; simp [hh]
  · cases hn

/-- **P-06, read again.** A call with lists gets a hold of the lock only when the lock is free and, read at that
moment, the app is enabled and the call's token newer than the cut-off. -/
theorem p06_hold_reads_again {c : Cfg} {s s' : State} {t : Nat} (hn : next c s (.turn t) = some s')
    (hh : s'.hold.isSome = true) : ∃ cl, s.th t = .waiting cl ∧ s.hold = none ∧ opened s cl.iat = true := by
  simp only [next] at hn
  split at hn
  · rename_i cl hth hhold
    split at hn
    · cases hn
    · split at hn
      · simp only [Option.some.injEq] at hn; subst hn; simp [hhold] at hh
      · rename_i hc; exact ⟨cl, hth, hhold, turnCheck_open hc⟩
  · cases hn

/-- **P-03, the empty list.** A call with no entry never takes the lock; a list with nothing in it has no entry
(`p03_empty_has_no_entry`). -/
theorem p03_no_entry_no_lock {c : Cfg} {s : State} {t : Nat} {cl : Call} (ht : s.th t = .waiting cl)
    (he : cl.rest = []) : next c s (.turn t) = none := by
  simp only [next, ht]
  cases s.hold <;> simp [he]

/-! ## P-01: what passes the list's checks passes each single call's -/

theorem pre_register {d : Data} {op : Bool} {k : Kind} {is : List Item}
    (hc : preCheck d op (.regEach k is none) = none) : op = true ∧ ∀ i, i ∈ is → singleOk d (.reg k i) = true := by
  simp [preCheck, registrable, ownerCheck] at hc
  exact ⟨hc.2.1, fun i _ => by simp [singleOk, hc.2.2]⟩

/-- With an owner: each item passes `register`, then the owner passes `grant` on it, and no item is taken. -/
theorem pre_register_owner {d : Data} {op : Bool} {k : Kind} {is : List Item} {u : User} {r : Role}
    (hc : preCheck d op (.regEach k is (some (u, r))) = none) :
    op = true ∧ ∀ i, i ∈ is → singleOk d (.reg k i) = true ∧
      singleOk (apply d (.addItem k i)) (.grant ⟨u, r, k, i⟩) = true ∧ taken d ⟨u, r, k, i⟩ = false := by
  simp [preCheck, registrable, ownerCheck, permits, isMember] at hc
  refine ⟨hc.2.1, fun i hi => ⟨by simp [singleOk, hc.2.2.1], ?_, ?_⟩⟩
  · simp [singleOk, apply, registered, permits, isMember, hc.2.2.1, hc.2.2.2.1, hc.2.2.2.2.1]
  · have := hc.2.2.2.2.2 i hi
    simpa [taken] using this

/-- Two or more people: everyone and every role passes `grant` before anything changes. -/
theorem pre_grant {d : Data} {op : Bool} {k : Kind} {i : Item} {us : List User} {rs : List Role}
    (hc : preCheck d op (.grantEach k i us rs) = none) (h2 : 2 ≤ us.length) :
    op = true ∧ ∀ u, u ∈ us → ∀ r, r ∈ rs → singleOk d (.grant ⟨u, r, k, i⟩) = true := by
  simp [preCheck, registered, permits, isMember] at hc
  refine ⟨hc.2.1, fun u hu r hr => ?_⟩
  have hm : (u, member) ∈ d.roles := by
    rcases hc.2.2.2.2.2 with h | h
    · rcases h with h | h
      · rcases h with h | h
        · subst h; simp at hu
        · subst h; simp at hr
      · omega
    · exact h u hu
  simp [singleOk, registered, permits, isMember, hc.2.2.1, hc.2.2.2.1, hc.2.2.2.2.1 r hr, hm]

/-- Under a person's hold (also for a list of one person): every role passes `grant`. -/
theorem turn_grant {d : Data} {op : Bool} {k : Kind} {i : Item} {us : List User} {rs : List Role} {u : User}
    (hc : turnCheck .real d op (.grantEach k i us rs) u = none) :
    op = true ∧ ∀ r, r ∈ rs → singleOk d (.grant ⟨u, r, k, i⟩) = true := by
  simp [turnCheck, Cfg.real, registered, permits, isMember] at hc
  exact ⟨hc.1, fun r hr => by simp [singleOk, registered, permits, isMember, hc.2.1, hc.2.2.1, hc.2.2.2.1 r hr, hc.2.2.2.2]⟩

theorem turn_delete {d : Data} {op : Bool} {k : Kind} {is : List Item} {e : Nat}
    (hc : turnCheck .real d op (.delEach k is) e = none) : op = true ∧ ∀ i, i ∈ is → singleOk d (.del k i) = true := by
  simp [turnCheck, registered] at hc
  exact ⟨hc.1, fun i hi => by simp [singleOk, registered, hc.2.1, hc.2.2 i hi]⟩

theorem turn_revoke {d : Data} {op : Bool} {k : Kind} {i : Item} {us : List User} {rs : List Role} {e : Nat}
    (hc : turnCheck .real d op (.revokeEach k i us rs) e = none) :
    op = true ∧ ∀ u r, r ∈ rs → singleOk d (.revoke ⟨u, r, k, i⟩) = true := by
  simp [turnCheck, registered, permits] at hc
  exact ⟨hc.1, fun u r hr => by simp [singleOk, registered, permits, hc.2.1, hc.2.2.1, hc.2.2.2 r hr]⟩

/-! ## P-02: a list does what the single calls would do

A call run to its end with nothing else going on, against the same entries sent one at a time. -/

def runEach (d : Data) (f : Form) : Data := (entries f).foldl (fun d e => applyAll d (writes .real d f e)) d

def runSingles (d : Data) (fs : List Single) : Data := fs.foldl (fun d f => applyAll d (singleWs d f)) d

/-- The single calls a list stands for, in the list's order. -/
def singlesOf : Form → List Single
  | .regEach k is none => is.map (.reg k)
  | .regEach k is (some (u, r)) => is.flatMap (fun i => [.reg k i, .grant ⟨u, r, k, i⟩])
  | .delEach k is => is.map (.del k)
  | .grantEach k i us rs => (pairs k i us rs).map .grant
  | .revokeEach k i us rs => (pairs k i us rs).map .revoke
  | .removeEach us => us.map .remove
  | .removeOne u => [.remove u]

/-- The same stores, read as sets. -/
structure Same (a b : Data) : Prop where
  kinds : a.kinds = b.kinds
  perms : a.perms = b.perms
  items : ∀ x, x ∈ a.items ↔ x ∈ b.items
  recs : ∀ x, x ∈ a.recs ↔ x ∈ b.recs
  tuples : ∀ x, x ∈ a.tuples ↔ x ∈ b.tuples
  roles : ∀ x, x ∈ a.roles ↔ x ∈ b.roles

theorem runSingles_append (d : Data) (a b : List Single) : runSingles d (a ++ b) = runSingles (runSingles d a) b := by
  simp [runSingles, List.foldl_append]

/-- **P-02, register.** Registering a list, with or without an owner, makes exactly the writes of registering each
item and then granting the owner the role on it. -/
theorem p02_register (d : Data) (k : Kind) (is : List Item) (own : Option (User × Role)) :
    runEach d (.regEach k is own) = runSingles d (singlesOf (.regEach k is own)) := by
  cases own with
  | none => simp [runEach, runSingles, singlesOf, entries, writes, singleWs, List.foldl_map]
  | some p =>
    obtain ⟨u, r⟩ := p
    simp [runEach, runSingles, singlesOf, entries, writes, singleWs, List.foldl_flatMap, applyAll, grantWs]

theorem grants_single (d : Data) (k : Kind) (i : Item) (u : User) (rs : List Role) :
    runSingles d ((rs.map (fun r => (⟨u, r, k, i⟩ : Grant))).map .grant) =
      applyAll d (rs.flatMap (fun r => grantWs ⟨u, r, k, i⟩)) := by
  induction rs generalizing d with
  | nil => rfl
  | cons r rs ih =>
    simp only [List.map_cons, List.flatMap_cons, applyAll_append]
    exact ih _

theorem grants_people (d : Data) (k : Kind) (i : Item) (us : List User) (rs : List Role) :
    runSingles d ((pairs k i us rs).map .grant) =
      us.foldl (fun d u => applyAll d (rs.flatMap (fun r => grantWs ⟨u, r, k, i⟩))) d := by
  induction us generalizing d with
  | nil => rfl
  | cons u us ih =>
    simp only [pairs, List.flatMap_cons, List.map_append, runSingles_append, List.foldl_cons] at ih ⊢
    rw [grants_single]
    exact ih _

theorem foldl_keep {α : Type} (l : List α) (d : Data) : l.foldl (fun d _ => d) d = d := by
  induction l with
  | nil => rfl
  | cons a l ih => simpa using ih

/-- **P-02, grant.** Granting lists of people and roles makes exactly the writes of the single grants, person by
person, role by role. -/
theorem p02_grant (d : Data) (k : Kind) (i : Item) (us : List User) (rs : List Role) :
    runEach d (.grantEach k i us rs) = runSingles d (singlesOf (.grantEach k i us rs)) := by
  simp only [singlesOf, grants_people, runEach, entries, writes]
  split
  · rename_i he
    cases us with
    | nil => rfl
    | cons u us =>
      cases rs with
      | nil => simp [applyAll, foldl_keep]
      | cons r rs => simp at he
  · rfl

/-- **P-02, remove members.** Removing a list of people is removing `member` from each, one after the other. -/
theorem p02_remove (d : Data) (us : List User) :
    runEach d (.removeEach us) = runSingles d (singlesOf (.removeEach us)) := by
  simp [runEach, runSingles, singlesOf, entries, writes, singleWs, List.foldl_map]

theorem pairs_nil {k : Kind} {i : Item} {us : List User} {rs : List Role} (h : us = [] ∨ rs = []) :
    pairs k i us rs = [] := by
  rcases h with rfl | rfl
  · rfl
  · induction us with
    | nil => rfl
    | cons u us ih => simp [pairs]

theorem revokes_single (d : Data) (G : List Grant) :
    runSingles d (G.map .revoke) = { d with tuples := d.tuples.filter (fun x => !G.contains x),
                                            recs := d.recs.filter (fun x => !G.contains x) } := by
  induction G generalizing d with
  | nil => cases d; simp [runSingles, filter_all]
  | cons g G ih =>
    show runSingles (applyAll d [.delTuple g, .delRec g]) (G.map .revoke) = _
    rw [ih]
    simp only [applyAll, List.foldl, apply, List.filter_filter]
    congr 1 <;> (apply List.filter_congr; intro a _; by_cases e : a = g <;> simp [e])

/-- **P-02, revoke.** A list revoke (every effect, then every record) leaves exactly what the single revocations
(effect, record, effect, record, …) leave. -/
theorem p02_revoke (d : Data) (k : Kind) (i : Item) (us : List User) (rs : List Role) :
    runEach d (.revokeEach k i us rs) = runSingles d (singlesOf (.revokeEach k i us rs)) := by
  by_cases h : us = [] ∨ rs = []
  · simp [runEach, entries, singlesOf, pairs_nil h, runSingles, h]
  · simp [runEach, entries, writes, singlesOf, revokes_single, applyAll_dropWs, h]

theorem del_single (d : Data) (k : Kind) (i : Item) :
    (applyAll d (singleWs d (.del k i))).kinds = d.kinds ∧ (applyAll d (singleWs d (.del k i))).perms = d.perms ∧
    (applyAll d (singleWs d (.del k i))).roles = d.roles ∧
    (∀ x, x ∈ (applyAll d (singleWs d (.del k i))).items ↔ x ∈ d.items ∧ x ≠ (k, i)) ∧
    (∀ x, x ∈ (applyAll d (singleWs d (.del k i))).recs ↔ x ∈ d.recs ∧ onItem k i x = false) ∧
    (∀ x, x ∈ (applyAll d (singleWs d (.del k i))).tuples ↔ x ∈ d.tuples ∧ ¬(x ∈ d.recs ∧ onItem k i x = true)) := by
  simp only [singleWs, applyAll_append, applyAll_dropWs]
  refine ⟨rfl, rfl, rfl, fun x => ?_, fun x => ?_, fun x => ?_⟩
  · simp [applyAll, apply, List.mem_filter]
  · simp [applyAll, apply, List.mem_filter]
    intro hx; cases onItem k i x <;> simp [hx]
  · simp [applyAll, apply, List.mem_filter]
    intro _; by_cases h : x ∈ d.recs <;> simp [h]

theorem del_singles (d : Data) (k : Kind) (is : List Item) :
    (runSingles d (is.map (.del k))).kinds = d.kinds ∧ (runSingles d (is.map (.del k))).perms = d.perms ∧
    (runSingles d (is.map (.del k))).roles = d.roles ∧
    (∀ x, x ∈ (runSingles d (is.map (.del k))).items ↔ x ∈ d.items ∧ ¬(x.1 = k ∧ x.2 ∈ is)) ∧
    (∀ x, x ∈ (runSingles d (is.map (.del k))).recs ↔ x ∈ d.recs ∧ onAny k is x = false) ∧
    (∀ x, x ∈ (runSingles d (is.map (.del k))).tuples ↔ x ∈ d.tuples ∧ ¬(x ∈ d.recs ∧ onAny k is x = true)) := by
  induction is generalizing d with
  | nil => simp [runSingles, onAny]
  | cons i is ih =>
    obtain ⟨a1, a2, a3, a4, a5, a6⟩ := del_single d k i
    obtain ⟨b1, b2, b3, b4, b5, b6⟩ := ih (applyAll d (singleWs d (.del k i)))
    have e : runSingles d ((i :: is).map (.del k)) = runSingles (applyAll d (singleWs d (.del k i))) (is.map (.del k)) := rfl
    rw [e]
    refine ⟨b1.trans a1, b2.trans a2, b3.trans a3, fun x => ?_, fun x => ?_, fun x => ?_⟩
    · rw [b4, a4]; obtain ⟨x1, x2⟩ := x; simp; constructor
      · rintro ⟨⟨h1, h2⟩, h3⟩; exact ⟨h1, fun hk => ⟨fun e => h2 hk e, h3 hk⟩⟩
      · rintro ⟨h1, h2⟩; exact ⟨⟨h1, fun hk e => (h2 hk).1 e⟩, fun hk => (h2 hk).2⟩
    · rw [b5, a5]; simp [onAny, onItem]; constructor
      · rintro ⟨⟨h1, h2⟩, h3⟩; exact ⟨h1, fun hk => ⟨h2 hk, h3 hk⟩⟩
      · rintro ⟨h1, h2⟩; exact ⟨⟨h1, fun hk => (h2 hk).1⟩, fun hk => (h2 hk).2⟩
    · rw [b6, a6, a5]; simp [onAny, onItem]; constructor
      · rintro ⟨⟨h1, h2⟩, h3⟩; exact ⟨h1, fun hr hk => ⟨h2 hr hk, h3 hr (fun hk' => h2 hr hk') hk⟩⟩
      · rintro ⟨h1, h2⟩; exact ⟨⟨h1, fun hr hk => (h2 hr hk).1⟩, fun hr _ hk => (h2 hr hk).2⟩

theorem del_each (d : Data) (k : Kind) (is : List Item) :
    (runEach d (.delEach k is)).kinds = d.kinds ∧ (runEach d (.delEach k is)).perms = d.perms ∧
    (runEach d (.delEach k is)).roles = d.roles ∧
    (∀ x, x ∈ (runEach d (.delEach k is)).items ↔ x ∈ d.items ∧ ¬(x.1 = k ∧ x.2 ∈ is)) ∧
    (∀ x, x ∈ (runEach d (.delEach k is)).recs ↔ x ∈ d.recs ∧ onAny k is x = false) ∧
    (∀ x, x ∈ (runEach d (.delEach k is)).tuples ↔ x ∈ d.tuples ∧ ¬(x ∈ d.recs ∧ onAny k is x = true)) := by
  cases is with
  | nil => simp [runEach, entries, onAny]
  | cons i0 is0 =>
  simp only [runEach, entries, writes, Cfg.real, ite_true, List.foldl, applyAll_append, applyAll_delTuples,
    List.isEmpty_cons, Bool.false_eq_true, ite_false]
  refine ⟨rfl, rfl, rfl, fun x => ?_, fun x => ?_, fun x => ?_⟩
  · obtain ⟨x1, x2⟩ := x; simp [applyAll, apply, List.mem_filter]
    intro _; by_cases h : x1 = k <;> simp [h]
  · simp [applyAll, apply, List.mem_filter]
  · simp [applyAll, apply, List.mem_filter]
    intro _; by_cases h : x ∈ d.recs <;> simp [h]

/-- **P-02, delete.** A list delete (the effects of every item's grants, then the items and their records in one
transaction) leaves the stores, read as sets, as the single deletions leave them. -/
theorem p02_delete (d : Data) (k : Kind) (is : List Item) :
    Same (runEach d (.delEach k is)) (runSingles d (singlesOf (.delEach k is))) := by
  obtain ⟨a1, a2, a3, a4, a5, a6⟩ := del_each d k is
  obtain ⟨b1, b2, b3, b4, b5, b6⟩ := del_singles d k is
  show Same _ (runSingles d (is.map (.del k)))
  exact ⟨a1.trans b1.symm, a2.trans b2.symm, fun x => (a4 x).trans (b4 x).symm, fun x => (a5 x).trans (b5 x).symm,
    fun x => (a6 x).trans (b6 x).symm, fun x => by rw [a3, b3]⟩

/-! ## P-05: the same list sent again

A call that stopped part-way has made some of its writes. Sent again, with nothing else going on in between, it ends
where the call would have ended had it succeeded the first time. -/

def isAdd : W → Bool
  | .addItem .. | .addRec _ | .addTuple _ => true
  | _ => false

theorem adds_mem {ws : List W} (h : ∀ w, w ∈ ws → isAdd w = true) (d : Data) :
    (applyAll d ws).kinds = d.kinds ∧ (applyAll d ws).perms = d.perms ∧ (applyAll d ws).roles = d.roles ∧
    (∀ x, x ∈ (applyAll d ws).items ↔ x ∈ d.items ∨ W.addItem x.1 x.2 ∈ ws) ∧
    (∀ x, x ∈ (applyAll d ws).recs ↔ x ∈ d.recs ∨ W.addRec x ∈ ws) ∧
    (∀ x, x ∈ (applyAll d ws).tuples ↔ x ∈ d.tuples ∨ W.addTuple x ∈ ws) := by
  induction ws generalizing d with
  | nil => simp [applyAll]
  | cons w ws ih =>
    have hw := h w (List.mem_cons_self ..)
    obtain ⟨a, b, c, e, f, g⟩ := ih (fun w' hw' => h w' (List.mem_cons_of_mem _ hw')) (apply d w)
    have e0 : applyAll d (w :: ws) = applyAll (apply d w) ws := rfl
    rw [e0]
    cases w <;> simp [isAdd] at hw
    · refine ⟨a, b, c, fun x => (e x).trans ?_, fun x => (f x).trans ?_, fun x => (g x).trans ?_⟩
      · obtain ⟨x1, x2⟩ := x
        simp only [apply, List.mem_cons, W.addItem.injEq, Prod.mk.injEq]
        constructor
        · rintro ((h1 | h1) | h1)
          · exact Or.inr (Or.inl h1)
          · exact Or.inl h1
          · exact Or.inr (Or.inr h1)
        · rintro (h1 | h1 | h1)
          · exact Or.inl (Or.inr h1)
          · exact Or.inl (Or.inl h1)
          · exact Or.inr h1
      · simp [apply]
      · simp [apply]
    · refine ⟨a, b, c, fun x => (e x).trans ?_, fun x => (f x).trans ?_, fun x => (g x).trans ?_⟩
      · simp [apply]
      · simp only [apply, List.mem_cons, W.addRec.injEq]
        constructor
        · rintro ((h1 | h1) | h1)
          · exact Or.inr (Or.inl h1)
          · exact Or.inl h1
          · exact Or.inr (Or.inr h1)
        · rintro (h1 | h1 | h1)
          · exact Or.inl (Or.inr h1)
          · exact Or.inl (Or.inl h1)
          · exact Or.inr h1
      · simp [apply]
    · refine ⟨a, b, c, fun x => (e x).trans ?_, fun x => (f x).trans ?_, fun x => (g x).trans ?_⟩
      · simp [apply]
      · simp [apply]
      · simp only [apply, List.mem_cons, W.addTuple.injEq]
        constructor
        · rintro ((h1 | h1) | h1)
          · exact Or.inr (Or.inl h1)
          · exact Or.inl h1
          · exact Or.inr (Or.inr h1)
        · rintro (h1 | h1 | h1)
          · exact Or.inl (Or.inr h1)
          · exact Or.inl (Or.inl h1)
          · exact Or.inr h1

/-- Writes that only add: made again after some of them were made, they leave what making them once leaves. -/
theorem p05_adds {ws pre post : List W} (h : ∀ w, w ∈ ws → isAdd w = true) (hs : ws = pre ++ post) (d : Data) :
    Same (applyAll (applyAll d pre) ws) (applyAll d ws) := by
  have hsub : ∀ w, w ∈ pre → w ∈ ws := fun w hw => by simp [hs, hw]
  have hp : ∀ w, w ∈ pre → isAdd w = true := fun w hw => h w (hsub w hw)
  obtain ⟨a1, a2, a3, a4, a5, a6⟩ := adds_mem h (applyAll d pre)
  obtain ⟨b1, b2, b3, b4, b5, b6⟩ := adds_mem hp d
  obtain ⟨c1, c2, c3, c4, c5, c6⟩ := adds_mem h d
  refine ⟨by rw [a1, b1, c1], by rw [a2, b2, c2], fun x => ?_, fun x => ?_, fun x => ?_, fun x => by rw [a3, b3, c3]⟩
  · rw [a4, b4, c4]; constructor
    · rintro ((h1 | h1) | h1)
      · exact Or.inl h1
      · exact Or.inr (hsub _ h1)
      · exact Or.inr h1
    · rintro (h1 | h1)
      · exact Or.inl (Or.inl h1)
      · exact Or.inr h1
  · rw [a5, b5, c5]; constructor
    · rintro ((h1 | h1) | h1)
      · exact Or.inl h1
      · exact Or.inr (hsub _ h1)
      · exact Or.inr h1
    · rintro (h1 | h1)
      · exact Or.inl (Or.inl h1)
      · exact Or.inr h1
  · rw [a6, b6, c6]; constructor
    · rintro ((h1 | h1) | h1)
      · exact Or.inl h1
      · exact Or.inr (hsub _ h1)
      · exact Or.inr h1
    · rintro (h1 | h1)
      · exact Or.inl (Or.inl h1)
      · exact Or.inr h1

/-- Every write of a list register or a list grant, in order. They do not depend on what the stores hold. -/
def allWrites (f : Form) : List W := (entries f).flatMap (writes .real ⟨[], [], [], [], [], []⟩ f)

theorem runEach_register (d : Data) (k : Kind) (is : List Item) (own : Option (User × Role)) :
    runEach d (.regEach k is own) = applyAll d (allWrites (.regEach k is own)) := by
  cases own with
  | none => simp [runEach, allWrites, applyAll, entries, writes, List.foldl_flatMap]
  | some p => obtain ⟨u, r⟩ := p; simp [runEach, allWrites, applyAll, entries, writes, List.foldl_flatMap]

theorem runEach_grant (d : Data) (k : Kind) (i : Item) (us : List User) (rs : List Role) :
    runEach d (.grantEach k i us rs) = applyAll d (allWrites (.grantEach k i us rs)) := by
  simp [runEach, allWrites, applyAll, entries, writes, List.foldl_flatMap]

/-- **P-05, register.** A list register that stopped after any number of its writes, sent again, leaves the stores
(read as sets) as the call succeeding once would have: an item already registered, a record or a grant already made
are not made twice. -/
theorem p05_register (d : Data) (k : Kind) (is : List Item) (own : Option (User × Role)) (pre post : List W)
    (hs : allWrites (.regEach k is own) = pre ++ post) :
    Same (runEach (applyAll d pre) (.regEach k is own)) (runEach d (.regEach k is own)) := by
  rw [runEach_register, runEach_register]
  refine p05_adds (fun w hw => ?_) hs d
  cases own with
  | none => simp [allWrites, entries, writes] at hw; obtain ⟨i, _, rfl⟩ := hw; rfl
  | some p =>
    obtain ⟨u, r⟩ := p
    simp [allWrites, entries, writes, grantWs] at hw
    obtain ⟨i, _, rfl | rfl | rfl⟩ := hw <;> rfl

/-- **P-05, grant.** The same for a list grant. -/
theorem p05_grant (d : Data) (k : Kind) (i : Item) (us : List User) (rs : List Role) (pre post : List W)
    (hs : allWrites (.grantEach k i us rs) = pre ++ post) :
    Same (runEach (applyAll d pre) (.grantEach k i us rs)) (runEach d (.grantEach k i us rs)) := by
  rw [runEach_grant, runEach_grant]
  refine p05_adds (fun w hw => ?_) hs d
  simp only [allWrites, entries, writes, List.mem_flatMap, grantWs] at hw
  obtain ⟨u, _, r, _, hw⟩ := hw
  simp at hw
  rcases hw with rfl | rfl <;> rfl

/-- With an owner, the checks pass again: after any of the call's own writes for an item, that item is still not
"taken" (nobody holds a role on it, or the owner already holds this one). -/
theorem resend_not_taken {d : Data} {g : Grant} (h : taken d g = false) (pre : List W)
    (hp : ∀ w, w ∈ pre → w = .addItem g.kind g.item ∨ w = .addRec g ∨ w = .addTuple g) :
    taken (applyAll d pre) g = false := by
  induction pre generalizing d with
  | nil => exact h
  | cons w pre ih =>
    refine ih (d := apply d w) ?_ (fun w' hw' => hp w' (List.mem_cons_of_mem _ hw'))
    rcases hp w (List.mem_cons_self ..) with rfl | rfl | rfl
    · exact h
    · simp [taken, apply]
    · exact h

/-- **P-05, revoke.** A list revoke that stopped after any of its effects and any of its records were removed, sent
again, leaves what the call succeeding once would have: a revocation already made is not an error. -/
theorem p05_revoke (d : Data) (k : Kind) (i : Item) (us : List User) (rs : List Role) (L1 L2 : List Grant)
    (h1 : ∀ g, g ∈ L1 → g ∈ pairs k i us rs) (h2 : ∀ g, g ∈ L2 → g ∈ pairs k i us rs) :
    Same (runEach (applyAll d (L1.map .delTuple ++ L2.map .delRec)) (.revokeEach k i us rs))
      (runEach d (.revokeEach k i us rs)) := by
  have e : ∀ d', runEach d' (.revokeEach k i us rs) = applyAll d' (dropWs (pairs k i us rs)) := fun d' => by
    by_cases h : us = [] ∨ rs = []
    · simp [runEach, entries, h, pairs_nil h, dropWs, applyAll]
    · simp [runEach, entries, writes, h]
  rw [e, e, applyAll_dropWs, applyAll_dropWs, applyAll_append, applyAll_delTuples, applyAll_delRecs]
  refine ⟨rfl, rfl, fun x => Iff.rfl, fun x => ?_, fun x => ?_, fun x => Iff.rfl⟩
  · simp only [List.mem_filter]
    constructor
    · rintro ⟨⟨a, _⟩, b⟩; exact ⟨a, b⟩
    · rintro ⟨a, b⟩; refine ⟨⟨a, ?_⟩, b⟩
      simp at b ⊢; exact fun hx => b (h2 x hx)
  · simp only [List.mem_filter]
    constructor
    · rintro ⟨⟨a, _⟩, b⟩; exact ⟨a, b⟩
    · rintro ⟨a, b⟩; refine ⟨⟨a, ?_⟩, b⟩
      simp at b ⊢; exact fun hx => b (h1 x hx)

/-- **P-05, delete.** A list delete that stopped after any of its effects were removed (its records and items are
then untouched: P-10), sent again, leaves what the call succeeding once would have. -/
theorem p05_delete (d : Data) (k : Kind) (is : List Item) (L1 : List Grant)
    (h1 : ∀ g, g ∈ L1 → g ∈ d.recs ∧ onAny k is g = true) :
    Same (runEach (applyAll d (L1.map .delTuple)) (.delEach k is)) (runEach d (.delEach k is)) := by
  rw [applyAll_delTuples]
  obtain ⟨a1, a2, a3, a4, a5, a6⟩ := del_each { d with tuples := d.tuples.filter (fun x => !L1.contains x) } k is
  obtain ⟨b1, b2, b3, b4, b5, b6⟩ := del_each d k is
  refine ⟨a1.trans b1.symm, a2.trans b2.symm, fun x => (a4 x).trans (b4 x).symm, fun x => (a5 x).trans (b5 x).symm,
    fun x => (a6 x).trans ((b6 x).trans ?_).symm, fun x => by rw [a3, b3]⟩
  simp only [List.mem_filter]
  constructor
  · rintro ⟨a, b⟩; refine ⟨⟨a, ?_⟩, b⟩
    simp; exact fun hx => b (h1 x hx)
  · rintro ⟨⟨a, _⟩, b⟩; exact ⟨a, b⟩

theorem remove_single (d : Data) (u : User) :
    (applyAll d (removeWs d u)).kinds = d.kinds ∧ (applyAll d (removeWs d u)).perms = d.perms ∧
    (applyAll d (removeWs d u)).items = d.items ∧
    (∀ x, x ∈ (applyAll d (removeWs d u)).recs ↔ x ∈ d.recs ∧ x.user ≠ u) ∧
    (∀ x, x ∈ (applyAll d (removeWs d u)).tuples ↔ x ∈ d.tuples ∧ ¬(x ∈ d.recs ∧ x.user = u)) ∧
    (∀ x, x ∈ (applyAll d (removeWs d u)).roles ↔ x ∈ d.roles ∧ x.1 ≠ u) := by
  simp only [removeWs, applyAll_append, applyAll_dropWs]
  split
  · refine ⟨rfl, rfl, rfl, fun x => ?_, fun x => ?_, fun x => ?_⟩
    · simp [applyAll, apply, List.mem_filter]
      intro h1 h2; exact absurd h1 h2
    · simp [applyAll, apply, List.mem_filter]
      intro _; by_cases h : x ∈ d.recs <;> simp [h]
    · simp [applyAll, apply, List.mem_filter]
  · rename_i hno
    refine ⟨rfl, rfl, rfl, fun x => ?_, fun x => ?_, fun x => ?_⟩
    · simp [applyAll, List.mem_filter]
      intro h1 h2; exact absurd h1 h2
    · simp [applyAll, List.mem_filter]
      intro _; by_cases h : x ∈ d.recs <;> simp [h]
    · simp [applyAll]
      intro hx e
      exact hno (List.any_eq_true.mpr ⟨x, hx, by simp [e]⟩)

theorem remove_each (d : Data) (us : List User) :
    (runEach d (.removeEach us)).kinds = d.kinds ∧ (runEach d (.removeEach us)).perms = d.perms ∧
    (runEach d (.removeEach us)).items = d.items ∧
    (∀ x, x ∈ (runEach d (.removeEach us)).recs ↔ x ∈ d.recs ∧ x.user ∉ us) ∧
    (∀ x, x ∈ (runEach d (.removeEach us)).tuples ↔ x ∈ d.tuples ∧ ¬(x ∈ d.recs ∧ x.user ∈ us)) ∧
    (∀ x, x ∈ (runEach d (.removeEach us)).roles ↔ x ∈ d.roles ∧ x.1 ∉ us) := by
  induction us generalizing d with
  | nil => simp [runEach, entries]
  | cons u us ih =>
    obtain ⟨a1, a2, a3, a4, a5, a6⟩ := remove_single d u
    obtain ⟨b1, b2, b3, b4, b5, b6⟩ := ih (applyAll d (removeWs d u))
    have e : runEach d (.removeEach (u :: us)) = runEach (applyAll d (removeWs d u)) (.removeEach us) := rfl
    rw [e]
    refine ⟨b1.trans a1, b2.trans a2, b3.trans a3, fun x => ?_, fun x => ?_, fun x => ?_⟩
    · rw [b4, a4]; simp; constructor
      · rintro ⟨⟨h1, h2⟩, h3⟩; exact ⟨h1, h2, h3⟩
      · rintro ⟨h1, h2, h3⟩; exact ⟨⟨h1, h2⟩, h3⟩
    · rw [b5, a5, a4]; simp; constructor
      · rintro ⟨⟨h1, h2⟩, h3⟩; exact ⟨h1, fun hr => ⟨h2 hr, h3 hr (h2 hr)⟩⟩
      · rintro ⟨h1, h2⟩; exact ⟨⟨h1, fun hr => (h2 hr).1⟩, fun hr _ => (h2 hr).2⟩
    · rw [b6, a6]; simp; constructor
      · rintro ⟨⟨h1, h2⟩, h3⟩; exact ⟨h1, h2, h3⟩
      · rintro ⟨h1, h2, h3⟩; exact ⟨⟨h1, h2⟩, h3⟩

/-- What a list removal that stopped part-way can have left of `d`: nothing added, nothing changed but grants and
roles of people of the list, an effect gone only where it was on record, and still no effect without its record. -/
structure Left (d d' : Data) (us : List User) : Prop where
  recorded : Recorded d'
  kinds : d'.kinds = d.kinds
  perms : d'.perms = d.perms
  items : d'.items = d.items
  recs : ∀ x, x ∈ d'.recs → x ∈ d.recs
  recsGone : ∀ x, x ∈ d.recs → x ∉ d'.recs → x.user ∈ us
  tuples : ∀ x, x ∈ d'.tuples → x ∈ d.tuples
  tuplesGone : ∀ x, x ∈ d.tuples → x ∉ d'.tuples → x ∈ d.recs ∧ x.user ∈ us
  roles : ∀ x, x ∈ d'.roles → x ∈ d.roles
  rolesGone : ∀ x, x ∈ d.roles → x ∉ d'.roles → x.1 ∈ us

theorem left_refl {d : Data} (h : Recorded d) (us : List User) : Left d d us :=
  ⟨h, rfl, rfl, rfl, fun _ hx => hx, fun _ hx hn => absurd hx hn, fun _ hx => hx, fun _ hx hn => absurd hx hn,
    fun _ hx => hx, fun _ hx hn => absurd hx hn⟩

/-- Each write of a removal of someone of the list keeps it so: an effect of theirs that is on record, a record of
theirs whose effect is gone, their roles once their grants are gone. -/
theorem left_write {d d' : Data} {us : List User} {w : W} (L : Left d d' us) (hok : ok d' w)
    (hw : (∃ g, w = .delTuple g ∧ g ∈ d'.recs ∧ g.user ∈ us) ∨ (∃ g, w = .delRec g ∧ g.user ∈ us) ∨
      (∃ u, w = .rmRoles u ∧ u ∈ us)) : Left d (apply d' w) us := by
  have hr := apply_recorded L.recorded hok
  rcases hw with ⟨g, rfl, hg, hu⟩ | ⟨g, rfl, hu⟩ | ⟨u, rfl, hu⟩
  · refine ⟨hr, L.kinds, L.perms, L.items, L.recs, L.recsGone, fun x hx => L.tuples x (List.mem_filter.mp hx).1,
      fun x hx hn => ?_, L.roles, L.rolesGone⟩
    by_cases e : x = g
    · subst e; exact ⟨L.recs x hg, hu⟩
    · exact L.tuplesGone x hx (fun h' => hn (List.mem_filter.mpr ⟨h', by simp [e]⟩))
  · refine ⟨hr, L.kinds, L.perms, L.items, fun x hx => L.recs x (List.mem_filter.mp hx).1, fun x hx hn => ?_,
      L.tuples, L.tuplesGone, L.roles, L.rolesGone⟩
    by_cases e : x = g
    · subst e; exact hu
    · exact L.recsGone x hx (fun h' => hn (List.mem_filter.mpr ⟨h', by simp [e]⟩))
  · refine ⟨hr, L.kinds, L.perms, L.items, L.recs, L.recsGone, L.tuples, L.tuplesGone,
      fun x hx => L.roles x (List.mem_filter.mp hx).1, fun x hx hn => ?_⟩
    by_cases e : x.1 = u
    · rw [e]; exact hu
    · exact L.rolesGone x hx (fun h' => hn (List.mem_filter.mpr ⟨h', by simp [e]⟩))

/-- **P-05, remove members.** From whatever a list removal that stopped part-way left, the same list sent again ends
where the call succeeding once would have. -/
theorem p05_remove {d d' : Data} {us : List User} (L : Left d d' us) :
    Same (runEach d' (.removeEach us)) (runEach d (.removeEach us)) := by
  obtain ⟨a1, a2, a3, a4, a5, a6⟩ := remove_each d' us
  obtain ⟨b1, b2, b3, b4, b5, b6⟩ := remove_each d us
  refine ⟨by rw [a1, b1, L.kinds], by rw [a2, b2, L.perms], fun x => by rw [a3, b3, L.items],
    fun x => (a4 x).trans ((b4 x).trans ?_).symm, fun x => (a5 x).trans ((b5 x).trans ?_).symm,
    fun x => (a6 x).trans ((b6 x).trans ?_).symm⟩
  · constructor
    · rintro ⟨h1, h2⟩
      exact ⟨Classical.byContradiction (fun hn => h2 (L.recsGone x h1 hn)), h2⟩
    · rintro ⟨h1, h2⟩; exact ⟨L.recs x h1, h2⟩
  · constructor
    · rintro ⟨h1, h2⟩
      have h3 : x ∈ d'.tuples := Classical.byContradiction (fun hn => h2 (L.tuplesGone x h1 hn))
      exact ⟨h3, fun h4 => h2 ⟨L.recs x h4.1, h4.2⟩⟩
    · rintro ⟨h1, h2⟩
      exact ⟨L.tuples x h1, fun h4 => h2 ⟨L.recorded x h1, h4.2⟩⟩
  · constructor
    · rintro ⟨h1, h2⟩
      exact ⟨Classical.byContradiction (fun hn => h2 (L.rolesGone x h1 hn)), h2⟩
    · rintro ⟨h1, h2⟩; exact ⟨L.roles x h1, h2⟩

/-! ## The states the theorems speak of are reached -/

open Act in
/-- One type (1), two roles that permit something on it (5, 6), two members (7, 8). -/
def setup : List Act := [redefine [1] [(5, 1), (6, 1)], setRoles [(7, 0), (8, 0)]]

open Act in
/-- Item 3 is registered by a single call. -/
def item3 : List Act := [single (.reg 1 3) 9, write, endTurn]

def endedWith (s : State) (t : Nat) (o : Outcome) (w : Nat) : Bool :=
  match s.th t with
  | .ended o' w' _ => decide (o' = o) && w' == w
  | _ => false

def isWaiting (s : State) (t : Nat) : Bool :=
  match s.th t with
  | .waiting _ => true
  | _ => false

open Act in
/-- Two items registered with an owner: done, six writes, the owner holds the role on both. -/
theorem reach_registered_with_owner : ∃ s, Reach .real s ∧
    (endedWith s 0 .done 6 && s.d.tuples.contains ⟨7, 5, 1, 3⟩ && s.d.tuples.contains ⟨7, 5, 1, 4⟩ &&
      s.d.items.contains (1, 4)) = true :=
  witness .real (setup ++ [pre 0 (.regEach 1 [3, 4] (some (7, 5))) 9, turn 0, write, write, write, endTurn,
    turn 0, write, write, write, endTurn]) _ (by decide)

open Act in
/-- LS-5: a disable between two people of a list grant stops the rest; the answer is 422 "may have been made", the
first person's grant stays. -/
theorem reach_stopped_by_disable : ∃ s, Reach .real s ∧
    (endedWith s 0 (.partly false) 2 && s.d.tuples.contains ⟨7, 5, 1, 3⟩ && !s.d.recs.contains ⟨8, 5, 1, 3⟩) = true :=
  witness .real (setup ++ item3 ++ [pre 0 (.grantEach 1 3 [7, 8] [5]) 9, turn 0, write, write, endTurn,
    setDisabled true, turn 0]) _ (by decide)

open Act in
/-- LS-6: a disable before the first entry's turn is the plain refusal, and nothing was written. -/
theorem reach_first_entry_refused : ∃ s, Reach .real s ∧ (endedWith s 0 .rejected 0 && s.d.recs.isEmpty) = true :=
  witness .real (setup ++ item3 ++ [pre 0 (.grantEach 1 3 [7, 8] [5]) 9, setDisabled true, turn 0]) _ (by decide)

open Act in
/-- LS-R8: an item taken between the checks and its turn refuses the call: 409 when it is the first item. -/
theorem reach_item_taken_at_its_turn : ∃ s, Reach .real s ∧
    (endedWith s 0 .conflict 0 && !s.d.recs.contains ⟨7, 5, 1, 3⟩) = true :=
  witness .real (setup ++ [pre 0 (.regEach 1 [3] (some (7, 5))) 9] ++ item3 ++
    [single (.grant ⟨8, 6, 1, 3⟩) 9, write, write, endTurn, turn 0]) _ (by decide)

open Act in
/-- **P-07**: between two people of a list grant, another change of the app takes the lock. -/
theorem reach_change_between_entries : ∃ s, Reach .real s ∧ (isWaiting s 0 && s.hold.isSome) = true :=
  witness .real (setup ++ item3 ++ [pre 0 (.grantEach 1 3 [7, 8] [5]) 9, turn 0, write, write, endTurn,
    single (.reg 1 4) 9]) _ (by decide)

open Act in
/-- **P-07, the exception** (H-4, kept by the owner): while a list delete holds the lock, no other change starts. -/
theorem list_delete_holds_the_lock_throughout :
    (run .real init (setup ++ item3 ++ [single (.reg 1 4) 9, write, endTurn, pre 0 (.delEach 1 [3, 4]) 9, turn 0,
      single (.reg 1 5) 9])).isNone = true := by decide

open Act in
/-- **P-03**: an empty list of people takes no lock and is done. -/
theorem empty_grant_takes_no_lock : ∃ s, Reach .real s ∧ (endedWith s 0 .done 0 && s.hold.isNone) = true :=
  witness .real (setup ++ item3 ++ [pre 0 (.grantEach 1 3 [] [5]) 9, finish 0]) _ (by decide)

/-- **P-03, the empty list has no entry**, so it never takes the lock (`p03_no_entry_no_lock`): each list form with
nothing in it. -/
theorem p03_empty_has_no_entry (k : Kind) (i : Item) (us : List User) (rs : List Role) (o : Option (User × Role)) :
    entries (.regEach k [] o) = [] ∧ entries (.delEach k []) = [] ∧ entries (.grantEach k i [] rs) = [] ∧
    entries (.grantEach k i us []) = [] ∧ entries (.revokeEach k i [] rs) = [] ∧ entries (.revokeEach k i us []) = [] ∧
    entries (.removeEach []) = [] := by
  simp [entries]

/-- **P-03, still refused.** A call with no entry is refused all the same for a disabled app or a token from before
the cut-off. -/
theorem p03_empty_still_refused (d : Data) {f : Form} (he : entries f = []) : preCheck d false f = some .rejected := by
  cases f with
  | regEach k is o => simp [entries] at he; subst he; simp [preCheck, registrable, need]
  | delEach k is => simp [entries] at he; subst he; simp [preCheck, need]
  | grantEach k i us rs =>
    simp [entries] at he
    have hh : us = [] ∨ rs = [] := by
      by_cases h1 : us = []
      · exact Or.inl h1
      · by_cases h2 : rs = []
        · exact Or.inr h2
        · exact absurd (he h1 h2) h1
    rcases hh with rfl | rfl <;> simp [preCheck, need]
  | revokeEach k i us rs =>
    simp [entries] at he
    have hh : us = [] ∨ rs = [] := by
      by_cases h1 : us = []
      · exact Or.inl h1
      · exact Or.inr (he h1)
    rcases hh with rfl | rfl <;> simp [preCheck, need]
  | removeEach us => simp [entries] at he; subst he; simp [preCheck, need]
  | removeOne u => simp [entries] at he

open Act in
/-- **P-03**: an empty list delete takes no lock: it is done while another change holds the lock. (Until 2026-12-05
it took the lock, and answered 503 here.) -/
theorem empty_delete_takes_no_lock : ∃ s, Reach .real s ∧ (endedWith s 0 .done 0 && s.hold.isSome) = true :=
  witness .real (setup ++ [single (.reg 1 3) 9, pre 0 (.delEach 1 []) 9, finish 0]) _ (by decide)

open Act in
/-- The same for a list revoke with nobody in it. -/
theorem empty_revoke_takes_no_lock : ∃ s, Reach .real s ∧ (endedWith s 0 .done 0 && s.hold.isSome) = true :=
  witness .real (setup ++ item3 ++ [single (.reg 1 4) 9, pre 0 (.revokeEach 1 3 [] [5]) 9, finish 0]) _ (by decide)

open Act in
/-- And it is refused for a disabled app. -/
theorem empty_delete_refused_when_disabled : ∃ s, Reach .real s ∧ endedWith s 0 .rejected 0 = true :=
  witness .real (setup ++ [setDisabled true, pre 0 (.delEach 1 []) 9]) _ (by decide)

/-! ## P-04 where it used to fall short: a failure before any entry is done, after a write -/

open Act in
/-- (LS-7) Postgres failing in the first entry, after that entry has written: the item is registered, its grant
record fails, and the answer says some changes may have been made. -/
theorem first_entry_failure_says_may_have_been_made : ∃ s, Reach .real s ∧
    (endedWith s 0 (.partly true) 1 && s.d.items.contains (1, 3)) = true :=
  witness .real (setup ++ [pre 0 (.regEach 1 [3] (some (7, 5))) 9, turn 0, write, fail false]) _ (by decide)

open Act in
/-- (LS-D5) A list delete: the grants have left OpenFGA, the transaction fails. The record stays, without effect, and
the answer says so. -/
theorem list_delete_failure_says_may_have_been_made : ∃ s, Reach .real s ∧
    (endedWith s 0 (.partly true) 1 && s.d.recs.contains ⟨7, 5, 1, 3⟩ && s.d.tuples.isEmpty && s.d.items.contains (1, 3)) = true :=
  witness .real (setup ++ item3 ++ [single (.grant ⟨7, 5, 1, 3⟩) 9, write, write, endTurn,
    pre 0 (.delEach 1 [3]) 9, turn 0, write, fail false]) _ (by decide)

open Act in
/-- One person's roles with `member` among them (`remove_roles_each`): the grant's effect is gone, its record fails. -/
theorem remove_one_failure_says_may_have_been_made : ∃ s, Reach .real s ∧
    (endedWith s 0 (.partly true) 1 && s.d.roles.contains (7, 0) && s.d.tuples.isEmpty) = true :=
  witness .real (setup ++ item3 ++ [single (.grant ⟨7, 5, 1, 3⟩) 9, write, write, endTurn,
    pre 0 (.removeOne 7) 9, turn 0, write, fail false]) _ (by decide)

open Act in
/-- Its lock not had is the plain 503 (the lock is outside `part_way`). -/
theorem remove_one_lock_not_had_is_plain : ∃ s, Reach .real s ∧ endedWith s 0 .unreachable 0 = true :=
  witness .real (setup ++ [pre 0 (.removeOne 7) 9, lockFail 0]) _ (by decide)

open Act in
/-- The safe side of the new answer, as H-8: the very first write fails without effect, and the answer still says
some changes may have been made. -/
theorem first_write_fails_and_may_have_been_made_is_said : ∃ s, Reach .real s ∧
    (endedWith s 0 (.partly true) 0 && s.d.items.isEmpty) = true :=
  witness .real (setup ++ [pre 0 (.regEach 1 [3] none) 9, turn 0, fail false]) _ (by decide)

open Act in
/-- **H-8** (P-04, "errs on the safe side"): the lock not had for the first person of a list grant answers "some
changes may have been made" although none was. -/
theorem h8_may_have_been_made_when_nothing_was : ∃ s, Reach .real s ∧ endedWith s 0 (.partly true) 0 = true :=
  witness .real (setup ++ item3 ++ [pre 0 (.grantEach 1 3 [7, 8] [5]) 9, lockFail 0]) _ (by decide)

open Act in
/-- A list register answers that case plainly. -/
theorem register_lock_not_had_is_plain : ∃ s, Reach .real s ∧ endedWith s 0 .unreachable 0 = true :=
  witness .real (setup ++ [pre 0 (.regEach 1 [3] none) 9, lockFail 0]) _ (by decide)

/-! ## Each safeguard is needed -/

open Act in
/-- Without reading "taken" again under the item's hold: an item registered and granted to someone else between the
checks and its turn is handed to the owner as well (P-09 fails). In the real model that run ends in 409:
`reach_item_taken_at_its_turn`. -/
theorem mutant_no_owner_recheck : ∃ s, Reach { Cfg.real with ownerRecheck := false } s ∧
    (endedWith s 0 .done 3 && s.d.tuples.contains ⟨7, 5, 1, 3⟩ && s.d.tuples.contains ⟨8, 6, 1, 3⟩) = true :=
  witness _ (setup ++ [pre 0 (.regEach 1 [3] (some (7, 5))) 9] ++ item3 ++
    [single (.grant ⟨8, 6, 1, 3⟩) 9, write, write, endTurn, turn 0, write, write, write, endTurn]) _ (by decide)

open Act in
/-- Without reading each person's membership again under their hold: someone removed between the checks and their
turn is granted a role (INV-18 fails). -/
theorem mutant_no_member_recheck : ∃ s, Reach { Cfg.real with memberRecheck := false } s ∧
    (s.d.tuples.contains ⟨8, 5, 1, 3⟩ && !s.d.roles.contains (8, 0)) = true :=
  witness _ (setup ++ item3 ++ [pre 0 (.grantEach 1 3 [7, 8] [5]) 9, single (.remove 8) 9, write, endTurn,
    turn 0, write, write, endTurn, turn 0, write, write, endTurn]) _ (by decide)

open Act in
/-- In the real model that run stops at the second person: 422 "may have been made". -/
theorem real_member_recheck_stops_it : ∃ s, Reach .real s ∧
    (endedWith s 0 (.partly false) 2 && !s.d.recs.contains ⟨8, 5, 1, 3⟩) = true :=
  witness .real (setup ++ item3 ++ [pre 0 (.grantEach 1 3 [7, 8] [5]) 9, single (.remove 8) 9, write, endTurn,
    turn 0, write, write, endTurn, turn 0]) _ (by decide)

open Act in
/-- Without the one transaction: a list delete that fails between two items leaves one deleted and one registered
(P-10 fails). -/
theorem mutant_delete_not_one_transaction : ∃ s, Reach { Cfg.real with oneTx := false } s ∧
    (endedWith s 0 (.partly true) 1 && !s.d.items.contains (1, 3) && s.d.items.contains (1, 4)) = true :=
  witness _ (setup ++ item3 ++ [single (.reg 1 4) 9, write, endTurn, pre 0 (.delEach 1 [3, 4]) 9, turn 0, write,
    fail false]) _ (by decide)

open Act in
/-- Without `writing` on the writes of a hold (the code before 2026-12-05): Postgres failing in the first entry, after
the item is registered, answers 500, which says nothing of the change made (P-04 fails). -/
theorem mutant_no_writing_flag : ∃ s, Reach { Cfg.real with writing := false } s ∧
    (endedWith s 0 .crash 1 && s.d.items.contains (1, 3)) = true :=
  witness _ (setup ++ [pre 0 (.regEach 1 [3] (some (7, 5))) 9, turn 0, write, fail false]) _ (by decide)

open Act in
/-- The same for a list delete after the store acted. -/
theorem mutant_no_writing_flag_delete : ∃ s, Reach { Cfg.real with writing := false } s ∧
    (endedWith s 0 .crash 1 && s.d.recs.contains ⟨7, 5, 1, 3⟩ && s.d.tuples.isEmpty) = true :=
  witness _ (setup ++ item3 ++ [single (.grant ⟨7, 5, 1, 3⟩) 9, write, write, endTurn,
    pre 0 (.delEach 1 [3]) 9, turn 0, write, fail false]) _ (by decide)

/-! ## What the proofs rest on -/

#print axioms inv20
#print axioms inv18
#print axioms inv19_order
#print axioms inv19_result
#print axioms removal_roles_last
#print axioms roles_kept
#print axioms p09
#print axioms p10
#print axioms p10_failure
#print axioms p01_nothing_changed
#print axioms pre_register
#print axioms pre_register_owner
#print axioms pre_grant
#print axioms turn_grant
#print axioms turn_delete
#print axioms turn_revoke
#print axioms p03_no_entry_no_lock
#print axioms p04_done
#print axioms p04_in_hold
#print axioms p04_refused_at_turn
#print axioms p06_write_under_lock
#print axioms p06_hold_reads_again
#print axioms p02_register
#print axioms p02_grant
#print axioms p02_remove
#print axioms p02_revoke
#print axioms p02_delete
#print axioms p05_register
#print axioms p05_grant
#print axioms resend_not_taken
#print axioms p05_revoke
#print axioms p05_delete
#print axioms left_write
#print axioms p05_remove
#print axioms reach_registered_with_owner
#print axioms reach_stopped_by_disable
#print axioms reach_first_entry_refused
#print axioms reach_item_taken_at_its_turn
#print axioms reach_change_between_entries
#print axioms list_delete_holds_the_lock_throughout
#print axioms empty_grant_takes_no_lock
#print axioms p03_empty_has_no_entry
#print axioms p03_empty_still_refused
#print axioms empty_delete_takes_no_lock
#print axioms empty_revoke_takes_no_lock
#print axioms empty_delete_refused_when_disabled
#print axioms first_entry_failure_says_may_have_been_made
#print axioms list_delete_failure_says_may_have_been_made
#print axioms remove_one_failure_says_may_have_been_made
#print axioms remove_one_lock_not_had_is_plain
#print axioms first_write_fails_and_may_have_been_made_is_said
#print axioms mutant_no_writing_flag
#print axioms mutant_no_writing_flag_delete
#print axioms h8_may_have_been_made_when_nothing_was
#print axioms register_lock_not_had_is_plain
#print axioms mutant_no_owner_recheck
#print axioms mutant_no_member_recheck
#print axioms real_member_recheck_stops_it
#print axioms mutant_delete_not_one_transaction

end Lists
