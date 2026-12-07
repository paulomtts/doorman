/-
  Access.lean: members, roles, items, grants, the check, and the definition update; any number of apps.

  The four stores are plain data, kept per app: doorman's records in Postgres (items, grants), OpenFGA's tuples,
  Keycloak's role mappings of the app's client. Accounts are shared by all apps.
  Every change of an app runs under that app's lock (proved to be one holder at a time in Interleaving.lean), so each
  app has at most one change in progress: `pc` says how far it is. Every external call is one step. A change may stop
  after any step (`abort`): a call that failed without effect, a call that took effect but whose answer was lost
  (take the step, then `abort`), or the process dying. Changes of different apps interleave freely.
  Reading (the check, several permissions in one check, the list of allowed items) takes no lock and is a function
  of the state it reads.

  Code modelled (file · function):
    app/modules/access/application/services/grants_service.py · register, delete_resource, grant, revoke, allows,
      allows_each, allowed, _registered, _member, _write
    app/modules/access/application/services/membership_service.py · _invite (the steps of `invite`), add_roles,
      remove_roles, _drop_grants, _send_setup, _person
    app/modules/access/domain/catalog.py · require_type, require_roles, require_item_role, declared, action_of,
      is_granted_by_some_role, roles_granting
    app/modules/access/domain/person.py · may_act, awaits_setup, require_member
    app/modules/access/domain/page.py · wanted, cut
    app/modules/access/application/logic/catalogs.py · known
    app/modules/access/adapters/openfga_relations.py · write, delete, allows, allowed_actions, allowed_among
    app/modules/access/adapters/db_records.py · items, granted_items (what they select; `sortIds` is their ORDER BY)
    app/modules/apps/adapters/openfga_permission_model.py · _item, _via (what a check evaluates)
    app/modules/access/adapters/keycloak_directory.py · person, add_roles, remove_roles, create, send_setup
    app/modules/apps/application/services/registration_service.py · _apply (the update's test, its writes, and the
      give-back of the old definition to Keycloak when the save fails or is refused)
    app/modules/apps/application/logic/removals.py · removed_roles, still_in_use
    app/kernel/logic/roles.py · MEMBER, permits_on
    app/modules/apps/adapters/keycloak_identity.py · update, held_roles

  Not here: the cut-off and the token (Interleaving.lean); the calls with lists that change things (Lists.lean); the
  shared lock on names and titles and the title comparison of an update (it refuses before anything is written, or
  under the shared lock, which is the step `updSaveFail`); limits, the invitation caps, address and definition syntax,
  HTTP. `add_roles` and `remove_roles` with no role at all change nothing and are not a step. Roles and permissions
  given twice are done once in the code; here a list with a repeat has the same effect as without.
  Core Lean 4 only. No `sorry`, no axioms beyond Lean's own.
-/

namespace Access

set_option linter.unusedSimpArgs false
set_option linter.unusedVariables false

abbrev App := Nat
abbrev User := Nat
abbrev Role := Nat
abbrev Kind := Nat
abbrev Item := Nat
abbrev Action := Nat

/-- `MEMBER`, the built-in role every app's client has. -/
def member : Role := 0

/-- An item grant: a person holds a role on one item. The same shape is a record in Postgres and a tuple in OpenFGA. -/
structure Grant where
  user : User
  role : Role
  kind : Kind
  item : Item
  deriving DecidableEq

/-- What an app declared: resource types with their actions, roles with their permissions (`type:action`).
The code holds both as dicts; here a name listed twice reads as the union. -/
structure Def where
  kinds : List (Kind × List Action)
  roles : List (Role × List (Kind × Action))
  deriving DecidableEq

def hasKind (d : Def) (k : Kind) : Bool := d.kinds.any (fun p => p.1 == k)
def hasAction (d : Def) (k : Kind) (a : Action) : Bool := d.kinds.any (fun p => p.1 == k && p.2.contains a)
def hasRole (d : Def) (r : Role) : Bool := d.roles.any (fun p => p.1 == r)
/-- `permits_on(roles.get(role, ()), kind)`: the role has some permission on the type. -/
def permitsOn (d : Def) (r : Role) (k : Kind) : Bool := d.roles.any (fun p => p.1 == r && p.2.any (fun q => q.1 == k))
/-- `is_granted_by_some_role(permission)`. -/
def grantedBySome (d : Def) (k : Kind) (a : Action) : Bool := d.roles.any (fun p => p.2.contains (k, a))
/-- `require_roles`: each is `member` or a declared role. -/
def rolesOk (d : Def) (R : List Role) : Bool := R.all (fun r => r == member || hasRole d r)
/-- `Definition._check_roles`: `member` cannot be declared. -/
def validDef (d : Def) : Bool := d.roles.all (fun p => p.1 != member)

structure Acct where
  enabled : Bool
  activated : Bool
  deriving DecidableEq

/-- An account as one app sees it (`Person`). -/
structure Person where
  enabled : Bool
  activated : Bool
  roles : List Role

/-- `Catalog.declared`: of the roles held, those that are `member` or declared. -/
def declared (d : Def) (held : List Role) : List Role := held.filter (fun r => r == member || hasRole d r)

/-- What OpenFGA answers for `can_<action>` on an item, with the model `_item` writes: some declared role that
includes the permission is held app-wide (a contextual tuple) or granted on the item (a stored tuple). -/
def fgaAllows (d : Def) (held : List Role) (tuples : List Grant) (u : User) (k : Kind) (a : Action) (i : Item) : Bool :=
  d.roles.any (fun p => p.2.contains (k, a) && (held.contains p.1 || tuples.contains ⟨u, p.1, k, i⟩))

/-- After a non-member's grants are dropped: go on removing them, or go on inviting them. -/
inductive Cont where
  | rm
  | inv (R : List Role) (aw : Bool)
  deriving DecidableEq

/-- How far the app's change in progress is. -/
inductive Pc where
  | idle
  | grantFga (g : Grant)
  | revokeRec (g : Grant)
  | delFga (k : Kind) (i : Item)
  | delRecs (k : Kind) (i : Item)
  | dropFga (u : User) (c : Cont)
  | dropRecs (u : User) (c : Cont)
  | rmRoles (u : User)
  | invRead (u : User) (R : List Role)
  | invClear (u : User) (R : List Role) (aw : Bool)
  /-- `fresh`: the person was not a member when the invitation read them. `aw`: they await setup. -/
  | invAdd (u : User) (R : List Role) (aw : Bool) (fresh : Bool)
  | invMail (u : User) (R : List Role) (added : List Role) (fresh : Bool)
  | invBack (u : User) (R : List Role) (added : List Role) (fresh : Bool)
  | updFga (d' : Def)
  | updKc (d' : Def)
  | updSave (d' : Def)
  /-- The save failed or was refused: Keycloak is being given back the old definition. -/
  | updBack (d' : Def)
  deriving DecidableEq

/-- One app. -/
structure AppSt where
  /-- The definition; `none` until the app is registered. -/
  defn : Option Def
  disabled : Bool
  /-- Postgres: registered items, and the record of grants. -/
  items : List (Kind × Item)
  recs : List Grant
  /-- OpenFGA: the grants in force. -/
  tuples : List Grant
  /-- Keycloak: who holds which role of this app's client. -/
  roles : List (User × Role)
  /-- Setup mails sent for this app (ghost). -/
  mails : List User
  pc : Pc

abbrev Accts := User → Option Acct

structure State where
  accts : Accts
  apps : App → AppSt

def AppSt.empty : AppSt := ⟨none, false, [], [], [], [], [], .idle⟩

def init : State := ⟨fun _ => none, fun _ => AppSt.empty⟩

/-- The safeguards. `real` has them all; each mutant drops one. -/
structure Cfg where
  /-- A grant is recorded in Postgres before it is written to OpenFGA. -/
  recordFirst : Bool
  /-- Removing `member` drops the person's item grants before their roles. -/
  grantsFirst : Bool
  /-- An invitation to a non-member drops item grants left from before. -/
  inviteDrops : Bool
  /-- An invitation to a non-member removes roles left from before. -/
  inviteClears : Bool
  /-- An update is refused while what it removes is in use. -/
  inUse : Bool

def Cfg.real : Cfg := ⟨true, true, true, true, true⟩

/-- `still_in_use`: a type with items is gone, a granted (type, role) no longer permits, or a removed role is held. -/
def stillInUse (d d' : Def) (st : AppSt) : Bool :=
  st.items.any (fun p => !hasKind d' p.1) || st.recs.any (fun g => !permitsOn d' g.role g.kind) ||
  st.roles.any (fun p => hasRole d p.2 && !hasRole d' p.2)

/-- `open_to` without the cut-off: the app is registered with definition `d` and enabled. -/
abbrev isOpen (st : AppSt) (d : Def) : Prop := st.defn = some d ∧ st.disabled = false

def guard (p : Prop) [Decidable p] (r : Accts × AppSt) : Option (Accts × AppSt) := if p then some r else none

@[simp] theorem guard_eq_some {p : Prop} [Decidable p] {r r' : Accts × AppSt} : guard p r = some r' ↔ p ∧ r = r' := by
  unfold guard; split <;> simp_all

def onItem (k : Kind) (i : Item) (g : Grant) : Bool := g.kind == k && g.item == i

/-- The roles an invitation adds: `member` and those asked for, less those already held. -/
def toAdd (st : AppSt) (u : User) (R : List Role) : List Role := (member :: R).filter (fun r => !st.roles.contains (u, r))

inductive TAct where
  | register (d : Def) | setDisabled (b : Bool) | hand (rs : List (User × Role)) | abort
  | addItem (d : Def) (k : Kind) (i : Item)
  | grantRec (d : Def) (g : Grant) | grantFga (g : Grant)
  | revokeFga (d : Def) (g : Grant) | revokeRec (g : Grant)
  | delStart (d : Def) (k : Kind) (i : Item) | delTuple (k : Kind) (i : Item) (g : Grant) | delFgaDone (k : Kind) (i : Item)
  | delRec (k : Kind) (i : Item) (g : Grant) | delItem (k : Kind) (i : Item)
  | addRoles (d : Def) (u : User) (R : List Role) | rmPlain (d : Def) (u : User) (R : List Role)
  | rmStart (d : Def) (u : User) (R : List Role)
  | dropTuple (u : User) (c : Cont) (g : Grant) | dropFgaDone (u : User) (c : Cont) | dropRec (u : User) (c : Cont) (g : Grant)
  | dropDoneRm (u : User) | dropDoneInv (u : User) (R : List Role) (aw : Bool)
  | rmAll (u : User)
  | invFind (d : Def) (u : User) (R : List Role)
  | invReadMember (u : User) (R : List Role) (a : Acct) | invReadNew (u : User) (R : List Role) (a : Acct)
  | invClear (u : User) (R : List Role) (aw : Bool)
  | invAddMail (u : User) (R : List Role) (fresh : Bool) | invAddDone (u : User) (R : List Role) (fresh : Bool)
  | invMailOk (u : User) (R : List Role) (added : List Role) (fresh : Bool)
  | invMailFail (u : User) (R : List Role) (added : List Role) (fresh : Bool)
  | invBack (u : User) (R : List Role) (added : List Role) (fresh : Bool)
  | updStart (d d' : Def) | updFga (d' : Def) | updKcDrop (d' : Def) (r : Role) | updKcDone (d' : Def) | updSave (d' : Def)
  | updSaveFail (d' : Def) | updBackDrop (d' : Def) (r : Role) | updBackDone (d' : Def)

/-- One step of one app, on the shared accounts and the app's own state. -/
def nextA (c : Cfg) (ac : Accts) (st : AppSt) : TAct → Option (Accts × AppSt)
  -- Registration (in full in Registration.lean): the app starts enabled, with nothing.
  | .register d => guard (st.defn = none ∧ validDef d = true) (ac, { st with defn := some d })
  -- An operator disables or enables the app.
  | .setDisabled b => guard (st.defn ≠ none) (ac, { st with disabled := b })
  -- Somebody edits the client's role mappings by hand in Keycloak, between two changes (A5 broken).
  | .hand rs => guard (st.pc = .idle ∧ rs.all (fun p => (ac p.1).isSome) = true) (ac, { st with roles := rs })
  -- The change in progress stops here.
  | .abort => guard (st.pc ≠ .idle) (ac, { st with pc := .idle })
  -- register: `require_type`, then the record.
  | .addItem d k i => guard (st.pc = .idle ∧ isOpen st d ∧ hasKind d k = true) (ac, { st with items := (k, i) :: st.items })
  -- grant: `_registered`, `require_item_role`, the person read fresh and a member; then the record, then OpenFGA.
  | .grantRec d g => guard (st.pc = .idle ∧ isOpen st d ∧ hasKind d g.kind = true ∧ (g.kind, g.item) ∈ st.items ∧
        permitsOn d g.role g.kind = true ∧ (ac g.user).isSome = true ∧ (g.user, member) ∈ st.roles)
      (ac, if c.recordFirst then { st with recs := g :: st.recs, pc := .grantFga g }
           else { st with tuples := g :: st.tuples, pc := .grantFga g })
  | .grantFga g => guard (st.pc = .grantFga g)
      (ac, if c.recordFirst then { st with tuples := g :: st.tuples, pc := .idle }
           else { st with recs := g :: st.recs, pc := .idle })
  -- revoke: OpenFGA first, then the record.
  | .revokeFga d g => guard (st.pc = .idle ∧ isOpen st d ∧ hasKind d g.kind = true ∧ (g.kind, g.item) ∈ st.items ∧
        permitsOn d g.role g.kind = true)
      (ac, { st with tuples := st.tuples.filter (fun x => x != g), pc := .revokeRec g })
  | .revokeRec g => guard (st.pc = .revokeRec g) (ac, { st with recs := st.recs.filter (fun x => x != g), pc := .idle })
  -- delete_resource: the recorded grants on the item go from OpenFGA (in batches: any one at a time here), then
  -- from the record one by one, then the item.
  | .delStart d k i => guard (st.pc = .idle ∧ isOpen st d ∧ hasKind d k = true ∧ (k, i) ∈ st.items) (ac, { st with pc := .delFga k i })
  | .delTuple k i g => guard (st.pc = .delFga k i ∧ onItem k i g = true ∧ g ∈ st.recs)
      (ac, { st with tuples := st.tuples.filter (fun x => x != g) })
  | .delFgaDone k i => guard (st.pc = .delFga k i ∧ st.tuples.all (fun g => !(onItem k i g && st.recs.contains g)) = true)
      (ac, { st with pc := .delRecs k i })
  | .delRec k i g => guard (st.pc = .delRecs k i ∧ onItem k i g = true) (ac, { st with recs := st.recs.filter (fun x => x != g) })
  | .delItem k i => guard (st.pc = .delRecs k i ∧ st.recs.all (fun g => !onItem k i g) = true)
      (ac, { st with items := st.items.filter (fun x => x != (k, i)), pc := .idle })
  -- add_roles: only for a member.
  | .addRoles d u R => guard (st.pc = .idle ∧ isOpen st d ∧ rolesOk d R = true ∧ (ac u).isSome = true ∧ (u, member) ∈ st.roles)
      (ac, { st with roles := R.map (fun r => (u, r)) ++ st.roles })
  -- remove_roles without `member`: one call.
  | .rmPlain d u R => guard (st.pc = .idle ∧ isOpen st d ∧ rolesOk d R = true ∧ member ∉ R)
      (ac, { st with roles := st.roles.filter (fun p => !(p.1 == u && R.contains p.2)) })
  -- remove_roles with `member`: `_drop_grants` first, then every role the person holds.
  | .rmStart d u R => guard (st.pc = .idle ∧ isOpen st d ∧ rolesOk d R = true ∧ member ∈ R)
      (ac, { st with pc := if c.grantsFirst then .dropFga u .rm else .rmRoles u })
  -- `_drop_grants`: the person's recorded grants go from OpenFGA, then from the record.
  | .dropTuple u k g => guard (st.pc = .dropFga u k ∧ g.user = u ∧ g ∈ st.recs)
      (ac, { st with tuples := st.tuples.filter (fun x => x != g) })
  | .dropFgaDone u k => guard (st.pc = .dropFga u k ∧ st.tuples.all (fun g => !(g.user == u && st.recs.contains g)) = true)
      (ac, { st with pc := .dropRecs u k })
  | .dropRec u k g => guard (st.pc = .dropRecs u k ∧ g.user = u) (ac, { st with recs := st.recs.filter (fun x => x != g) })
  | .dropDoneRm u => guard (st.pc = .dropRecs u .rm ∧ st.recs.all (fun g => g.user != u) = true) (ac, { st with pc := .rmRoles u })
  | .dropDoneInv u R aw => guard (st.pc = .dropRecs u (.inv R aw) ∧ st.recs.all (fun g => g.user != u) = true)
      (ac, { st with pc := .invClear u R aw })
  | .rmAll u => guard (st.pc = .rmRoles u) (ac, { st with roles := st.roles.filter (fun p => p.1 != u), pc := .idle })
  -- invite: `require_roles`; find the account or create it (enabled, setup still to do).
  | .invFind d u R => guard (st.pc = .idle ∧ isOpen st d ∧ rolesOk d R = true)
      (if (ac u).isSome then ac else fun x => if x = u then some ⟨true, false⟩ else ac x, { st with pc := .invRead u R })
  -- `_person`: a member goes straight to the roles; a non-member has grants and roles from before removed first.
  | .invReadMember u R a => guard (st.pc = .invRead u R ∧ ac u = some a ∧ (u, member) ∈ st.roles)
      (ac, { st with pc := .invAdd u R (a.enabled && !a.activated) false })
  | .invReadNew u R a => guard (st.pc = .invRead u R ∧ ac u = some a ∧ (u, member) ∉ st.roles)
      (ac, { st with pc := if c.inviteDrops then .dropFga u (.inv R (a.enabled && !a.activated))
                           else .invClear u R (a.enabled && !a.activated) })
  | .invClear u R aw => guard (st.pc = .invClear u R aw)
      (ac, { st with roles := if c.inviteClears then st.roles.filter (fun p => p.1 != u) else st.roles, pc := .invAdd u R aw true })
  -- `add_roles(added)`: then the setup mail if the account awaits setup, or the end.
  | .invAddMail u R fresh => guard (st.pc = .invAdd u R true fresh)
      (ac, { st with roles := (toAdd st u R).map (fun r => (u, r)) ++ st.roles, pc := .invMail u R (toAdd st u R) fresh })
  | .invAddDone u R fresh => guard (st.pc = .invAdd u R false fresh)
      (ac, { st with roles := (toAdd st u R).map (fun r => (u, r)) ++ st.roles, pc := .idle })
  | .invMailOk u R added fresh => guard (st.pc = .invMail u R added fresh) (ac, { st with mails := u :: st.mails, pc := .idle })
  -- The mail fails: the roles this invitation added are taken back.
  | .invMailFail u R added fresh => guard (st.pc = .invMail u R added fresh) (ac, { st with pc := .invBack u R added fresh })
  | .invBack u R added fresh => guard (st.pc = .invBack u R added fresh)
      (ac, { st with roles := st.roles.filter (fun p => !(p.1 == u && added.contains p.2)), pc := .idle })
  -- update: the in-use test, the new model in OpenFGA, Keycloak (client roles the new definition lacks are deleted,
  -- one by one, and with them their mappings), then the definition is saved.
  | .updStart d d' => guard (st.pc = .idle ∧ isOpen st d ∧ validDef d' = true ∧ (c.inUse = true → stillInUse d d' st = false))
      (ac, { st with pc := .updFga d' })
  | .updFga d' => guard (st.pc = .updFga d') (ac, { st with pc := .updKc d' })
  | .updKcDrop d' r => guard (st.pc = .updKc d' ∧ r ≠ member ∧ hasRole d' r = false)
      (ac, { st with roles := st.roles.filter (fun p => p.2 != r) })
  | .updKcDone d' => guard (st.pc = .updKc d' ∧ st.roles.all (fun p => p.2 == member || hasRole d' p.2) = true)
      (ac, { st with pc := .updSave d' })
  | .updSave d' => guard (st.pc = .updSave d') (ac, { st with defn := some d', pc := .idle })
  -- The save fails or is refused (the title was taken meanwhile; the shared lock or Postgres failed): nothing is
  -- saved, and `identity.update(client, before)` gives Keycloak back the old definition. That deletes the client roles
  -- only the new definition declared, one by one, and with them their mappings (the old ones are made again first).
  | .updSaveFail d' => guard (st.pc = .updSave d') (ac, { st with pc := .updBack d' })
  | .updBackDrop d' r => guard (st.pc = .updBack d' ∧ r ≠ member ∧ hasRole d' r = true ∧
        st.defn.map (fun d => hasRole d r) = some false)
      (ac, { st with roles := st.roles.filter (fun p => p.2 != r) })
  | .updBackDone d' => guard (st.pc = .updBack d') (ac, { st with pc := .idle })

/-- One step: app `A` takes its next step. The app is a parameter of the step, never of what the step reads. -/
def next (c : Cfg) (s : State) (A : App) (a : TAct) : Option State :=
  (nextA c s.accts (s.apps A) a).map (fun r => { accts := r.1, apps := fun x => if x = A then r.2 else s.apps x })

inductive Reach (c : Cfg) : State → Prop
  | init : Reach c init
  | step {s s' : State} (A : App) (a : TAct) : Reach c s → next c s A a = some s' → Reach c s'

def run (c : Cfg) (s : State) : List (App × TAct) → Option State
  | [] => some s
  | x :: xs => (next c s x.1 x.2).bind (fun s' => run c s' xs)

theorem reach_run {c : Cfg} {s s' : State} (xs : List (App × TAct)) (h : Reach c s) (hr : run c s xs = some s') : Reach c s' := by
  induction xs generalizing s with
  | nil => simp [run] at hr; exact hr ▸ h
  | cons x xs ih =>
    simp only [run] at hr
    cases hn : next c s x.1 x.2 with
    | none => simp [hn] at hr
    | some s1 => simp [hn] at hr; exact ih (Reach.step x.1 x.2 h hn) hr

theorem witness (c : Cfg) (xs : List (App × TAct)) (p : State → Bool) (h : (run c init xs).any p = true) :
    ∃ s, Reach c s ∧ p s = true := by
  cases hr : run c init xs with
  | none => simp [hr] at h
  | some s => exact ⟨s, reach_run xs Reach.init hr, by simpa [hr] using h⟩

/-! ## The check -/

inductive Answer where
  | allowed | denied | error
  deriving DecidableEq

/-- `GrantsService.allows`, for the person `p` it read (fresh, or an answer kept for up to 30 seconds).
`kcDown` and `fgaDown`: the call to Keycloak or to OpenFGA fails. -/
def check (st : AppSt) (p : Option Person) (kcDown fgaDown : Bool) (u : User) (k : Kind) (a : Action) (i : Item) : Answer :=
  match st.defn with
  | none => .error
  | some d =>
    if st.disabled then .error
    else if !hasKind d k then .error
    else if !st.items.contains (k, i) then .error
    else if !hasAction d k a then .error
    else if kcDown then .error
    else match p with
      | none => .denied
      | some p =>
        if !(p.enabled && p.roles.contains member) || !grantedBySome d k a then .denied
        else if fgaDown then .error
        else if fgaAllows d (declared d p.roles) st.tuples u k a i then .allowed else .denied

/-- **INV-15.** "Allowed" means: the app is registered and enabled, the item is registered, the action is declared for
its type, the account exists and is enabled, the person holds `member`, and some role the app declared includes the
permission and is held by the person app-wide or granted to them on the item. -/
theorem inv15 {st : AppSt} {p : Option Person} {kc fga : Bool} {u : User} {k : Kind} {a : Action} {i : Item}
    (h : check st p kc fga u k a i = .allowed) :
    ∃ d, st.defn = some d ∧ st.disabled = false ∧ (k, i) ∈ st.items ∧ hasAction d k a = true ∧
      ∃ pp, p = some pp ∧ pp.enabled = true ∧ member ∈ pp.roles ∧
        ∃ r perms, (r, perms) ∈ d.roles ∧ (k, a) ∈ perms ∧ (r ∈ pp.roles ∨ (⟨u, r, k, i⟩ : Grant) ∈ st.tuples) := by
  unfold check at h
  split at h
  · simp at h
  · rename_i d hd
    refine ⟨d, hd, ?_⟩
    split at h; · simp at h
    split at h; · simp at h
    split at h; · simp at h
    split at h; · simp at h
    split at h; · simp at h
    split at h
    · simp at h
    · rename_i pp
      split at h; · simp at h
      split at h; · simp at h
      split at h
      · rename_i hallow
        simp only [fgaAllows, List.any_eq_true, Bool.and_eq_true, Bool.or_eq_true, List.contains_iff_mem, Prod.exists] at hallow
        obtain ⟨r, perms, hmem, hperm, hheld⟩ := hallow
        simp_all [declared]
        refine ⟨r, perms, hmem, hperm, ?_⟩
        rcases hheld with h1 | h1
        · exact Or.inl h1.1
        · exact Or.inr h1
      · simp at h

/-- **INV-16**, for the check: if Keycloak or OpenFGA cannot be reached, the answer is not "allowed". -/
theorem inv16 (st : AppSt) (p : Option Person) (kc fga : Bool) (u : User) (k : Kind) (a : Action) (i : Item)
    (h : kc = true ∨ fga = true) : check st p kc fga u k a i ≠ .allowed := by
  unfold check
  rcases h with rfl | rfl <;> (repeat' split) <;> simp_all

/-- **INV-17.** Without `member` (or without an account) no check says "allowed", whatever roles or grants are left. -/
theorem inv17 (st : AppSt) (p : Option Person) (kc fga : Bool) (u : User) (k : Kind) (a : Action) (i : Item)
    (h : ∀ pp, p = some pp → member ∉ pp.roles) : check st p kc fga u k a i ≠ .allowed := by
  intro hc
  obtain ⟨_, _, _, _, _, pp, hp, _, hm, _⟩ := inv15 hc
  exact h pp hp hm

/-- **INV-32**, for the check: for someone who is not a member, the answer is the same whether or not the account
exists. -/
theorem inv32_check (st : AppSt) (pp : Person) (kc fga : Bool) (u : User) (k : Kind) (a : Action) (i : Item)
    (h : member ∉ pp.roles) : check st (some pp) kc fga u k a i = check st none kc fga u k a i := by
  unfold check
  (repeat' split) <;> simp_all

/-- **INV-24**, for the check: a role the app did not declare (made by hand in Keycloak) changes no answer. -/
theorem inv24_check (st : AppSt) (d : Def) (pp : Person) (r : Role) (kc fga : Bool) (u : User) (k : Kind) (a : Action) (i : Item)
    (hd : st.defn = some d) (hr : hasRole d r = false) (hm : r ≠ member) :
    check st (some { pp with roles := r :: pp.roles }) kc fga u k a i = check st (some pp) kc fga u k a i := by
  have h1 : declared d (r :: pp.roles) = declared d pp.roles := by
    simp [declared, List.filter_cons, hr, hm]
  have h2 : (r :: pp.roles).contains member = pp.roles.contains member := by
    simp [List.contains_cons, hm, Ne.symm hm]
  unfold check
  simp only [hd, h1, h2]

/-! ## What holds of every app in every reachable state, in the middle of a change too -/

/-- The person has no item grant: neither on record nor in OpenFGA. -/
def noGrants (st : AppSt) (u : User) : Prop := (∀ g, g ∈ st.tuples → g.user ≠ u) ∧ (∀ g, g ∈ st.recs → g.user ≠ u)

/-- The account awaits setup: enabled, never activated. -/
def awaits (ac : Accts) (u : User) : Prop := ∃ a, ac u = some a ∧ a.enabled = true ∧ a.activated = false

/-- Whom the invitation in progress is for. -/
def inviteOf : Pc → Option User
  | .invRead u _ | .dropFga u (.inv ..) | .dropRecs u (.inv ..) | .invClear u .. | .invAdd u .. => some u
  | _ => none

/-- The roles the invitation in progress asked for, until they are added. -/
def askedOf : Pc → Option (List Role)
  | .invRead _ R | .dropFga _ (.inv R _) | .dropRecs _ (.inv R _) | .invClear _ R _ | .invAdd _ R .. => some R
  | _ => none

/-- The invitation in progress is for someone it read as not a member, and their old roles are not yet removed. -/
def earlyOf : Pc → Option User
  | .dropFga u (.inv ..) | .dropRecs u (.inv ..) | .invClear u .. => some u
  | _ => none

structure AppInv (ac : Accts) (st : AppSt) : Prop where
  /-- **INV-20.** Every grant in OpenFGA has its record. -/
  recorded : ∀ g, g ∈ st.tuples → g ∈ st.recs
  /-- Roles are mapped only to accounts that exist. -/
  accounts : ∀ u r, (u, r) ∈ st.roles → (ac u).isSome = true
  /-- A grant on its way to OpenFGA is on record; the item is registered, the role permits something on its type,
  and the person is a member with an account. -/
  granting : ∀ g, st.pc = .grantFga g → g ∈ st.recs ∧ (g.kind, g.item) ∈ st.items ∧ (g.user, member) ∈ st.roles ∧
    (ac g.user).isSome = true ∧ ∃ d, st.defn = some d ∧ hasKind d g.kind = true ∧ permitsOn d g.role g.kind = true
  revoking : ∀ g, st.pc = .revokeRec g → g ∉ st.tuples
  deleting : ∀ k i, st.pc = .delRecs k i → ∀ g, g ∈ st.tuples → onItem k i g = false
  dropping : ∀ u c, st.pc = .dropRecs u c → ∀ g, g ∈ st.tuples → g.user ≠ u
  removing : ∀ u, st.pc = .rmRoles u → noGrants st u
  clearing : ∀ u R aw, st.pc = .invClear u R aw → noGrants st u
  /-- A non-member being invited has, when the roles are about to be added, no grant and no role of the app. -/
  addingNew : ∀ u R aw, st.pc = .invAdd u R aw true → noGrants st u ∧ ∀ r, (u, r) ∉ st.roles
  addingOld : ∀ u R aw, st.pc = .invAdd u R aw false → (u, member) ∈ st.roles
  /-- With the roles added, a non-member holds exactly `member` and the roles asked for, and that is what would be
  taken back. -/
  mailingNew : ∀ u R added, (st.pc = .invMail u R added true ∨ st.pc = .invBack u R added true) →
    noGrants st u ∧ (∀ r, (u, r) ∈ st.roles ↔ (r = member ∨ r ∈ R)) ∧ (∀ r, r ∈ added ↔ (r = member ∨ r ∈ R))
  mailingOld : ∀ u R added, (st.pc = .invMail u R added false ∨ st.pc = .invBack u R added false) →
    (u, member) ∈ st.roles ∧ member ∉ added
  /-- Whoever is about to be mailed awaits setup. -/
  mail : ∀ u R added fresh, st.pc = .invMail u R added fresh → awaits ac u
  mailAdd : ∀ u R fresh, st.pc = .invAdd u R true fresh → awaits ac u
  mailClear : ∀ u R, st.pc = .invClear u R true → awaits ac u
  mailDrop : ∀ u R, (st.pc = .dropFga u (.inv R true) ∨ st.pc = .dropRecs u (.inv R true)) → awaits ac u
  /-- An update in progress passed the in-use test, and nothing it tested has changed since. -/
  updating : ∀ d', (st.pc = .updFga d' ∨ st.pc = .updKc d' ∨ st.pc = .updSave d') →
    ∃ d, st.defn = some d ∧ (∀ p, p ∈ st.items → hasKind d' p.1 = true) ∧
      (∀ g, g ∈ st.recs → permitsOn d' g.role g.kind = true) ∧ (∀ p, p ∈ st.roles → hasRole d p.2 = true → hasRole d' p.2 = true)
  /-- The person being invited has an account. -/
  invited : ∀ u, inviteOf st.pc = some u → (ac u).isSome = true
  /-- The roles an invitation asked for are `member` or declared by the app. -/
  asked : ∀ R, askedOf st.pc = some R → ∃ d, st.defn = some d ∧ rolesOk d R = true
  /-- Until an invitation removes the old roles of someone it read as not a member, they are still not a member. -/
  outsider : ∀ u, earlyOf st.pc = some u → (u, member) ∉ st.roles

theorem appInv_empty (ac : Accts) : AppInv ac AppSt.empty := by
  constructor <;> simp [AppSt.empty, inviteOf, askedOf, earlyOf]

/-- Accounts are only ever created: one that exists stays as it is. -/
theorem accts_step {c : Cfg} {ac ac' : Accts} {st st' : AppSt} {a : TAct} (h : nextA c ac st a = some (ac', st')) :
    ∀ u x, ac u = some x → ac' u = some x := by
  cases a <;> simp only [nextA, guard_eq_some, Prod.mk.injEq] at h <;> obtain ⟨hg, rfl, rfl⟩ := h
  all_goals intro u x hx
  all_goals (try exact hx)
  split
  · exact hx
  · rename_i hnone
    show (if u = _ then _ else ac u) = some x
    split
    · rename_i e; subst e; simp [hx] at hnone
    · exact hx

theorem appInv_accts {ac ac' : Accts} {st : AppSt} (I : AppInv ac st) (hm : ∀ u x, ac u = some x → ac' u = some x) :
    AppInv ac' st := by
  have hs : ∀ u, (ac u).isSome = true → (ac' u).isSome = true := by
    intro u hu
    cases hx : ac u with
    | none => simp [hx] at hu
    | some x => simp [hm u x hx]
  have ha : ∀ u, awaits ac u → awaits ac' u := by
    intro u ⟨a, h1, h2, h3⟩; exact ⟨a, hm u a h1, h2, h3⟩
  exact { I with
    accounts := fun u r h => hs u (I.accounts u r h)
    granting := fun g h => by
      obtain ⟨h1, h2, h3, h4, h5⟩ := I.granting g h
      exact ⟨h1, h2, h3, hs _ h4, h5⟩
    mail := fun u R added fresh h => ha u (I.mail u R added fresh h)
    mailAdd := fun u R fresh h => ha u (I.mailAdd u R fresh h)
    mailClear := fun u R h => ha u (I.mailClear u R h)
    mailDrop := fun u R h => ha u (I.mailDrop u R h)
    invited := fun u h => hs u (I.invited u h) }

macro "acases " h:ident : tactic => `(tactic| (
  cases ‹TAct› <;> simp only [nextA, guard_eq_some, Prod.mk.injEq] at $h:ident <;>
  obtain ⟨hg, hac, hst⟩ := $h:ident <;> subst hac <;> subst hst))

set_option maxHeartbeats 8000000 in
/-- Every step of an app keeps all of the above for that app. -/
theorem appInv_step {ac ac' : Accts} {st st' : AppSt} {a : TAct} (I : AppInv ac st)
    (h : nextA .real ac st a = some (ac', st')) : AppInv ac' st' := by
  have hm := accts_step h
  have I' := appInv_accts I hm
  obtain ⟨J1, J2, J3, J4, J5, J6, J7, J8, J9, J10, J11, J12, J13, J14, J15, J16, J17, J18, J19, J20⟩ := I'
  constructor
  · -- recorded
    clear J2 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J1)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
    case revokeRec g hg =>
      intro t ht
      refine List.mem_filter.mpr ⟨J1 t ht, ?_⟩
      simp; intro e; exact J4 g hg (e ▸ ht)
    case delRec k i g hg =>
      intro t ht
      refine List.mem_filter.mpr ⟨J1 t ht, ?_⟩
      simp; intro e
      have := J5 k i hg.1 t ht
      subst e; simp [hg.2] at this
    case dropRec u c g hg =>
      intro t ht
      refine List.mem_filter.mpr ⟨J1 t ht, ?_⟩
      simp; intro e
      have := J6 u c hg.1 t ht
      subst e; exact this hg.2
  · -- accounts
    clear J1 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J19 J20
    acases h
    all_goals (try exact J2)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
    case hand rs hg =>
      intro u r hmem
      have := List.all_eq_true.mp hg.2 (u, r) hmem
      simpa using this
    case addRoles d u0 R hg =>
      intro u r hmem
      rcases List.mem_append.mp hmem with h1 | h1
      · obtain ⟨r', _, e⟩ := List.mem_map.mp h1
        cases e; exact hg.2.2.2.1
      · exact J2 u r h1
    case rmPlain d u0 R hg => intro u r hmem; exact J2 u r (List.mem_filter.mp hmem).1
    case rmAll u0 hg => intro u r hmem; exact J2 u r (List.mem_filter.mp hmem).1
    case invBack u0 R added fresh hg => intro u r hmem; exact J2 u r (List.mem_filter.mp hmem).1
    case updKcDrop d' r0 hg => intro u r hmem; exact J2 u r (List.mem_filter.mp hmem).1
    case updBackDrop d' r0 hg => intro u r hmem; exact J2 u r (List.mem_filter.mp hmem).1
    case invClear u0 R aw hg =>
      intro u r hmem
      simp [Cfg.real] at hmem
      exact J2 u r hmem.1
    case invAddMail u0 R fresh hg =>
      intro u r hmem
      rcases List.mem_append.mp hmem with h1 | h1
      · obtain ⟨r', _, e⟩ := List.mem_map.mp h1
        cases e; exact J18 u0 (by simp [hg, inviteOf])
      · exact J2 u r h1
    case invAddDone u0 R fresh hg =>
      intro u r hmem
      rcases List.mem_append.mp hmem with h1 | h1
      · obtain ⟨r', _, e⟩ := List.mem_map.mp h1
        cases e; exact J18 u0 (by simp [hg, inviteOf])
      · exact J2 u r h1
  · -- granting
    clear J1 J2 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J3)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
  · -- revoking
    clear J1 J2 J3 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J4)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
  · -- deleting
    clear J2 J3 J4 J6 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J5)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
    case delFgaDone k i hg =>
      intro k' i' hpc g hmem
      cases hpc
      have h1 := List.all_eq_true.mp hg.2 g hmem
      have h2 := J1 g hmem
      cases hx : onItem k i g <;> simp_all
  · -- dropping
    clear J2 J3 J4 J5 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J6)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
  · -- removing
    clear J2 J3 J4 J5 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J7)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
  · -- clearing
    clear J2 J3 J4 J5 J7 J9 J10 J11 J12 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J8)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
  · -- addingNew
    clear J1 J2 J3 J4 J5 J6 J7 J10 J11 J12 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J9)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
  · -- addingOld
    clear J1 J2 J3 J4 J5 J6 J7 J8 J9 J11 J12 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J10)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
  · -- mailingNew
    clear J1 J2 J3 J4 J5 J6 J7 J8 J10 J12 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J11)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
  · -- mailingOld
    clear J1 J2 J3 J4 J5 J6 J7 J8 J9 J11 J13 J14 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J12)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
  · -- mail
    clear J1 J2 J3 J4 J5 J6 J7 J8 J9 J10 J11 J12 J15 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J13)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
    case invAddMail u R fresh hg =>
      intro u' R' added f' hpc
      cases hpc
      exact J14 u R fresh hg
  · -- mailAdd
    clear J1 J2 J3 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J16 J17 J18 J19 J20
    acases h
    all_goals (try exact J14)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
    case invReadMember u R a hg =>
      intro u' R' fresh hpc
      simp only [Pc.invAdd.injEq] at hpc
      obtain ⟨rfl, rfl, haw, rfl⟩ := hpc
      have : a.enabled = true ∧ a.activated = false := by simpa using haw
      exact ⟨a, hg.2.1, this.1, this.2⟩
  · -- mailClear
    clear J1 J2 J3 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 J17 J18 J19 J20
    acases h
    all_goals (try exact J15)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
  · -- mailDrop
    clear J1 J2 J3 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 J15 J17 J18 J19 J20
    acases h
    all_goals (try exact J16)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
    case invReadNew u R a hg =>
      intro u' R' hpc
      simp [Cfg.real] at hpc
      obtain ⟨rfl, rfl, h1, h2⟩ := hpc
      exact ⟨a, hg.2.1, h1, h2⟩
  · -- updating
    clear J1 J2 J3 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J18 J19 J20
    acases h
    all_goals (try exact J17)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
    case updStart d d' hg =>
      intro d'' hpc
      simp at hpc; subst hpc
      obtain ⟨_, ⟨hd, _⟩, _, huse⟩ := hg
      have huse := huse rfl
      simp [stillInUse] at huse
      exact ⟨d, hd, fun p hp => huse.1.1 p.1 p.2 hp, fun g hg' => huse.1.2 g hg', fun p hp => huse.2 p.1 p.2 hp⟩
    case updKcDrop d' r hg =>
      intro d'' hpc
      obtain ⟨d, hd, h1, h2, h3⟩ := J17 d'' hpc
      exact ⟨d, hd, h1, h2, fun p hp => h3 p (List.mem_filter.mp hp).1⟩
  · -- invited
    clear J1 J2 J3 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J19 J20
    acases h
    all_goals (try exact J18)
    all_goals (try (simp_all [Cfg.real, noGrants, onItem, List.mem_filter, List.mem_append, List.mem_map, toAdd, inviteOf, askedOf]; done))
    case invFind d u R hg =>
      intro u' hpc
      simp [inviteOf] at hpc; subst hpc
      split <;> simp_all
    case dropFgaDone u c hg =>
      intro u' hpc
      cases c <;> simp_all [inviteOf]
  · -- asked
    clear J1 J2 J3 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J18 J20
    acases h
    all_goals (try exact J19)
    all_goals (try (simp_all [Cfg.real, askedOf]; done))
    case dropFgaDone u c hg =>
      intro R hpc
      cases c <;> simp_all [askedOf]
  · -- outsider
    clear J1 J2 J3 J4 J5 J6 J7 J8 J9 J10 J11 J12 J13 J14 J15 J16 J17 J18 J19
    acases h
    all_goals (try exact J20)
    all_goals (try (simp_all [Cfg.real, earlyOf]; done))
    case dropFgaDone u c hg =>
      intro u' hpc
      cases c <;> simp_all [earlyOf]

/-! ## All apps -/

theorem next_eq {c : Cfg} {s s' : State} {A : App} {a : TAct} (h : next c s A a = some s') :
    ∃ ac' st', nextA c s.accts (s.apps A) a = some (ac', st') ∧ s'.accts = ac' ∧ s'.apps A = st' ∧
      ∀ B, B ≠ A → s'.apps B = s.apps B := by
  unfold next at h
  cases hn : nextA c s.accts (s.apps A) a with
  | none => simp [hn] at h
  | some r =>
    simp [hn] at h; subst h
    exact ⟨r.1, r.2, rfl, rfl, by simp, fun B hB => by simp [hB]⟩

/-- **INV-08, the frame.** A step of app `A` leaves every other app's definition, flag, items, records, tuples, role
mappings and mails exactly as they were. Balances, deliveries and subscriptions, which INV-08 names since 2026-12-06,
are not in this model: Credits.lean has that a send, a publish and a credit call change the balances of the calling
app only (`p35_send`, `p35_publish`, `p37_charge_own`), and Deliveries.lean what one app can cause in another, a
post, and only with the consent read for it (`p34_post`). -/
theorem frame {c : Cfg} {s s' : State} {A : App} {a : TAct} (h : next c s A a = some s') {B : App} (hB : B ≠ A) :
    s'.apps B = s.apps B := by
  obtain ⟨_, _, _, _, _, hf⟩ := next_eq h
  exact hf B hB

/-- **INV-07.** What a step of app `A` does depends on the accounts and on `A`'s own state only: two states that agree
on those give the same result for `A`, whatever the other apps hold. This is for the calls modelled here. A send and
a subscription name another app (INV-07, as reworded 2026-12-06), and what comes of that depends on the other app's
consent: Deliveries.lean. -/
theorem own_state_only {c : Cfg} {s1 s2 : State} {A : App} (a : TAct) (hac : s1.accts = s2.accts) (hA : s1.apps A = s2.apps A) :
    (next c s1 A a).map (fun s => (s.accts, s.apps A)) = (next c s2 A a).map (fun s => (s.accts, s.apps A)) := by
  unfold next
  rw [hac, hA]
  cases nextA c s2.accts (s2.apps A) a <;> simp

def Inv (s : State) : Prop := ∀ A, AppInv s.accts (s.apps A)

theorem inv {s : State} (h : Reach .real s) : Inv s := by
  induction h with
  | init => intro A; exact appInv_empty _
  | step A a _ hn ih =>
    obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
    intro B
    by_cases hB : B = A
    · subst hB; rw [hac, hA]; exact appInv_step (ih B) hstep
    · rw [hac, hf B hB]; exact appInv_accts (ih B) (accts_step hstep)

/-- **INV-20.** In every reachable state, in the middle of a change too, every grant in OpenFGA has its record in
Postgres. Since a change may stop after any step, this covers every failure and the process dying. -/
theorem inv20 {s : State} (h : Reach .real s) (A : App) (g : Grant) (hg : g ∈ (s.apps A).tuples) : g ∈ (s.apps A).recs :=
  (inv h A).recorded g hg

/-- **INV-18.** When a grant is written to OpenFGA (the moment it takes effect), the item is registered, its type
declared, the role permits something on that type, and the person holds `member` and has an account. -/
theorem inv18 {s s' : State} {A : App} {g : Grant} (h : Reach .real s) (hn : next .real s A (.grantFga g) = some s') :
    (g.kind, g.item) ∈ (s.apps A).items ∧ (g.user, member) ∈ (s.apps A).roles ∧ (s.accts g.user).isSome = true ∧
      ∃ d, (s.apps A).defn = some d ∧ hasKind d g.kind = true ∧ permitsOn d g.role g.kind = true := by
  obtain ⟨_, _, hstep, _⟩ := next_eq hn
  simp only [nextA, guard_eq_some] at hstep
  obtain ⟨_, h2, h3, h4, h5⟩ := (inv h A).granting g hstep.1
  exact ⟨h2, h3, h4, h5⟩

/-- An account as app `A` sees it, read fresh. -/
def rolesOf (st : AppSt) (u : User) : List Role := (st.roles.filter (fun p => p.1 == u)).map (fun p => p.2)

def personOf (s : State) (A : App) (u : User) : Option Person :=
  (s.accts u).map (fun a => ⟨a.enabled, a.activated, rolesOf (s.apps A) u⟩)

theorem mem_rolesOf {st : AppSt} {u : User} {r : Role} : r ∈ rolesOf st u ↔ (u, r) ∈ st.roles := by
  simp [rolesOf, List.mem_map, List.mem_filter]

/-- **INV-19, the result.** When the removal of `member` completes, the person holds no role of the app and has no
item grant in it, on record or in OpenFGA; and a check that reads them afresh does not say "allowed". -/
theorem inv19 {s s' : State} {A : App} {u : User} (h : Reach .real s) (hn : next .real s A (.rmAll u) = some s') :
    (∀ r, (u, r) ∉ (s'.apps A).roles) ∧ noGrants (s'.apps A) u ∧
    ∀ kc fga k a i, check (s'.apps A) (personOf s' A u) kc fga u k a i ≠ .allowed := by
  obtain ⟨ac', st', hstep, hac, hA, _⟩ := next_eq hn
  simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
  obtain ⟨hpc, rfl, rfl⟩ := hstep
  have hno := (inv h A).removing u hpc
  have hroles : ∀ r, (u, r) ∉ (s'.apps A).roles := by
    intro r; rw [hA]; simp [List.mem_filter]
  refine ⟨hroles, by rw [hA]; exact hno, ?_⟩
  intro kc fga k a i
  apply inv17
  intro pp hpp
  unfold personOf at hpp
  cases hx : s'.accts u with
  | none => simp [hx] at hpp
  | some x =>
    simp [hx] at hpp; subst hpp
    simp only [mem_rolesOf]; exact hroles member

/-- **INV-19, the order.** Whenever a step of doorman takes `member` from someone, they have no item grant left, on
record or in OpenFGA. So whatever step a removal stops at, nobody is a non-member with grants because of it.
(A hand edit in Keycloak is not a step of doorman.) -/
theorem inv19_order {s s' : State} {A : App} {a : TAct} {u : User} (h : Reach .real s) (hn : next .real s A a = some s')
    (hand : ∀ rs, a ≠ .hand rs) (hm : (u, member) ∈ (s.apps A).roles) (hm' : (u, member) ∉ (s'.apps A).roles) :
    noGrants (s'.apps A) u := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  have I := inv h A
  rw [hA] at hm' ⊢
  cases a <;> simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep <;> obtain ⟨hg, rfl, rfl⟩ := hstep
  all_goals (try (exact absurd hm hm'))
  all_goals (try (exact absurd rfl (hand _)))
  case addRoles d u0 R => exact absurd (List.mem_append_right _ hm) hm'
  case invAddDone u0 R fresh => exact absurd (List.mem_append_right _ hm) hm'
  case invAddMail u0 R fresh => exact absurd (List.mem_append_right _ hm) hm'
  case rmPlain d u0 R => exact absurd (List.mem_filter.mpr ⟨hm, by simp [hg.2.2.2]⟩) hm'
  case updKcDrop d' r => exact absurd (List.mem_filter.mpr ⟨hm, by simp [Ne.symm hg.2.1]⟩) hm'
  case updBackDrop d' r => exact absurd (List.mem_filter.mpr ⟨hm, by simp [Ne.symm hg.2.1]⟩) hm'
  case rmAll u0 =>
    by_cases e : u = u0
    · subst e; exact I.removing u hg
    · exact absurd (List.mem_filter.mpr ⟨hm, by simp [e]⟩) hm'
  case invClear u0 R aw =>
    by_cases e : u = u0
    · subst e; exact I.clearing u R aw hg
    · exact absurd (by simp [Cfg.real, List.mem_filter, hm, e]) hm'
  case invBack u0 R added fresh =>
    by_cases e : u = u0
    · subst e
      cases fresh with
      | true => exact (I.mailingNew u R added (Or.inr hg)).1
      | false =>
        have hk := (I.mailingOld u R added (Or.inr hg)).2
        exact absurd (List.mem_filter.mpr ⟨hm, by simp [hk]⟩) hm'
    · exact absurd (List.mem_filter.mpr ⟨hm, by simp [e]⟩) hm'

/-- **INV-21.** When an invitation adds the roles for someone who was not a member when it read them, no item grant
of theirs is left, on record or in OpenFGA; nor any role of the app. -/
theorem inv21 {s s' : State} {A : App} {u : User} {R : List Role} (h : Reach .real s)
    (hn : next .real s A (.invAddMail u R true) = some s' ∨ next .real s A (.invAddDone u R true) = some s') :
    noGrants (s.apps A) u ∧ noGrants (s'.apps A) u ∧ ∀ r, (u, r) ∉ (s.apps A).roles := by
  rcases hn with hn | hn <;>
  · obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
    simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
    obtain ⟨hpc, rfl, rfl⟩ := hstep
    obtain ⟨h1, h2⟩ := (inv h A).addingNew u R _ hpc
    exact ⟨h1, by rw [hA]; exact h1, h2⟩

/-- **INV-22.** Only the step of an invitation that adds its roles makes anyone a member (a hand edit apart). -/
theorem inv22 {s s' : State} {A : App} {a : TAct} {u : User} (hn : next .real s A a = some s')
    (hm' : (u, member) ∈ (s'.apps A).roles) :
    (u, member) ∈ (s.apps A).roles ∨ (∃ R f, a = .invAddMail u R f ∨ a = .invAddDone u R f) ∨ ∃ rs, a = .hand rs := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  rw [hA] at hm'
  cases a <;> simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep <;> obtain ⟨hg, rfl, rfl⟩ := hstep
  all_goals (try (exact Or.inl hm'))
  all_goals (try (exact Or.inr (Or.inr ⟨_, rfl⟩)))
  case rmPlain d u0 R => exact Or.inl (List.mem_filter.mp hm').1
  case rmAll u0 => exact Or.inl (List.mem_filter.mp hm').1
  case invBack u0 R added fresh => exact Or.inl (List.mem_filter.mp hm').1
  case updKcDrop d' r => exact Or.inl (List.mem_filter.mp hm').1
  case updBackDrop d' r => exact Or.inl (List.mem_filter.mp hm').1
  case invClear u0 R aw => simp [Cfg.real, List.mem_filter] at hm'; exact Or.inl hm'.1
  case addRoles d u0 R =>
    rcases List.mem_append.mp hm' with h1 | h1
    · obtain ⟨r', _, e⟩ := List.mem_map.mp h1
      cases e; exact Or.inl hg.2.2.2.2
    · exact Or.inl h1
  case invAddDone u0 R f =>
    rcases List.mem_append.mp hm' with h1 | h1
    · obtain ⟨r', _, e⟩ := List.mem_map.mp h1
      cases e; exact Or.inr (Or.inl ⟨R, f, Or.inr rfl⟩)
    · exact Or.inl h1
  case invAddMail u0 R f =>
    rcases List.mem_append.mp hm' with h1 | h1
    · obtain ⟨r', _, e⟩ := List.mem_map.mp h1
      cases e; exact Or.inr (Or.inl ⟨R, f, Or.inl rfl⟩)
    · exact Or.inl h1

/-- **INV-23, success.** When the invitation of someone who was not a member completes, they hold exactly `member`
and the roles asked for. -/
theorem inv23 {s s' : State} {A : App} {u : User} {R added : List Role} (h : Reach .real s)
    (hn : next .real s A (.invAddDone u R true) = some s' ∨ next .real s A (.invMailOk u R added true) = some s') :
    ∀ r, (u, r) ∈ (s'.apps A).roles ↔ (r = member ∨ r ∈ R) := by
  rcases hn with hn | hn
  · obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
    simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
    obtain ⟨hpc, rfl, rfl⟩ := hstep
    obtain ⟨_, h2⟩ := (inv h A).addingNew u R _ hpc
    intro r; rw [hA]
    simp [toAdd, List.mem_append, List.mem_map, List.mem_filter, h2]
  · obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
    simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
    obtain ⟨hpc, rfl, rfl⟩ := hstep
    intro r; rw [hA]
    exact ((inv h A).mailingNew u R added (Or.inl hpc)).2.1 r

/-- **INV-23, the mail fails (IN-10).** When the roles are taken back from someone who was not a member, they are left
with no role of the app. -/
theorem inv23_mail_fails {s s' : State} {A : App} {u : User} {R added : List Role} (h : Reach .real s)
    (hn : next .real s A (.invBack u R added true) = some s') : ∀ r, (u, r) ∉ (s'.apps A).roles := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
  obtain ⟨hpc, rfl, rfl⟩ := hstep
  obtain ⟨_, h2, h3⟩ := (inv h A).mailingNew u R added (Or.inr hpc)
  intro r; rw [hA]
  simp only [List.mem_filter]
  intro ⟨hmem, hkeep⟩
  have := (h3 r).mpr ((h2 r).mp hmem)
  simp [this] at hkeep

/-- **INV-23, the mail fails for a member.** The take-back leaves a member a member. -/
theorem inv23_member_stays {s s' : State} {A : App} {u : User} {R added : List Role} (h : Reach .real s)
    (hn : next .real s A (.invBack u R added false) = some s') : (u, member) ∈ (s'.apps A).roles := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
  obtain ⟨hpc, rfl, rfl⟩ := hstep
  obtain ⟨h1, h2⟩ := (inv h A).mailingOld u R added (Or.inr hpc)
  rw [hA]
  exact List.mem_filter.mpr ⟨h1, by simp [h2]⟩

/-- **INV-23, any failure.** While someone who was not a member is being invited, once the roles left from before
have been removed they hold nothing but `member` and the roles asked for, whatever step the invitation stops at. -/
theorem inv23_no_more {s : State} {A : App} {u : User} {R added : List Role} (h : Reach .real s) :
    (∀ aw, (s.apps A).pc = .invAdd u R aw true → ∀ r, (u, r) ∉ (s.apps A).roles) ∧
    (((s.apps A).pc = .invMail u R added true ∨ (s.apps A).pc = .invBack u R added true) →
      ∀ r, (u, r) ∈ (s.apps A).roles → (r = member ∨ r ∈ R)) :=
  ⟨fun aw hpc => ((inv h A).addingNew u R aw hpc).2, fun hpc r hr => (((inv h A).mailingNew u R added hpc).2.1 r).mp hr⟩

/-- **INV-24.** A step of doorman gives a person only `member` or a role the app's definition declares. -/
theorem inv24 {s s' : State} {A : App} {a : TAct} {u : User} {r : Role} (h : Reach .real s) (hn : next .real s A a = some s')
    (hr : (u, r) ∈ (s'.apps A).roles) :
    (u, r) ∈ (s.apps A).roles ∨ r = member ∨ (∃ d, (s.apps A).defn = some d ∧ hasRole d r = true) ∨ ∃ rs, a = .hand rs := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  have I := inv h A
  rw [hA] at hr
  have key : ∀ R, (∃ d, (s.apps A).defn = some d ∧ rolesOk d R = true) → r ∈ member :: R →
      r = member ∨ (∃ d, (s.apps A).defn = some d ∧ hasRole d r = true) := by
    intro R ⟨d, hd, hok⟩ hmem
    rcases List.mem_cons.mp hmem with e | e
    · exact Or.inl e
    · have := List.all_eq_true.mp hok r e
      simp at this
      rcases this with e' | e'
      · exact Or.inl e'
      · exact Or.inr ⟨d, hd, e'⟩
  cases a <;> simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep <;> obtain ⟨hg, rfl, rfl⟩ := hstep
  all_goals (try (exact Or.inl hr))
  all_goals (try (exact Or.inr (Or.inr (Or.inr ⟨_, rfl⟩))))
  case rmPlain d u0 R => exact Or.inl (List.mem_filter.mp hr).1
  case rmAll u0 => exact Or.inl (List.mem_filter.mp hr).1
  case invBack u0 R added fresh => exact Or.inl (List.mem_filter.mp hr).1
  case updKcDrop d' r0 => exact Or.inl (List.mem_filter.mp hr).1
  case updBackDrop d' r0 => exact Or.inl (List.mem_filter.mp hr).1
  case invClear u0 R aw => simp [Cfg.real, List.mem_filter] at hr; exact Or.inl hr.1
  case addRoles d u0 R =>
    rcases List.mem_append.mp hr with h1 | h1
    · obtain ⟨r', hr', e⟩ := List.mem_map.mp h1
      cases e
      exact Or.inr ((key R ⟨d, hg.2.1.1, hg.2.2.1⟩ (List.mem_cons_of_mem _ hr')).imp id Or.inl)
    · exact Or.inl h1
  case invAddDone u0 R f =>
    rcases List.mem_append.mp hr with h1 | h1
    · obtain ⟨r', hr', e⟩ := List.mem_map.mp h1
      cases e
      exact Or.inr ((key R (I.asked R (by simp [hg, askedOf])) (List.mem_filter.mp hr').1).imp id Or.inl)
    · exact Or.inl h1
  case invAddMail u0 R f =>
    rcases List.mem_append.mp hr with h1 | h1
    · obtain ⟨r', hr', e⟩ := List.mem_map.mp h1
      cases e
      exact Or.inr ((key R (I.asked R (by simp [hg, askedOf])) (List.mem_filter.mp hr').1).imp id Or.inl)
    · exact Or.inl h1

/-- **INV-25.** When an update is saved: every registered item's type is declared by the new definition; every
granted (type, role) pair still has the role permitting something on the type; every role that someone holds and the
old definition declared is declared by the new one; and the step changes no item, grant or role mapping. Consent
(`accepts`, `publishes`, endpoints) is not in this model and may be removed (INV-25, as reworded 2026-12-06):
Deliveries.lean has what then becomes of a delivery (`cancelled_only_as_read`, `run_withheld_then_cancelled`). -/
theorem inv25 {s s' : State} {A : App} {d' : Def} (h : Reach .real s) (hn : next .real s A (.updSave d') = some s') :
    (s'.apps A).defn = some d' ∧
    (∀ p, p ∈ (s'.apps A).items → hasKind d' p.1 = true) ∧
    (∀ g, g ∈ (s'.apps A).recs → permitsOn d' g.role g.kind = true) ∧
    (∃ d, (s.apps A).defn = some d ∧ ∀ p, p ∈ (s'.apps A).roles → hasRole d p.2 = true → hasRole d' p.2 = true) ∧
    (s'.apps A).items = (s.apps A).items ∧ (s'.apps A).recs = (s.apps A).recs ∧
    (s'.apps A).tuples = (s.apps A).tuples ∧ (s'.apps A).roles = (s.apps A).roles := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
  obtain ⟨hpc, rfl, rfl⟩ := hstep
  obtain ⟨d, hd, h1, h2, h3⟩ := (inv h A).updating d' (Or.inr (Or.inr hpc))
  rw [hA]
  exact ⟨rfl, h1, h2, ⟨d, hd, h3⟩, rfl, rfl, rfl, rfl⟩

/-- **INV-25, the one step of an update that removes role mappings.** It removes only mappings of a role the old
definition did not declare (one made by hand, which counts for nothing), and nothing else. -/
theorem inv25_drop {s s' : State} {A : App} {d' : Def} {r : Role} (h : Reach .real s)
    (hn : next .real s A (.updKcDrop d' r) = some s') :
    (∃ d, (s.apps A).defn = some d ∧ ∀ u, (u, r) ∈ (s.apps A).roles → hasRole d r = false) ∧
    (∀ p, p.2 ≠ r → (p ∈ (s'.apps A).roles ↔ p ∈ (s.apps A).roles)) ∧
    (s'.apps A).items = (s.apps A).items ∧ (s'.apps A).recs = (s.apps A).recs ∧ (s'.apps A).tuples = (s.apps A).tuples := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
  obtain ⟨hg, rfl, rfl⟩ := hstep
  obtain ⟨d, hd, h1, h2, h3⟩ := (inv h A).updating d' (Or.inr (Or.inl hg.1))
  rw [hA]
  refine ⟨⟨d, hd, ?_⟩, ?_, rfl, rfl, rfl⟩
  · intro u hu
    cases hx : hasRole d r with
    | false => rfl
    | true => have := h3 (u, r) hu hx; simp [hg.2.2] at this
  · intro p hp
    simp [List.mem_filter, hp]

/-- **INV-25, an update whose save fails or is refused.** Giving Keycloak back the old definition removes only
mappings of a role that the definition still saved does not declare (a role the refused definition would have added,
so held only through a hand edit), never `member`, and nothing else: the definition, the items and the grants stay. -/
theorem inv25_back {s s' : State} {A : App} {d' : Def} {r : Role} (hn : next .real s A (.updBackDrop d' r) = some s') :
    (∃ d, (s.apps A).defn = some d ∧ hasRole d r = false) ∧ r ≠ member ∧
    (∀ p, p.2 ≠ r → (p ∈ (s'.apps A).roles ↔ p ∈ (s.apps A).roles)) ∧
    (s'.apps A).defn = (s.apps A).defn ∧ (s'.apps A).items = (s.apps A).items ∧
    (s'.apps A).recs = (s.apps A).recs ∧ (s'.apps A).tuples = (s.apps A).tuples := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
  obtain ⟨hg, rfl, rfl⟩ := hstep
  rw [hA]
  refine ⟨?_, hg.2.1, ?_, rfl, rfl, rfl, rfl⟩
  · cases hx : (s.apps A).defn with
    | none => simp [hx] at hg
    | some d => exact ⟨d, rfl, by simpa [hx] using hg.2.2.2⟩
  · intro p hp
    simp [List.mem_filter, hp]

/-- **INV-30.** No step changes or removes an account. The only thing a step does to accounts is create one, enabled
and with its setup still to do, for the address an invitation names. -/
theorem inv30 {c : Cfg} {s s' : State} {A : App} {a : TAct} (hn : next c s A a = some s') (u : User) :
    s'.accts u = s.accts u ∨ (s.accts u = none ∧ s'.accts u = some ⟨true, false⟩ ∧ ∃ d R, a = .invFind d u R) := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  rw [hac]
  cases a <;> simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep <;> obtain ⟨hg, rfl, rfl⟩ := hstep
  all_goals (try (exact Or.inl rfl))
  case invFind d u0 R =>
    by_cases hs : (s.accts u0).isSome = true
    · simp [hs]
    · by_cases e : u = u0
      · subst e
        refine Or.inr ⟨by simpa using hs, by simp [hs], d, R, rfl⟩
      · simp [hs, e]

/-- **INV-31.** A setup mail is sent only by the last step of an invitation, to the account the invitation is for, and
that account is enabled and has not finished its setup. -/
theorem inv31 {s s' : State} {A : App} {a : TAct} (h : Reach .real s) (hn : next .real s A a = some s')
    (hmail : (s'.apps A).mails ≠ (s.apps A).mails) :
    ∃ u R added fresh, a = .invMailOk u R added fresh ∧ awaits s.accts u ∧ (s'.apps A).mails = u :: (s.apps A).mails := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  rw [hA] at hmail ⊢
  cases a <;> simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep <;> obtain ⟨hg, rfl, rfl⟩ := hstep
  all_goals (try (exact absurd rfl hmail))
  all_goals (try (simp [Cfg.real] at hmail; done))
  case invMailOk u R added fresh => exact ⟨u, R, added, fresh, rfl, (inv h A).mail u R added fresh hg, rfl⟩

/-- **INV-08, the checks.** A step of app `A` changes the answer of no check of another app `B`, for anyone. -/
theorem inv08_checks {s s' : State} {A B : App} {a : TAct} (h : Reach .real s) (hn : next .real s A a = some s') (hB : B ≠ A)
    (kc fga : Bool) (u : User) (k : Kind) (act : Action) (i : Item) :
    check (s'.apps B) (personOf s' B u) kc fga u k act i = check (s.apps B) (personOf s B u) kc fga u k act i := by
  rw [frame hn hB]
  unfold personOf
  rw [frame hn hB]
  rcases inv30 hn u with e | ⟨hnone, hsome, _⟩
  · rw [e]
  · rw [hnone, hsome]
    simp only [Option.map]
    apply inv32_check
    intro hm
    have := (inv h B).accounts u member (mem_rolesOf.mp hm)
    simp [hnone] at this

/-- **INV-23, a failure before the roles are added (IN-9).** An invitation of someone who was not a member that stops
after their old roles were removed and before the new ones are added leaves them with no role of the app. -/
theorem inv23_fails_before_add {s s' : State} {A : App} {u : User} {R : List Role} {aw : Bool} (h : Reach .real s)
    (hpc : (s.apps A).pc = .invAdd u R aw true) (hn : next .real s A .abort = some s') :
    (s'.apps A).pc = .idle ∧ ∀ r, (u, r) ∉ (s'.apps A).roles := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
  obtain ⟨_, rfl, rfl⟩ := hstep
  rw [hA]
  exact ⟨rfl, ((inv h A).addingNew u R aw hpc).2⟩

/-- **INV-23, a failure before the old roles are removed (IN-6, IN-9).** While an invitation of someone it read as
not a member has not yet removed their old roles, they are still not a member; and every step it takes up to there,
and its stopping, leaves the app's role mappings exactly as they were. So they hold what they held, without
`member`, which counts for nothing (`inv17`). -/
theorem inv23_fails_early {s s' : State} {A : App} {a : TAct} {u : User} (h : Reach .real s)
    (hpc : earlyOf (s.apps A).pc = some u) (hn : next .real s A a = some s')
    (ha : (∀ R aw, a ≠ .invClear u R aw)) :
    (s'.apps A).roles = (s.apps A).roles ∧ (u, member) ∉ (s'.apps A).roles ∧
      ((s'.apps A).pc = .idle ∨ earlyOf (s'.apps A).pc = some u) := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  have hm := (inv h A).outsider u hpc
  rw [hA]
  cases a <;> simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep <;> obtain ⟨hg, rfl, rfl⟩ := hstep
  all_goals (try (simp_all [earlyOf]; done))
  case dropFgaDone u0 c =>
    cases c <;> simp_all [earlyOf]

/-- The step that enters that phase: the person was read as not a member, and nothing has been changed yet. -/
theorem inv23_enters_early {s s' : State} {A : App} {u : User} {R : List Role} {acct : Acct}
    (hn : next .real s A (.invReadNew u R acct) = some s') :
    earlyOf (s'.apps A).pc = some u ∧ (s'.apps A).roles = (s.apps A).roles ∧ (u, member) ∉ (s.apps A).roles := by
  obtain ⟨ac', st', hstep, hac, hA, hf⟩ := next_eq hn
  simp only [nextA, guard_eq_some, Prod.mk.injEq] at hstep
  obtain ⟨hg, rfl, rfl⟩ := hstep
  rw [hA]
  exact ⟨by simp [Cfg.real, earlyOf], rfl, hg.2.2⟩

/-- The calls INV-32 names, about person `u` (the check is `inv32_check`). -/
def about (u : User) (a : TAct) : Prop :=
  (∃ d R, a = .addRoles d u R) ∨ (∃ d R, a = .rmPlain d u R) ∨ (∃ d R, a = .rmStart d u R) ∨
  (∃ d g, a = .grantRec d g ∧ g.user = u) ∨ (∃ d g, a = .revokeFga d g ∧ g.user = u)

/-- **INV-32**, for the changes: for someone who is not a member, adding a role, removing a role, granting and
revoking begin (or are refused) the same way whatever the accounts are: with or without theirs. -/
theorem inv32_steps (ac1 ac2 : Accts) (st : AppSt) (u : User) (a : TAct) (hm : (u, member) ∉ st.roles) (ha : about u a) :
    (nextA .real ac1 st a).map Prod.snd = (nextA .real ac2 st a).map Prod.snd := by
  rcases ha with ⟨d, R, rfl⟩ | ⟨d, R, rfl⟩ | ⟨d, R, rfl⟩ | ⟨d, g, rfl, rfl⟩ | ⟨d, g, rfl, rfl⟩ <;>
    simp [nextA, guard, hm]

/-! ## The states the theorems speak of are reached -/

open TAct

/-- An app: one resource type (1) with one action (1); one role (5) with the permission 1:1. -/
def d0 : Def := ⟨[(1, [1])], [(5, [(1, 1)])]⟩

def g0 : Grant := ⟨7, 5, 1, 9⟩

/-- App 0 is registered and invites person 7 with no role: the account is created, the mail sent. -/
def inviteRun (R : List Role) : List (App × TAct) :=
  [(0, invFind d0 7 R), (0, invReadNew 7 R ⟨true, false⟩), (0, dropFgaDone 7 (.inv R true)), (0, dropDoneInv 7 R true),
   (0, invClear 7 R true), (0, invAddMail 7 R true), (0, invMailOk 7 R (member :: R) true)]

/-- Then an item is registered and the role granted on it to the person. -/
def grantRun : List (App × TAct) := [(0, addItem d0 1 9), (0, grantRec d0 g0), (0, grantFga g0)]

/-- Then `member` is removed: grants first, then roles. -/
def removeRun : List (App × TAct) :=
  [(0, rmStart d0 7 [member]), (0, dropTuple 7 .rm g0), (0, dropFgaDone 7 .rm), (0, dropRec 7 .rm g0), (0, dropDoneRm 7), (0, rmAll 7)]

/-- INV-15's case: a member with a grant is allowed, by a check that reads them afresh. -/
theorem reach_allowed : ∃ s, Reach .real s ∧
    (decide (check (s.apps 0) (personOf s 0 7) false false 7 1 1 9 = .allowed) && (s.apps 0).mails == [7]) = true :=
  witness .real ((0, register d0) :: inviteRun [] ++ grantRun) _ (by decide)

/-- INV-19's case: the removal completes, and nothing is left. -/
theorem reach_removed : ∃ s, Reach .real s ∧
    ((s.apps 0).roles.isEmpty && (s.apps 0).recs.isEmpty && (s.apps 0).tuples.isEmpty &&
      decide (check (s.apps 0) (personOf s 0 7) false false 7 1 1 9 = .denied)) = true :=
  witness .real ((0, register d0) :: inviteRun [] ++ grantRun ++ removeRun) _ (by decide)

/-- INV-21's and INV-23's case: `member` is taken away by hand in Keycloak, leaving role 5 and the grant; the person
is invited again with no role, and ends with `member` alone and no grant. -/
theorem reach_reinvited : ∃ s, Reach .real s ∧
    ((s.apps 0).roles == [(7, member)] && (s.apps 0).recs.isEmpty && (s.apps 0).tuples.isEmpty) = true :=
  witness .real ((0, register d0) :: inviteRun [] ++ grantRun ++
    [(0, hand [(7, 5)]), (0, invFind d0 7 []), (0, invReadNew 7 [] ⟨true, false⟩), (0, dropTuple 7 (.inv [] true) g0),
     (0, dropFgaDone 7 (.inv [] true)), (0, dropRec 7 (.inv [] true) g0), (0, dropDoneInv 7 [] true), (0, invClear 7 [] true),
     (0, invAddMail 7 [] true), (0, invMailOk 7 [] [member] true)]) _ (by decide)

/-- INV-25's case: an update that adds a role is saved; one that drops the granted role is refused. -/
def d1 : Def := ⟨[(1, [1])], [(5, [(1, 1)]), (6, [])]⟩
def dNone : Def := ⟨[(1, [1])], []⟩

theorem reach_updated : ∃ s, Reach .real s ∧
    (decide ((s.apps 0).defn = some d1) && (next .real s 0 (updStart d1 dNone)).isNone) = true :=
  witness .real ((0, register d0) :: inviteRun [5] ++ grantRun ++
    [(0, updStart d0 d1), (0, updFga d1), (0, updKcDone d1), (0, updSave d1)]) _ (by decide)

/-- INV-08's case: two apps, each with its own member; app 1's steps happen while app 0 is in the middle of a grant. -/
theorem reach_two_apps : ∃ s, Reach .real s ∧
    ((s.apps 0).roles == [(7, member)] && (s.apps 1).roles == [(8, member)] && (s.apps 0).tuples == [g0]) = true :=
  witness .real ((0, register d0) :: inviteRun [] ++ [(0, addItem d0 1 9), (0, grantRec d0 g0), (1, register d0),
    (1, invFind d0 8 []), (1, invReadNew 8 [] ⟨true, false⟩), (1, dropFgaDone 8 (.inv [] true)), (1, dropDoneInv 8 [] true),
    (0, grantFga g0), (1, invClear 8 [] true), (1, invAddMail 8 [] true), (1, invMailOk 8 [] [member] true)]) _ (by decide)

/-! ## The cases INV-23 sets apart, shown as runs of the real model -/

/-- **INV-23's third failure sentence, reached.** Someone holds role 5 without `member` (a hand edit). An invitation
drops their grants and then stops before the old roles are removed (IN-9): they still hold role 5, and not `member`
(`inv23_fails_early`), so it counts for nothing (`inv17`). This is why the rule does not say "none" for this case. -/
theorem failed_invitation_keeps_old_role : ∃ s, Reach .real s ∧
    ((s.apps 0).roles == [(7, 5)] && decide ((s.apps 0).pc = .idle) && (s.apps 0).recs.isEmpty &&
      decide (check (s.apps 0) (personOf s 0 7) false false 7 1 1 9 = .denied)) = true :=
  witness .real ((0, register d0) :: inviteRun [] ++ grantRun ++
    [(0, hand [(7, 5)]), (0, invFind d0 7 []), (0, invReadNew 7 [] ⟨true, false⟩), (0, dropTuple 7 (.inv [] true) g0),
     (0, dropFgaDone 7 (.inv [] true)), (0, dropRec 7 (.inv [] true) g0), (0, dropDoneInv 7 [] true), (0, abort)]) _ (by decide)

/-- **INV-23's exclusion (IN-11), reached.** The mail fails and so does the take-back: the person is a member with
the new roles and got no mail. -/
theorem in11_member_without_mail : ∃ s, Reach .real s ∧
    ((s.apps 0).roles == [(7, member)] && (s.apps 0).mails.isEmpty && decide ((s.apps 0).pc = .idle)) = true :=
  witness .real [(0, register d0), (0, invFind d0 7 []), (0, invReadNew 7 [] ⟨true, false⟩), (0, dropFgaDone 7 (.inv [] true)),
    (0, dropDoneInv 7 [] true), (0, invClear 7 [] true), (0, invAddMail 7 [] true), (0, invMailFail 7 [] [member] true),
    (0, abort)] _ (by decide)

/-! ## Each safeguard is needed -/

/-- Without "record first": a grant that stops half-way is in force in OpenFGA with no record. INV-20 fails. -/
theorem mutant_fga_first : ∃ s, Reach { Cfg.real with recordFirst := false } s ∧
    ((s.apps 0).tuples == [g0] && (s.apps 0).recs.isEmpty && decide ((s.apps 0).pc = .idle)) = true :=
  witness _ ((0, register d0) :: inviteRun [] ++ [(0, addItem d0 1 9), (0, grantRec d0 g0), (0, abort)]) _ (by decide)

/-- Without "grants first": a removal leaves a non-member whose grant is still on record and in force. INV-19 fails. -/
theorem mutant_roles_first : ∃ s, Reach { Cfg.real with grantsFirst := false } s ∧
    ((s.apps 0).roles.isEmpty && (s.apps 0).tuples == [g0] && (s.apps 0).recs == [g0]) = true :=
  witness _ ((0, register d0) :: inviteRun [] ++ grantRun ++ [(0, rmStart d0 7 [member]), (0, rmAll 7)]) _ (by decide)

/-- Without dropping grants at an invitation: someone whose `member` was removed by hand comes back with the old
grant in force, and a check allows them. INV-21 fails. -/
theorem mutant_invite_keeps_grants : ∃ s, Reach { Cfg.real with inviteDrops := false } s ∧
    ((s.apps 0).tuples == [g0] && decide (check (s.apps 0) (personOf s 0 7) false false 7 1 1 9 = .allowed)) = true :=
  witness _ ([(0, register d0), (0, invFind d0 7 []), (0, invReadNew 7 [] ⟨true, false⟩), (0, invClear 7 [] true),
     (0, invAddMail 7 [] true), (0, invMailOk 7 [] [member] true)] ++ grantRun ++
    [(0, hand []), (0, invFind d0 7 []), (0, invReadNew 7 [] ⟨true, false⟩), (0, invClear 7 [] true),
     (0, invAddMail 7 [] true), (0, invMailOk 7 [] [member] true)]) _ (by decide)

/-- Without clearing old roles at an invitation: someone holding role 5 without `member` is invited with no role and
ends with `member` and role 5. INV-23 fails. -/
theorem mutant_invite_keeps_roles : ∃ s, Reach { Cfg.real with inviteClears := false } s ∧
    ((s.apps 0).roles == [(7, member), (7, 5)]) = true :=
  witness _ ((0, register d0) :: inviteRun [] ++
    [(0, hand [(7, 5)]), (0, invFind d0 7 []), (0, invReadNew 7 [] ⟨true, false⟩), (0, dropFgaDone 7 (.inv [] true)),
     (0, dropDoneInv 7 [] true), (0, invClear 7 [] true), (0, invAddMail 7 [] true), (0, invMailOk 7 [] [member] true)]) _ (by decide)

/-- Without the in-use test: an update drops role 5 while it is granted on an item; the grant stays on record with a
role the definition no longer has. INV-25 fails. -/
theorem mutant_update_in_use : ∃ s, Reach { Cfg.real with inUse := false } s ∧
    (decide ((s.apps 0).defn = some dNone) && (s.apps 0).recs == [g0] && !permitsOn dNone 5 1) = true :=
  witness _ ((0, register d0) :: inviteRun [] ++ grantRun ++
    [(0, updStart d0 dNone), (0, updFga dNone), (0, updKcDone dNone), (0, updSave dNone)]) _ (by decide)

/-- INV-25's other case: the save of an update fails or is refused (its title was taken meanwhile). Keycloak is given
back the old definition; the definition saved is still the old one, and the mapping of role 6, which only the refused
definition declared and person 7 held by a hand edit, is gone with the role. `member` stays. -/
theorem reach_update_given_back : ∃ s, Reach .real s ∧
    (decide ((s.apps 0).defn = some d0) && (s.apps 0).roles == [(7, member)] && decide ((s.apps 0).pc = .idle)) = true :=
  witness .real ((0, register d0) :: inviteRun [] ++
    [(0, hand [(7, member), (7, 6)]), (0, updStart d0 d1), (0, updFga d1), (0, updKcDone d1), (0, updSaveFail d1),
     (0, updBackDrop d1 6), (0, updBackDone d1)]) _ (by decide)


/-! ## Reading: several permissions in one check, and the list of allowed items (P-11, P-12) -/

/-- `dict.fromkeys`: each entry once, in the order first given. -/
def dedupe {α : Type} [DecidableEq α] : List α → List α
  | [] => []
  | x :: xs => x :: (dedupe xs).filter (fun y => y != x)

theorem mem_dedupe {α : Type} [DecidableEq α] {l : List α} {x : α} : x ∈ dedupe l ↔ x ∈ l := by
  induction l with
  | nil => simp [dedupe]
  | cons y ys ih =>
    simp only [dedupe, List.mem_cons, List.mem_filter, ih]
    by_cases e : x = y <;> simp [e]

theorem nodup_dedupe {α : Type} [DecidableEq α] (l : List α) : (dedupe l).Nodup := by
  induction l with
  | nil => simp [dedupe]
  | cons y ys ih =>
    simp only [dedupe, List.nodup_cons, List.mem_filter]
    exact ⟨by simp, ih.sublist List.filter_sublist⟩

/-- A permission as it is sent, `type:action`. -/
abbrev Perm := Kind × Action

/-- `GrantsService.allows` for a permission as sent: `action_of` refuses one that names another type than the item's. -/
def checkPerm (st : AppSt) (p : Option Person) (kcDown fgaDown : Bool) (u : User) (q : Perm) (k : Kind) (i : Item) : Answer :=
  if q.1 = k then check st p kcDown fgaDown u k q.2 i else .error

/-- `GrantsService.allows_each`. `none`: the call is refused or fails, and gives no answer for any permission.
`fgaDown`: the one batch question to OpenFGA fails, or leaves an action unanswered. -/
def checkEach (st : AppSt) (p : Option Person) (kcDown fgaDown : Bool) (u : User) (P : List Perm) (k : Kind) (i : Item) :
    Option (List (Perm × Bool)) :=
  let asked := dedupe P
  if asked.length = 0 ∨ 20 < asked.length then none
  else match st.defn with
  | none => none
  | some d =>
    if st.disabled then none
    else if !hasKind d k then none
    else if !st.items.contains (k, i) then none
    else if !asked.all (fun q => q.1 == k && hasAction d k q.2) then none
    else if kcDown then none
    else match p with
      | none => some (asked.map (fun q => (q, false)))
      | some pp =>
        if !(pp.enabled && pp.roles.contains member) then some (asked.map (fun q => (q, false)))
        else
          let askable := asked.filter (fun q => grantedBySome d q.1 q.2)
          if askable.isEmpty then some (asked.map (fun q => (q, false)))
          else if fgaDown then none
          else some (asked.map (fun q => (q, askable.contains q && fgaAllows d (declared d pp.roles) st.tuples u k q.2 i)))

/-- **P-11, the answers.** When the call answers, it answers each permission asked, once, in the order given, and each
answer is the single check's: "yes" exactly when `allows` says allowed, and no single check would have been refused
or failed. -/
theorem p11_answers {st : AppSt} {p : Option Person} {kc fga : Bool} {u : User} {P : List Perm} {k : Kind} {i : Item}
    {L : List (Perm × Bool)} (h : checkEach st p kc fga u P k i = some L) :
    L.map Prod.fst = dedupe P ∧
    ∀ q b, (q, b) ∈ L → checkPerm st p kc fga u q k i = (if b then .allowed else .denied) := by
  unfold checkEach at h
  simp only at h
  split at h; · simp at h
  split at h; · simp at h
  rename_i d hd
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  rename_i h1 h2 h3 h4 h5 h6
  have hact : ∀ q, q ∈ dedupe P → q.1 = k ∧ hasAction d k q.2 = true := by
    intro q hq
    have h5' := h5
    simp at h5'
    exact h5' q.1 q.2 hq
  split at h
  · simp at h; subst h
    refine ⟨by simp [List.map_map, Function.comp_def], ?_⟩
    intro q b hqb
    obtain ⟨q', hq', e⟩ := List.mem_map.mp hqb
    cases e
    obtain ⟨e1, e2⟩ := hact q hq'
    simp_all [checkPerm, check]
  · rename_i pp
    split at h
    · simp at h; subst h
      refine ⟨by simp [List.map_map, Function.comp_def], ?_⟩
      intro q b hqb
      obtain ⟨q', hq', e⟩ := List.mem_map.mp hqb
      cases e
      obtain ⟨e1, e2⟩ := hact q hq'
      simp_all [checkPerm, check]
    · split at h
      · rename_i hempty
        simp at h; subst h
        refine ⟨by simp [List.map_map, Function.comp_def], ?_⟩
        intro q b hqb
        obtain ⟨q', hq', e⟩ := List.mem_map.mp hqb
        cases e
        obtain ⟨e1, e2⟩ := hact q hq'
        have hng : grantedBySome d q.1 q.2 = false := by
          cases hx : grantedBySome d q.1 q.2 with
          | false => rfl
          | true =>
            simp [List.isEmpty_iff] at hempty
            have := hempty q.1 q.2 hq'
            simp [hx] at this
        rw [e1] at hng
        simp_all [checkPerm, check]
      · split at h; · simp at h
        rename_i hfga
        simp at h; subst h
        refine ⟨by simp [List.map_map, Function.comp_def], ?_⟩
        intro q b hqb
        obtain ⟨q', hq', e⟩ := List.mem_map.mp hqb
        cases e
        obtain ⟨e1, e2⟩ := hact q hq'
        have hfa : fgaAllows d (declared d pp.roles) st.tuples u k q.2 i = true → grantedBySome d k q.2 = true := by
          intro hx
          simp only [fgaAllows, List.any_eq_true, Bool.and_eq_true] at hx
          obtain ⟨r, hr, hc, _⟩ := hx
          simp only [grantedBySome, List.any_eq_true]
          exact ⟨r, hr, hc⟩
        have hk : grantedBySome d q.fst q.snd = grantedBySome d k q.snd := by rw [e1]
        rw [hk]
        cases hx : grantedBySome d k q.2 <;> cases hy : fgaAllows d (declared d pp.roles) st.tuples u k q.2 i <;>
          simp_all [checkPerm, check]

/-- **P-11, one refusal refuses all; a failure gives no answer.** With 1 to 20 different permissions asked, the call
gives no answer exactly when some single check would have been refused or would have failed. -/
theorem p11_refused {st : AppSt} {p : Option Person} {kc fga : Bool} {u : User} {P : List Perm} {k : Kind} {i : Item}
    (hn : 0 < (dedupe P).length ∧ (dedupe P).length ≤ 20) :
    checkEach st p kc fga u P k i = none ↔ ∃ q, q ∈ dedupe P ∧ checkPerm st p kc fga u q k i = .error := by
  constructor
  · intro h
    obtain ⟨q0, hq0⟩ : ∃ q0, q0 ∈ dedupe P := by
      cases hl : dedupe P with
      | nil => simp [hl] at hn
      | cons q0 _ => exact ⟨q0, by simp⟩
    have any : ∀ q, (q.1 = k → check st p kc fga u k q.2 i = .error) → checkPerm st p kc fga u q k i = .error := by
      intro q hq; unfold checkPerm; split
      · rename_i e; exact hq e
      · rfl
    unfold checkEach at h
    simp only at h
    split at h; · rename_i hbad; omega
    split at h
    · rename_i hd; exact ⟨q0, hq0, any q0 (fun _ => by simp [check, hd])⟩
    rename_i d hd
    split at h; · rename_i hx; exact ⟨q0, hq0, any q0 (fun _ => by simp [check, hd, hx])⟩
    split at h; · rename_i _ hx; exact ⟨q0, hq0, any q0 (fun _ => by simp_all [check])⟩
    split at h; · rename_i _ _ hx; exact ⟨q0, hq0, any q0 (fun _ => by simp_all [check])⟩
    split at h
    · rename_i _ _ _ hx
      simp at hx
      obtain ⟨a, b, hmem, hbad⟩ := hx
      refine ⟨(a, b), hmem, any (a, b) (fun e => ?_)⟩
      simp at e
      have := hbad e
      simp_all [check]
    split at h; · rename_i _ _ _ _ hx; exact ⟨q0, hq0, any q0 (fun _ => by simp_all [check])⟩
    rename_i h2 h3 h4 h5 h6
    have h5' := h5
    simp at h5'
    split at h; · simp at h
    rename_i pp
    split at h; · simp at h
    split at h; · simp at h
    rename_i hmay hne
    split at h
    · rename_i hfga
      simp [List.isEmpty_iff] at hne
      obtain ⟨a, b, hmem, hgr⟩ := hne
      obtain ⟨e1, e2⟩ := h5' a b hmem
      subst e1
      refine ⟨(a, b), hmem, ?_⟩
      simp_all [checkPerm, check]
    · simp at h
  · intro ⟨q, hq, herr⟩
    cases hc : checkEach st p kc fga u P k i with
    | none => rfl
    | some L =>
      obtain ⟨h1, h2⟩ := p11_answers hc
      have : q ∈ L.map Prod.fst := h1 ▸ hq
      obtain ⟨⟨q', b⟩, hmem, e⟩ := List.mem_map.mp this
      simp at e; subst e
      have := h2 q' b hmem
      rw [herr] at this
      cases b <;> simp at this

/-- **INV-16 for several permissions.** Keycloak down: no answer at all. OpenFGA down: no "yes". -/
theorem inv16_each (st : AppSt) (p : Option Person) (kc fga : Bool) (u : User) (P : List Perm) (k : Kind) (i : Item) :
    (kc = true → checkEach st p kc fga u P k i = none) ∧
    (fga = true → ∀ L, checkEach st p kc fga u P k i = some L → ∀ q b, (q, b) ∈ L → b = false) := by
  constructor
  · intro h; subst h
    unfold checkEach; simp only
    (repeat' split) <;> simp_all
  · intro h L hL q b hqb
    have := (p11_answers hL).2 q b hqb
    cases b with
    | false => rfl
    | true =>
      simp only [checkPerm] at this
      split at this
      · exact absurd this (inv16 st p kc fga u k q.2 i (Or.inr h))
      · simp at this

/-- **INV-15 for several permissions.** A "yes" for one of them means what a single "allowed" means. -/
theorem inv15_each {st : AppSt} {p : Option Person} {kc fga : Bool} {u : User} {P : List Perm} {k : Kind} {i : Item}
    {L : List (Perm × Bool)} {q : Perm} (h : checkEach st p kc fga u P k i = some L) (hq : (q, true) ∈ L) :
    q.1 = k ∧ check st p kc fga u k q.2 i = .allowed := by
  have := (p11_answers h).2 q true hq
  simp only [checkPerm] at this
  split at this
  · rename_i e; exact ⟨e, by simpa using this⟩
  · simp at this

/-- **INV-17 and INV-32 for several permissions.** Someone who is not a member gets "no" for every permission, and the
whole answer is the same whether or not the account exists. -/
theorem inv32_each (st : AppSt) (pp : Person) (kc fga : Bool) (u : User) (P : List Perm) (k : Kind) (i : Item)
    (h : member ∉ pp.roles) :
    checkEach st (some pp) kc fga u P k i = checkEach st none kc fga u P k i ∧
    ∀ L, checkEach st (some pp) kc fga u P k i = some L → ∀ q b, (q, b) ∈ L → b = false := by
  have e : checkEach st (some pp) kc fga u P k i = checkEach st none kc fga u P k i := by
    unfold checkEach; simp only
    (repeat' split) <;> simp_all
  refine ⟨e, ?_⟩
  intro L hL q b hqb
  rw [e] at hL
  have := (p11_answers hL).2 q b hqb
  cases b with
  | false => rfl
  | true =>
    simp only [checkPerm] at this
    split at this
    · exact absurd this (inv17 st none kc fga u k q.2 i (fun pp h => by cases h))
    · simp at this

/-! ### The list of allowed items -/

/-- `ORDER BY resource_id`, with `DISTINCT`: the IDs in increasing order, each once. -/
def insertId (x : Item) : List Item → List Item
  | [] => [x]
  | y :: ys => if x < y then x :: y :: ys else if x = y then y :: ys else y :: insertId x ys

def sortIds (l : List Item) : List Item := l.foldr insertId []

theorem mem_insertId {x y : Item} {l : List Item} : y ∈ insertId x l ↔ y = x ∨ y ∈ l := by
  induction l with
  | nil => simp [insertId]
  | cons z zs ih =>
    simp only [insertId]
    split
    · simp
    · split
      · rename_i e; subst e; simp
      · simp only [List.mem_cons, ih]
        constructor
        · rintro (h | h | h) <;> simp [h]
        · rintro (h | h | h) <;> simp [h]

theorem mem_sortIds {y : Item} {l : List Item} : y ∈ sortIds l ↔ y ∈ l := by
  induction l with
  | nil => simp [sortIds]
  | cons z zs ih =>
    have : sortIds (z :: zs) = insertId z (sortIds zs) := rfl
    rw [this, mem_insertId, ih]; simp

theorem sorted_insertId {x : Item} {l : List Item} (h : l.Pairwise (· < ·)) : (insertId x l).Pairwise (· < ·) := by
  induction l with
  | nil => simp [insertId]
  | cons z zs ih =>
    rw [List.pairwise_cons] at h
    simp only [insertId]
    split
    · rename_i hlt
      refine List.pairwise_cons.mpr ⟨?_, List.pairwise_cons.mpr h⟩
      intro a ha
      rcases List.mem_cons.mp ha with e | e
      · subst e; exact hlt
      · exact Nat.lt_trans hlt (h.1 a e)
    · split
      · exact List.pairwise_cons.mpr h
      · refine List.pairwise_cons.mpr ⟨?_, ih h.2⟩
        intro a ha
        rcases mem_insertId.mp ha with e | e
        · subst e; rename_i h1 h2; exact Nat.lt_of_le_of_ne (Nat.le_of_not_lt h1) (fun e => h2 e.symm)
        · exact h.1 a e

theorem sorted_sortIds (l : List Item) : (sortIds l).Pairwise (· < ·) := by
  induction l with
  | nil => simp [sortIds]
  | cons z zs ih => exact sorted_insertId ih

/-- `Catalog.roles_granting`: the declared roles that include the permission. -/
def granting (d : Def) (k : Kind) (a : Action) : List Role := (d.roles.filter (fun p => p.2.contains (k, a))).map (fun p => p.1)

/-- Where the items to ask about are found, in doorman's record: every registered item of the type for someone who
holds, app-wide, a role that includes the permission (`Records.items`); otherwise the registered items on which a
grant record gives them such a role (`Records.granted_items`, the grants joined to the items). -/
def candidates (d : Def) (st : AppSt) (held : List Role) (u : User) (k : Kind) (a : Action) : List Item :=
  if (granting d k a).any (fun r => held.contains r) then (st.items.filter (fun p => p.1 == k)).map (fun p => p.2)
  else (st.recs.filter (fun g => g.user == u && g.kind == k && (granting d k a).contains g.role && st.items.contains (k, g.item))).map
    (fun g => g.item)

/-- `WHERE resource_id > after`. -/
def isAfter (after : Option Item) (x : Item) : Bool :=
  match after with
  | none => true
  | some a => decide (a < x)

/-- What the query returns: the candidates after `after`, in order, `limit + 1` of them at most (`Page.wanted`). -/
def found (cands : List Item) (after : Option Item) (limit : Nat) : List Item :=
  ((sortIds cands).filter (isAfter after)).take (limit + 1)

structure Listing where
  ids : List Item
  following : Option Item
  deriving DecidableEq

/-- `GrantsService.allowed`. `none`: refused or failed, no list. `fgaDown`: a question to OpenFGA fails or is left
unanswered (none is asked for an empty page). The form of `after` (an item ID) is syntax and is not modelled. -/
def listAllowed (st : AppSt) (p : Option Person) (kcDown fgaDown : Bool) (u : User) (q : Perm) (k : Kind)
    (after : Option Item) (limit : Nat) : Option Listing :=
  match st.defn with
  | none => none
  | some d =>
    if st.disabled then none
    else if !hasKind d k then none
    else if !(q.1 == k && hasAction d k q.2) then none
    else if limit = 0 ∨ 100 < limit then none
    else if kcDown then none
    else match p with
      | none => some ⟨[], none⟩
      | some pp =>
        if !(pp.enabled && pp.roles.contains member) || !grantedBySome d k q.2 then some ⟨[], none⟩
        else
          let held := declared d pp.roles
          let fnd := found (candidates d st held u k q.2) after limit
          let page := fnd.take limit
          if fgaDown && !page.isEmpty then none
          else some ⟨page.filter (fun i => fgaAllows d held st.tuples u k q.2 i),
                     if limit < fnd.length then page.getLast? else none⟩

/-- The page a listing was cut from: the first `limit` candidates after `after`. -/
def pageOf (d : Def) (st : AppSt) (pp : Person) (u : User) (k : Kind) (a : Action) (after : Option Item) (limit : Nat) : List Item :=
  (found (candidates d st (declared d pp.roles) u k a) after limit).take limit

theorem candidate_registered {d : Def} {st : AppSt} {held : List Role} {u : User} {k : Kind} {a : Action} {i : Item}
    (h : i ∈ candidates d st held u k a) : (k, i) ∈ st.items := by
  unfold candidates at h
  split at h
  · simp only [List.mem_map, List.mem_filter] at h
    obtain ⟨⟨k', i'⟩, ⟨hm, hk⟩, e⟩ := h
    simp at hk e; subst hk; subst e; exact hm
  · simp only [List.mem_map, List.mem_filter] at h
    obtain ⟨g, ⟨_, hg⟩, e⟩ := h
    simp at hg; subst e; exact hg.2

theorem mem_pageOf {d : Def} {st : AppSt} {pp : Person} {u : User} {k : Kind} {a : Action} {after : Option Item} {limit : Nat}
    {i : Item} (h : i ∈ pageOf d st pp u k a after limit) :
    i ∈ candidates d st (declared d pp.roles) u k a ∧ isAfter after i = true := by
  unfold pageOf found at h
  have h1 := List.mem_of_mem_take (List.mem_of_mem_take h)
  rw [List.mem_filter, mem_sortIds] at h1
  exact h1

/-- **P-12, the list holds exactly what a check allows.** When the call answers, an item is listed exactly when it is on
the page (one of the first `limit` items after `after` that doorman's record offers) and a check for that person,
permission and item says "allowed". -/
theorem p12_listed {st : AppSt} {p : Option Person} {kc fga : Bool} {u : User} {q : Perm} {k : Kind} {after : Option Item}
    {limit : Nat} {L : Listing} (h : listAllowed st p kc fga u q k after limit = some L) (i : Item) :
    i ∈ L.ids ↔ ∃ d pp, st.defn = some d ∧ p = some pp ∧ i ∈ pageOf d st pp u k q.2 after limit ∧
      checkPerm st p kc false u q k i = .allowed := by
  unfold listAllowed at h
  split at h; · simp at h
  rename_i d hd
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  rename_i h2 h3 h4 h5 h6
  simp at h4
  split at h
  · simp at h; subst h; simp
  · rename_i pp
    split at h
    · rename_i hno
      simp at h; subst h
      simp only [List.not_mem_nil, false_iff]
      rintro ⟨d', pp', hd', hp', _, hc⟩
      cases hp'
      simp_all [checkPerm, check]
      split at hc <;> simp at hc
    · rename_i hyes
      simp only at h
      split at h; · simp at h
      simp at h; subst h
      simp only [List.mem_filter]
      constructor
      · rintro ⟨hpage, hfga⟩
        refine ⟨d, pp, hd, rfl, hpage, ?_⟩
        have hreg := candidate_registered (mem_pageOf hpage).1
        simp_all [checkPerm, check]
      · rintro ⟨d', pp', hd', hp', hpage, hc⟩
        cases hp'
        rw [hd] at hd'; cases hd'
        refine ⟨hpage, ?_⟩
        have hreg := candidate_registered (mem_pageOf hpage).1
        simp_all [checkPerm, check]

/-- What an answer is made of: nothing for someone no check would allow anything; otherwise the page, less the items
OpenFGA does not allow, and the page's last item as the place the next page starts when more was found. -/
theorem listAllowed_shape {st : AppSt} {p : Option Person} {kc fga : Bool} {u : User} {q : Perm} {k : Kind}
    {after : Option Item} {limit : Nat} {L : Listing} (h : listAllowed st p kc fga u q k after limit = some L) :
    (L = ⟨[], none⟩ ∧ ∀ i, checkPerm st p kc false u q k i ≠ .allowed) ∨
    ∃ d pp, st.defn = some d ∧ p = some pp ∧ 0 < limit ∧ limit ≤ 100 ∧
      L.ids = (pageOf d st pp u k q.2 after limit).filter (fun i => fgaAllows d (declared d pp.roles) st.tuples u k q.2 i) ∧
      L.following = (if limit < (found (candidates d st (declared d pp.roles) u k q.2) after limit).length
        then (pageOf d st pp u k q.2 after limit).getLast? else none) := by
  unfold listAllowed at h
  split at h; · simp at h
  rename_i d hd
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  split at h; · simp at h
  rename_i h2 h3 h4 h5 h6
  split at h
  · simp at h; subst h
    exact Or.inl ⟨rfl, fun i => by unfold checkPerm; split <;> simp [inv17]⟩
  · rename_i pp
    split at h
    · rename_i hno
      simp at h; subst h
      refine Or.inl ⟨rfl, fun i hc => ?_⟩
      simp_all [checkPerm, check]
      split at hc <;> simp at hc
    · simp only at h
      split at h; · simp at h
      simp at h; subst h
      exact Or.inr ⟨d, pp, hd, rfl, by omega, by omega, rfl, rfl⟩

/-- A check that says "allowed" is about an item doorman's record offers as a candidate, **provided every grant in
OpenFGA has its record** (INV-20): an item reached only through a grant is found through that grant's record. -/
theorem allowed_is_candidate {st : AppSt} {d : Def} {pp : Person} {kc fga : Bool} {u : User} {k : Kind} {a : Action} {i : Item}
    (hrec : ∀ g, g ∈ st.tuples → g ∈ st.recs) (hd : st.defn = some d)
    (h : check st (some pp) kc fga u k a i = .allowed) : i ∈ candidates d st (declared d pp.roles) u k a := by
  obtain ⟨d', hd', _, hitem, _, pp', hp, _, _, r, perms, hmem, hperm, hheld⟩ := inv15 h
  rw [hd] at hd'; cases hd'; cases hp
  have hgr : r ∈ granting d k a := by
    simp only [granting, List.mem_map, List.mem_filter]
    exact ⟨(r, perms), ⟨hmem, by simpa using hperm⟩, rfl⟩
  have hrole : hasRole d r = true := by
    simp only [hasRole, List.any_eq_true]; exact ⟨(r, perms), hmem, by simp⟩
  unfold candidates
  split
  · simp only [List.mem_map, List.mem_filter]
    exact ⟨(k, i), ⟨hitem, by simp⟩, rfl⟩
  · rename_i hnot
    rcases hheld with h1 | h1
    · exfalso; apply hnot
      simp only [List.any_eq_true]
      exact ⟨r, hgr, by simp [declared, List.mem_filter, h1, hrole]⟩
    · simp only [List.mem_map, List.mem_filter]
      exact ⟨⟨u, r, k, i⟩, ⟨hrec _ h1, by simp [hgr, hitem]⟩, rfl⟩

/-- In a list in increasing order, cut to its first `n`: whatever is no greater than the last one kept was kept. -/
theorem take_complete {F : List Item} (hs : F.Pairwise (· < ·)) {n : Nat} (hn : 0 < n) {i : Item} (hi : i ∈ F)
    (hrange : ∀ m, (if n < (F.take (n + 1)).length then (F.take n).getLast? else none) = some m → i ≤ m) : i ∈ F.take n := by
  by_cases hlen : n < F.length
  · have hl : n < (F.take (n + 1)).length := by rw [List.length_take]; omega
    simp only [hl, ↓reduceIte] at hrange
    rw [← List.take_append_drop n F] at hi hs
    rcases List.mem_append.mp hi with h1 | h1
    · exact h1
    · cases hlast : (F.take n).getLast? with
      | none =>
        rw [List.getLast?_eq_none_iff, List.take_eq_nil_iff] at hlast
        rcases hlast with e | e
        · omega
        · subst e; simp at hlen
      | some m =>
        have hm := List.mem_of_getLast? hlast
        have hlt := (List.pairwise_append.mp hs).2.2 m hm i h1
        have hle := hrange m hlast
        exact absurd hlt (Nat.not_lt.mpr hle)
  · rw [List.take_of_length_le (Nat.le_of_not_lt hlen)]; exact hi

theorem pageOf_eq (d : Def) (st : AppSt) (pp : Person) (u : User) (k : Kind) (a : Action) (after : Option Item) (limit : Nat) :
    pageOf d st pp u k a after limit = ((sortIds (candidates d st (declared d pp.roles) u k a)).filter (isAfter after)).take limit := by
  unfold pageOf found
  rw [List.take_take]
  congr 1; omega

/-- **P-12, nothing allowed is missed (needs INV-20).** In every reachable state: when the call answers, every item
after `after` for which a check says "allowed", up to the place the answer gives for the next page (or any at all when
it gives none), is listed. -/
theorem p12_complete {s : State} (hr : Reach .real s) (A : App) {p : Option Person} {kc fga : Bool} {u : User} {q : Perm}
    {k : Kind} {after : Option Item} {limit : Nat} {L : Listing}
    (h : listAllowed (s.apps A) p kc fga u q k after limit = some L) {i : Item}
    (hc : checkPerm (s.apps A) p kc false u q k i = .allowed) (ha : isAfter after i = true)
    (hrange : ∀ n, L.following = some n → i ≤ n) : i ∈ L.ids := by
  rcases listAllowed_shape h with ⟨_, hno⟩ | ⟨d, pp, hd, hp, hpos, _, hids, hfol⟩
  · exact absurd hc (hno i)
  · subst hp
    refine (p12_listed h i).mpr ⟨d, pp, hd, rfl, ?_, hc⟩
    have hck : check (s.apps A) (some pp) kc false u k q.2 i = .allowed := by
      unfold checkPerm at hc; split at hc
      · exact hc
      · simp at hc
    have hcand := allowed_is_candidate (inv hr A).recorded hd hck
    rw [pageOf_eq]
    have hsorted : ((sortIds (candidates d (s.apps A) (declared d pp.roles) u k q.2)).filter (isAfter after)).Pairwise (· < ·) :=
      (sorted_sortIds _).sublist List.filter_sublist
    apply take_complete hsorted hpos (List.mem_filter.mpr ⟨mem_sortIds.mpr hcand, ha⟩)
    intro m hm
    apply hrange m
    rw [hfol, pageOf_eq]
    exact hm

/-- **P-12, the page.** The items come in increasing order of ID, each once, at most `limit` of them (1 to 100), all
after `after`; and the place given for the next page is an item of this page that none listed comes after. -/
theorem p12_page {st : AppSt} {p : Option Person} {kc fga : Bool} {u : User} {q : Perm} {k : Kind} {after : Option Item}
    {limit : Nat} {L : Listing} (h : listAllowed st p kc fga u q k after limit = some L) :
    L.ids.Pairwise (· < ·) ∧ L.ids.length ≤ limit ∧ limit ≤ 100 ∧ (∀ i, i ∈ L.ids → isAfter after i = true) ∧
    ∀ n, L.following = some n → isAfter after n = true ∧ ∀ i, i ∈ L.ids → i ≤ n := by
  have hlim : 0 < limit ∧ limit ≤ 100 := by
    unfold listAllowed at h
    split at h; · simp at h
    split at h; · simp at h
    split at h; · simp at h
    split at h; · simp at h
    split at h; · simp at h
    omega
  rcases listAllowed_shape h with ⟨rfl, _⟩ | ⟨d, pp, hd, hp, hpos, hle, hids, hfol⟩
  · simp [hlim.2]
  · have hsorted : (pageOf d st pp u k q.2 after limit).Pairwise (· < ·) := by
      rw [pageOf_eq]
      exact ((sorted_sortIds _).sublist List.filter_sublist).sublist (List.take_sublist _ _)
    have hsub : L.ids.Sublist (pageOf d st pp u k q.2 after limit) := hids ▸ List.filter_sublist
    refine ⟨hsorted.sublist hsub, ?_, hle, fun i hi => (mem_pageOf (hsub.subset hi)).2, ?_⟩
    · have := hsub.length_le
      rw [pageOf_eq] at this
      exact Nat.le_trans this (List.length_take_le _ _)
    · intro n hn
      rw [hfol] at hn
      split at hn
      · have hmem := List.mem_of_getLast? hn
        refine ⟨(mem_pageOf hmem).2, fun i hi => ?_⟩
        obtain ⟨ys, hys⟩ := List.getLast?_eq_some_iff.mp hn
        have hi' := hsub.subset hi
        rw [hys] at hi' hsorted
        rcases List.mem_append.mp hi' with h1 | h1
        · exact Nat.le_of_lt ((List.pairwise_append.mp hsorted).2.2 i h1 n (by simp))
        · simp at h1; exact Nat.le_of_eq h1
      · simp at hn

/-- **INV-15 for the list.** A listed item meets everything "allowed" means. -/
theorem inv15_list {st : AppSt} {p : Option Person} {kc fga : Bool} {u : User} {q : Perm} {k : Kind} {after : Option Item}
    {limit : Nat} {L : Listing} (h : listAllowed st p kc fga u q k after limit = some L) {i : Item} (hi : i ∈ L.ids) :
    q.1 = k ∧ check st p kc false u k q.2 i = .allowed := by
  obtain ⟨_, _, _, _, _, hc⟩ := (p12_listed h i).mp hi
  unfold checkPerm at hc; split at hc
  · rename_i e; exact ⟨e, hc⟩
  · simp at hc

/-- **INV-17 and INV-32 for the list.** Someone who is not a member, a disabled account and an unknown account get the
same answer, and it lists nothing. -/
theorem inv32_list (st : AppSt) (pp : Person) (kc fga : Bool) (u : User) (q : Perm) (k : Kind) (after : Option Item) (limit : Nat)
    (h : member ∉ pp.roles ∨ pp.enabled = false) :
    listAllowed st (some pp) kc fga u q k after limit = listAllowed st none kc fga u q k after limit ∧
    ∀ L, listAllowed st none kc fga u q k after limit = some L → L = ⟨[], none⟩ := by
  constructor
  · unfold listAllowed
    rcases h with h | h <;> (repeat' split) <;> simp_all
  · intro L hL
    unfold listAllowed at hL
    (repeat' split at hL) <;> simp_all

/-- **INV-16 for the list.** Keycloak down: no list. OpenFGA down: no item is listed. -/
theorem inv16_list (st : AppSt) (p : Option Person) (kc fga : Bool) (u : User) (q : Perm) (k : Kind) (after : Option Item) (limit : Nat) :
    (kc = true → listAllowed st p kc fga u q k after limit = none) ∧
    (fga = true → ∀ L, listAllowed st p kc fga u q k after limit = some L → L.ids = []) := by
  constructor
  · intro h; subst h
    unfold listAllowed
    (repeat' split) <;> simp_all
  · intro h L hL
    subst h
    unfold listAllowed at hL
    (repeat' split at hL) <;> simp_all
    all_goals (first | (obtain ⟨_, rfl⟩ := hL; rfl) | (subst hL; simp_all))

/-- **INV-24 for the list.** A role the app did not declare (made by hand in Keycloak) changes no list. -/
theorem inv24_list (st : AppSt) (d : Def) (pp : Person) (r : Role) (kc fga : Bool) (u : User) (q : Perm) (k : Kind)
    (after : Option Item) (limit : Nat) (hd : st.defn = some d) (hr : hasRole d r = false) (hm : r ≠ member) :
    listAllowed st (some { pp with roles := r :: pp.roles }) kc fga u q k after limit =
      listAllowed st (some pp) kc fga u q k after limit := by
  have h1 : declared d (r :: pp.roles) = declared d pp.roles := by
    simp [declared, List.filter_cons, hr, hm]
  have h2 : (r :: pp.roles).contains member = pp.roles.contains member := by
    simp [List.contains_cons, hm, Ne.symm hm]
  unfold listAllowed
  simp only [hd, h1, h2]

/-- **INV-08 for the list.** A step of app `A` changes no list of another app `B`: `B`'s lists hold `B`'s items only,
found in `B`'s own record. -/
theorem inv08_lists {s s' : State} {A B : App} {a : TAct} (h : Reach .real s) (hn : next .real s A a = some s') (hB : B ≠ A)
    (kc fga : Bool) (u : User) (q : Perm) (k : Kind) (after : Option Item) (limit : Nat) :
    listAllowed (s'.apps B) (personOf s' B u) kc fga u q k after limit =
      listAllowed (s.apps B) (personOf s B u) kc fga u q k after limit := by
  rw [frame hn hB]
  unfold personOf
  rw [frame hn hB]
  rcases inv30 hn u with e | ⟨hnone, hsome, _⟩
  · rw [e]
  · rw [hnone, hsome]
    simp only [Option.map]
    refine (inv32_list _ _ kc fga u q k after limit (Or.inl ?_)).1
    intro hm
    have := (inv h B).accounts u member (mem_rolesOf.mp hm)
    simp [hnone] at this

/-- P-12's case: person 7, a member, holds role 5 on item 9 only (not app-wide); items 9 and 10 are registered. The
list holds item 9 and not item 10, and several permissions in one check answer as the single check does. -/
theorem reach_listed : ∃ s, Reach .real s ∧
    (decide (listAllowed (s.apps 0) (personOf s 0 7) false false 7 (1, 1) 1 none 100 = some ⟨[9], none⟩) &&
     decide (checkEach (s.apps 0) (personOf s 0 7) false false 7 [(1, 1), (1, 1)] 1 9 = some [((1, 1), true)]) &&
     decide (checkEach (s.apps 0) (personOf s 0 7) false false 7 [(1, 1)] 1 10 = some [((1, 1), false)])) = true :=
  witness .real ((0, register d0) :: inviteRun [] ++ grantRun ++ [(0, addItem d0 1 10)]) _ (by decide)

/-- A page of one: the first page holds item 9 and says the next starts after it; the page after 9 is the last. -/
theorem reach_pages : ∃ s, Reach .real s ∧
    (decide (listAllowed (s.apps 0) (personOf s 0 7) false false 7 (1, 1) 1 none 1 = some ⟨[9], some 9⟩) &&
     decide (listAllowed (s.apps 0) (personOf s 0 7) false false 7 (1, 1) 1 (some 9) 1 = some ⟨[10], none⟩)) = true :=
  witness .real ((0, register d0) :: inviteRun [5] ++ [(0, addItem d0 1 10), (0, addItem d0 1 9)]) _ (by decide)

/-- **Why P-12 needs INV-20.** Without "record first", a grant that stops half-way is in force in OpenFGA with no
record: a check allows the person the item, and the list, which looks for candidates in the record, misses it. -/
theorem mutant_unrecorded_grant_not_listed : ∃ s, Reach { Cfg.real with recordFirst := false } s ∧
    (decide (check (s.apps 0) (personOf s 0 7) false false 7 1 1 9 = .allowed) &&
     decide (listAllowed (s.apps 0) (personOf s 0 7) false false 7 (1, 1) 1 none 100 = some ⟨[], none⟩)) = true :=
  witness _ ((0, register d0) :: inviteRun [] ++ [(0, addItem d0 1 9), (0, grantRec d0 g0), (0, abort)]) _ (by decide)

/-! ## What the proofs rest on -/

#print axioms inv15
#print axioms inv16
#print axioms inv17
#print axioms inv32_check
#print axioms inv24_check
#print axioms inv32_steps
#print axioms frame
#print axioms own_state_only
#print axioms inv08_checks
#print axioms inv18
#print axioms inv19
#print axioms inv19_order
#print axioms inv20
#print axioms inv21
#print axioms inv22
#print axioms inv23
#print axioms inv23_mail_fails
#print axioms inv23_fails_before_add
#print axioms inv23_fails_early
#print axioms inv24
#print axioms inv25
#print axioms inv25_drop
#print axioms inv30
#print axioms inv31
#print axioms reach_allowed
#print axioms reach_reinvited
#print axioms failed_invitation_keeps_old_role
#print axioms in11_member_without_mail
#print axioms mutant_fga_first
#print axioms mutant_roles_first
#print axioms mutant_invite_keeps_grants
#print axioms mutant_invite_keeps_roles
#print axioms mutant_update_in_use
#print axioms inv25_back
#print axioms reach_update_given_back
#print axioms p11_answers
#print axioms p11_refused
#print axioms inv15_each
#print axioms inv16_each
#print axioms inv32_each
#print axioms p12_listed
#print axioms p12_complete
#print axioms p12_page
#print axioms inv15_list
#print axioms inv16_list
#print axioms inv24_list
#print axioms inv32_list
#print axioms inv08_lists
#print axioms reach_listed
#print axioms reach_pages
#print axioms mutant_unrecorded_grant_not_listed

end Access
