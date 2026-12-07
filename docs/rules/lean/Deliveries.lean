/-
  Deliveries.lean: a delivery from the queue to its post, with any number of dispatchers at once.

  What is modelled, one step for each statement or read of the code:
    - apps and subscriptions change at any time (an update, a disable, an enable, a removal, an unsubscription);
    - a claim round reads each app once and keeps it (`rRead`), reads a copy's subscription anew (`rSub`), and then
      takes a waiting delivery for an attempt (`rTake`) or cancels it (`rCancel`); a sweep's cancel is the same step;
    - a lease that has run out is put back, or failed if that was the sixth attempt (`putBack`);
    - an app cancels a waiting delivery, and the sweep expires one (`cancel`, `expire`);
    - an attempt, on its own thread, reads the subscription, the sender and the receiver again, one read at a time
      (`aSub`, `aSender`, `aReceiver`); puts the delivery back uncounted when it is no longer allowed (`aRelease`,
      tried once); reads the time (`aTime`); posts (`aPost`); and writes the result (`aFinish`, which may be tried
      again when the answer to its commit is lost);
    - any attempt may stop at any point (`aDie`: the process dies, a read fails, the thread is cut off).
  Any number of rounds and attempts run at once, in any order: a round is a number, an attempt is the number of its
  claim. Nothing ties an attempt to a dispatcher, so every result holds for any number of dispatchers.

  Code modelled (file · function):
    app/modules/relay/domain/peer.py · Peer.takes, lets_hear, address
    app/modules/relay/domain/delivery.py · DeliveryRules.endpoint, after_failure; MOST_ATTEMPTS, LEASE, LEASE_LEFT
    app/modules/relay/application/services/dispatch_service.py · claim, _visit, _claim_for, _addressed, _endpoint,
      _peer, deliver, _allowed, sweep
    app/modules/relay/adapters/db_queue.py · finish, _finish, release, cancel, expire, cancel_route, _made_final,
      _final; DbClaiming · put_back, cancel, take
    app/modules/relay/application/controller.py · deliver

  Not here:
    - Credits, refunds and the pace: Credits.lean. Callback tokens. A receiver's cap of 4 in flight, the 100
      receivers and the 5 seconds of a round, the waiting caps, the retry waits and the times of `due_at` and
      `expires_at`: a step here may be taken at any time, which is more than the code allows.
    - The consent check a send and a subscription make when they are called, and which copies a publish makes: a
      delivery is put in the queue here with no check at all, so nothing proved rests on that check.
    - doorman's own log lines, and the lines kept for a dispatcher.
    - What is posted (the body, the token), and what the receiver does with it.
  Core Lean 4 only. No `sorry`, no axioms beyond Lean's own (see `#print axioms` at the end).
-/

namespace Deliveries

set_option linter.unusedSimpArgs false
set_option linter.unusedVariables false

abbrev App := Nat
abbrev Did := Nat
abbrev Cid := Nat
abbrev Rid := Nat
abbrev Ep := Nat
abbrev Url := Nat
abbrev Name := Nat

inductive Kind where
  | job | event
  deriving DecidableEq

/-- `Peer`: an app as the relay reads it. An endpoint's pace is left out. -/
structure Peer where
  disabled : Bool
  endpoints : Ep → Option Url
  accepts : Name → Option (Ep × List App)
  publishes : Name → List App

/-- `Peer.takes`: the endpoint a job of this name from `sender` goes to. -/
def takes (p : Peer) (self : App) (job : Name) (sender : App) : Option Ep :=
  match p.accepts job with
  | none => none
  | some (e, senders) =>
    if (p.endpoints e).isSome = true ∧ (sender = self ∨ sender ∈ senders) then some e else none

/-- `DeliveryRules.endpoint`: where a delivery goes, from an app as read for the sender, one for the receiver, and
for an event's copy the subscription's endpoint as read. -/
def endpointOf (k : Kind) (name : Name) (S R : App) (sp rp : Option Peer) (sub : Option Ep) : Option Ep :=
  match sp, rp with
  | some s, some r =>
    if s.disabled = true then none
    else match k with
      | .job => takes r R name S
      | .event =>
        match sub with
        | none => none
        | some e => if R ∈ s.publishes name ∧ (r.endpoints e).isSome = true then some e else none
  | _, _ => none

/-- `_addressed`: the URL a delivery goes to, or none when it has lost its consent. -/
def addressOf (k : Kind) (name : Name) (S R : App) (sp rp : Option Peer) (sub : Option Ep) : Option Url :=
  match endpointOf k name S R sp rp sub, rp with
  | some e, some r => r.endpoints e
  | _, _ => none

/-- `_allowed`: whether, as read, the delivery may be posted to `url`. -/
def allowed (k : Kind) (name : Name) (S R : App) (sp rp : Option Peer) (sub : Option Ep) (url : Url) : Bool :=
  match rp with
  | some r => !r.disabled && (addressOf k name S R sp rp sub == some url)
  | none => false

inductive Status where
  | pending | delivering | delivered | failed | expired | cancelled
  deriving DecidableEq

def isFinal : Status → Bool
  | .pending | .delivering => false
  | _ => true

/-- A row of `deliveries`. `holder` is a ghost: the claim that last took it. -/
structure Row where
  kind : Kind
  sender : App
  receiver : App
  name : Name
  status : Status
  attempts : Nat
  lease : Nat
  payload : Bool
  holder : Option Cid

/-- Where an attempt's thread is. -/
inductive Pc where
  | ready       -- handed out by its claim
  | gotSub      -- an event's copy: the subscription is read
  | gotSender   -- the sender is read
  | allowed     -- the receiver is read, and the delivery is still allowed
  | refused     -- the receiver is read, and it is not
  | timed       -- the time is read, and more than 15 seconds of the lease are left
  | posted      -- the post is made
  | done        -- nothing more is written by this attempt
  deriving DecidableEq

/-- Not yet posted, and not finished. -/
def unposted : Pc → Bool
  | .posted | .done => false
  | _ => true

/-- `Attempt`, and what its thread has read so far. -/
structure Att where
  d : Did
  kind : Kind
  sender : App
  receiver : App
  name : Name
  /-- The attempt number the claim gave it. -/
  n : Nat
  url : Url
  claimedAt : Nat
  lease : Nat
  pc : Pc
  /-- The subscription, the sender and the receiver as read just before the post. -/
  sb : Option Ep
  sp : Option Peer
  rp : Option Peer
  /-- The time read before the post. -/
  readAt : Nat

structure State where
  /-- Postgres, `apps`: none when there is no such app. -/
  apps : App → Option Peer
  /-- Postgres, `subscriptions`: subscriber, publisher, event → the subscriber's endpoint. -/
  subs : App → App → Name → Option Ep
  rows : Did → Option Row
  atts : Cid → Option Att
  /-- A round's `peers`: each app as the round read it, once. -/
  cache : Rid → App → Option (Option Peer)
  /-- A copy's subscription as a round read it for that copy. -/
  subSeen : Rid → Did → Option (Option Ep)
  now : Nat
  /-- Ghost: posts made for a delivery under an attempt number. -/
  posts : Did → Nat → Nat
  /-- Ghost: posts made for a delivery in all. -/
  total : Did → Nat

def init : State :=
  ⟨fun _ => none, fun _ _ _ => none, fun _ => none, fun _ => none, fun _ _ => none, fun _ _ => none, 0,
    fun _ _ => 0, fun _ => 0⟩

/-- The safeguards. -/
structure Cfg where
  /-- "Not made" is written at most once for a claim. -/
  releaseOnce : Bool
  /-- A run-out lease on the sixth attempt is failed, not put back. -/
  sixth : Bool
  /-- A result is written only while the delivery is `delivering` on the attempt's number. -/
  guarded : Bool
  /-- A3: every dispatcher's clock is the one clock. -/
  clocks : Bool

def Cfg.real : Cfg := ⟨true, true, true, true⟩

def upd {α : Type} (f : Nat → α) (k : Nat) (v : α) : Nat → α := fun x => if x = k then v else f x

@[simp] theorem upd_same {α : Type} (f : Nat → α) (k : Nat) (v : α) : upd f k v k = v := by simp [upd]
theorem upd_other {α : Type} (f : Nat → α) {k x : Nat} (v : α) (h : x ≠ k) : upd f k v x = f x := by simp [upd, h]

def guard (p : Prop) [Decidable p] (r : State) : Option State := if p then some r else none

@[simp] theorem guard_eq_some {p : Prop} [Decidable p] {r r' : State} : guard p r = some r' ↔ p ∧ r = r' := by
  unfold guard; split <;> simp_all

def setRow (s : State) (d : Did) (row : Row) : State := { s with rows := upd s.rows d (some row) }
def setAtt (s : State) (c : Cid) (a : Att) : State := { s with atts := upd s.atts c (some a) }

/-- What a round has read for a delivery. -/
structure Reading where
  sp : Option Peer
  rp : Option Peer
  sb : Option Ep

/-- The round's reading for a delivery, once it has read both apps and, for a copy, the subscription. -/
def reading (s : State) (r : Rid) (row : Row) (d : Did) : Option Reading :=
  match s.cache r row.sender, s.cache r row.receiver with
  | some sp, some rp =>
    match row.kind with
    | .job => some ⟨sp, rp, none⟩
    | .event => (s.subSeen r d).map (fun sb => ⟨sp, rp, sb⟩)
  | _, _ => none

inductive Act where
  | tick (dt : Nat)
  | setApp (A : App) (p : Option Peer)
  | setSub (R S : App) (name : Name) (e : Option Ep)
  | accept (d : Did) (k : Kind) (S R : App) (name : Name)      -- a send's job, or a publish's copy
  | rRead (r : Rid) (A : App)                                  -- `_peer`: read once a round
  | rSub (r : Rid) (d : Did)                                   -- `_endpoint`: the subscription, read anew
  | rTake (r : Rid) (d : Did) (c : Cid) (t : Nat)              -- `take`, on the round's reading; `t` the round's time
  | rCancel (r : Rid) (d : Did)                                -- `DbClaiming.cancel`, `cancel_route`
  | putBack (d : Did) (t : Nat)                                -- `put_back`, at a claim's time `t`
  | cancel (d : Did)                                           -- the sender's own cancel
  | expire (d : Did)
  | aSub (c : Cid)
  | aSender (c : Cid)
  | aReceiver (c : Cid)
  | aRelease (c : Cid) (landed : Bool)                         -- `release`: the one try; `landed`, it was committed
  | aTime (c : Cid) (t : Nat)                                  -- the time read once the delivery is still allowed
  | aPost (c : Cid)
  | aFinish (c : Cid) (ok : Bool) (ack : Bool)                 -- `finish`: a 2xx or not; `ack`, the answer came back
  | aDie (c : Cid)

def next (c : Cfg) (s : State) : Act → Option State
  | .tick dt => some { s with now := s.now + dt }
  | .setApp A p => some { s with apps := upd s.apps A p }
  | .setSub R S name e =>
    some { s with subs := fun r p n => if r = R ∧ p = S ∧ n = name then e else s.subs r p n }
  | .accept d k S R name =>
    guard ((s.rows d).isNone = true) (setRow s d ⟨k, S, R, name, .pending, 0, 0, true, none⟩)
  | .rRead r A =>
    guard ((s.cache r A).isNone = true) { s with cache := upd s.cache r (upd (s.cache r) A (some (s.apps A))) }
  | .rSub r d =>
    match s.rows d with
    | some row =>
      some { s with subSeen := upd s.subSeen r (upd (s.subSeen r) d (some (s.subs row.receiver row.sender row.name))) }
    | none => none
  | .rTake r d cid t =>
    match s.rows d with
    | some row =>
      match reading s r row d with
      | some rd =>
        match addressOf row.kind row.name row.sender row.receiver rd.sp rd.rp rd.sb with
        | some url =>
          guard (row.status = .pending ∧ (s.atts cid).isNone = true ∧ rd.rp.any (fun p => !p.disabled) = true ∧
              (c.clocks = false ∨ t ≤ s.now))
            (setAtt (setRow s d { row with status := .delivering, attempts := row.attempts + 1, lease := t + 60,
                                           holder := some cid }) cid
              ⟨d, row.kind, row.sender, row.receiver, row.name, row.attempts + 1, url, t, t + 60, .ready, none, none,
                none, 0⟩)
        | none => none
      | none => none
    | none => none
  | .rCancel r d =>
    match s.rows d with
    | some row =>
      match reading s r row d with
      | some rd =>
        guard (row.status = .pending ∧
            (addressOf row.kind row.name row.sender row.receiver rd.sp rd.rp rd.sb).isNone = true)
          (setRow s d { row with status := .cancelled, payload := false })
      | none => none
    | none => none
  | .putBack d t =>
    match s.rows d with
    | some row =>
      guard (row.status = .delivering ∧ row.lease ≤ t ∧ (c.clocks = false ∨ t ≤ s.now))
        (setRow s d (if c.sixth = true ∧ 6 ≤ row.attempts then { row with status := .failed, payload := false }
                     else { row with status := .pending }))
    | none => none
  | .cancel d =>
    match s.rows d with
    | some row => guard (row.status = .pending) (setRow s d { row with status := .cancelled, payload := false })
    | none => none
  | .expire d =>
    match s.rows d with
    | some row => guard (row.status = .pending) (setRow s d { row with status := .expired, payload := false })
    | none => none
  | .aSub cid =>
    match s.atts cid with
    | some a =>
      guard (a.pc = .ready ∧ a.kind = .event)
        (setAtt s cid { a with pc := .gotSub, sb := s.subs a.receiver a.sender a.name })
    | none => none
  | .aSender cid =>
    match s.atts cid with
    | some a =>
      guard (a.pc = (if a.kind = .job then .ready else .gotSub))
        (setAtt s cid { a with pc := .gotSender, sp := s.apps a.sender })
    | none => none
  | .aReceiver cid =>
    match s.atts cid with
    | some a =>
      guard (a.pc = .gotSender)
        (setAtt s cid
          { a with rp := if a.sender = a.receiver then a.sp else s.apps a.receiver,
                   pc := if allowed a.kind a.name a.sender a.receiver a.sp
                              (if a.sender = a.receiver then a.sp else s.apps a.receiver) a.sb a.url = true
                         then .allowed else .refused })
    | none => none
  | .aRelease cid landed =>
    match s.atts cid with
    | some a =>
      guard (a.pc = .refused)
        (setAtt
          (match s.rows a.d with
           | some row =>
             if landed = true ∧ (c.guarded = false ∨ (row.status = .delivering ∧ row.attempts = a.n)) then
               setRow s a.d { row with status := .pending, attempts := a.n - 1 }
             else s
           | none => s)
          cid { a with pc := if c.releaseOnce = true then .done else .refused })
    | none => none
  | .aTime cid t =>
    match s.atts cid with
    | some a =>
      guard (a.pc = .allowed ∧ (c.clocks = false ∨ t = s.now))
        (setAtt s cid (if t + 15 < a.lease then { a with pc := .timed, readAt := t } else { a with pc := .done }))
    | none => none
  | .aPost cid =>
    match s.atts cid with
    | some a =>
      guard (a.pc = .timed)
        { setAtt s cid { a with pc := .posted } with
          posts := upd s.posts a.d (upd (s.posts a.d) a.n (s.posts a.d a.n + 1)),
          total := upd s.total a.d (s.total a.d + 1) }
    | none => none
  | .aFinish cid ok ack =>
    match s.atts cid with
    | some a =>
      guard (a.pc = .posted)
        (setAtt
          (match s.rows a.d with
           | some row =>
             if c.guarded = false ∨ (row.status = .delivering ∧ row.attempts = a.n) then
               setRow s a.d (if ok = true then { row with status := .delivered, payload := false }
                             else if 6 ≤ a.n then { row with status := .failed, payload := false }
                             else { row with status := .pending })
             else s
           | none => s)
          cid { a with pc := if ack = true then .done else .posted })
    | none => none
  | .aDie cid =>
    match s.atts cid with
    | some a => some (setAtt s cid { a with pc := .done })
    | none => none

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

/-! ## What holds in every reachable state -/

structure RowOk (row : Row) : Prop where
  /-- The count never passes six. -/
  six : row.attempts ≤ 6
  /-- A waiting delivery has had at most five attempts: it can be taken once more. -/
  pend : row.status = .pending → row.attempts ≤ 5
  /-- The payload is there exactly while the delivery is not final. -/
  payload : row.payload = !isFinal row.status

structure Inv (s : State) : Prop where
  row : ∀ d row, s.rows d = some row → RowOk row
  /-- An attempt that may still write carries a number no higher than the row's count; and when the row is in
  flight on exactly that number, this attempt is the claim that took it. -/
  att : ∀ c a, s.atts c = some a → 1 ≤ a.n ∧ a.n ≤ 6 ∧ a.lease = a.claimedAt + 60 ∧
    (a.pc ≠ .done → ∃ row, s.rows a.d = some row ∧ a.n ≤ row.attempts ∧
      (row.status = .delivering → a.n = row.attempts → row.holder = some c))
  /-- At most one attempt of a delivery under a number has not yet posted. -/
  uniq : ∀ c1 c2 a1 a2, s.atts c1 = some a1 → s.atts c2 = some a2 → a1.d = a2.d → a1.n = a2.n →
    unposted a1.pc = true → unposted a2.pc = true → c1 = c2
  /-- A number a post was made under was posted under once, is counted, and has no attempt left that could post. -/
  post : ∀ d n, 0 < s.posts d n → s.posts d n = 1 ∧ 1 ≤ n ∧ (∃ row, s.rows d = some row ∧ n ≤ row.attempts) ∧
    ∀ c a, s.atts c = some a → a.d = d → a.n = n → unposted a.pc = false
  total : ∀ d, s.total d = s.posts d 1 + s.posts d 2 + s.posts d 3 + s.posts d 4 + s.posts d 5 + s.posts d 6

theorem inv_init : Inv init := by
  constructor <;> simp [init]

theorem unposted_not_done {p : Pc} (h : unposted p = true) : p ≠ .done := by
  intro e; subst e; simp [unposted] at h

/-- An attempt's thread moves on: its delivery, number and lease stay, it does not come back from having posted or
from being finished. -/
theorem inv_att {s : State} (I : Inv s) {c : Cid} {a a' : Att} (ha : s.atts c = some a)
    (hd : a'.d = a.d) (hn : a'.n = a.n) (hl : a'.lease = a.lease) (hc : a'.claimedAt = a.claimedAt)
    (hu : unposted a'.pc = true → unposted a.pc = true) (hdone : a'.pc ≠ .done → a.pc ≠ .done) :
    Inv (setAtt s c a') := by
  have back : ∀ c0 a0, (setAtt s c a').atts c0 = some a0 →
      ∃ b, s.atts c0 = some b ∧ b.d = a0.d ∧ b.n = a0.n ∧ (unposted a0.pc = true → unposted b.pc = true) := by
    intro c0 a0 h0
    by_cases e : c0 = c
    · subst e
      simp [setAtt] at h0; subst h0
      exact ⟨a, ha, hd.symm, hn.symm, hu⟩
    · simp [setAtt, upd_other _ _ e] at h0
      exact ⟨a0, h0, rfl, rfl, id⟩
  refine ⟨I.row, ?_, ?_, ?_, I.total⟩
  · intro c0 a0 h0
    by_cases e : c0 = c
    · subst e
      simp [setAtt] at h0; subst h0
      obtain ⟨h1, h2, h3, h4⟩ := I.att c0 a ha
      refine ⟨by omega, by omega, by omega, ?_⟩
      intro hne
      obtain ⟨row, r1, r2, r3⟩ := h4 (hdone hne)
      exact ⟨row, by simpa [setAtt, hd] using r1, by omega, fun x y => r3 x (by omega)⟩
    · simp [setAtt, upd_other _ _ e] at h0
      exact I.att c0 a0 h0
  · intro c1 c2 a1 a2 h1 h2 e1 e2 u1 u2
    obtain ⟨b1, hb1, d1, n1, v1⟩ := back c1 a1 h1
    obtain ⟨b2, hb2, d2, n2, v2⟩ := back c2 a2 h2
    exact I.uniq c1 c2 b1 b2 hb1 hb2 (d1.trans (e1.trans d2.symm)) (n1.trans (e2.trans n2.symm)) (v1 u1) (v2 u2)
  · intro d n hp
    obtain ⟨p1, p2, p3, p4⟩ := I.post d n hp
    refine ⟨p1, p2, p3, ?_⟩
    intro c0 a0 h0 e1 e2
    obtain ⟨b, hb, d1, n1, v⟩ := back c0 a0 h0
    have hf := p4 c0 b hb (d1.trans e1) (n1.trans e2)
    cases hx : unposted a0.pc with
    | false => rfl
    | true => rw [v hx] at hf; simp at hf

/-- A row's status changes, its count and its claim staying, and it does not become `delivering`. -/
theorem inv_row {s : State} (I : Inv s) {d : Did} {row row' : Row} (hr : s.rows d = some row)
    (ha : row'.attempts = row.attempts) (hh : row'.holder = row.holder)
    (hs : row'.status = .delivering → row.status = .delivering) (hok : RowOk row') : Inv (setRow s d row') := by
  refine ⟨?_, ?_, I.uniq, ?_, I.total⟩
  · intro d0 r0 h0
    by_cases e : d0 = d
    · subst e; simp [setRow] at h0; subst h0; exact hok
    · simp [setRow, upd_other _ _ e] at h0; exact I.row d0 r0 h0
  · intro c a h0
    obtain ⟨h1, h2, h3, h4⟩ := I.att c a h0
    refine ⟨h1, h2, h3, ?_⟩
    intro hne
    obtain ⟨r, r1, r2, r3⟩ := h4 hne
    by_cases e : a.d = d
    · rw [e, hr] at r1; simp only [Option.some.injEq] at r1; subst r1
      exact ⟨row', by simp [setRow, e], by omega, fun x y => by rw [hh]; exact r3 (hs x) (by omega)⟩
    · exact ⟨r, by simp [setRow, upd_other _ _ e, r1], r2, r3⟩
  · intro d0 n hp
    obtain ⟨p1, p2, ⟨r, r1, r2⟩, p4⟩ := I.post d0 n hp
    refine ⟨p1, p2, ?_, p4⟩
    by_cases e : d0 = d
    · subst e; rw [hr] at r1; simp only [Option.some.injEq] at r1; subst r1
      exact ⟨row', by simp [setRow], by omega⟩
    · exact ⟨r, by simp [setRow, upd_other _ _ e, r1], r2⟩

/-- A new delivery under an ID never used. -/
theorem inv_accept {s : State} (I : Inv s) {d : Did} {row : Row} (hr : s.rows d = none) (hok : RowOk row) :
    Inv (setRow s d row) := by
  refine ⟨?_, ?_, I.uniq, ?_, I.total⟩
  · intro d0 r0 h0
    by_cases e : d0 = d
    · subst e; simp [setRow] at h0; subst h0; exact hok
    · simp [setRow, upd_other _ _ e] at h0; exact I.row d0 r0 h0
  · intro c a h0
    obtain ⟨h1, h2, h3, h4⟩ := I.att c a h0
    refine ⟨h1, h2, h3, ?_⟩
    intro hne
    obtain ⟨r, r1, r2, r3⟩ := h4 hne
    have e : a.d ≠ d := fun e => by rw [e, hr] at r1; simp at r1
    exact ⟨r, by simp [setRow, upd_other _ _ e, r1], r2, r3⟩
  · intro d0 n hp
    obtain ⟨p1, p2, ⟨r, r1, r2⟩, p4⟩ := I.post d0 n hp
    have e : d0 ≠ d := fun e => by subst e; rw [hr] at r1; simp at r1
    exact ⟨p1, p2, ⟨r, by simp [setRow, upd_other _ _ e, r1], r2⟩, p4⟩

/-- A claim takes a waiting delivery: one more on the count, and a new attempt under that number. -/
theorem inv_take {s : State} (I : Inv s) {d : Did} {row : Row} {cid : Cid} (hr : s.rows d = some row)
    (hp : row.status = .pending) (hc : s.atts cid = none) (t : Nat) (url : Url) :
    Inv (setAtt (setRow s d { row with status := .delivering, attempts := row.attempts + 1, lease := t + 60,
                                       holder := some cid }) cid
      ⟨d, row.kind, row.sender, row.receiver, row.name, row.attempts + 1, url, t, t + 60, .ready, none, none, none, 0⟩) := by
  have R := I.row d row hr
  have hp5 := R.pend hp
  refine ⟨?_, ?_, ?_, ?_, I.total⟩
  · intro d0 r0 h0
    by_cases e : d0 = d
    · subst e; simp [setAtt, setRow] at h0; subst h0
      refine ⟨by simp; omega, by simp, ?_⟩
      have := R.payload
      simp [hp, isFinal] at this ⊢
      exact this
    · simp [setAtt, setRow, upd_other _ _ e] at h0; exact I.row d0 r0 h0
  · intro c a h0
    by_cases e : c = cid
    · subst e
      simp [setAtt] at h0; subst h0
      refine ⟨by simp, by simp; omega, by simp, ?_⟩
      intro _
      refine ⟨_, upd_same _ _ _, ?_, ?_⟩
      · simp
      · intro _ _; simp
    · simp [setAtt, upd_other _ _ e] at h0
      obtain ⟨h1, h2, h3, h4⟩ := I.att c a h0
      refine ⟨h1, h2, h3, ?_⟩
      intro hne
      obtain ⟨r, r1, r2, r3⟩ := h4 hne
      by_cases e2 : a.d = d
      · rw [e2, hr] at r1; simp only [Option.some.injEq] at r1; subst r1
        rw [e2]
        refine ⟨_, upd_same _ _ _, ?_, ?_⟩
        · first | omega | (simp; omega)
        · intro _ y; simp at y; omega
      · exact ⟨r, by simp [setAtt, setRow, upd_other _ _ e2, r1], r2, r3⟩
  · intro c1 c2 a1 a2 h1 h2 e1 e2 u1 u2
    by_cases x1 : c1 = cid
    · by_cases x2 : c2 = cid
      · rw [x1, x2]
      · exfalso
        subst x1
        simp [setAtt] at h1; subst h1
        simp [setAtt, upd_other _ _ x2] at h2
        obtain ⟨_, _, _, h4⟩ := I.att c2 a2 h2
        obtain ⟨r, r1, r2, _⟩ := h4 (unposted_not_done u2)
        simp at e1 e2
        rw [← e1, hr] at r1; simp only [Option.some.injEq] at r1; subst r1
        omega
    · by_cases x2 : c2 = cid
      · exfalso
        subst x2
        simp [setAtt] at h2; subst h2
        simp [setAtt, upd_other _ _ x1] at h1
        obtain ⟨_, _, _, h4⟩ := I.att c1 a1 h1
        obtain ⟨r, r1, r2, _⟩ := h4 (unposted_not_done u1)
        simp at e1 e2
        rw [e1, hr] at r1; simp only [Option.some.injEq] at r1; subst r1
        omega
      · simp [setAtt, upd_other _ _ x1] at h1
        simp [setAtt, upd_other _ _ x2] at h2
        exact I.uniq c1 c2 a1 a2 h1 h2 e1 e2 u1 u2
  · intro d0 n hpn
    obtain ⟨p1, p2, ⟨r, r1, r2⟩, p4⟩ := I.post d0 n hpn
    refine ⟨p1, p2, ?_, ?_⟩
    · by_cases e : d0 = d
      · subst e; rw [hr] at r1; simp only [Option.some.injEq] at r1; subst r1
        refine ⟨_, upd_same _ _ _, ?_⟩
        first | omega | (simp; omega)
      · exact ⟨r, by simp [setAtt, setRow, upd_other _ _ e, r1], r2⟩
    · intro c a h0 e1 e2
      by_cases e : c = cid
      · exfalso
        subst e
        simp [setAtt] at h0; subst h0
        simp at e1 e2
        subst e1
        rw [hr] at r1; simp only [Option.some.injEq] at r1; subst r1
        omega
      · simp [setAtt, upd_other _ _ e] at h0
        exact p4 c a h0 e1 e2

/-- "Not made" lands: the delivery waits again with one attempt fewer, and the attempt that wrote it is finished. -/
theorem inv_release {s : State} (I : Inv s) {c : Cid} {a : Att} {row : Row} (ha : s.atts c = some a)
    (hpc : a.pc = .refused) (hr : s.rows a.d = some row) (hs : row.status = .delivering) (hn : row.attempts = a.n) :
    Inv (setAtt (setRow s a.d { row with status := .pending, attempts := a.n - 1 }) c { a with pc := .done }) := by
  have R := I.row a.d row hr
  obtain ⟨a1, a2, a3, a4⟩ := I.att c a ha
  obtain ⟨row0, q1, q2, q3⟩ := a4 (by rw [hpc]; simp)
  rw [hr] at q1; simp only [Option.some.injEq] at q1; subst q1
  have hhold := q3 hs hn.symm
  refine ⟨?_, ?_, ?_, ?_, I.total⟩
  · intro d0 r0 h0
    by_cases e : d0 = a.d
    · subst e; simp [setAtt, setRow] at h0; subst h0
      refine ⟨by simp; omega, by simp; omega, ?_⟩
      have := R.payload
      simp [hs, isFinal] at this ⊢
      exact this
    · simp [setAtt, setRow, upd_other _ _ e] at h0; exact I.row d0 r0 h0
  · intro c0 a0 h0
    by_cases e : c0 = c
    · subst e
      simp [setAtt] at h0; subst h0
      exact ⟨a1, a2, a3, fun hne => by simp at hne⟩
    · simp [setAtt, upd_other _ _ e] at h0
      obtain ⟨h1, h2, h3, h4⟩ := I.att c0 a0 h0
      refine ⟨h1, h2, h3, ?_⟩
      intro hne
      obtain ⟨r, r1, r2, r3⟩ := h4 hne
      by_cases e2 : a0.d = a.d
      · rw [e2, hr] at r1; simp only [Option.some.injEq] at r1; subst r1
        have hlt : a0.n ≠ row.attempts := by
          intro hx
          have := r3 hs hx
          rw [hhold] at this
          simp only [Option.some.injEq] at this
          exact e this.symm
        rw [e2]
        refine ⟨_, upd_same _ _ _, ?_, ?_⟩
        · first | omega | (simp; omega)
        · intro x _; simp at x
      · exact ⟨r, by simp [setAtt, setRow, upd_other _ _ e2, r1], r2, r3⟩
  · intro c1 c2 b1 b2 h1 h2 e1 e2 u1 u2
    by_cases x1 : c1 = c
    · subst x1; simp [setAtt] at h1; subst h1; simp [unposted] at u1
    · by_cases x2 : c2 = c
      · subst x2; simp [setAtt] at h2; subst h2; simp [unposted] at u2
      · simp [setAtt, upd_other _ _ x1] at h1
        simp [setAtt, upd_other _ _ x2] at h2
        exact I.uniq c1 c2 b1 b2 h1 h2 e1 e2 u1 u2
  · intro d0 n hpn
    obtain ⟨p1, p2, ⟨r, r1, r2⟩, p4⟩ := I.post d0 n hpn
    refine ⟨p1, p2, ?_, ?_⟩
    · by_cases e : d0 = a.d
      · subst e; rw [hr] at r1; simp only [Option.some.injEq] at r1; subst r1
        have hne : n ≠ a.n := by
          intro hx
          have := p4 c a ha rfl hx.symm
          rw [hpc] at this; simp [unposted] at this
        refine ⟨_, upd_same _ _ _, ?_⟩
        first | omega | (simp; omega)
      · exact ⟨r, by simp [setAtt, setRow, upd_other _ _ e, r1], r2⟩
    · intro c0 a0 h0 e1 e2
      by_cases e : c0 = c
      · subst e; simp [setAtt] at h0; subst h0; simp [unposted]
      · simp [setAtt, upd_other _ _ e] at h0
        exact p4 c0 a0 h0 e1 e2

theorem sum_upd (P : Nat → Nat) (n : Nat) (h1 : 1 ≤ n) (h6 : n ≤ 6) :
    upd P n (P n + 1) 1 + upd P n (P n + 1) 2 + upd P n (P n + 1) 3 + upd P n (P n + 1) 4 + upd P n (P n + 1) 5 +
      upd P n (P n + 1) 6 = P 1 + P 2 + P 3 + P 4 + P 5 + P 6 + 1 := by
  have : n = 1 ∨ n = 2 ∨ n = 3 ∨ n = 4 ∨ n = 5 ∨ n = 6 := by omega
  rcases this with rfl | rfl | rfl | rfl | rfl | rfl <;> simp [upd] <;> omega

/-- The post. -/
theorem inv_post {s : State} (I : Inv s) {c : Cid} {a : Att} (ha : s.atts c = some a) (hpc : a.pc = .timed) :
    Inv { setAtt s c { a with pc := .posted } with
          posts := upd s.posts a.d (upd (s.posts a.d) a.n (s.posts a.d a.n + 1)),
          total := upd s.total a.d (s.total a.d + 1) } := by
  obtain ⟨a1, a2, a3, a4⟩ := I.att c a ha
  obtain ⟨row, q1, q2, q3⟩ := a4 (by rw [hpc]; simp)
  have hzero : s.posts a.d a.n = 0 := by
    cases hx : s.posts a.d a.n with
    | zero => rfl
    | succ k =>
      have := (I.post a.d a.n (by omega)).2.2.2 c a ha rfl rfl
      rw [hpc] at this; simp [unposted] at this
  refine ⟨I.row, ?_, ?_, ?_, ?_⟩
  · intro c0 a0 h0
    by_cases e : c0 = c
    · subst e
      simp [setAtt] at h0; subst h0
      exact ⟨a1, a2, a3, fun _ => ⟨row, q1, q2, q3⟩⟩
    · simp [setAtt, upd_other _ _ e] at h0
      exact I.att c0 a0 h0
  · intro c1 c2 b1 b2 h1 h2 e1 e2 u1 u2
    by_cases x1 : c1 = c
    · subst x1; simp [setAtt] at h1; subst h1; simp [unposted] at u1
    · by_cases x2 : c2 = c
      · subst x2; simp [setAtt] at h2; subst h2; simp [unposted] at u2
      · simp [setAtt, upd_other _ _ x1] at h1
        simp [setAtt, upd_other _ _ x2] at h2
        exact I.uniq c1 c2 b1 b2 h1 h2 e1 e2 u1 u2
  · intro d0 n hpn
    by_cases e : d0 = a.d ∧ n = a.n
    · obtain ⟨rfl, rfl⟩ := e
      refine ⟨by simp [hzero], a1, ⟨row, q1, q2⟩, ?_⟩
      intro c0 a0 h0 e1 e2
      by_cases x : c0 = c
      · subst x; simp [setAtt] at h0; subst h0; simp [unposted]
      · simp [setAtt, upd_other _ _ x] at h0
        cases hx : unposted a0.pc with
        | false => rfl
        | true => exact absurd (I.uniq c0 c a0 a h0 ha e1 e2 hx (by rw [hpc]; simp [unposted])) x
    · have hsame : upd s.posts a.d (upd (s.posts a.d) a.n (s.posts a.d a.n + 1)) d0 n = s.posts d0 n := by
        by_cases e1 : d0 = a.d
        · subst e1
          have e2 : n ≠ a.n := fun h => e ⟨rfl, h⟩
          simp [upd_other _ _ e2]
        · simp [upd_other _ _ e1]
      simp only [hsame] at hpn ⊢
      obtain ⟨p1, p2, p3, p4⟩ := I.post d0 n hpn
      refine ⟨p1, p2, p3, ?_⟩
      intro c0 a0 h0 e1 e2
      by_cases x : c0 = c
      · subst x; simp [setAtt] at h0; subst h0; simp [unposted]
      · simp [setAtt, upd_other _ _ x] at h0
        exact p4 c0 a0 h0 e1 e2
  · intro d0
    by_cases e : d0 = a.d
    · subst e
      simp only [upd_same]
      rw [sum_upd (s.posts a.d) a.n a1 a2, I.total a.d]
    · simp only [upd_other _ _ e]
      exact I.total d0

theorem inv_step {s s' : State} {a : Act} (I : Inv s) (h : next .real s a = some s') : Inv s' := by
  cases a with
  | tick dt =>
    simp only [next, Option.some.injEq] at h; subst h; exact ⟨I.row, I.att, I.uniq, I.post, I.total⟩
  | setApp A p =>
    simp only [next, Option.some.injEq] at h; subst h; exact ⟨I.row, I.att, I.uniq, I.post, I.total⟩
  | setSub R S name e =>
    simp only [next, Option.some.injEq] at h; subst h; exact ⟨I.row, I.att, I.uniq, I.post, I.total⟩
  | rRead r A =>
    simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact ⟨I.row, I.att, I.uniq, I.post, I.total⟩
  | rSub r d =>
    simp only [next] at h
    split at h
    · simp only [Option.some.injEq] at h; subst h; exact ⟨I.row, I.att, I.uniq, I.post, I.total⟩
    · simp at h
  | accept d k S R name =>
    simp only [next, guard_eq_some] at h; obtain ⟨hn, rfl⟩ := h
    exact inv_accept I (by simpa using hn) ⟨by simp, by simp, by simp [isFinal]⟩
  | rTake r d cid t =>
    simp only [next] at h
    split at h
    · rename_i row hrow
      split at h
      · split at h
        · simp only [guard_eq_some] at h; obtain ⟨⟨h1, h2, _, _⟩, rfl⟩ := h
          exact inv_take I hrow h1 (by simpa using h2) t _
        · simp at h
      · simp at h
    · simp at h
  | rCancel r d =>
    simp only [next] at h
    split at h
    · rename_i row hrow
      split at h
      · simp only [guard_eq_some] at h; obtain ⟨⟨h1, _⟩, rfl⟩ := h
        have R := I.row d row hrow
        exact inv_row I hrow rfl rfl (by simp) ⟨R.six, by simp, by simp [isFinal]⟩
      · simp at h
    · simp at h
  | cancel d =>
    simp only [next] at h
    split at h
    · rename_i row hrow
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      have R := I.row d row hrow
      exact inv_row I hrow rfl rfl (by simp) ⟨R.six, by simp, by simp [isFinal]⟩
    · simp at h
  | expire d =>
    simp only [next] at h
    split at h
    · rename_i row hrow
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      have R := I.row d row hrow
      exact inv_row I hrow rfl rfl (by simp) ⟨R.six, by simp, by simp [isFinal]⟩
    · simp at h
  | putBack d t =>
    simp only [next] at h
    split at h
    · rename_i row hrow
      simp only [guard_eq_some] at h; obtain ⟨⟨h1, _, _⟩, rfl⟩ := h
      have R := I.row d row hrow
      have hpl := R.payload
      simp [h1, isFinal] at hpl
      by_cases h6 : 6 ≤ row.attempts
      · simp only [Cfg.real, h6, and_self, ite_true]
        exact inv_row I hrow rfl rfl (by simp) ⟨R.six, by simp, by simp [isFinal]⟩
      · simp only [Cfg.real, h6, and_false, ite_false]
        exact inv_row I hrow rfl rfl (by simp) ⟨R.six, fun _ => by simp; omega, by simp [isFinal, hpl]⟩
    · simp at h
  | aSub cid =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨⟨h1, _⟩, rfl⟩ := h
      exact inv_att I ha rfl rfl rfl rfl (by simp [h1, unposted]) (by simp [h1])
    · simp at h
  | aSender cid =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      refine inv_att I ha rfl rfl rfl rfl ?_ ?_
      · intro _; rw [h1]; split <;> simp [unposted]
      · intro _; rw [h1]; split <;> simp
    · simp at h
  | aReceiver cid =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      exact inv_att I ha rfl rfl rfl rfl (by simp [h1, unposted]) (by simp [h1])
    · simp at h
  | aTime cid t =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨⟨h1, _⟩, rfl⟩ := h
      split
      · exact inv_att I ha rfl rfl rfl rfl (by simp [h1, unposted]) (by simp [h1])
      · exact inv_att I ha rfl rfl rfl rfl (by simp [unposted]) (by simp)
    · simp at h
  | aDie cid =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [Option.some.injEq] at h; subst h
      exact inv_att I ha rfl rfl rfl rfl (by simp [unposted]) (by simp)
    · simp at h
  | aPost cid =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      exact inv_post I ha h1
    · simp at h
  | aFinish cid ok ack =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      have hu : unposted (if ack = true then Pc.done else Pc.posted) = true → unposted a.pc = true := by
        intro hx; split at hx <;> simp [unposted] at hx
      have hd : (if ack = true then Pc.done else Pc.posted) ≠ .done → a.pc ≠ .done := by
        intro _; rw [h1]; simp
      split
      · rename_i row hrow
        split
        · rename_i hm
          have hm' : row.status = .delivering ∧ row.attempts = a.n := by simpa [Cfg.real] using hm
          have R := I.row a.d row hrow
          have hpl := R.payload
          simp [hm'.1, isFinal] at hpl
          obtain ⟨_, a2, _, _⟩ := I.att cid a ha
          have I' : Inv (setRow s a.d (if ok = true then { row with status := .delivered, payload := false }
                             else if 6 ≤ a.n then { row with status := .failed, payload := false }
                             else { row with status := .pending })) := by
            split
            · exact inv_row I hrow rfl rfl (by simp) ⟨R.six, by simp, by simp [isFinal]⟩
            · split
              · exact inv_row I hrow rfl rfl (by simp) ⟨R.six, by simp, by simp [isFinal]⟩
              · exact inv_row I hrow rfl rfl (by simp) ⟨R.six, fun _ => by simp; omega, by simp [isFinal, hpl]⟩
          exact inv_att (a := a) I' ha rfl rfl rfl rfl hu hd
        · exact inv_att I ha rfl rfl rfl rfl hu hd
      · exact inv_att I ha rfl rfl rfl rfl hu hd
    · simp at h
  | aRelease cid landed =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      split
      · rename_i row hrow
        split
        · rename_i hm
          have hm' : row.status = .delivering ∧ row.attempts = a.n := by simpa [Cfg.real] using hm.2
          exact inv_release I ha h1 hrow hm'.1 hm'.2
        · exact inv_att I ha rfl rfl rfl rfl (by simp [Cfg.real, unposted]) (by simp [Cfg.real])
      · exact inv_att I ha rfl rfl rfl rfl (by simp [Cfg.real, unposted]) (by simp [Cfg.real])
    · simp at h

theorem inv {s : State} (h : Reach .real s) : Inv s := by
  induction h with
  | init => exact inv_init
  | step a _ hn ih => exact inv_step ih hn

/-! ## What an attempt has read when it posts -/

/-- What an attempt's own reads must show once it is past them, and once it has read the time. -/
def GoodAtt (a : Att) : Prop :=
  ((a.pc = .allowed ∨ a.pc = .timed ∨ a.pc = .posted) →
    allowed a.kind a.name a.sender a.receiver a.sp a.rp a.sb a.url = true) ∧
  ((a.pc = .timed ∨ a.pc = .posted) → a.readAt + 15 < a.lease)

def Seen (s : State) : Prop := ∀ c a, s.atts c = some a → GoodAtt a

theorem seen_set {s s' : State} (S : Seen s) {c : Cid} {a' : Att} (h : s'.atts = upd s.atts c (some a'))
    (g : GoodAtt a') : Seen s' := by
  intro c0 a0 h0
  rw [h] at h0
  by_cases e : c0 = c
  · subst e; simp at h0; subst h0; exact g
  · rw [upd_other _ _ e] at h0; exact S c0 a0 h0

theorem seen_step {s s' : State} {a : Act} (S : Seen s) (h : next .real s a = some s') : Seen s' := by
  cases a with
  | tick dt => simp only [next, Option.some.injEq] at h; subst h; exact S
  | setApp A p => simp only [next, Option.some.injEq] at h; subst h; exact S
  | setSub R S' name e => simp only [next, Option.some.injEq] at h; subst h; exact S
  | rRead r A => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact S
  | rSub r d =>
    simp only [next] at h
    split at h
    · simp only [Option.some.injEq] at h; subst h; exact S
    · simp at h
  | accept d k S' R name => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact S
  | rTake r d cid t =>
    simp only [next] at h
    split at h
    · split at h
      · split at h
        · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
          exact seen_set S rfl ⟨by simp, by simp⟩
        · simp at h
      · simp at h
    · simp at h
  | rCancel r d =>
    simp only [next] at h
    split at h
    · split at h
      · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact S
      · simp at h
    · simp at h
  | cancel d =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact S
    · simp at h
  | expire d =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact S
    · simp at h
  | putBack d t =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact S
    · simp at h
  | aSub cid =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      exact seen_set S rfl ⟨by simp, by simp⟩
    · simp at h
  | aSender cid =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      exact seen_set S rfl ⟨by simp, by simp⟩
    · simp at h
  | aReceiver cid =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      refine seen_set S rfl ⟨?_, ?_⟩
      · intro hp
        by_cases hx : allowed a.kind a.name a.sender a.receiver a.sp
            (if a.sender = a.receiver then a.sp else s.apps a.receiver) a.sb a.url = true
        · exact hx
        · simp [hx] at hp
      · intro hp
        by_cases hx : allowed a.kind a.name a.sender a.receiver a.sp
            (if a.sender = a.receiver then a.sp else s.apps a.receiver) a.sb a.url = true <;> simp [hx] at hp
    · simp at h
  | aTime cid t =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨⟨h1, _⟩, rfl⟩ := h
      split
      · rename_i hx
        exact seen_set S rfl ⟨fun _ => (S cid a ha).1 (Or.inl h1), fun _ => hx⟩
      · exact seen_set S rfl ⟨by simp, by simp⟩
    · simp at h
  | aPost cid =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      exact seen_set S rfl ⟨fun _ => (S cid a ha).1 (Or.inr (Or.inl h1)), fun _ => (S cid a ha).2 (Or.inl h1)⟩
    · simp at h
  | aFinish cid ok ack =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      have g : GoodAtt { a with pc := if ack = true then Pc.done else Pc.posted } :=
        ⟨fun _ => (S cid a ha).1 (Or.inr (Or.inr h1)), fun _ => (S cid a ha).2 (Or.inr h1)⟩
      split
      · split
        · exact seen_set S rfl g
        · exact seen_set S rfl g
      · exact seen_set S rfl g
    · simp at h
  | aRelease cid landed =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      have g : GoodAtt { a with pc := if Cfg.real.releaseOnce = true then Pc.done else Pc.refused } :=
        ⟨by simp [Cfg.real], by simp [Cfg.real]⟩
      split
      · split
        · exact seen_set S rfl g
        · exact seen_set S rfl g
      · exact seen_set S rfl g
    · simp at h
  | aDie cid =>
    simp only [next] at h
    split at h
    · simp only [Option.some.injEq] at h; subst h
      exact seen_set S rfl ⟨by simp, by simp⟩
    · simp at h

theorem seen {s : State} (h : Reach .real s) : Seen s := by
  induction h with
  | init => intro c a h0; simp [init] at h0
  | step a _ hn ih => exact seen_step ih hn

/-! ## P-34: delivery only with consent -/

/-- **P-34, what "allowed" means.** A reading that allows a post to `url` shows: the sender there and enabled, the
receiver there and enabled, an endpoint the receiver declares at exactly `url`; for a job, that the receiver accepts
the job at that endpoint and from this sender (or is the sender itself); for an event's copy, that the receiver's
subscription names that endpoint and the publisher lists the receiver for the event. -/
theorem allowed_facts {k : Kind} {name : Name} {S R : App} {sp rp : Option Peer} {sb : Option Ep} {url : Url}
    (h : allowed k name S R sp rp sb url = true) :
    ∃ s r e, sp = some s ∧ rp = some r ∧ s.disabled = false ∧ r.disabled = false ∧ r.endpoints e = some url ∧
      (k = .job → ∃ senders, r.accepts name = some (e, senders) ∧ (S = R ∨ S ∈ senders)) ∧
      (k = .event → sb = some e ∧ R ∈ s.publishes name) := by
  unfold allowed at h
  cases rp with
  | none => simp at h
  | some r =>
    simp only [Bool.and_eq_true, Bool.not_eq_true', beq_iff_eq] at h
    obtain ⟨hr, haddr⟩ := h
    unfold addressOf at haddr
    cases he : endpointOf k name S R sp (some r) sb with
    | none => simp [he] at haddr
    | some e =>
      simp only [he] at haddr
      unfold endpointOf at he
      cases sp with
      | none => simp at he
      | some s =>
        simp only at he
        by_cases hs : s.disabled = true
        · simp [hs] at he
        · simp only [hs, ite_false] at he
          refine ⟨s, r, e, rfl, rfl, by simpa using hs, hr, haddr, ?_, ?_⟩
          · intro hk; subst hk
            simp only [takes] at he
            cases ha : r.accepts name with
            | none => simp [ha] at he
            | some pr =>
              obtain ⟨e', senders⟩ := pr
              simp [ha] at he
              obtain ⟨hc, rfl⟩ := he
              exact ⟨senders, rfl, hc.2⟩
          · intro hk; subst hk
            simp only at he
            cases sb with
            | none => simp at he
            | some e' =>
              simp at he
              obtain ⟨hc, rfl⟩ := he
              exact ⟨rfl, hc.1⟩

/-- **P-34, the post.** Every post is made by an attempt whose own reads, made after its claim and each from the
database at that moment, allowed it (`allowed_facts` says what that is), to the URL those reads gave; and the time
it read after them was less than 45 seconds after its claim's. -/
theorem p34_post {s s' : State} {cid : Cid} (hR : Reach .real s) (h : next .real s (.aPost cid) = some s') :
    ∃ a, s.atts cid = some a ∧ allowed a.kind a.name a.sender a.receiver a.sp a.rp a.sb a.url = true ∧
      a.readAt < a.claimedAt + 45 ∧ s'.total a.d = s.total a.d + 1 := by
  simp only [next] at h
  split at h
  · rename_i a ha
    simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
    have g := seen hR cid a ha
    have hl := ((inv hR).att cid a ha).2.2.1
    have ht := g.2 (Or.inl h1)
    exact ⟨a, ha, g.1 (Or.inr (Or.inl h1)), by omega, by simp⟩
  · simp at h

/-- **P-34, the reads are from the database, each at its own moment.** The subscription, the sender and the
receiver an attempt holds are what the database held at the step that read them; a job's sender who is also its
receiver is read once. -/
theorem p34_reads {c : Cfg} {s s' : State} {cid : Cid} :
    (next c s (.aSub cid) = some s' → ∃ a, s.atts cid = some a ∧
      s'.atts cid = some { a with pc := .gotSub, sb := s.subs a.receiver a.sender a.name }) ∧
    (next c s (.aSender cid) = some s' → ∃ a, s.atts cid = some a ∧
      s'.atts cid = some { a with pc := .gotSender, sp := s.apps a.sender }) ∧
    (next c s (.aReceiver cid) = some s' → ∃ a a', s.atts cid = some a ∧ s'.atts cid = some a' ∧
      a'.rp = (if a.sender = a.receiver then a.sp else s.apps a.receiver) ∧ a'.sp = a.sp ∧ a'.sb = a.sb ∧
      (a'.pc = .allowed ∨ a'.pc = .refused) ∧
      (a'.pc = .allowed ↔ allowed a.kind a.name a.sender a.receiver a.sp a'.rp a.sb a.url = true)) := by
  refine ⟨?_, ?_, ?_⟩
  · intro h
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      exact ⟨a, ha, by simp [setAtt]⟩
    · simp at h
  · intro h
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      exact ⟨a, ha, by simp [setAtt]⟩
    · simp at h
  · intro h
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      refine ⟨a, _, ha, upd_same _ _ _, rfl, rfl, rfl, ?_, ?_⟩
      · simp only; split <;> simp
      · simp only; split <;> simp_all
    · simp at h

/-- **P-34, an attempt that read "no longer allowed" never posts.** From there it can only write "not made", or
stop. -/
theorem p34_refused_never_posts {s s' : State} {cid : Cid} {a : Att} (ha : s.atts cid = some a)
    (hpc : a.pc = .refused ∨ a.pc = .done) (h : next .real s (.aPost cid) = some s') : False := by
  simp only [next, ha, guard_eq_some] at h
  rcases hpc with e | e <;> rw [e] at h <;> simp at h

/-- **P-34, the claim.** A delivery is taken for an attempt only when the round's reading (each app as the round
read it, once; a copy's subscription as it read it for that copy) allowed it, to the URL that reading gave, and the
receiver, as read, was enabled. The lease is 60 seconds from the round's time. -/
theorem p34_claim {c : Cfg} {s s' : State} {r : Rid} {d : Did} {cid : Cid} {t : Nat}
    (h : next c s (.rTake r d cid t) = some s') :
    ∃ row rd url, s.rows d = some row ∧ row.status = .pending ∧ reading s r row d = some rd ∧
      allowed row.kind row.name row.sender row.receiver rd.sp rd.rp rd.sb url = true ∧
      s'.atts cid = some ⟨d, row.kind, row.sender, row.receiver, row.name, row.attempts + 1, url, t, t + 60, .ready,
        none, none, none, 0⟩ ∧
      s'.rows d = some { row with status := .delivering, attempts := row.attempts + 1, lease := t + 60,
                                  holder := some cid } := by
  simp only [next] at h
  split at h
  · rename_i row hrow
    split at h
    · rename_i rd hrd
      split at h
      · rename_i url hurl
        simp only [guard_eq_some] at h; obtain ⟨⟨h1, _, h3, _⟩, rfl⟩ := h
        refine ⟨row, rd, url, hrow, h1, hrd, ?_, by simp [setAtt], by simp [setAtt, setRow]⟩
        unfold allowed
        cases hrp : rd.rp with
        | none => rw [hrp] at h3; simp at h3
        | some p => rw [hrp] at h3 hurl; simp at h3; simp [h3, hurl]
      · simp at h
    · simp at h
  · simp at h

/-- What a round's reading is made of. -/
theorem reading_facts {s : State} {r : Rid} {row : Row} {d : Did} {rd : Reading} (h : reading s r row d = some rd) :
    s.cache r row.sender = some rd.sp ∧ s.cache r row.receiver = some rd.rp ∧
      (row.kind = .event → s.subSeen r d = some rd.sb) := by
  unfold reading at h
  split at h
  · rename_i sp rp h1 h2
    split at h
    · simp only [Option.some.injEq] at h; subst h; exact ⟨h1, h2, fun hk => by simp_all⟩
    · cases hx : s.subSeen r d with
      | none => simp [hx] at h
      | some sb => simp [hx] at h; subst h; exact ⟨h1, h2, fun _ => rfl⟩
  · simp at h

/-- **INV-25, P-34: a dispatcher cancels only what its reading does not allow.** A claim or a sweep cancels a
waiting delivery only when, in what it read, the delivery had nowhere to go: the sender gone or disabled, the
receiver gone, or the consent, the subscription or the endpoint missing. -/
theorem cancelled_only_as_read {c : Cfg} {s s' : State} {r : Rid} {d : Did} (h : next c s (.rCancel r d) = some s') :
    ∃ row rd, s.rows d = some row ∧ row.status = .pending ∧ reading s r row d = some rd ∧
      addressOf row.kind row.name row.sender row.receiver rd.sp rd.rp rd.sb = none ∧
      s'.rows d = some { row with status := .cancelled, payload := false } := by
  simp only [next] at h
  split at h
  · rename_i row hrow
    split at h
    · rename_i rd hrd
      simp only [guard_eq_some] at h; obtain ⟨⟨h1, h2⟩, rfl⟩ := h
      exact ⟨row, rd, hrow, h1, hrd, by simpa using h2, by simp [setRow]⟩
    · simp at h
  · simp at h

/-! ## P-38: `delivering`, the count, and the posts -/

/-- **P-38, the count.** It never passes six, and a waiting delivery has had at most five attempts. **INV-37:** the
payload is there exactly while the delivery is not final. -/
theorem p38_count {s : State} (h : Reach .real s) {d : Did} {row : Row} (hr : s.rows d = some row) :
    row.attempts ≤ 6 ∧ (row.status = .pending → row.attempts ≤ 5) ∧ row.payload = !isFinal row.status :=
  ⟨((inv h).row d row hr).six, ((inv h).row d row hr).pend, ((inv h).row d row hr).payload⟩

/-- **P-38, never a seventh post.** Whatever any number of dispatchers do, a delivery is posted at most once under
each attempt number, only under the numbers 1 to 6, and so at most six times in all. -/
theorem p38_never_a_seventh {s : State} (h : Reach .real s) (d : Did) :
    s.total d ≤ 6 ∧ (∀ n, s.posts d n ≤ 1) ∧ (∀ n, 0 < s.posts d n → 1 ≤ n ∧ n ≤ 6) := by
  have I := inv h
  have hle : ∀ n, s.posts d n ≤ 1 := by
    intro n
    cases hx : s.posts d n with
    | zero => omega
    | succ k => have := (I.post d n (by omega)).1; omega
  refine ⟨?_, hle, ?_⟩
  · rw [I.total d]
    have := hle 1; have := hle 2; have := hle 3; have := hle 4; have := hle 5; have := hle 6
    omega
  · intro n hn
    obtain ⟨_, h1, ⟨row, hr, h2⟩, _⟩ := I.post d n hn
    have := (I.row d row hr).six
    omega

/-- **P-38, only a result or a run-out lease.** Take a delivery that is `delivering`, and any step at all. Either
the delivery's row is exactly as it was; or the step is the result of a post, written by the attempt whose claim took
it and under that claim's number; or it is "not made", landed, written by that same attempt; or it is a claim's
put-back, at a time at or after the lease's end. A cancel, an expiry, a disable, a withdrawal of consent, another
claim and every other attempt leave it as it is. -/
theorem p38_only_a_result_or_a_lease {s s' : State} {a : Act} (hR : Reach .real s) (h : next .real s a = some s')
    {d : Did} {row : Row} (hr : s.rows d = some row) (hs : row.status = .delivering) :
    s'.rows d = some row ∨
    (∃ c ok ack att, a = .aFinish c ok ack ∧ row.holder = some c ∧ s.atts c = some att ∧ att.n = row.attempts) ∨
    (∃ c att, a = .aRelease c true ∧ row.holder = some c ∧ s.atts c = some att ∧ att.n = row.attempts) ∨
    (∃ t, a = .putBack d t ∧ row.lease ≤ t ∧ t ≤ s.now) := by
  have I := inv hR
  have other : ∀ d0 row0, s.rows d0 = some row0 → row0.status = .pending → d ≠ d0 := by
    intro d0 row0 h0 hp e
    subst e
    rw [hr] at h0; simp only [Option.some.injEq] at h0; subst h0
    rw [hs] at hp; simp at hp
  cases a with
  | tick dt => simp only [next, Option.some.injEq] at h; subst h; exact Or.inl hr
  | setApp A p => simp only [next, Option.some.injEq] at h; subst h; exact Or.inl hr
  | setSub R S name e => simp only [next, Option.some.injEq] at h; subst h; exact Or.inl hr
  | rRead r A => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact Or.inl hr
  | rSub r d0 =>
    simp only [next] at h
    split at h
    · simp only [Option.some.injEq] at h; subst h; exact Or.inl hr
    · simp at h
  | accept d0 k S R name =>
    simp only [next, guard_eq_some] at h; obtain ⟨hn, rfl⟩ := h
    have e : d ≠ d0 := fun e => by subst e; rw [hr] at hn; simp at hn
    exact Or.inl (by simp [setRow, upd_other _ _ e, hr])
  | rTake r d0 cid t =>
    simp only [next] at h
    split at h
    · rename_i row0 hrow0
      split at h
      · split at h
        · simp only [guard_eq_some] at h; obtain ⟨⟨h1, _⟩, rfl⟩ := h
          have e := other d0 row0 hrow0 h1
          exact Or.inl (by simp [setAtt, setRow, upd_other _ _ e, hr])
        · simp at h
      · simp at h
    · simp at h
  | rCancel r d0 =>
    simp only [next] at h
    split at h
    · rename_i row0 hrow0
      split at h
      · simp only [guard_eq_some] at h; obtain ⟨⟨h1, _⟩, rfl⟩ := h
        have e := other d0 row0 hrow0 h1
        exact Or.inl (by simp [setRow, upd_other _ _ e, hr])
      · simp at h
    · simp at h
  | cancel d0 =>
    simp only [next] at h
    split at h
    · rename_i row0 hrow0
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      have e := other d0 row0 hrow0 h1
      exact Or.inl (by simp [setRow, upd_other _ _ e, hr])
    · simp at h
  | expire d0 =>
    simp only [next] at h
    split at h
    · rename_i row0 hrow0
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      have e := other d0 row0 hrow0 h1
      exact Or.inl (by simp [setRow, upd_other _ _ e, hr])
    · simp at h
  | putBack d0 t =>
    simp only [next] at h
    split at h
    · rename_i row0 hrow0
      simp only [guard_eq_some] at h; obtain ⟨⟨h1, h2, h3⟩, rfl⟩ := h
      by_cases e : d = d0
      · subst e
        rw [hr] at hrow0; simp only [Option.some.injEq] at hrow0; subst hrow0
        exact Or.inr (Or.inr (Or.inr ⟨t, rfl, h2, by simpa [Cfg.real] using h3⟩))
      · exact Or.inl (by simp [setRow, upd_other _ _ e, hr])
    · simp at h
  | aSub cid =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact Or.inl hr
    · simp at h
  | aSender cid =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact Or.inl hr
    · simp at h
  | aReceiver cid =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact Or.inl hr
    · simp at h
  | aTime cid t =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact Or.inl hr
    · simp at h
  | aPost cid =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact Or.inl hr
    · simp at h
  | aDie cid =>
    simp only [next] at h
    split at h
    · simp only [Option.some.injEq] at h; subst h; exact Or.inl hr
    · simp at h
  | aFinish cid ok ack =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      split
      · rename_i row0 hrow0
        split
        · rename_i hm
          have hm' : row0.status = .delivering ∧ row0.attempts = a.n := by simpa [Cfg.real] using hm
          by_cases e : d = a.d
          · subst e
            rw [hr] at hrow0; simp only [Option.some.injEq] at hrow0; subst hrow0
            obtain ⟨_, _, _, a4⟩ := I.att cid a ha
            obtain ⟨row1, q1, _, q3⟩ := a4 (by rw [h1]; simp)
            rw [hr] at q1; simp only [Option.some.injEq] at q1; subst q1
            exact Or.inr (Or.inl ⟨cid, ok, ack, a, rfl, q3 hm'.1 hm'.2.symm, ha, hm'.2.symm⟩)
          · exact Or.inl (by simp [setAtt, setRow, upd_other _ _ e, hr])
        · exact Or.inl hr
      · exact Or.inl hr
    · simp at h
  | aRelease cid landed =>
    simp only [next] at h
    split at h
    · rename_i a ha
      simp only [guard_eq_some] at h; obtain ⟨h1, rfl⟩ := h
      split
      · rename_i row0 hrow0
        split
        · rename_i hm
          have hl : landed = true := hm.1
          subst hl
          have hm' : row0.status = .delivering ∧ row0.attempts = a.n := by simpa [Cfg.real] using hm.2
          by_cases e : d = a.d
          · subst e
            rw [hr] at hrow0; simp only [Option.some.injEq] at hrow0; subst hrow0
            obtain ⟨_, _, _, a4⟩ := I.att cid a ha
            obtain ⟨row1, q1, _, q3⟩ := a4 (by rw [h1]; simp)
            rw [hr] at q1; simp only [Option.some.injEq] at q1; subst q1
            exact Or.inr (Or.inr (Or.inl ⟨cid, a, rfl, q3 hm'.1 hm'.2.symm, ha, hm'.2.symm⟩))
          · exact Or.inl (by simp [setAtt, setRow, upd_other _ _ e, hr])
        · exact Or.inl hr
      · exact Or.inl hr
    · simp at h

/-- **P-38, "not made" is not counted.** When it lands, the delivery waits again with one attempt fewer and its
payload as it was; the attempt that wrote it made no post, and writes nothing more. -/
theorem p38_not_made {s s' : State} {cid : Cid} {a : Att} {row : Row} (hR : Reach .real s)
    (h : next .real s (.aRelease cid true) = some s') (ha : s.atts cid = some a) (hr : s.rows a.d = some row)
    (hs : row.status = .delivering) (hn : row.attempts = a.n) :
    s'.rows a.d = some { row with status := .pending, attempts := row.attempts - 1 } ∧ s.posts a.d a.n = 0 ∧
      s'.atts cid = some { a with pc := .done } ∧ s'.total = s.total := by
  simp only [next, ha, guard_eq_some] at h
  obtain ⟨hpc, rfl⟩ := h
  have hz : s.posts a.d a.n = 0 := by
    cases hx : s.posts a.d a.n with
    | zero => rfl
    | succ k =>
      have := ((inv hR).post a.d a.n (by omega)).2.2.2 cid a ha rfl rfl
      rw [hpc] at this; simp [unposted] at this
  refine ⟨?_, hz, ?_, ?_⟩ <;> simp [hr, hs, hn, Cfg.real, setAtt, setRow]

/-- **P-38, a late result changes nothing.** A result, or "not made", for an attempt whose delivery is no longer
`delivering` on that attempt's number (it was put back, claimed again, or is final) leaves every delivery as it
is. -/
theorem p38_late_result {s s' : State} {cid : Cid} {a : Att} (ha : s.atts cid = some a)
    (hlate : ∀ row, s.rows a.d = some row → ¬(row.status = .delivering ∧ row.attempts = a.n)) :
    (∀ ok ack, next .real s (.aFinish cid ok ack) = some s' → s'.rows = s.rows) ∧
    (∀ landed, next .real s (.aRelease cid landed) = some s' → s'.rows = s.rows) := by
  refine ⟨?_, ?_⟩
  · intro ok ack h
    simp only [next, ha, guard_eq_some] at h
    obtain ⟨_, rfl⟩ := h
    cases hrow : s.rows a.d with
    | none => simp [setAtt]
    | some row => have := hlate row hrow; simp [setAtt, Cfg.real, this]
  · intro landed h
    simp only [next, ha, guard_eq_some] at h
    obtain ⟨_, rfl⟩ := h
    cases hrow : s.rows a.d with
    | none => simp [setAtt]
    | some row => have := hlate row hrow; simp [setAtt, Cfg.real, this]

/-- **P-38, a run-out lease.** A put-back is made only at a claim's time at or after the lease's end. It counts the
lost attempt: the delivery waits again with its count as it is, or is `failed`, its payload removed, if that was the
sixth. -/
theorem p38_put_back {s s' : State} {d : Did} {t : Nat} (h : next .real s (.putBack d t) = some s') :
    ∃ row, s.rows d = some row ∧ row.status = .delivering ∧ row.lease ≤ t ∧ t ≤ s.now ∧
      s'.rows d = some (if 6 ≤ row.attempts then { row with status := .failed, payload := false }
                        else { row with status := .pending }) := by
  simp only [next] at h
  split at h
  · rename_i row hrow
    simp only [guard_eq_some] at h; obtain ⟨⟨h1, h2, h3⟩, rfl⟩ := h
    exact ⟨row, hrow, h1, h2, by simpa [Cfg.real] using h3, by simp [setRow, Cfg.real]⟩
  · simp at h

/-! ## Example runs

App 1 sends job 0 to app 2, which accepts it from app 1 at its endpoint 0, declared at URL 100; app 1 publishes
event 0 and lists app 2. Delivery 10 is a job, 11 an event's copy. Round 0 reads both apps at the start. -/

def p1 : Peer := ⟨false, fun _ => none, fun _ => none, fun ev => if ev = 0 then [2] else []⟩
def p2 : Peer :=
  ⟨false, fun e => if e = 0 then some 100 else none, fun j => if j = 0 then some (0, [1]) else none, fun _ => []⟩
def p1off : Peer := { p1 with disabled := true }
def p2off : Peer := { p2 with disabled := true }
/-- App 2 no longer accepts the job. -/
def p2none : Peer := { p2 with accepts := fun _ => none }
/-- App 2 declares its endpoint at another URL. -/
def p2moved : Peer := { p2 with endpoints := fun e => if e = 0 then some 200 else none }

def setup : List Act := [.setApp 1 (some p1), .setApp 2 (some p2), .accept 10 .job 1 2 0, .rRead 0 1, .rRead 0 2]
def setupEvent : List Act :=
  [.setApp 1 (some p1), .setApp 2 (some p2), .setSub 2 1 0 (some 0), .accept 11 .event 1 2 0, .rRead 0 1, .rRead 0 2,
    .rSub 0 11]
/-- Claim `i` of delivery 10 at time `t`, its reads, and its post. -/
def attempt (i t : Nat) : List Act := [.rTake 0 10 i t, .aSender i, .aReceiver i, .aTime i t, .aPost i]
def failing (i : Nat) : List Act := attempt i 0 ++ [.aFinish i false true]
def round1 : List Act := [.rRead 1 1, .rRead 1 2]

def st (s : State) (d : Did) (x : Status) (n : Nat) : Bool := (s.rows d).any (fun r => r.status == x && r.attempts == n)

/-- A job is claimed, read to be still allowed, posted and delivered; its payload is removed. -/
theorem run_delivered : ∃ s, Reach .real s ∧
    (st s 10 .delivered 1 && s.total 10 == 1 && (s.rows 10).any (fun r => !r.payload)) = true :=
  witness .real (setup ++ attempt 0 0 ++ [.aFinish 0 true true]) _ (by decide)

/-- An event's copy: the subscription is read at the claim and again before the post. -/
theorem run_event_delivered : ∃ s, Reach .real s ∧ (st s 11 .delivered 1 && s.total 11 == 1) = true :=
  witness .real (setupEvent ++ [.rTake 0 11 0 0, .aSub 0, .aSender 0, .aReceiver 0, .aTime 0 0, .aPost 0,
    .aFinish 0 true true]) _ (by decide)

/-- **P-34, P-38.** Consent is withdrawn between the claim and the post: nothing is posted, the delivery waits again
with the attempt not counted and its payload kept; the next round cancels it. -/
theorem run_withheld : ∃ s, Reach .real s ∧
    (st s 10 .pending 0 && s.total 10 == 0 && (s.rows 10).any (fun r => r.payload)) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .setApp 2 (some p2none), .aSender 0, .aReceiver 0, .aRelease 0 true]) _
    (by decide)

theorem run_withheld_then_cancelled : ∃ s, Reach .real s ∧ (st s 10 .cancelled 0 && s.total 10 == 0) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .setApp 2 (some p2none), .aSender 0, .aReceiver 0, .aRelease 0 true] ++
    round1 ++ [.rCancel 1 10]) _ (by decide)

/-- **P-34, P-38.** Consent is back before the next round looks: the delivery is taken again under the same number,
and is posted once under it. -/
theorem run_withheld_same_number : ∃ s, Reach .real s ∧
    (st s 10 .delivered 1 && s.posts 10 1 == 1 && s.total 10 == 1) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .setApp 2 (some p2none), .aSender 0, .aReceiver 0, .aRelease 0 true,
    .setApp 2 (some p2)] ++ round1 ++ [.rTake 1 10 1 0, .aSender 1, .aReceiver 1, .aTime 1 0, .aPost 1,
    .aFinish 1 true true]) _ (by decide)

/-- **INV-25.** The endpoint's address changes between the claim and the post: nothing goes to the old one, and the
next claim sends it to the new one. -/
theorem run_address_changed : ∃ s, Reach .real s ∧
    (s.total 10 == 0 && (s.atts 1).any (fun a => a.url == 200) && st s 10 .delivering 1) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .setApp 2 (some p2moved), .aSender 0, .aReceiver 0, .aRelease 0 true] ++
    round1 ++ [.rTake 1 10 1 0]) _ (by decide)

/-- **INV-10, a disabled receiver.** The receiver is disabled between the claim and the post: nothing is posted, the
delivery waits, and a round that reads the receiver disabled neither takes nor cancels it. -/
theorem run_disabled_receiver_waits : ∃ s, Reach .real s ∧
    (st s 10 .pending 0 && s.total 10 == 0 && (next .real s (.rCancel 1 10)).isNone &&
      (next .real s (.rTake 1 10 1 0)).isNone) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .setApp 2 (some p2off), .aSender 0, .aReceiver 0, .aRelease 0 true] ++
    round1) _ (by decide)

/-- **INV-10, a disabled sender.** The sender is disabled between the claim and the post: nothing is posted, and the
next round cancels the delivery. -/
theorem run_disabled_sender : ∃ s, Reach .real s ∧ (st s 10 .cancelled 0 && s.total 10 == 0) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .setApp 1 (some p1off), .aSender 0, .aReceiver 0, .aRelease 0 true] ++
    round1 ++ [.rCancel 1 10]) _ (by decide)

/-- **P-38.** Six posts, each failed: the delivery is `failed` after the sixth, and cannot be taken again. -/
theorem run_six_then_failed : ∃ s, Reach .real s ∧
    (st s 10 .failed 6 && s.total 10 == 6 && (next .real s (.rTake 0 10 6 0)).isNone) = true :=
  witness .real (setup ++ failing 0 ++ failing 1 ++ failing 2 ++ failing 3 ++ failing 4 ++ failing 5) _ (by decide)

/-- **P-38.** A lease runs out: a claim puts the delivery back, and the lost attempt counts. -/
theorem run_lost_lease : ∃ s, Reach .real s ∧ (st s 10 .pending 1) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .tick 60, .putBack 10 60]) _ (by decide)

/-- **P-38.** The sixth attempt's lease runs out: `failed`, never put back. -/
theorem run_sixth_lost : ∃ s, Reach .real s ∧ (st s 10 .failed 6 && s.total 10 == 5) = true :=
  witness .real (setup ++ failing 0 ++ failing 1 ++ failing 2 ++ failing 3 ++ failing 4 ++
    [.rTake 0 10 5 0, .tick 60, .putBack 10 60]) _ (by decide)

/-- **P-38.** A result that arrives after the delivery was put back and claimed again changes nothing. -/
theorem run_late_result : ∃ s, Reach .real s ∧
    (st s 10 .delivering 2 && (s.rows 10).any (fun r => r.holder == some 1)) = true :=
  witness .real (setup ++ attempt 0 0 ++ [.tick 60, .putBack 10 60, .rTake 0 10 1 60, .aFinish 0 true true]) _
    (by decide)

/-- **P-38.** A result that comes after the lease has run out, and before any claim put the delivery back, is
written. -/
theorem run_result_after_the_lease : ∃ s, Reach .real s ∧ (st s 10 .delivered 1 && s.now == 100) = true :=
  witness .real (setup ++ attempt 0 0 ++ [.tick 100, .aFinish 0 true true]) _ (by decide)

/-- **P-38.** With 15 seconds or less of the lease left when the time is read, nothing is posted and nothing is
written: the delivery is left to its lease. -/
theorem run_too_late_to_post : ∃ s, Reach .real s ∧
    (st s 10 .delivering 1 && s.total 10 == 0 && (s.atts 0).any (fun a => a.pc == .done)) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .aSender 0, .aReceiver 0, .tick 45, .aTime 0 45]) _ (by decide)

/-- **P-38.** A cancel, an expiry and a round's cancel cannot be taken on a delivery in flight. -/
theorem run_in_flight_is_left : ∃ s, Reach .real s ∧
    (st s 10 .delivering 1 && (next .real s (.cancel 10)).isNone && (next .real s (.expire 10)).isNone &&
      (next .real s (.rCancel 0 10)).isNone) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .setApp 2 (some p2none)]) _ (by decide)

/-- **P-38.** "Not made" gets no answer and did not land: the attempt writes nothing more, the delivery is left to
its lease, and the attempt counts. -/
theorem run_not_made_lost : ∃ s, Reach .real s ∧ (st s 10 .pending 1 && s.total 10 == 0) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .setApp 2 (some p2none), .aSender 0, .aReceiver 0, .aRelease 0 false,
    .tick 60, .putBack 10 60]) _ (by decide)

/-! ## What the wording of 2026-12-06 did not cover

Each run is taken by the model as the code is, with every safeguard on. They are not failures of the theorems
above; they are cases the rules' words of 2026-12-06 did not say, or said otherwise (see `proposed.md`, H-37 to
H-41). The owner decided them on 2026-12-07 by changing the words, with no code change: P-34 and INV-25 now say what
each run shows. -/

/-- **The reads are not one moment.** The publisher is disabled before the attempt's reads begin. The subscription
is read (it is there); the subscriber unsubscribes; the publisher is enabled again; the sender is read (enabled).
The post is made, though at no moment since the reads began were the publisher enabled and the subscription there
together. -/
theorem reads_not_one_moment : ∃ s, Reach .real s ∧ (s.total 11 == 1 && (s.subs 2 1 0).isNone) = true :=
  witness .real (setupEvent ++ [.rTake 0 11 0 0, .setApp 1 (some p1off), .aSub 0, .setSub 2 1 0 none,
    .setApp 1 (some p1), .aSender 0, .aReceiver 0, .aTime 0 0, .aPost 0]) _ (by decide)

/-- **A round cancels on what it read earlier.** The round reads the sender while it is disabled. The sender is
enabled again and a job is accepted. The same round then meets that job and cancels it, though the job had its
consent, and its sender was enabled, at every moment since it was accepted. -/
theorem stale_reading_cancels : ∃ s, Reach .real s ∧
    (st s 10 .cancelled 0 && (s.apps 1).any (fun p => !p.disabled)) = true :=
  witness .real [.setApp 1 (some p1off), .setApp 2 (some p2), .rRead 0 1, .setApp 1 (some p1), .accept 10 .job 1 2 0,
    .rRead 0 2, .rCancel 0 10] _ (by decide)

/-- **The time is read, then the post is made.** The 45 seconds bound the time that was read. A thread that stalls
after reading it posts later. -/
theorem stall_after_the_time_is_read : ∃ s, Reach .real s ∧ (s.total 10 == 1 && s.now == 100) = true :=
  witness .real (setup ++ [.rTake 0 10 0 0, .aSender 0, .aReceiver 0, .aTime 0 0, .tick 100, .aPost 0]) _ (by decide)

/-! ## Safeguards removed -/

/-- **"Not made" tried twice.** The first try landed; the delivery was claimed again under the same number and
posted. The second try of the earlier attempt then finds the delivery `delivering` on its number and puts it back:
it is claimed a third time under that number and posted under it twice. -/
theorem mutant_release_twice : ∃ s, Reach { Cfg.real with releaseOnce := false } s ∧ (s.posts 10 1 == 2) = true :=
  witness _ (setup ++ [.rTake 0 10 0 0, .setApp 2 (some p2none), .aSender 0, .aReceiver 0, .aRelease 0 true,
    .setApp 2 (some p2)] ++ round1 ++ [.rTake 1 10 1 0, .aSender 1, .aReceiver 1, .aTime 1 0, .aPost 1,
    .aRelease 0 true, .rTake 1 10 2 0, .aSender 2, .aReceiver 2, .aTime 2 0, .aPost 2]) _ (by decide)

/-- Claim `i` at time `t`, a post whose result never comes, and the put-back once the lease has run out. -/
def lost (i t : Nat) : List Act := attempt i t ++ [.tick 60, .putBack 10 (t + 60)]

/-- **A sixth attempt put back.** Six posts whose leases run out, and a seventh. -/
theorem mutant_sixth_put_back : ∃ s, Reach { Cfg.real with sixth := false } s ∧ (s.total 10 == 7) = true :=
  witness _ (setup ++ lost 0 0 ++ lost 1 60 ++ lost 2 120 ++ lost 3 180 ++ lost 4 240 ++ lost 5 300 ++ attempt 6 360)
    _ (by decide)

/-- **A result written without looking.** The first attempt's 2xx arrives after the delivery was put back and
claimed again: it is marked `delivered` while the second attempt is in flight, which then posts it again. -/
theorem mutant_unguarded_result : ∃ s, Reach { Cfg.real with guarded := false } s ∧
    (st s 10 .delivered 2 && s.total 10 == 2) = true :=
  witness _ (setup ++ attempt 0 0 ++ [.tick 60, .putBack 10 60, .rTake 0 10 1 60, .aFinish 0 true true, .aSender 1,
    .aReceiver 1, .aTime 1 60, .aPost 1]) _ (by decide)

/-- **A3 does not hold.** A dispatcher whose clock is 60 seconds ahead puts a delivery back the moment it was
claimed, and it is posted twice within its first lease. -/
theorem mutant_clock_ahead : ∃ s, Reach { Cfg.real with clocks := false } s ∧ (s.total 10 == 2 && s.now == 0) = true :=
  witness _ (setup ++ attempt 0 0 ++ [.putBack 10 60, .rTake 0 10 1 0, .aSender 1, .aReceiver 1, .aTime 1 0,
    .aPost 1]) _ (by decide)

#print axioms inv
#print axioms seen
#print axioms allowed_facts
#print axioms p34_post
#print axioms p34_reads
#print axioms p34_refused_never_posts
#print axioms p34_claim
#print axioms reading_facts
#print axioms cancelled_only_as_read
#print axioms p38_count
#print axioms p38_never_a_seventh
#print axioms p38_only_a_result_or_a_lease
#print axioms p38_not_made
#print axioms p38_late_result
#print axioms p38_put_back
#print axioms run_delivered
#print axioms run_event_delivered
#print axioms run_withheld
#print axioms run_withheld_then_cancelled
#print axioms run_withheld_same_number
#print axioms run_address_changed
#print axioms run_disabled_receiver_waits
#print axioms run_disabled_sender
#print axioms run_six_then_failed
#print axioms run_lost_lease
#print axioms run_sixth_lost
#print axioms run_late_result
#print axioms run_result_after_the_lease
#print axioms run_too_late_to_post
#print axioms run_in_flight_is_left
#print axioms run_not_made_lost
#print axioms reads_not_one_moment
#print axioms stale_reading_cancels
#print axioms stall_after_the_time_is_read
#print axioms mutant_release_twice
#print axioms mutant_sixth_put_back
#print axioms mutant_unguarded_result
#print axioms mutant_clock_ahead

end Deliveries
