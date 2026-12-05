/-
  MembersOnly.lean: Keycloak signs in to an app only its members (P-20, P-21, P-22; the Keycloak half of INV-17, X2).

  Three things are modelled, each written from a file of the repository:
    1. the member step's decision, from the Java;
    2. the two flows of the realm file, as trees of executions, run by a small semantics of Keycloak's flow
       processor. **That semantics is an assumption about Keycloak** (stated where it is defined); the repository
       holds the flows, not the processor;
    3. the life of an app's client in Keycloak, call by call, with a sign-in tried at any moment.

  Code modelled (file · what):
    deploy/keycloak/require-app-member/src/doorman/RequireAppMember.java · authenticate, admitted, setting, action
    deploy/keycloak/doorman-realm.json · authenticationFlows `app-browser`, `app-browser sign-in`, `app-browser forms`,
      `app-browser conditional otp`, `app-reset-credentials`, `app-reset-credentials conditional otp`;
      authenticatorConfig; resetCredentialsFlow; clientPolicies and clientProfiles `doorman-members-only`
      (transcribed by hand; clients/python/tests/test_members_only.py pins the file's shape)
    app/modules/apps/adapters/keycloak_identity.py · create (disabled, `member` role, enabled), delete, set_enabled,
      update (never deletes `member`)

  Paths: a fresh sign-in (forms), single sign-on (cookie), `prompt=none`, and a forgotten-password reset followed to
  its end are attempts of the two flows. **The set-password link is not modelled**: `execute-actions-email`
  (keycloak_directory.py · send_setup) runs no flow of the realm file but Keycloak's own action-token handler, and
  what Keycloak does once the actions are done is not in this repository (`deploy/e2e.py` is the only check, live).

  Not here, because they are facts about Keycloak or about files no model reaches, not rules a model can carry:
    that Keycloak's processor behaves as assumed; that the client policy's `client-roles` condition and
    `auth-flow-enforcer` executor bind the flow; that a disabled or unknown client signs nobody in; that a flow naming
    a step the server lacks cannot run; that `challenge` is not counted by brute-force protection; `hasRole` through
    groups and composite roles; the refusal page and the theme (`doorman-refused.ftl`, `brand.ftl`: P-19, P-22's
    wording); the image build (Dockerfile); `members_only.py` (P-24, tested in test_members_only.py); tokens already
    issued and refresh tokens (X3); the Python client's sessions (P-27).
  Core Lean 4 only. No `sorry`, no axioms beyond Lean's own.
-/

namespace MembersOnly

set_option linter.unusedSimpArgs false
set_option linter.unusedVariables false

/-! ## The member step (`RequireAppMember.java`) -/

/-- The client being signed in to: does it have a role named `member` (`client.getRole("member") != null`). -/
structure Client where
  hasMember : Bool
  deriving DecidableEq

/-- An account as the step sees it: `user.isEnabled()`, and `user.hasRole(member)` for this client's `member` role
(Keycloak counts a role held directly, through a group or through a composite role). -/
structure User where
  enabled : Bool
  member : Bool
  deriving DecidableEq

/-- A value of the setting `clients-without-member-role`. -/
inductive Word where
  | refuse | allow | other
  deriving DecidableEq

/-- The step's configuration as the Java reads it: no configuration at all, one without a map of values, or a map
that holds the setting or not. -/
inductive Config where
  | missing
  | noValues
  | values (setting : Option Word)
  deriving DecidableEq

/-- The safeguards. `real` has them all; each mutant drops one. -/
structure Cfg where
  /-- `setting`: anything but an explicit value reads as "refuse". -/
  defaultRefuse : Bool
  /-- The member step is REQUIRED in its flow. -/
  memberRequired : Bool
  /-- The member step is at the top of `app-browser`, after both the cookie and the forms. -/
  memberAfterAll : Bool
  /-- `KeycloakIdentity.create` makes the client disabled, and enables it once its `member` role exists. -/
  disabledUntilMember : Bool
  /-- The client policy `doorman-members-only` is in the realm (a realm made from the realm file, or one on which
  `members_only.py` was run). -/
  policyBound : Bool

def Cfg.real : Cfg := ⟨true, true, true, true, true⟩

/-- `setting(config)`. -/
def setting (c : Cfg) : Config → Word
  | .values (some w) => w
  | _ => if c.defaultRefuse then .refuse else .allow

/-- `admitted(context, client, user)`. -/
def admitted (c : Cfg) (cfg : Config) (client : Client) (user : User) : Bool :=
  if client.hasMember then user.enabled && user.member else setting c cfg == .allow

/-- What an execution of a flow can answer. `challenge`: a page is shown (or, with `prompt=none`, an error is sent
back) and no code is issued now; nothing is counted. `failure`: a failed attempt, which Keycloak's brute-force
protection counts. `attempted`: the step does not apply (no cookie). -/
inductive Out where
  | success (user : Option User)
  | attempted
  | challenge
  | failure
  deriving DecidableEq

/-- `authenticate(context)`: `context.success()` for an admitted user of a known client, else the refusal page as
`context.challenge(...)`. The Java never calls `context.failure`. -/
def authenticate (c : Cfg) (cfg : Config) (client : Option Client) (user : Option User) : Out :=
  match client, user with
  | some cl, some u => if admitted c cfg cl u then .success (some u) else .challenge
  | _, _ => .challenge

/-- What is posted from the refusal page. -/
inductive Posted where
  | anotherAccount
  | anythingElse

/-- What answering the refusal page does. `restart`: the Keycloak session is ended and the flow starts again from its
first step with nobody signed in (`signOut`, `context.resetFlow()`). -/
inductive Answered where
  | restart
  | again (o : Out)
  deriving DecidableEq

/-- `action(context)`. -/
def action (c : Cfg) (cfg : Config) (client : Option Client) (user : Option User) : Posted → Answered
  | .anotherAccount => .restart
  | .anythingElse => .again (authenticate c cfg client user)

/-! ## Flows

The semantics below is **an assumption about Keycloak's flow processor** (`DefaultAuthenticationFlow`), written from
its documented behaviour; nothing in this repository contains it:
  * the executions of one level run in order of priority;
  * if a level has a REQUIRED or CONDITIONAL execution, its ALTERNATIVE executions are not run; every REQUIRED one must
    succeed, in order, each seeing the user the ones before it set; a CONDITIONAL sub-flow runs as REQUIRED when its
    condition holds and is skipped otherwise;
  * otherwise the ALTERNATIVE executions are tried in order and the first that succeeds completes the level; one that
    does not apply (`attempted`) passes to the next;
  * a challenge or a failure anywhere ends the attempt without a code;
  * a code is issued, for the user the flow ended with, only when the top level succeeds.
-/

inductive Req where
  | required | alternative | conditional
  deriving DecidableEq

inductive Step where
  /-- `auth-cookie`: single sign-on from a Keycloak session. -/
  | cookie
  /-- `auth-username-password-form`. -/
  | form
  /-- `conditional-user-configured`: the condition of the OTP sub-flows. -/
  | userConfigured
  /-- `auth-otp-form`, `reset-otp`. -/
  | otp
  /-- `reset-credentials-choose-user`, `reset-credential-email`, `reset-password`. -/
  | chooseUser | resetEmail | resetPassword
  /-- `require-app-member`, with its configuration. -/
  | member (cfg : Config)
  deriving DecidableEq

inductive Exec where
  | step : Step → Req → Exec
  | sub : List Exec → Req → Exec

/-- One attempt to sign in: everything outside the flow that decides what its steps answer. -/
structure Attempt where
  /-- The client of the authentication session. -/
  client : Option Client
  /-- Whose Keycloak session the browser's cookie carries, if any (single sign-on). -/
  cookie : Option User
  /-- `prompt=none`: no page may be shown. -/
  promptNone : Bool
  /-- Whose name is typed in the form, and whether the password is right. -/
  typed : Option (User × Bool)
  /-- The user has a one-time-password device, and the code typed is right. -/
  hasOtp : Bool
  otpRight : Bool
  /-- Whose reset was asked for, and whether the link in the mail is followed. -/
  resetFor : Option User
  followsLink : Bool

def runStep (c : Cfg) (a : Attempt) (u : Option User) : Step → Out
  | .cookie => match a.cookie with
    | some x => .success (some x)
    | none => .attempted
  | .form => if a.promptNone then .challenge else match a.typed with
    | none => .challenge
    | some (x, right) => if right then .success (some x) else .failure
  | .userConfigured => .success u
  | .otp => if a.otpRight then .success u else .failure
  | .chooseUser => match a.resetFor with
    | some x => .success (some x)
    | none => .challenge
  | .resetEmail => if a.followsLink then .success u else .challenge
  | .resetPassword => .success u
  | .member cfg => authenticate c cfg a.client u

def hasReq (es : List Exec) : Bool :=
  es.any (fun e => match e with
    | .step _ r => r != .alternative
    | .sub _ r => r != .alternative)

/-- The condition of a CONDITIONAL sub-flow: `conditional-user-configured` holds when the user has the device. -/
def condHolds (a : Attempt) (es : List Exec) : Bool :=
  es.all (fun e => match e with
    | .step .userConfigured _ => a.hasOtp
    | _ => true)

/-- What a REQUIRED execution's answer means for its level. -/
def must (o : Out) (rest : Option User → Out) : Out :=
  match o with
  | .success u => rest u
  | .attempted => .failure
  | o => o

def reqOf : Exec → Req
  | .step _ r => r
  | .sub _ r => r

/-- Whether a CONDITIONAL execution's condition holds. -/
def condOf (a : Attempt) : Exec → Bool
  | .sub es _ => condHolds a es
  | .step _ _ => true

mutual
/-- One execution: a step, or a sub-flow run as its own level. -/
def runExec (c : Cfg) (a : Attempt) (u : Option User) : Exec → Out
  | .step s _ => runStep c a u s
  | .sub es _ => if hasReq es then runReq c a u es else runAlt c a u es
/-- A level with a REQUIRED or CONDITIONAL execution. -/
def runReq (c : Cfg) (a : Attempt) (u : Option User) : List Exec → Out
  | [] => .success u
  | e :: es => match reqOf e with
    | .alternative => runReq c a u es
    | .required => must (runExec c a u e) (fun u' => runReq c a u' es)
    | .conditional => if condOf a e then must (runExec c a u e) (fun u' => runReq c a u' es) else runReq c a u es
/-- A level of ALTERNATIVE executions only. -/
def runAlt (c : Cfg) (a : Attempt) (u : Option User) : List Exec → Out
  | [] => .attempted
  | e :: es => if reqOf e = .alternative then
      (match runExec c a u e with
        | .attempted => runAlt c a u es
        | o => o)
    else runAlt c a u es
end

/-- A top-level flow, started with nobody signed in. -/
def run (c : Cfg) (a : Attempt) (flow : List Exec) : Out :=
  if hasReq flow then runReq c a none flow else runAlt c a none flow

/-- For whom a code is issued: the user a flow that succeeded ended with. -/
def code (o : Out) : Option User :=
  match o with
  | .success u => u
  | _ => none


/-! ## The flows of `deploy/keycloak/doorman-realm.json`

Transcribed by hand from the realm file's `authenticationFlows` and `authenticatorConfig`. The file's shape is pinned
by `clients/python/tests/test_members_only.py` · test_the_realm_files_browser_flow_has_the_shape_the_spec_names(),
test_the_reset_flow_ends_with_the_member_step_letting_clients_without_the_role_through(). -/

/-- `app-browser members only`: `clients-without-member-role = refuse`. -/
def browserSetting : Config := .values (some .refuse)
/-- `app-reset-credentials members only`: `clients-without-member-role = allow`. -/
def resetSetting : Config := .values (some .allow)

def memberStep (c : Cfg) (cfg : Config) : Exec := .step (.member cfg) (if c.memberRequired then .required else .alternative)

/-- `app-browser conditional otp`. -/
def conditionalOtp : List Exec := [.step .userConfigured .required, .step .otp .required]
/-- `app-browser forms`. (The mutant puts the member step here, where single sign-on never comes.) -/
def forms (c : Cfg) : List Exec :=
  [.step .form .required, .sub conditionalOtp .conditional] ++ (if c.memberAfterAll then [] else [memberStep c browserSetting])
/-- `app-browser sign-in`. -/
def signIn (c : Cfg) : List Exec := [.step .cookie .alternative, .sub (forms c) .alternative]
/-- `app-browser`: the sign-in, then the member step. -/
def appBrowser (c : Cfg) : List Exec :=
  [.sub (signIn c) .required] ++ (if c.memberAfterAll then [memberStep c browserSetting] else [])
/-- `app-reset-credentials`, the realm's `resetCredentialsFlow`. -/
def appReset (c : Cfg) : List Exec :=
  [.step .chooseUser .required, .step .resetEmail .required, .step .resetPassword .required,
   .sub conditionalOtp .conditional, memberStep c resetSetting]
/-- Keycloak's built-in `browser` flow, as far as it matters here: it has no member step. -/
def builtInBrowser : List Exec := [.sub (signIn { Cfg.real with memberAfterAll := true }) .required]

/-- The flow a browser sign-in to `client` runs. The client policy `doorman-members-only` (condition `client-roles`:
`member`; executor `auth-flow-enforcer`: `app-browser`) sends every client that has a role named `member` through
`app-browser`. That the policy does so is Keycloak's behaviour, assumed. -/
def browserFlow (c : Cfg) (client : Client) : List Exec :=
  if c.policyBound && client.hasMember then appBrowser c else builtInBrowser

/-! ## P-20: Keycloak signs in to an app only its members -/

theorem must_success {o : Out} {rest : Option User → Out} {v : Option User} (h : must o rest = .success v) :
    ∃ w, o = .success w ∧ rest w = .success v := by
  cases o <;> simp [must] at h
  exact ⟨_, rfl, h⟩

/-- When the member step lets the flow go on, the client is known, somebody is signed in, and they are admitted. -/
theorem authenticate_success {c : Cfg} {cfg : Config} {client : Option Client} {w v : Option User}
    (h : authenticate c cfg client w = .success v) :
    ∃ cl u, client = some cl ∧ w = some u ∧ v = some u ∧ admitted c cfg cl u = true := by
  unfold authenticate at h
  split at h
  · rename_i cl u
    split at h
    · rename_i hadm; simp at h; exact ⟨cl, u, rfl, rfl, h.symm, hadm⟩
    · simp at h
  · simp at h

/-- **Why the member step is last and REQUIRED.** A level that ends with the member step, REQUIRED, succeeds only if
that step let through the very user the level ends with: nothing after it can change who is signed in, and nothing
before it can make the level succeed without it. -/
theorem ends_with_member (c : Cfg) (a : Attempt) (cfg : Config) : ∀ (pre : List Exec) (u v : Option User),
    runReq c a u (pre ++ [Exec.step (.member cfg) .required]) = .success v →
    ∃ w, authenticate c cfg a.client w = .success v := by
  intro pre
  induction pre with
  | nil =>
    intro u v h
    simp only [List.nil_append, runReq, reqOf, runExec, runStep] at h
    obtain ⟨w, h1, h2⟩ := must_success h
    simp at h2; subst h2
    exact ⟨u, h1⟩
  | cons e pre ih =>
    intro u v h
    simp only [List.cons_append, runReq] at h
    split at h
    · exact ih _ _ h
    · obtain ⟨w, _, h2⟩ := must_success h
      exact ih _ _ h2
    · split at h
      · obtain ⟨w, _, h2⟩ := must_success h
        exact ih _ _ h2
      · exact ih _ _ h

theorem code_some {o : Out} {u : User} (h : code o = some u) : o = .success (some u) := by
  cases o <;> simp [code] at h
  subst h; rfl

/-- **P-20, the browser flow** (a fresh sign-in through the forms, single sign-on through the cookie, `prompt=none`):
whatever the attempt, `app-browser` issues a code only for a client that has a `member` role, to an account that is
enabled and holds it. -/
theorem p20_browser (a : Attempt) (u : User) (h : code (run .real a (appBrowser .real)) = some u) :
    ∃ cl, a.client = some cl ∧ cl.hasMember = true ∧ u.enabled = true ∧ u.member = true := by
  have h1 : run .real a (appBrowser .real) =
      runReq .real a none ([Exec.sub (signIn .real) .required] ++ [Exec.step (.member browserSetting) .required]) := rfl
  rw [h1] at h
  obtain ⟨w, hw⟩ := ends_with_member .real a browserSetting _ _ _ (code_some h)
  obtain ⟨cl, u', hcl, _, hv, hadm⟩ := authenticate_success hw
  cases hv
  refine ⟨cl, hcl, ?_⟩
  simp [admitted, setting, browserSetting] at hadm
  cases hm : cl.hasMember <;> simp_all

/-- **P-20, the reset flow** (a forgotten-password reset followed to its end): `app-reset-credentials`, which every
client of the realm shares, issues a code for a client that has a `member` role only to an account that is enabled and
holds it. -/
theorem p20_reset (a : Attempt) (u : User) (h : code (run .real a (appReset .real)) = some u) :
    ∃ cl, a.client = some cl ∧ (cl.hasMember = true → u.enabled = true ∧ u.member = true) := by
  have h1 : run .real a (appReset .real) =
      runReq .real a none ([Exec.step .chooseUser .required, .step .resetEmail .required, .step .resetPassword .required,
        .sub conditionalOtp .conditional] ++ [Exec.step (.member resetSetting) .required]) := rfl
  rw [h1] at h
  obtain ⟨w, hw⟩ := ends_with_member .real a resetSetting _ _ _ (code_some h)
  obtain ⟨cl, u', hcl, _, hv, hadm⟩ := authenticate_success hw
  cases hv
  refine ⟨cl, hcl, fun hm => ?_⟩
  simpa [admitted, hm] using hadm


/-! ## P-21: the member step fails closed -/

/-- **P-21.** In `app-browser`, nobody signs in to a client that has no `member` role. -/
theorem p21_browser_refuses_client_without_role (a : Attempt) (cl : Client) (hc : a.client = some cl)
    (hm : cl.hasMember = false) : code (run .real a (appBrowser .real)) = none := by
  cases h : code (run .real a (appBrowser .real)) with
  | none => rfl
  | some u =>
    obtain ⟨cl', hcl', hm', _⟩ := p20_browser a u h
    rw [hc] at hcl'; cases hcl'
    simp [hm] at hm'

/-- **P-21.** The step lets nobody through by default: no client, nobody signed in, or, for a client without a
`member` role, any configuration that does not say "allow" in so many words (none, one without values, one without
the setting, another word). -/
theorem p21_fails_closed (cfg : Config) (client : Option Client) (w v : Option User)
    (h : authenticate .real cfg client w = .success v) :
    ∃ cl u, client = some cl ∧ w = some u ∧ v = some u ∧
      (cl.hasMember = true ∧ u.enabled = true ∧ u.member = true ∨ cl.hasMember = false ∧ cfg = .values (some .allow)) := by
  obtain ⟨cl, u, hcl, hw, hv, hadm⟩ := authenticate_success h
  refine ⟨cl, u, hcl, hw, hv, ?_⟩
  unfold admitted at hadm
  split at hadm
  · rename_i hm; simp at hadm; exact Or.inl ⟨hm, hadm.1, hadm.2⟩
  · rename_i hm
    refine Or.inr ⟨by simpa using hm, ?_⟩
    cases cfg with
    | missing => simp [setting, Cfg.real] at hadm
    | noValues => simp [setting, Cfg.real] at hadm
    | values s =>
      cases s with
      | none => simp [setting, Cfg.real] at hadm
      | some w' => cases w' <;> simp [setting] at hadm; rfl

/-! ## P-22: a refusal is not a failed sign-in -/

/-- **P-22.** The member step never answers with a failure: it lets the flow go on or shows the refusal page. So a
refusal is not counted towards Keycloak's lock-out. -/
theorem p22_never_a_failure (c : Cfg) (cfg : Config) (client : Option Client) (w : Option User) :
    authenticate c cfg client w ≠ .failure ∧ authenticate c cfg client w ≠ .attempted := by
  unfold authenticate
  constructor <;> (repeat' split) <;> simp

/-- **P-22, in the flow.** Someone signed in to Keycloak already (single sign-on, with or without `prompt=none`) who
is not a member of the app, or is disabled, ends at the refusal: no code, and no failure counted. -/
theorem p22_refused_by_cookie (a : Attempt) (cl : Client) (w : User) (hc : a.client = some cl) (hk : a.cookie = some w)
    (hm : cl.hasMember = true) (hw : ¬ (w.enabled = true ∧ w.member = true)) :
    run .real a (appBrowser .real) = .challenge := by
  obtain ⟨client, cookie, promptNone, typed, hasOtp, otpRight, resetFor, followsLink⟩ := a
  simp only at hc hk; subst hc; subst hk
  simp [run, appBrowser, signIn, forms, conditionalOtp, memberStep, browserSetting, hasReq, Cfg.real,
    runReq, runAlt, runExec, reqOf, condOf, runStep, must, authenticate, admitted, hm, hw]

/-- **P-22, in the flow.** Someone who types the right password (and has no one-time-password device) and is not a
member, or is disabled, ends at the refusal too: the right password is not counted as a failed attempt. -/
theorem p22_refused_after_password (a : Attempt) (cl : Client) (w : User) (hc : a.client = some cl) (hk : a.cookie = none)
    (hp : a.promptNone = false) (ht : a.typed = some (w, true)) (ho : a.hasOtp = false)
    (hm : cl.hasMember = true) (hw : ¬ (w.enabled = true ∧ w.member = true)) :
    run .real a (appBrowser .real) = .challenge := by
  obtain ⟨client, cookie, promptNone, typed, hasOtp, otpRight, resetFor, followsLink⟩ := a
  simp only at hc hk hp ht ho; subst hc; subst hk; subst hp; subst ht; subst ho
  simp [run, appBrowser, signIn, forms, conditionalOtp, memberStep, browserSetting, hasReq, condHolds, Cfg.real,
    runReq, runAlt, runExec, reqOf, condOf, runStep, must, authenticate, admitted, hm, hw]

/-- **P-22.** Posting the refusal page again checks again, so someone still not admitted sees it again; "sign in with
another account" starts the flow again with nobody signed in, and whoever signs in then passes the step like anyone
(`p20_browser` is for every attempt). Nothing posted lets anyone through. -/
theorem p22_posting_again (c : Cfg) (cfg : Config) (client : Option Client) (w : Option User) (p : Posted) :
    action c cfg client w p = .restart ∨ action c cfg client w p = .again (authenticate c cfg client w) := by
  cases p <;> simp [action]

/-! ## P-21: a client is never open before the policy applies to it

`KeycloakIdentity.create`, step by step, with the calls that can follow it; a sign-in may be tried at any moment. -/

inductive Phase where
  | absent
  /-- `POST /clients` answered. -/
  | posted
  /-- The `member` role exists (the first of the roles made). -/
  | roles
  /-- `_change(client, enabled=True)` took effect; `create` has not returned yet. -/
  | enabled
  /-- `create` returned and the app was saved. -/
  | registered
  /-- A clean-up that failed left the client behind; doorman never touches it again. -/
  | orphan
  deriving DecidableEq

/-- An app's client in Keycloak. -/
structure Kc where
  present : Bool
  enabled : Bool
  hasMember : Bool
  phase : Phase
  deriving DecidableEq

def Kc.init : Kc := ⟨false, false, false, .absent⟩

inductive KAct where
  | post | memberRole | enable | returned
  /-- A call failed (or its answer was lost), or the registration was undone: `delete(client)`, which may fail too. -/
  | delete (ok : Bool)
  /-- An operator disables or enables the app (`set_enabled`). -/
  | setEnabled (b : Bool)
  /-- `KeycloakIdentity.update`: the roles it deletes are those other than `member` and the definition's. -/
  | update

def kNext (c : Cfg) (k : Kc) : KAct → Option Kc
  | .post => if k.phase = .absent then some ⟨true, !c.disabledUntilMember, false, .posted⟩ else none
  | .memberRole => if k.phase = .posted then some { k with hasMember := true, phase := .roles } else none
  | .enable => if k.phase = .roles then some { k with enabled := true, phase := .enabled } else none
  | .returned => if k.phase = .enabled then some { k with phase := .registered } else none
  | .delete ok => if k.phase = .posted ∨ k.phase = .roles ∨ k.phase = .enabled then
      some (if ok then Kc.init else { k with phase := .orphan }) else none
  | .setEnabled b => if k.phase = .registered then some { k with enabled := b } else none
  | .update => if k.phase = .registered then some k else none

inductive KReach (c : Cfg) : Kc → Prop
  | init : KReach c Kc.init
  | step {k k' : Kc} (a : KAct) : KReach c k → kNext c k a = some k' → KReach c k'

def kRun (c : Cfg) (k : Kc) : List KAct → Option Kc
  | [] => some k
  | a :: as => (kNext c k a).bind (fun k' => kRun c k' as)

theorem kReach_run {c : Cfg} {k k' : Kc} (as : List KAct) (h : KReach c k) (hr : kRun c k as = some k') : KReach c k' := by
  induction as generalizing k with
  | nil => simp [kRun] at hr; exact hr ▸ h
  | cons a as ih =>
    simp only [kRun] at hr
    cases hn : kNext c k a with
    | none => simp [hn] at hr
    | some k1 => simp [hn] at hr; exact ih (KReach.step a h hn) hr

theorem kWitness (c : Cfg) (as : List KAct) (p : Kc → Bool) (h : (kRun c Kc.init as).any p = true) :
    ∃ k, KReach c k ∧ p k = true := by
  cases hr : kRun c Kc.init as with
  | none => simp [hr] at h
  | some k => exact ⟨k, kReach_run as KReach.init hr, by simpa [hr] using h⟩

/-- **P-21.** At no moment is the client enabled without its `member` role: so whenever anyone can sign in to it, the
members-only policy already picks it. -/
theorem p21_never_open {k : Kc} (h : KReach .real k) : k.enabled = true → k.hasMember = true := by
  have key : (k.enabled = true → k.hasMember = true) ∧
      (k.phase = .roles ∨ k.phase = .enabled ∨ k.phase = .registered → k.hasMember = true) := by
    induction h with
    | init => simp [Kc.init]
    | step a _ hn ih =>
      cases a <;> simp only [kNext] at hn <;> split at hn <;> simp at hn <;> subst hn
      all_goals (try split)
      all_goals simp_all [Cfg.real, Kc.init]
  exact key.1

/-- A browser sign-in to the app's client as Keycloak has it. Keycloak signs nobody in to a client that does not exist
or is disabled (its own behaviour, assumed). -/
def browserSignIn (c : Cfg) (k : Kc) (a : Attempt) : Out :=
  if k.present && k.enabled then
    run c { a with client := some ⟨k.hasMember⟩ } (browserFlow c ⟨k.hasMember⟩)
  else .challenge

/-- **P-20 and P-21 together.** Whatever point the client's registration, clean-up, disabling or update has reached,
a browser sign-in to it issues a code only to an enabled account that holds its `member` role. -/
theorem p21_members_only_at_every_moment {k : Kc} (h : KReach .real k) (a : Attempt) (u : User)
    (hc : code (browserSignIn .real k a) = some u) : u.enabled = true ∧ u.member = true := by
  unfold browserSignIn at hc
  split at hc
  · rename_i hon
    simp at hon
    have hm := p21_never_open h hon.2
    simp only [browserFlow, hm, Cfg.real, Bool.and_self, ite_true] at hc
    obtain ⟨_, _, _, h1, h2⟩ := p20_browser _ u hc
    exact ⟨h1, h2⟩
  · simp [code] at hc

/-! ## The states the theorems speak of are reached -/

def app : Client := ⟨true⟩
def ana : User := ⟨true, true⟩
/-- An account that exists and is enabled, and is not a member of the app. -/
def stranger : User := ⟨true, false⟩
def nobody : Attempt := ⟨some app, none, false, none, false, false, none, false⟩

/-- A member gets a code on each path: the forms, single sign-on, `prompt=none` with a session, and a reset followed
to its end; and through the whole life of the client once it is registered. -/
theorem reach_member_signs_in :
    (code (run .real { nobody with typed := some (ana, true) } (appBrowser .real)) == some ana &&
     code (run .real { nobody with cookie := some ana } (appBrowser .real)) == some ana &&
     code (run .real { nobody with cookie := some ana, promptNone := true } (appBrowser .real)) == some ana &&
     code (run .real { nobody with resetFor := some ana, followsLink := true } (appReset .real)) == some ana) = true := by
  decide

theorem reach_registered : ∃ k, KReach .real k ∧
    (decide (k.phase = .registered) && code (browserSignIn .real k { nobody with typed := some (ana, true) }) == some ana &&
      code (browserSignIn .real k { nobody with typed := some (stranger, true) }) == none) = true :=
  kWitness .real [.post, .memberRole, .enable, .returned] _ (by decide)

/-- Someone who is not a member gets no code on any of the four paths, nor does `prompt=none` without a session. -/
theorem reach_stranger_refused :
    (run .real { nobody with typed := some (stranger, true) } (appBrowser .real) == .challenge &&
     run .real { nobody with cookie := some stranger } (appBrowser .real) == .challenge &&
     run .real { nobody with cookie := some stranger, promptNone := true } (appBrowser .real) == .challenge &&
     run .real { nobody with promptNone := true } (appBrowser .real) == .challenge &&
     run .real { nobody with resetFor := some stranger, followsLink := true } (appReset .real) == .challenge &&
     run .real { nobody with typed := some (ana, false) } (appBrowser .real) == .failure) = true := by
  decide

/-- **P-21, the other setting.** The reset flow is the realm's, shared with clients that are not apps (the account
console, Grafana): with "allow", a reset for a client without a `member` role goes through. -/
theorem reset_lets_other_clients_through :
    code (run .real { nobody with client := some ⟨false⟩, resetFor := some stranger, followsLink := true } (appReset .real))
      = some stranger := by
  decide

/-- A client left behind by a clean-up that failed stays as it was: disabled if it was never enabled. -/
theorem reach_orphan : ∃ k, KReach .real k ∧ (decide (k.phase = .orphan) && k.present && !k.enabled && !k.hasMember) = true :=
  kWitness .real [.post, .delete false] _ (by decide)

/-! ## What the rules leave open, shown as runs -/

/-- **R-X2, what is left (H-6).** On a realm where the client policy is not in place (made before members-only, and
`members_only.py` never run), an app's client runs Keycloak's own browser flow, and any account signs in. -/
theorem x2_left_old_realm : ∃ k, KReach { Cfg.real with policyBound := false } k ∧
    (code (browserSignIn { Cfg.real with policyBound := false } k { nobody with typed := some (stranger, true) })
      == some stranger) = true :=
  kWitness _ [.post, .memberRole, .enable, .returned] _ (by decide)

/-! ## Each safeguard is needed -/

/-- The client made enabled from the start: before its `member` role exists the policy does not pick it, and anyone
signs in to it. P-21 fails. -/
theorem mutant_enabled_first : ∃ k, KReach { Cfg.real with disabledUntilMember := false } k ∧
    (k.enabled && !k.hasMember &&
     code (browserSignIn { Cfg.real with disabledUntilMember := false } k { nobody with typed := some (stranger, true) })
      == some stranger) = true :=
  kWitness _ [.post] _ (by decide)

/-- The member step ALTERNATIVE instead of REQUIRED: beside a REQUIRED sign-in it is never run. P-20 fails. -/
theorem mutant_member_alternative :
    code (run { Cfg.real with memberRequired := false } { nobody with typed := some (stranger, true) }
      (appBrowser { Cfg.real with memberRequired := false })) = some stranger := by
  decide

/-- The member step after the forms only, not after the cookie too: single sign-on from another app passes without
it. P-20 fails. -/
theorem mutant_member_after_forms_only :
    (code (run { Cfg.real with memberAfterAll := false } { nobody with cookie := some stranger }
      (appBrowser { Cfg.real with memberAfterAll := false })) == some stranger &&
     run { Cfg.real with memberAfterAll := false } { nobody with typed := some (stranger, true) }
      (appBrowser { Cfg.real with memberAfterAll := false }) == .challenge) = true := by
  decide

/-- The setting read as "allow" when it is missing: a step without its configuration lets anyone in to a client
without a `member` role. P-21 fails. -/
theorem mutant_default_allow :
    authenticate { Cfg.real with defaultRefuse := false } .missing (some ⟨false⟩) (some stranger) = .success (some stranger) := by
  decide

/-! ## What the proofs rest on -/

#print axioms ends_with_member
#print axioms p20_browser
#print axioms p20_reset
#print axioms p21_browser_refuses_client_without_role
#print axioms p21_fails_closed
#print axioms p21_never_open
#print axioms p21_members_only_at_every_moment
#print axioms p22_never_a_failure
#print axioms p22_refused_by_cookie
#print axioms p22_refused_after_password
#print axioms p22_posting_again
#print axioms reach_member_signs_in
#print axioms reach_registered
#print axioms reach_stranger_refused
#print axioms reset_lets_other_clients_through
#print axioms reach_orphan
#print axioms x2_left_old_realm
#print axioms mutant_enabled_first
#print axioms mutant_member_alternative
#print axioms mutant_member_after_forms_only
#print axioms mutant_default_allow

end MembersOnly
