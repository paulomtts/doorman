/-
  Credits.lean: balances, the charge of a send or a publish, and what is given back.

  Two parts.
  1. A balance as plain arithmetic: how it refills, and what `take`, `give`, `charge` and `create` make of one row.
     Whole numbers, as the code has them: the amount may be negative, times are microseconds.
  2. Any number of apps, balances, sends, publishes and deliveries at once. Every transaction of the code is one
     step, with the statements inside it in the code's order; a transaction that fails before its commit is no
     step at all (or, where an answer is modelled, a step that changes nothing). A delivery's status moves as the
     queue lets it move, with no dispatcher logic here: any waiting delivery may be claimed, cancelled or expired, and
     any delivery in flight may be delivered, put back or failed. That is more than the dispatcher does
     (Deliveries.lean has what it does), so what is proved here holds for whatever it does.

  Code modelled (file · function):
    app/kernel/logic/refill.py · refilled, _steady, resettled (the calendar's boundaries are any function)
    app/platform/sql/balances.py · take, give, charge, _locked, _refilled, _write
    app/modules/credits/adapters/db_balances.py · create, move, delete
    app/modules/credits/domain/rules.py · check_settings, check_amounts (as the guards of the steps)
    app/modules/relay/adapters/db_queue.py · accept, _accept, publish, _publish, _charged, _answered, _published,
      cancel, expire, cancel_route, finish, _finish, _made_final, _change, _refund, _owed, _give_back, _added,
      refund_publications, forget; DbClaiming · put_back, cancel, paced, _take_one, take
    app/modules/relay/domain/delivery.py · check_spend (as a guard)

  Not here:
    - Who may send to whom, leases, attempt numbers, the read before a post: Deliveries.lean.
    - A waiting cap is not counted: a full queue is a switch of the step (`full`), which may be set at any time.
    - What a transaction reads between its statements while others commit. A transaction is one step. That rests on
      what the code locks: a balance row from the moment a change reads it (`FOR UPDATE`) to its commit, a delivery
      row from the statement that changes it, a key by its advisory lock.
    - Keys of credit calls, pages, the 1,000 balances an app may hold, sizes, rate limits.
    - `wait_for` (the seconds a 402 names).
  Core Lean 4 only. No `sorry`, no axioms beyond Lean's own.
-/

namespace Credits

set_option linter.unusedSimpArgs false
set_option linter.unusedVariables false

abbrev App := Nat
abbrev BName := Nat
abbrev Did := Nat
abbrev Pub := Nat
abbrev Key := Nat

/-! ## 1. One balance -/

/-- `MICRO`: microseconds in a second. -/
def MICRO : Nat := 1000000

inductive Mode where
  | never | steady | daily | weekly | monthly
  deriving DecidableEq

/-- `Refill`: `amount` credits every `per` seconds when `steady`. -/
structure Refill where
  mode : Mode
  amount : Nat
  per : Nat
  deriving DecidableEq

/-- `BalanceRow`: the amount as of the refill clock (`at`, in microseconds). -/
structure Bal where
  amount : Int
  capacity : Int
  refill : Refill
  clock : Nat
  deriving DecidableEq

/-- `_boundary`: the latest reset boundary at or before a moment. Any function: nothing below depends on the
calendar. -/
abbrev Cal := Mode → Nat → Nat

/-- `-(-a // b)`. -/
def ceilDiv (a b : Nat) : Nat := (a + b - 1) / b

/-- `_steady`. -/
def steady (amount capacity : Int) (r : Refill) (clock now : Nat) : Int × Nat :=
  if now ≤ clock then (amount, clock)
  else if capacity ≤ amount then (amount, now)
  else if capacity ≤ amount + (((now - clock) * r.amount / (r.per * MICRO) : Nat) : Int) then (capacity, now)
  else (amount + (((now - clock) * r.amount / (r.per * MICRO) : Nat) : Int),
        clock + ceilDiv ((now - clock) * r.amount / (r.per * MICRO) * r.per * MICRO) r.amount)

/-- `refilled`: the amount as of `now`, and the new refill clock. -/
def refilled (cal : Cal) (amount capacity : Int) (r : Refill) (clock now : Nat) : Int × Nat :=
  match r.mode with
  | .steady => steady amount capacity r clock now
  | .never => (amount, clock)
  | m => if clock < cal m now then (capacity, now) else (amount, clock)

/-- A row's amount and clock as of `now` (`_refilled`). -/
def Bal.asOf (cal : Cal) (b : Bal) (now : Nat) : Int × Nat := refilled cal b.amount b.capacity b.refill b.clock now

/-- One row of `take`: none when it is refused (asked more than the capacity, or more than it holds). -/
def takeRow (cal : Cal) (b : Bal) (n : Int) (now : Nat) : Option Bal :=
  if b.capacity < n then none
  else if (b.asOf cal now).1 < n then none
  else some { b with amount := (b.asOf cal now).1 - n, clock := (b.asOf cal now).2 }

/-- One row of `give`. `capped` is the safeguard: it stops at the capacity. -/
def giveRow (capped : Bool) (cal : Cal) (b : Bal) (n : Int) (now : Nat) : Bal :=
  { b with amount := if capped then min ((b.asOf cal now).1 + n) b.capacity else (b.asOf cal now).1 + n,
           clock := (b.asOf cal now).2 }

/-- One row of `charge`. -/
def chargeRow (cal : Cal) (b : Bal) (n : Int) (now : Nat) : Bal :=
  { b with amount := (b.asOf cal now).1 - n, clock := (b.asOf cal now).2 }

/-- `resettled`. -/
def resettled (cal : Cal) (b : Bal) (now : Nat) (cap : Int) (r : Refill) : Int × Nat :=
  if b.capacity = cap ∧ b.refill = r then (b.amount, b.clock)
  else (min (b.asOf cal now).1 cap, max b.clock now)

/-- One name of `DbBalances.create`: a new row holds `start`, or the capacity when none is given; an existing one is
resettled, and `start` is not looked at. -/
def createRow (cal : Cal) (old : Option Bal) (cap : Int) (r : Refill) (start : Option Int) (now : Nat) : Bal :=
  match old with
  | none => ⟨start.getD cap, cap, r, now⟩
  | some b => ⟨(resettled cal b now cap r).1, cap, r, (resettled cal b now cap r).2⟩

/-- What the rules say of a stored balance: a capacity of at least 1, and an amount at most the capacity. -/
def Good (b : Bal) : Prop := 1 ≤ b.capacity ∧ b.amount ≤ b.capacity

theorem steady_le {amount capacity : Int} (r : Refill) (clock now : Nat) (h : amount ≤ capacity) :
    (steady amount capacity r clock now).1 ≤ capacity := by
  unfold steady
  split
  · exact h
  · split
    · exact h
    · split
      · exact Int.le_refl _
      · simp only; omega

theorem steady_ge {amount capacity : Int} (r : Refill) (clock now : Nat) (h : amount ≤ capacity) :
    amount ≤ (steady amount capacity r clock now).1 := by
  unfold steady
  split
  · exact Int.le_refl _
  · split
    · exact Int.le_refl _
    · split
      · exact h
      · have h0 : (0 : Int) ≤ (((now - clock) * r.amount / (r.per * MICRO) : Nat) : Int) := Int.natCast_nonneg _
        simp only; omega

/-- **P-37, a refill.** A refill, steady or a reset, never takes a balance above its capacity, and never lowers
it. -/
theorem refilled_le (cal : Cal) {amount capacity : Int} (r : Refill) (clock now : Nat) (h : amount ≤ capacity) :
    (refilled cal amount capacity r clock now).1 ≤ capacity ∧ amount ≤ (refilled cal amount capacity r clock now).1 := by
  unfold refilled
  split
  · exact ⟨steady_le r clock now h, steady_ge r clock now h⟩
  · exact ⟨h, Int.le_refl _⟩
  · split
    · exact ⟨Int.le_refl _, h⟩
    · exact ⟨h, Int.le_refl _⟩

/-- **P-37, a reset.** Once a boundary has passed, a reset sets the amount to the capacity, whatever it was: a
debt is wiped. -/
theorem reset_fills (cal : Cal) (amount capacity : Int) (r : Refill) (clock now : Nat)
    (hm : r.mode = .daily ∨ r.mode = .weekly ∨ r.mode = .monthly) (hb : clock < cal r.mode now) :
    (refilled cal amount capacity r clock now).1 = capacity := by
  unfold refilled
  rcases hm with e | e | e <;> simp [e] <;> (rw [e] at hb; simp [hb])

/-- **P-37, `take`.** A take that goes through leaves the balance at zero or more and at most its capacity; it
went through only because the balance, refilled as of now, held what was asked. -/
theorem take_bounds {cal : Cal} {b b' : Bal} {n : Int} {now : Nat} (hb : Good b) (hn : 0 ≤ n)
    (h : takeRow cal b n now = some b') :
    Good b' ∧ 0 ≤ b'.amount ∧ n ≤ (b.asOf cal now).1 ∧ b'.amount = (b.asOf cal now).1 - n := by
  unfold takeRow at h
  split at h; · simp at h
  split at h; · simp at h
  simp only [Option.some.injEq] at h
  subst h
  have hr := refilled_le cal b.refill b.clock now hb.2
  unfold Good Bal.asOf at *
  refine ⟨⟨?_, ?_⟩, ?_, ?_, ?_⟩ <;> (try simp only) <;> omega

/-- **P-37, a debt.** A balance that is below zero as of now refuses every take of 1 or more. -/
theorem take_refused_in_debt (cal : Cal) (b : Bal) (n : Int) (now : Nat) (hd : (b.asOf cal now).1 < 0) (hn : 1 ≤ n) :
    takeRow cal b n now = none := by
  unfold takeRow
  split; · rfl
  split; · rfl
  omega

/-- **P-37, P-36, `give`.** A give, and so a refund, never takes a balance above its capacity, whatever it adds and
whatever the balance held; and it adds at most what was given. -/
theorem give_bounds (cal : Cal) (b : Bal) (n : Int) (now : Nat) (hb : 1 ≤ b.capacity) :
    Good (giveRow true cal b n now) ∧ (giveRow true cal b n now).amount ≤ (b.asOf cal now).1 + n := by
  unfold giveRow Good
  simp only [ite_true]
  omega

/-- **P-36, "a balance at its capacity gets nothing".** -/
theorem give_at_capacity (cal : Cal) (b : Bal) (n : Int) (now : Nat) (hb : Good b) (hfull : b.amount = b.capacity) (hn : 0 ≤ n) :
    (giveRow true cal b n now).amount = b.capacity := by
  have hr := refilled_le cal b.refill b.clock now hb.2
  unfold giveRow Bal.asOf at *
  simp only [ite_true]
  omega

/-- **P-37, `charge`.** A charge subtracts without looking: the new amount is the refilled amount less the charge,
whatever that is. -/
theorem charge_amount (cal : Cal) (b : Bal) (n : Int) (now : Nat) :
    (chargeRow cal b n now).amount = (b.asOf cal now).1 - n ∧ (chargeRow cal b n now).capacity = b.capacity := ⟨rfl, rfl⟩

theorem charge_good {cal : Cal} {b : Bal} {n : Int} {now : Nat} (hb : Good b) (hn : 0 ≤ n) : Good (chargeRow cal b n now) := by
  have hr := refilled_le cal b.refill b.clock now hb.2
  unfold chargeRow Good Bal.asOf at *
  simp only
  omega

/-- **P-37, `create` on a balance that exists, same settings.** Nothing changes, the refill clock included. -/
theorem create_same (cal : Cal) (b : Bal) (start : Option Int) (now : Nat) :
    createRow cal (some b) b.capacity b.refill start now = b := by
  simp [createRow, resettled]

/-- **P-37, `create` with a setting that differs.** The amount is what the old settings had earned by now, cut to
the new capacity; `start` is not looked at. So it is at most the new capacity, never more than the old settings had
earned (it "never fills the balance otherwise"), and a debt the old settings had not earned away is kept. -/
theorem create_differs (cal : Cal) (b : Bal) (cap : Int) (r : Refill) (start : Option Int) (now : Nat)
    (hd : ¬(b.capacity = cap ∧ b.refill = r)) :
    (createRow cal (some b) cap r start now).amount = min (b.asOf cal now).1 cap ∧
    (createRow cal (some b) cap r start now).capacity = cap := by
  simp [createRow, resettled, hd]

theorem create_keeps_debt (cal : Cal) (b : Bal) (cap : Int) (r : Refill) (start : Option Int) (now : Nat)
    (hcap : 1 ≤ cap) (hdebt : (b.asOf cal now).1 < 0) :
    (createRow cal (some b) cap r start now).amount = (b.asOf cal now).1 ∨
    (createRow cal (some b) cap r start now).amount = b.amount := by
  by_cases hd : b.capacity = cap ∧ b.refill = r
  · right; simp [createRow, resettled, hd]
  · left; rw [(create_differs cal b cap r start now hd).1]; omega

theorem create_good (cal : Cal) (old : Option Bal) (cap : Int) (r : Refill) (start : Option Int) (now : Nat)
    (hold : ∀ b, old = some b → Good b) (hcap : 1 ≤ cap) (hstart : ∀ x, start = some x → x ≤ cap) :
    Good (createRow cal old cap r start now) := by
  cases old with
  | none =>
    cases start with
    | none => simp [createRow, Good, hcap]
    | some x => simpa [createRow, Good, hcap] using hstart x rfl
  | some b =>
    have hb := hold b rfl
    by_cases hd : b.capacity = cap ∧ b.refill = r
    · obtain ⟨rfl, rfl⟩ := hd
      rw [create_same]; exact hb
    · refine ⟨hcap, ?_⟩
      rw [(create_differs cal b cap r start now hd).1, (create_differs cal b cap r start now hd).2]; omega

/-! ## 2. Sends, publishes, and what is given back -/

/-- Amounts by balance name: a `spend`, the amounts of a credit call, or what a row spent. -/
abbrev Spend := List (BName × Int)

def upd {α : Type} (f : Nat → α) (k : Nat) (v : α) : Nat → α := fun x => if x = k then v else f x

@[simp] theorem upd_same {α : Type} (f : Nat → α) (k : Nat) (v : α) : upd f k v k = v := by simp [upd]
theorem upd_other {α : Type} (f : Nat → α) {k x : Nat} (v : α) (h : x ≠ k) : upd f k v x = f x := by simp [upd, h]

/-- `check_spend`, `check_amounts`: each amount is a whole number of 1 or more. -/
def amountsOk (l : Spend) : Bool := l.all (fun e => decide (1 ≤ e.2))

/-- No ID twice. -/
def nodup : List Nat → Bool
  | [] => true
  | x :: xs => !xs.contains x && nodup xs

/-- Whether every balance named can give what is asked, `times` over. A name with no row stops a credit call and is
passed over by a send (`skip_missing`). -/
def canTake (cal : Cal) (bs : BName → Option Bal) (l : Spend) (times : Nat) (now : Nat) (skip : Bool) : Bool :=
  l.all fun e => match bs e.1 with
    | none => skip
    | some b => (takeRow cal b (e.2 * (times : Int)) now).isSome

/-- `take`: all or nothing. None when it is refused, and then nothing is written. -/
def takeAll (cal : Cal) (bs : BName → Option Bal) (l : Spend) (times : Nat) (now : Nat) (skip : Bool) :
    Option (BName → Option Bal) :=
  if canTake cal bs l times now skip then
    some fun n => match l.lookup n, bs n with
      | some a, some b => some ((takeRow cal b (a * (times : Int)) now).getD b)
      | _, r => r
  else none

/-- `give` with `skip_missing`: each balance named that exists gets its amount; the others are passed over. -/
def giveMap (capped : Bool) (cal : Cal) (bs : BName → Option Bal) (m : BName → Option Int) (now : Nat) : BName → Option Bal :=
  fun n => match m n, bs n with
    | some a, some b => some (giveRow capped cal b a now)
    | _, r => r

/-- `give` as a credit call: refused when a name has no row. -/
def giveAll (capped : Bool) (cal : Cal) (bs : BName → Option Bal) (l : Spend) (now : Nat) : Option (BName → Option Bal) :=
  if l.all (fun e => (bs e.1).isSome) then some (giveMap capped cal bs (fun n => l.lookup n) now) else none

/-- `charge`: refused when a name has no row. -/
def chargeAll (cal : Cal) (bs : BName → Option Bal) (l : Spend) (now : Nat) : Option (BName → Option Bal) :=
  if l.all (fun e => (bs e.1).isSome) then
    some fun n => match l.lookup n, bs n with
      | some a, some b => some (chargeRow cal b a now)
      | _, r => r
  else none

inductive Status where
  | pending | delivering | delivered | failed | expired | cancelled
  deriving DecidableEq

/-- `GIVEN_BACK`: the final statuses in which a job gives back what it spent. -/
def givenBack : Status → Bool
  | .failed | .expired | .cancelled => true
  | _ => false

def isFinal : Status → Bool
  | .pending | .delivering => false
  | _ => true

/-- A delivery, as far as credits go. A record `forget` removes is final and stays in the model as it was: nothing
changes a final row, and its ID is never used again. -/
structure Row where
  job : Bool
  sender : App
  pub : Option Pub
  status : Status
  /-- What the send took for this one job, by balance; empty when nothing was. -/
  spent : Spend
  refunded : Bool
  deriving DecidableEq

/-- A publication. `copyIds`: the copies it made. `left`: its copies are still in the database; `forget` removes them
all in one statement, and only when every one is final. -/
structure PubRow where
  publisher : App
  copyIds : List Did
  spent : Spend
  refunded : Bool
  settled : Bool
  left : Bool

structure State where
  /-- Postgres, `balances`. -/
  bals : App → BName → Option Bal
  /-- Postgres, `deliveries`. -/
  rows : Did → Option Row
  /-- Postgres, `publications`. -/
  pubs : Pub → Option PubRow
  /-- A send or a publish by this app under this key is remembered (24 hours). -/
  keyed : App → Key → Bool
  /-- Microseconds. -/
  now : Nat
  /-- Ghost: how many times a give-back was made for this delivery. -/
  gave : Did → Nat
  /-- Ghost: how many times a give-back was made for this publication. -/
  pgave : Pub → Nat

def init : State := ⟨fun _ _ => none, fun _ => none, fun _ => none, fun _ _ => false, 0, fun _ => 0, fun _ => 0⟩

/-- The safeguards. -/
structure Cfg where
  cal : Cal
  /-- The take and the rows of a send or a publish are one transaction. -/
  sendOneTxn : Bool
  /-- A job's give-back is in the transaction that makes it failed, expired or cancelled. -/
  refundInTxn : Bool
  /-- A publication is given back only when none of its copies is waiting, in flight or delivered. -/
  weighCopies : Bool
  /-- A publication given back is marked, and one marked is not given back. -/
  markRefunded : Bool
  /-- A give stops at the capacity. -/
  capped : Bool

def Cfg.real (cal : Cal) : Cfg := ⟨cal, true, true, true, true, true⟩

def guard (p : Prop) [Decidable p] (r : State) : Option State := if p then some r else none

@[simp] theorem guard_eq_some {p : Prop} [Decidable p] {r r' : State} : guard p r = some r' ↔ p ∧ r = r' := by
  unfold guard; split <;> simp_all

/-- Where a send's or a publish's transaction stops. -/
inductive Stop where
  | commit      -- committed, and the caller is told
  | lost        -- committed, and the answer to the commit is lost: the caller is told 503
  | before      -- the database fails before anything is taken: 503
  | afterTake   -- the database fails, or the process dies, after the take and before the commit
  deriving DecidableEq

inductive Ans where
  | done | first | full | short | unreachable
  deriving DecidableEq

/-- `_charged`: what one job took of each balance, the names with no row left out. -/
def share (bs : BName → Option Bal) (spend : Spend) : Spend := spend.filter (fun e => (bs e.1).isSome)

def remembered (s : State) (A : App) (key : Option Key) : Bool := key.any (fun k => s.keyed A k)

def remember (s : State) (A : App) : Option Key → App → Key → Bool
  | none => s.keyed
  | some k => upd s.keyed A (upd (s.keyed A) k true)

/-- `SendingService.send` from the queue on, and `DbQueue._accept`: the key, the caps, the take, the rows, the
commit. The answer, and the state after. -/
def sendOut (c : Cfg) (s : State) (A : App) (ds : List Did) (spend : Spend) (key : Option Key) (full : Bool) (stop : Stop) :
    Ans × State :=
  if remembered s A key then (.first, s)
  else if stop = .before then (.unreachable, s)
  else if full then (.full, s)
  else match takeAll c.cal (s.bals A) spend ds.length s.now true with
    | none => (.short, s)
    | some bs =>
      if stop = .afterTake then (.unreachable, if c.sendOneTxn then s else { s with bals := upd s.bals A bs })
      else (if stop = .lost then .unreachable else .done,
            { s with bals := upd s.bals A bs,
                     rows := fun d => if d ∈ ds then some ⟨true, A, none, .pending, share (s.bals A) spend, false⟩ else s.rows d,
                     keyed := remember s A key })

/-- `SendingService.publish` from the queue on, and `DbQueue._publish`. `ds` are the copies made: those of the
subscribers whose queue has room. With none, nothing is taken. -/
def publishOut (c : Cfg) (s : State) (A : App) (p : Pub) (ds : List Did) (spend : Spend) (key : Option Key) (stop : Stop) :
    Ans × State :=
  if remembered s A key then (.first, s)
  else if stop = .before then (.unreachable, s)
  else match (if ds.isEmpty then some (s.bals A) else takeAll c.cal (s.bals A) spend 1 s.now true) with
    | none => (.short, s)
    | some bs =>
      if stop = .afterTake then (.unreachable, if c.sendOneTxn then s else { s with bals := upd s.bals A bs })
      else (if stop = .lost then .unreachable else .done,
            { s with bals := upd s.bals A bs,
                     rows := fun d => if d ∈ ds then some ⟨false, A, some p, .pending, [], false⟩ else s.rows d,
                     pubs := upd s.pubs p (some ⟨A, ds, if ds.isEmpty then [] else share (s.bals A) spend, false, false, true⟩),
                     keyed := remember s A key })

/-- `_owed`: a job that spent something and was not yet given back. -/
def marks (r : Row) : Bool := r.job && !r.spent.isEmpty && !r.refunded

/-- What a row owes app `A`'s balance `b`. -/
def owes (r : Row) (A : App) (b : BName) : Option Int :=
  if marks r = true ∧ r.sender = A then r.spent.lookup b else none

/-- `_added`: amounts added up; none when nothing names the balance. -/
def addUp (xs : List (Option Int)) : Option Int :=
  xs.foldl (fun acc x => match x with | some v => some (acc.getD 0 + v) | none => acc) none

def owedRows (rows : Did → Option Row) (ds : List Did) (A : App) (b : BName) : Option Int :=
  addUp (ds.map fun d => (rows d).bind fun r => owes r A b)

def owedPubs (pubs : Pub → Option PubRow) (ps : List Pub) (A : App) (b : BName) : Option Int :=
  addUp (ps.map fun p => (pubs p).bind fun pr => if pr.publisher = A then pr.spent.lookup b else none)

/-- `_made_final` and `_finish` (`_change`, then `_refund`), and what a claim makes final (`put_back`, `cancel`,
given back by `paced` or as the claim ends): the rows `ds` become `st`, and with `refund` each job among them that
spent something is marked and what they spent, added up, is given to the senders' balances. -/
def finalOut (c : Cfg) (s : State) (ds : List Did) (st : Status) (refund : Bool) : State :=
  { s with
    rows := fun d => if d ∈ ds then (s.rows d).map (fun r => { r with status := st, refunded := r.refunded || (refund && marks r) })
                     else s.rows d,
    bals := if refund then fun A => giveMap c.capped c.cal (s.bals A) (owedRows s.rows ds A) s.now else s.bals,
    gave := if refund then fun d => if d ∈ ds ∧ (s.rows d).any marks = true then s.gave d + 1 else s.gave d else s.gave }

/-- `refund_publications`, its second transaction: which publications are due. -/
def due (c : Cfg) (s : State) (p : Pub) : Bool :=
  match s.pubs p with
  | none => false
  | some pr =>
    (!c.markRefunded || !pr.refunded) && !pr.settled && !pr.spent.isEmpty && !pr.copyIds.isEmpty && pr.left
      && (if c.weighCopies then pr.copyIds.all (fun d => (s.rows d).all (fun r => givenBack r.status))
          else pr.copyIds.any (fun d => (s.rows d).any (fun r => givenBack r.status)))

def refundOut (c : Cfg) (s : State) (ps : List Pub) : State :=
  { s with
    pubs := fun p => if p ∈ ps then (s.pubs p).map (fun pr => { pr with refunded := true }) else s.pubs p,
    bals := fun A => giveMap c.capped c.cal (s.bals A) (owedPubs s.pubs ps A) s.now,
    pgave := fun p => if p ∈ ps then s.pgave p + 1 else s.pgave p }

inductive Act where
  | tick (dt : Nat)
  | create (A : App) (b : BName) (cap : Int) (r : Refill) (start : Option Int)   -- one name of `credits.create`
  | delete (A : App) (b : BName)
  | take (A : App) (l : Spend)
  | give (A : App) (l : Spend)
  | charge (A : App) (l : Spend)
  | pace (R : App) (b : BName)                 -- one paced attempt: 1 from the receiver's balance (`_take_one`)
  | send (A : App) (ds : List Did) (spend : Spend) (key : Option Key) (full : Bool) (stop : Stop)
  | publish (A : App) (p : Pub) (ds : List Did) (spend : Spend) (key : Option Key) (stop : Stop)
  | claim (d : Did)                            -- taken for an attempt
  | back (d : Did)                             -- pending again: a retry, a lapsed lease, an attempt not made
  | delivered (d : Did)
  | final (ds : List Did) (st : Status) (refund : Bool)
  | settle (p : Pub)                           -- `refund_publications`, its first transaction
  | refundPubs (ps : List Pub)
  | forgetCopies (p : Pub)                     -- `forget`: every copy has been final for 30 days
  | clearKey (A : App) (k : Key)               -- 24 hours have passed

def setRow (s : State) (d : Did) (r : Row) : State := { s with rows := upd s.rows d (some r) }

def next (c : Cfg) (s : State) : Act → Option State
  | .tick dt => some { s with now := s.now + dt }
  | .create A b cap r start =>
    guard (1 ≤ cap ∧ start.all (fun x => decide (0 ≤ x ∧ x ≤ cap)) = true)
      { s with bals := upd s.bals A (upd (s.bals A) b (some (createRow c.cal (s.bals A b) cap r start s.now))) }
  | .delete A b => some { s with bals := upd s.bals A (upd (s.bals A) b none) }
  | .take A l =>
    guard (amountsOk l = true)
      (match takeAll c.cal (s.bals A) l 1 s.now false with
       | some bs => { s with bals := upd s.bals A bs }
       | none => s)
  | .give A l =>
    guard (amountsOk l = true)
      (match giveAll c.capped c.cal (s.bals A) l s.now with
       | some bs => { s with bals := upd s.bals A bs }
       | none => s)
  | .charge A l =>
    guard (amountsOk l = true)
      (match chargeAll c.cal (s.bals A) l s.now with
       | some bs => { s with bals := upd s.bals A bs }
       | none => s)
  | .pace R b =>
    some (match takeAll c.cal (s.bals R) [(b, 1)] 1 s.now true with
          | some bs => { s with bals := upd s.bals R bs }
          | none => s)
  | .send A ds spend key full stop =>
    guard (ds ≠ [] ∧ nodup ds = true ∧ ds.all (fun d => (s.rows d).isNone) = true ∧ amountsOk spend = true)
      (sendOut c s A ds spend key full stop).2
  | .publish A p ds spend key stop =>
    guard (nodup ds = true ∧ ds.all (fun d => (s.rows d).isNone) = true ∧ (s.pubs p).isNone = true ∧ amountsOk spend = true)
      (publishOut c s A p ds spend key stop).2
  | .claim d =>
    match s.rows d with
    | some r => guard (r.status = .pending) (setRow s d { r with status := .delivering })
    | none => none
  | .back d =>
    match s.rows d with
    | some r => guard (r.status = .delivering) (setRow s d { r with status := .pending })
    | none => none
  | .delivered d =>
    match s.rows d with
    | some r => guard (r.status = .delivering) (setRow s d { r with status := .delivered })
    | none => none
  | .final ds st refund =>
    guard (nodup ds = true ∧ givenBack st = true ∧
        ds.all (fun d => (s.rows d).any (fun r => r.status == (if st = .failed then .delivering else .pending))) = true ∧
        (refund = true ∨ c.refundInTxn = false))
      (finalOut c s ds st refund)
  | .settle p =>
    match s.pubs p with
    | some pr =>
      guard (pr.refunded = false ∧ pr.settled = false ∧ pr.spent ≠ [] ∧ pr.left = true ∧
          pr.copyIds.any (fun d => (s.rows d).any (fun r => r.status == .delivered)) = true)
        { s with pubs := upd s.pubs p (some { pr with settled := true }) }
    | none => none
  | .refundPubs ps => guard (nodup ps = true ∧ ps.all (due c s) = true) (refundOut c s ps)
  | .forgetCopies p =>
    match s.pubs p with
    | some pr =>
      guard (pr.left = true ∧ pr.copyIds.all (fun d => (s.rows d).any (fun r => isFinal r.status)) = true)
        { s with pubs := upd s.pubs p (some { pr with left := false }) }
    | none => none
  | .clearKey A k => some { s with keyed := upd s.keyed A (upd (s.keyed A) k false) }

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

theorem lookup_mem {l : Spend} {n : BName} {a : Int} (h : l.lookup n = some a) : (n, a) ∈ l := by
  induction l with
  | nil => simp at h
  | cons x xs ih =>
    obtain ⟨k, v⟩ := x
    by_cases e : n = k
    · subst e; simp at h; subst h; simp
    · have e' : (n == k) = false := by simpa using e
      simp [List.lookup, e'] at h
      exact List.mem_cons_of_mem _ (ih h)

theorem amount_pos {l : Spend} {n : BName} {a : Int} (hl : amountsOk l = true) (h : l.lookup n = some a) : 1 ≤ a := by
  have hm := lookup_mem h
  simp only [amountsOk, List.all_eq_true] at hl
  simpa using hl _ hm

/-- What `takeAll` leaves in each row: the row as it was, or the row a take of that one balance leaves. -/
theorem takeAll_row {cal : Cal} {bs bs' : BName → Option Bal} {l : Spend} {times now : Nat} {skip : Bool}
    (h : takeAll cal bs l times now skip = some bs') (n : BName) :
    bs' n = bs n ∨ ∃ a b b', l.lookup n = some a ∧ bs n = some b ∧ takeRow cal b (a * (times : Int)) now = some b' ∧ bs' n = some b' := by
  unfold takeAll at h
  split at h
  · rename_i hc
    simp only [Option.some.injEq] at h
    subst h
    cases hl : l.lookup n with
    | none => left; simp [hl]
    | some a =>
      cases hb : bs n with
      | none => left; simp [hl, hb]
      | some b =>
        right
        have hm := lookup_mem hl
        simp only [canTake, List.all_eq_true] at hc
        have h1 := hc _ hm
        simp only [hb] at h1
        cases ht : takeRow cal b (a * (times : Int)) now with
        | none => simp [ht] at h1
        | some b' => exact ⟨a, b, b', rfl, rfl, ht, by simp [hl, hb, ht]⟩
  · simp at h

theorem good_takeAll {cal : Cal} {bs bs' : BName → Option Bal} {l : Spend} {times now : Nat} {skip : Bool}
    (hb : ∀ n b, bs n = some b → Good b) (hl : amountsOk l = true) (h : takeAll cal bs l times now skip = some bs') :
    ∀ n b, bs' n = some b → Good b := by
  intro n b hn
  rcases takeAll_row h n with e | ⟨a, b0, b1, hlk, hb0, ht, hb1⟩
  · exact hb n b (e ▸ hn)
  · rw [hb1] at hn
    simp only [Option.some.injEq] at hn
    subst hn
    have ha := amount_pos hl hlk
    exact (take_bounds (hb n b0 hb0) (Int.mul_nonneg (by omega) (Int.natCast_nonneg _)) ht).1

theorem good_giveMap (cal : Cal) {bs : BName → Option Bal} (m : BName → Option Int) (now : Nat)
    (hb : ∀ n b, bs n = some b → Good b) : ∀ n b, giveMap true cal bs m now n = some b → Good b := by
  intro n b hn
  unfold giveMap at hn
  cases hm : m n with
  | none => simp [hm] at hn; exact hb n b hn
  | some a =>
    cases hb0 : bs n with
    | none => simp [hm, hb0] at hn
    | some b0 =>
      simp [hm, hb0] at hn
      subst hn
      exact (give_bounds cal b0 a now (hb n b0 hb0).1).1

theorem good_chargeAll {cal : Cal} {bs bs' : BName → Option Bal} {l : Spend} {now : Nat}
    (hb : ∀ n b, bs n = some b → Good b) (hl : amountsOk l = true) (h : chargeAll cal bs l now = some bs') :
    ∀ n b, bs' n = some b → Good b := by
  intro n b hn
  unfold chargeAll at h
  split at h
  · simp only [Option.some.injEq] at h
    subst h
    cases hlk : l.lookup n with
    | none => simp [hlk] at hn; exact hb n b hn
    | some a =>
      cases hb0 : bs n with
      | none => simp [hlk, hb0] at hn
      | some b0 =>
        simp [hlk, hb0] at hn
        subst hn
        have ha := amount_pos hl hlk
        exact charge_good (hb n b0 hb0) (by omega)
  · simp at h

theorem cap_upd {bals : App → BName → Option Bal} {A : App} {bs : BName → Option Bal}
    (hc : ∀ A b bal, bals A b = some bal → Good bal) (hb : ∀ b bal, bs b = some bal → Good bal) :
    ∀ A' b bal, upd bals A bs A' b = some bal → Good bal := by
  intro A' b bal h
  by_cases e : A' = A
  · subst e; rw [upd_same] at h; exact hb _ _ h
  · rw [upd_other _ _ e] at h; exact hc _ _ _ h

/-- What a publication's copies must show. -/
def PubOk (rows : Did → Option Row) (p : Pub) (pr : PubRow) : Prop :=
  (pr.refunded = true → ∀ d, d ∈ pr.copyIds → ∀ r, rows d = some r → givenBack r.status = true) ∧
  (∀ d, d ∈ pr.copyIds → ∃ r, rows d = some r ∧ r.pub = some p)

/-- Every row that was there is still there, of the same publication; and one that was failed, expired or cancelled
is exactly as it was. -/
def Same (rows rows' : Did → Option Row) : Prop :=
  ∀ d r, rows d = some r → ∃ r', rows' d = some r' ∧ r'.pub = r.pub ∧ (givenBack r.status = true → r' = r)

theorem pubOk_same {rows rows' : Did → Option Row} {p : Pub} {pr : PubRow} (hS : Same rows rows') (h : PubOk rows p pr) :
    PubOk rows' p pr := by
  obtain ⟨h1, h2⟩ := h
  refine ⟨?_, ?_⟩
  · intro hr d hd r' hr'
    obtain ⟨r, hrow, _⟩ := h2 d hd
    obtain ⟨r'', h3, _, h5⟩ := hS d r hrow
    have hg := h1 hr d hd r hrow
    rw [h3] at hr'
    simp only [Option.some.injEq] at hr'
    subst hr'
    rw [h5 hg]; exact hg
  · intro d hd
    obtain ⟨r, hrow, hp⟩ := h2 d hd
    obtain ⟨r', h3, h4, _⟩ := hS d r hrow
    exact ⟨r', h3, h4 ▸ hp⟩

structure Inv (s : State) : Prop where
  /-- No balance is above its capacity. -/
  cap : ∀ A b bal, s.bals A b = some bal → Good bal
  /-- A delivery is marked given back exactly when it is a job that spent something and is failed, expired or
  cancelled; and it was then given back once, and otherwise never. A copy spent nothing of its own. -/
  row : ∀ d r, s.rows d = some r →
    r.refunded = (r.job && !r.spent.isEmpty && givenBack r.status) ∧ s.gave d = (if r.refunded then 1 else 0) ∧
    (r.job = false → r.spent = [])
  norow : ∀ d, s.rows d = none → s.gave d = 0
  /-- A publication was given back once if it is marked, and otherwise never; one marked has no copy that is
  waiting, in flight or delivered. -/
  pub : ∀ p pr, s.pubs p = some pr → s.pgave p = (if pr.refunded then 1 else 0) ∧ PubOk s.rows p pr
  nopub : ∀ p, s.pubs p = none → s.pgave p = 0
  /-- A copy belongs to the publication it names. -/
  link : ∀ d r p, s.rows d = some r → r.pub = some p → ∃ pr, s.pubs p = some pr ∧ d ∈ pr.copyIds

theorem inv_init : Inv init := by
  constructor <;> simp [init]

/-- A step that changes one row, keeping its publication, and not a row that is failed, expired or cancelled. -/
theorem same_setRow {s : State} {d : Did} {r r' : Row} (hr : s.rows d = some r) (hp : r'.pub = r.pub)
    (hg : givenBack r.status = false) : Same s.rows (upd s.rows d (some r')) := by
  intro d0 r0 h0
  by_cases e : d0 = d
  · subst e
    rw [hr] at h0; simp only [Option.some.injEq] at h0; subst h0
    exact ⟨r', by simp, hp, fun hh => by simp [hg] at hh⟩
  · exact ⟨r0, by simp [upd, e, h0], rfl, fun _ => rfl⟩

/-- The invariant after a step that changes one row's status, between statuses in which nothing is given back. -/
theorem inv_setRow {s : State} {d : Did} {r : Row} {st : Status} (I : Inv s) (hr : s.rows d = some r)
    (h1 : givenBack r.status = false) (h2 : givenBack st = false) : Inv (setRow s d { r with status := st }) := by
  obtain ⟨Jc, Jr, Jn, Jp, Jq, Jl⟩ := I
  have hS : Same s.rows (upd s.rows d (some { r with status := st })) := same_setRow hr rfl h1
  refine ⟨Jc, ?_, ?_, ?_, Jq, ?_⟩
  · intro d0 r0 h0
    by_cases e : d0 = d
    · subst e
      simp [setRow] at h0; subst h0
      obtain ⟨a1, a2, a3⟩ := Jr d0 r hr
      rw [h1] at a1
      refine ⟨?_, a2, a3⟩
      simp only [h2]; simpa using a1
    · simp [setRow, upd, e] at h0
      exact Jr d0 r0 h0
  · intro d0 h0
    by_cases e : d0 = d
    · subst e; simp [setRow] at h0
    · simp [setRow, upd, e] at h0; exact Jn d0 h0
  · intro p pr hp
    exact ⟨(Jp p pr hp).1, pubOk_same hS (Jp p pr hp).2⟩
  · intro d0 r0 p h0 hpub
    by_cases e : d0 = d
    · subst e
      simp [setRow] at h0; subst h0
      exact Jl d0 r p hr hpub
    · simp [setRow, upd, e] at h0
      exact Jl d0 r0 p h0 hpub

theorem fresh_none {rows : Did → Option Row} {ds : List Did} (h : ds.all (fun d => (rows d).isNone) = true) :
    ∀ d, d ∈ ds → rows d = none := by
  intro d hd
  simp only [List.all_eq_true] at h
  simpa using h d hd

set_option maxHeartbeats 1000000 in
theorem inv_step {cal : Cal} {s s' : State} {a : Act} (I : Inv s) (h : next (.real cal) s a = some s') : Inv s' := by
  cases a with
  | tick dt =>
    simp only [next, Option.some.injEq] at h; subst h
    exact ⟨I.cap, I.row, I.norow, I.pub, I.nopub, I.link⟩
  | clearKey A k =>
    simp only [next, Option.some.injEq] at h; subst h
    exact ⟨I.cap, I.row, I.norow, I.pub, I.nopub, I.link⟩
  | create A b cap r start =>
    simp only [next, guard_eq_some, Cfg.real] at h; obtain ⟨⟨hcap, hstart⟩, rfl⟩ := h
    refine ⟨cap_upd I.cap ?_, I.row, I.norow, I.pub, I.nopub, I.link⟩
    intro b' bal hb
    by_cases e : b' = b
    · subst e
      rw [upd_same] at hb; simp only [Option.some.injEq] at hb; subst hb
      refine create_good _ _ _ _ _ _ (fun b0 h0 => I.cap A b' b0 h0) hcap ?_
      intro x hx; subst hx; simp at hstart; exact hstart.2
    · rw [upd_other _ _ e] at hb; exact I.cap A b' bal hb
  | delete A b =>
    simp only [next, Option.some.injEq] at h; subst h
    refine ⟨cap_upd I.cap ?_, I.row, I.norow, I.pub, I.nopub, I.link⟩
    intro b' bal hb
    by_cases e : b' = b
    · subst e; simp at hb
    · rw [upd_other _ _ e] at hb; exact I.cap A b' bal hb
  | take A l =>
    simp only [next, guard_eq_some, Cfg.real] at h; obtain ⟨hl, rfl⟩ := h
    cases ht : takeAll cal (s.bals A) l 1 s.now false with
    | none => exact I
    | some bs => exact ⟨cap_upd I.cap (good_takeAll (I.cap A) hl ht), I.row, I.norow, I.pub, I.nopub, I.link⟩
  | give A l =>
    simp only [next, guard_eq_some, Cfg.real] at h; obtain ⟨hl, rfl⟩ := h
    cases ht : giveAll true cal (s.bals A) l s.now with
    | none => exact I
    | some bs =>
      refine ⟨cap_upd I.cap ?_, I.row, I.norow, I.pub, I.nopub, I.link⟩
      unfold giveAll at ht
      split at ht
      · simp only [Option.some.injEq] at ht; subst ht
        exact good_giveMap cal _ s.now (I.cap A)
      · simp at ht
  | charge A l =>
    simp only [next, guard_eq_some, Cfg.real] at h; obtain ⟨hl, rfl⟩ := h
    cases ht : chargeAll cal (s.bals A) l s.now with
    | none => exact I
    | some bs => exact ⟨cap_upd I.cap (good_chargeAll (I.cap A) hl ht), I.row, I.norow, I.pub, I.nopub, I.link⟩
  | pace R b =>
    simp only [next, Option.some.injEq, Cfg.real] at h; subst h
    cases ht : takeAll cal (s.bals R) [(b, 1)] 1 s.now true with
    | none => exact I
    | some bs =>
      exact ⟨cap_upd I.cap (good_takeAll (I.cap R) (by simp [amountsOk]) ht), I.row, I.norow, I.pub, I.nopub, I.link⟩
  | send A ds spend key full stop =>
    simp only [next, guard_eq_some, Cfg.real] at h; obtain ⟨⟨hne, hnd, hfresh, hl⟩, rfl⟩ := h
    have hfr := fresh_none hfresh
    unfold sendOut
    split; · exact I
    split; · exact I
    split; · exact I
    split
    · exact I
    · rename_i bs ht
      split
      · exact I
      · refine ⟨cap_upd I.cap (good_takeAll (I.cap A) hl ht), ?_, ?_, ?_, I.nopub, ?_⟩
        · intro d r hr
          by_cases hd : d ∈ ds
          · simp [hd] at hr; subst hr
            refine ⟨by simp [givenBack], ?_, by simp⟩
            simp [I.norow d (hfr d hd)]
          · simp [hd] at hr; exact I.row d r hr
        · intro d hr
          by_cases hd : d ∈ ds
          · simp [hd] at hr
          · simp [hd] at hr; exact I.norow d hr
        · intro p pr hp
          refine ⟨(I.pub p pr hp).1, pubOk_same ?_ (I.pub p pr hp).2⟩
          intro d r hr
          have hd : d ∉ ds := fun hd => by rw [hfr d hd] at hr; simp at hr
          exact ⟨r, by simp [hd, hr], rfl, fun _ => rfl⟩
        · intro d r p hr hp
          by_cases hd : d ∈ ds
          · simp [hd] at hr; subst hr; simp at hp
          · simp [hd] at hr; exact I.link d r p hr hp
  | publish A p ds spend key stop =>
    simp only [next, guard_eq_some, Cfg.real] at h; obtain ⟨⟨hnd, hfresh, hnew, hl⟩, rfl⟩ := h
    have hfr := fresh_none hfresh
    have hnew' : s.pubs p = none := by simpa using hnew
    unfold publishOut
    split; · exact I
    split; · exact I
    split
    · exact I
    · rename_i bs ht
      have hbs : ∀ n b, bs n = some b → Good b := by
        split at ht
        · simp only [Option.some.injEq] at ht; subst ht; exact I.cap A
        · exact good_takeAll (I.cap A) hl ht
      split
      · exact I
      · refine ⟨cap_upd I.cap hbs, ?_, ?_, ?_, ?_, ?_⟩
        · intro d r hr
          by_cases hd : d ∈ ds
          · simp [hd] at hr; subst hr
            refine ⟨by simp [givenBack], ?_, by simp⟩
            simp [I.norow d (hfr d hd)]
          · simp [hd] at hr; exact I.row d r hr
        · intro d hr
          by_cases hd : d ∈ ds
          · simp [hd] at hr
          · simp [hd] at hr; exact I.norow d hr
        · intro p' pr hp
          by_cases e : p' = p
          · subst e
            simp only [upd_same, Option.some.injEq] at hp; subst hp
            refine ⟨by simp [I.nopub p' hnew'], by simp, ?_⟩
            intro d hd
            have hd' : d ∈ ds := hd
            simp [hd']
          · simp only [upd_other _ _ e] at hp
            refine ⟨(I.pub p' pr hp).1, pubOk_same ?_ (I.pub p' pr hp).2⟩
            intro d r hr
            have hd : d ∉ ds := fun hd => by rw [hfr d hd] at hr; simp at hr
            exact ⟨r, by simp [hd, hr], rfl, fun _ => rfl⟩
        · intro p' hp
          by_cases e : p' = p
          · subst e; simp at hp
          · simp only [upd_other _ _ e] at hp; exact I.nopub p' hp
        · intro d r p' hr hp
          by_cases hd : d ∈ ds
          · simp [hd] at hr; subst hr
            simp at hp; subst hp
            exact ⟨_, upd_same _ _ _, hd⟩
          · simp [hd] at hr
            obtain ⟨pr, h1, h2⟩ := I.link d r p' hr hp
            have e : p' ≠ p := fun e => by subst e; rw [hnew'] at h1; simp at h1
            exact ⟨pr, by simp [upd_other _ _ e, h1], h2⟩
  | claim d =>
    simp only [next] at h
    split at h
    · rename_i r hr
      simp only [guard_eq_some] at h; obtain ⟨hg, rfl⟩ := h
      exact inv_setRow I hr (by simp [hg, givenBack]) (by simp [givenBack])
    · simp at h
  | back d =>
    simp only [next] at h
    split at h
    · rename_i r hr
      simp only [guard_eq_some] at h; obtain ⟨hg, rfl⟩ := h
      exact inv_setRow I hr (by simp [hg, givenBack]) (by simp [givenBack])
    · simp at h
  | delivered d =>
    simp only [next] at h
    split at h
    · rename_i r hr
      simp only [guard_eq_some] at h; obtain ⟨hg, rfl⟩ := h
      exact inv_setRow I hr (by simp [hg, givenBack]) (by simp [givenBack])
    · simp at h
  | final ds st refund =>
    simp only [next, guard_eq_some] at h; obtain ⟨⟨hnd, hst, hfrom, href⟩, rfl⟩ := h
    have href' : refund = true := by simpa [Cfg.real] using href
    subst href'
    have hrow : ∀ d, d ∈ ds → ∃ r, s.rows d = some r ∧ givenBack r.status = false := by
      intro d hd
      simp only [List.all_eq_true] at hfrom
      have h1 := hfrom d hd
      cases hr : s.rows d with
      | none => simp [hr] at h1
      | some r =>
        refine ⟨r, rfl, ?_⟩
        simp [hr] at h1
        split at h1 <;> simp [h1, givenBack]
    have hS : Same s.rows (finalOut (Cfg.real cal) s ds st true).rows := by
      intro d r hr
      by_cases hd : d ∈ ds
      · obtain ⟨r0, h0, hg⟩ := hrow d hd
        rw [hr] at h0; simp only [Option.some.injEq] at h0; subst h0
        have hx : ∃ r', (finalOut (Cfg.real cal) s ds st true).rows d = some r' ∧ r'.pub = r.pub := by
          simp [finalOut, hd, hr]
        obtain ⟨r', h1, h2⟩ := hx
        exact ⟨r', h1, h2, fun hh => by simp [hg] at hh⟩
      · exact ⟨r, by simp [finalOut, hd, hr], rfl, fun _ => rfl⟩
    refine ⟨?_, ?_, ?_, ?_, I.nopub, ?_⟩
    · intro A b bal hb
      exact good_giveMap cal _ s.now (I.cap A) b bal (by simpa [finalOut, Cfg.real] using hb)
    · intro d r' hr'
      by_cases hd : d ∈ ds
      · obtain ⟨r, hr, hg⟩ := hrow d hd
        obtain ⟨a1, a2, a3⟩ := I.row d r hr
        have hrf : r.refunded = false := by rw [hg] at a1; simpa using a1
        simp [finalOut, hd, hr] at hr'; subst hr'
        simp [finalOut, hd, hr, hrf, marks, hst] at a2 ⊢
        refine ⟨?_, a3⟩
        cases hj : r.job <;> cases he : r.spent.isEmpty <;> simp [hj, he, a2]
      · simp [finalOut, hd] at hr'
        simpa [finalOut, hd] using I.row d r' hr'
    · intro d hr
      by_cases hd : d ∈ ds
      · obtain ⟨r, h0, _⟩ := hrow d hd
        simp [finalOut, hd, h0] at hr
      · simp [finalOut, hd] at hr
        simpa [finalOut, hd] using I.norow d hr
    · intro p pr hp
      exact ⟨(I.pub p pr hp).1, pubOk_same hS (I.pub p pr hp).2⟩
    · intro d r' p hr' hp
      by_cases hd : d ∈ ds
      · obtain ⟨r, hr, hg⟩ := hrow d hd
        simp [finalOut, hd, hr] at hr'; subst hr'
        exact I.link d r p hr hp
      · simp [finalOut, hd] at hr'
        exact I.link d r' p hr' hp
  | settle p =>
    simp only [next] at h
    split at h
    · rename_i pr hpr
      simp only [guard_eq_some] at h; obtain ⟨⟨h1, h2, h3, h4⟩, rfl⟩ := h
      refine ⟨I.cap, I.row, I.norow, ?_, ?_, ?_⟩
      · intro p' pr' hp
        by_cases e : p' = p
        · subst e
          simp only [upd_same, Option.some.injEq] at hp; subst hp
          exact I.pub p' pr hpr
        · simp only [upd_other _ _ e] at hp; exact I.pub p' pr' hp
      · intro p' hp
        by_cases e : p' = p
        · subst e; simp at hp
        · simp only [upd_other _ _ e] at hp; exact I.nopub p' hp
      · intro d r p' hr hp
        obtain ⟨pr', h5, h6⟩ := I.link d r p' hr hp
        by_cases e : p' = p
        · subst e
          rw [hpr] at h5; simp only [Option.some.injEq] at h5; subst h5
          exact ⟨_, upd_same _ _ _, h6⟩
        · exact ⟨pr', by simp [upd_other _ _ e, h5], h6⟩
    · simp at h
  | forgetCopies p =>
    simp only [next] at h
    split at h
    · rename_i pr hpr
      simp only [guard_eq_some] at h; obtain ⟨hg, rfl⟩ := h
      refine ⟨I.cap, I.row, I.norow, ?_, ?_, ?_⟩
      · intro p' pr' hp
        by_cases e : p' = p
        · subst e
          simp only [upd_same, Option.some.injEq] at hp; subst hp
          exact I.pub p' pr hpr
        · simp only [upd_other _ _ e] at hp; exact I.pub p' pr' hp
      · intro p' hp
        by_cases e : p' = p
        · subst e; simp at hp
        · simp only [upd_other _ _ e] at hp; exact I.nopub p' hp
      · intro d r p' hr hp
        obtain ⟨pr', h5, h6⟩ := I.link d r p' hr hp
        by_cases e : p' = p
        · subst e
          rw [hpr] at h5; simp only [Option.some.injEq] at h5; subst h5
          exact ⟨_, upd_same _ _ _, h6⟩
        · exact ⟨pr', by simp [upd_other _ _ e, h5], h6⟩
    · simp at h
  | refundPubs ps =>
    simp only [next, guard_eq_some] at h; obtain ⟨⟨hnd, hdue⟩, rfl⟩ := h
    have hd : ∀ p, p ∈ ps → ∃ pr, s.pubs p = some pr ∧ pr.refunded = false ∧
        ∀ d, d ∈ pr.copyIds → ∀ r, s.rows d = some r → givenBack r.status = true := by
      intro p hp
      simp only [List.all_eq_true] at hdue
      have h1 := hdue p hp
      unfold due at h1
      cases hpr : s.pubs p with
      | none => simp [hpr] at h1
      | some pr =>
        simp [hpr, Cfg.real] at h1
        refine ⟨pr, rfl, h1.1.1.1.1.1, ?_⟩
        intro d hd r hr
        have := h1.2 d hd
        simpa [hr] using this
    refine ⟨?_, I.row, I.norow, ?_, ?_, ?_⟩
    · intro A b bal hb
      exact good_giveMap cal _ s.now (I.cap A) b bal (by simpa [refundOut, Cfg.real] using hb)
    · intro p pr' hp'
      by_cases hp : p ∈ ps
      · obtain ⟨pr, hpr, hnr, hall⟩ := hd p hp
        simp [refundOut, hp, hpr] at hp'; subst hp'
        obtain ⟨a1, a2⟩ := I.pub p pr hpr
        refine ⟨by simp [refundOut, hp, a1, hnr], fun _ => hall, a2.2⟩
      · simp [refundOut, hp] at hp'
        simpa [refundOut, hp] using I.pub p pr' hp'
    · intro p hp'
      by_cases hp : p ∈ ps
      · obtain ⟨pr, hpr, _⟩ := hd p hp
        simp [refundOut, hp, hpr] at hp'
      · simp [refundOut, hp] at hp'
        simpa [refundOut, hp] using I.nopub p hp'
    · intro d r p hr hpub
      obtain ⟨pr, h5, h6⟩ := I.link d r p hr hpub
      by_cases hp : p ∈ ps
      · exact ⟨{ pr with refunded := true }, by simp [refundOut, hp, h5], h6⟩
      · exact ⟨pr, by simp [refundOut, hp, h5], h6⟩

theorem inv {cal : Cal} {s : State} (h : Reach (.real cal) s) : Inv s := by
  induction h with
  | init => exact inv_init
  | step a _ hn ih => exact inv_step ih hn

/-! ## P-35: the charge and the job together -/

/-- A take that went through took exactly the amount, `times` over, from each balance named that exists, and the
balance held it. -/
theorem takeAll_exact {cal : Cal} {bs bs' : BName → Option Bal} {l : Spend} {times now : Nat} {skip : Bool}
    (h : takeAll cal bs l times now skip = some bs') {n : BName} {a : Int} {b : Bal}
    (hl : l.lookup n = some a) (hb : bs n = some b) :
    ∃ b', bs' n = some b' ∧ b'.amount = (b.asOf cal now).1 - a * (times : Int) ∧
      a * (times : Int) ≤ (b.asOf cal now).1 := by
  unfold takeAll at h
  split at h
  · rename_i hc
    simp only [Option.some.injEq] at h
    subst h
    have hm := lookup_mem hl
    simp only [canTake, List.all_eq_true] at hc
    have h1 := hc _ hm
    simp only [hb] at h1
    cases ht : takeRow cal b (a * (times : Int)) now with
    | none => simp [ht] at h1
    | some b' =>
      have hk : b'.amount = (b.asOf cal now).1 - a * (times : Int) ∧ a * (times : Int) ≤ (b.asOf cal now).1 := by
        unfold takeRow at ht
        split at ht
        · simp at ht
        · split at ht
          · simp at ht
          · rename_i h2 h3
            simp only [Option.some.injEq] at ht
            subst ht
            exact ⟨rfl, Int.not_lt.mp h3⟩
      exact ⟨b', by simp [hl, hb, ht], hk⟩
  · simp at h

/-- A name with no balance is passed over, and a balance not named is not touched. -/
theorem takeAll_others {cal : Cal} {bs bs' : BName → Option Bal} {l : Spend} {times now : Nat} {skip : Bool}
    (h : takeAll cal bs l times now skip = some bs') (n : BName) (hn : bs n = none ∨ l.lookup n = none) :
    bs' n = bs n := by
  rcases takeAll_row h n with e | ⟨a, b, b', hlk, hb, _, _⟩
  · exact e
  · rcases hn with e | e
    · rw [e] at hb; simp at hb
    · rw [e] at hlk; simp at hlk

/-- **P-35, a send.** Whatever stops it and whatever it answers, a send did neither or both. Neither: the state is
exactly as it was, and the answer is not "done". Both: the spend was taken once for each job, all of it or the call
would have been refused; every job is there, waiting, holding what it took; and the key is remembered. Only the
sender's balances change. -/
theorem p35_send (cal : Cal) (s : State) (A : App) (ds : List Did) (spend : Spend) (key : Option Key) (full : Bool)
    (stop : Stop) :
    ((sendOut (.real cal) s A ds spend key full stop).2 = s ∧ (sendOut (.real cal) s A ds spend key full stop).1 ≠ .done) ∨
    (∃ bs, takeAll cal (s.bals A) spend ds.length s.now true = some bs ∧
      (sendOut (.real cal) s A ds spend key full stop).2.bals = upd s.bals A bs ∧
      (∀ d, d ∈ ds → (sendOut (.real cal) s A ds spend key full stop).2.rows d =
        some ⟨true, A, none, .pending, share (s.bals A) spend, false⟩) ∧
      (∀ d, d ∉ ds → (sendOut (.real cal) s A ds spend key full stop).2.rows d = s.rows d) ∧
      (∀ k, key = some k → remembered (sendOut (.real cal) s A ds spend key full stop).2 A (some k) = true) ∧
      ((sendOut (.real cal) s A ds spend key full stop).1 = .done ∨
        (sendOut (.real cal) s A ds spend key full stop).1 = .unreachable)) := by
  unfold sendOut
  by_cases h1 : remembered s A key = true
  · left; simp [h1]
  by_cases h2 : stop = .before
  · left; simp [h1, h2]
  by_cases h3 : full = true
  · left; simp [h1, h2, h3]
  cases h4 : takeAll cal (s.bals A) spend ds.length s.now true with
  | none => left; simp [h1, h2, h3, h4, Cfg.real]
  | some bs =>
    by_cases h5 : stop = .afterTake
    · left; simp [h1, h2, h3, h4, h5, Cfg.real]
    · right
      refine ⟨bs, rfl, ?_, ?_, ?_, ?_, ?_⟩
      · simp [h1, h2, h3, h4, h5, Cfg.real]
      · intro d hd; simp [h1, h2, h3, h4, h5, Cfg.real, hd]
      · intro d hd; simp [h1, h2, h3, h4, h5, Cfg.real, hd]
      · intro k hk; subst hk
        have h1' : s.keyed A k = false := by simpa [remembered] using h1
        simp [h1', h2, h3, h4, h5, Cfg.real, remembered, remember]
      · by_cases h6 : stop = .lost <;> simp [h1, h2, h3, h4, h5, Cfg.real, h6]

/-- **P-35, a send that is refused.** A send answered "the first answer again" (the key), 429 (a full queue) or 402
(a short balance) changed nothing. -/
theorem p35_refused_send (cal : Cal) (s : State) (A : App) (ds : List Did) (spend : Spend) (key : Option Key)
    (full : Bool) (stop : Stop)
    (h : (sendOut (.real cal) s A ds spend key full stop).1 = .first ∨
         (sendOut (.real cal) s A ds spend key full stop).1 = .full ∨
         (sendOut (.real cal) s A ds spend key full stop).1 = .short) :
    (sendOut (.real cal) s A ds spend key full stop).2 = s := by
  rcases p35_send cal s A ds spend key full stop with ⟨e, _⟩ | ⟨_, _, _, _, _, _, e⟩
  · exact e
  · rcases e with e | e <;> rw [e] at h <;> simp at h

/-- **P-35, the same key again.** A send or a publish under a key that is remembered answers the first answer and
changes nothing. -/
theorem p35_key_again (c : Cfg) (s : State) (A : App) (ds : List Did) (spend : Spend) (key : Option Key) (full : Bool)
    (stop : Stop) (p : Pub) (h : remembered s A key = true) :
    sendOut c s A ds spend key full stop = (.first, s) ∧ publishOut c s A p ds spend key stop = (.first, s) := by
  simp [sendOut, publishOut, h]

/-- **P-35, a publish.** Neither or both, as a send. Both: the publication and every copy are there, the copies
holding nothing of their own; and the spend was taken once if a copy was made, and not at all if none was. -/
theorem p35_publish (cal : Cal) (s : State) (A : App) (p : Pub) (ds : List Did) (spend : Spend) (key : Option Key)
    (stop : Stop) :
    ((publishOut (.real cal) s A p ds spend key stop).2 = s ∧ (publishOut (.real cal) s A p ds spend key stop).1 ≠ .done) ∨
    (∃ bs, (if ds.isEmpty then some (s.bals A) else takeAll cal (s.bals A) spend 1 s.now true) = some bs ∧
      (publishOut (.real cal) s A p ds spend key stop).2.bals = upd s.bals A bs ∧
      (∀ d, d ∈ ds → (publishOut (.real cal) s A p ds spend key stop).2.rows d =
        some ⟨false, A, some p, .pending, [], false⟩) ∧
      (∀ d, d ∉ ds → (publishOut (.real cal) s A p ds spend key stop).2.rows d = s.rows d) ∧
      (publishOut (.real cal) s A p ds spend key stop).2.pubs p =
        some ⟨A, ds, if ds.isEmpty then [] else share (s.bals A) spend, false, false, true⟩ ∧
      (∀ k, key = some k → remembered (publishOut (.real cal) s A p ds spend key stop).2 A (some k) = true) ∧
      ((publishOut (.real cal) s A p ds spend key stop).1 = .done ∨
        (publishOut (.real cal) s A p ds spend key stop).1 = .unreachable)) := by
  unfold publishOut
  by_cases h1 : remembered s A key = true
  · left; simp [h1]
  by_cases h2 : stop = .before
  · left; simp [h1, h2]
  cases h4 : (if ds = [] then some (s.bals A) else takeAll cal (s.bals A) spend 1 s.now true) with
  | none => left; simp [h1, h2, h4, Cfg.real]
  | some bs =>
    by_cases h5 : stop = .afterTake
    · left; simp [h1, h2, h4, h5, Cfg.real]
    · right
      refine ⟨bs, by simpa using h4, ?_, ?_, ?_, ?_, ?_, ?_⟩
      · simp [h1, h2, h4, h5, Cfg.real]
      · intro d hd; simp [h1, h2, h4, h5, Cfg.real, hd]
      · intro d hd; simp [h1, h2, h4, h5, Cfg.real, hd]
      · simp [h1, h2, h4, h5, Cfg.real]
      · intro k hk; subst hk
        have h1' : s.keyed A k = false := by simpa [remembered] using h1
        simp [h1', h2, h4, h5, Cfg.real, remembered, remember]
      · by_cases h6 : stop = .lost <;> simp [h1, h2, h4, h5, Cfg.real, h6]

/-- **P-35, a publish that makes no copy** takes nothing, and a short balance does not refuse it: no balance of
anyone changes, whatever the spend. -/
theorem p35_publish_no_copy (cal : Cal) (s : State) (A : App) (p : Pub) (spend : Spend) (key : Option Key) (stop : Stop) :
    ∀ A' b, (publishOut (.real cal) s A p [] spend key stop).2.bals A' b = s.bals A' b := by
  intro A' b
  unfold publishOut
  by_cases h1 : remembered s A key = true
  · simp [h1]
  by_cases h2 : stop = .before
  · simp [h1, h2]
  by_cases h5 : stop = .afterTake
  · simp [h1, h2, h5, Cfg.real]
  · by_cases e : A' = A
    · subst e; simp [h1, h2, h5]
    · simp [h1, h2, h5, upd_other _ _ e]

/-! ## P-36: what is given back -/

/-- **P-36, at most once.** No delivery and no publication is ever given back twice. -/
theorem p36_at_most_once {cal : Cal} {s : State} (h : Reach (.real cal) s) (d : Did) (p : Pub) :
    s.gave d ≤ 1 ∧ s.pgave p ≤ 1 := by
  have I := inv h
  refine ⟨?_, ?_⟩
  · cases hr : s.rows d with
    | none => rw [I.norow d hr]; omega
    | some r => rw [(I.row d r hr).2.1]; split <;> omega
  · cases hp : s.pubs p with
    | none => rw [I.nopub p hp]; omega
    | some pr => rw [(I.pub p pr hp).1]; split <;> omega

/-- **P-36, a job.** A delivery was given back, once, exactly when it is a job that spent something and is failed,
expired or cancelled. So one that is delivered, waiting or in flight (a retry, an attempt not made) was given
nothing back, and nor was an event's copy, whatever became of it. -/
theorem p36_job {cal : Cal} {s : State} (h : Reach (.real cal) s) {d : Did} {r : Row} (hr : s.rows d = some r) :
    (s.gave d = 1 ↔ (r.job = true ∧ r.spent ≠ [] ∧ givenBack r.status = true)) ∧
    (s.gave d = 0 ↔ ¬(r.job = true ∧ r.spent ≠ [] ∧ givenBack r.status = true)) := by
  obtain ⟨a1, a2, _⟩ := (inv h).row d r hr
  rw [a2, a1]
  cases r.job <;> cases hg : givenBack r.status <;> cases he : r.spent.isEmpty <;> simp_all

/-- **P-36, in the same transaction.** The step that makes jobs failed, expired or cancelled is the step that gives
back what each of them spent: after it, each that spent something has been given back once. -/
theorem p36_same_transaction {cal : Cal} {s s' : State} {ds : List Did} {st : Status} {refund : Bool}
    (h : Reach (.real cal) s) (hn : next (.real cal) s (.final ds st refund) = some s')
    {d : Did} {r : Row} (hd : d ∈ ds) (hr : s.rows d = some r) (hj : r.job = true) (hs : r.spent ≠ []) :
    s.gave d = 0 ∧ s'.gave d = 1 := by
  have h' : Reach (.real cal) s' := Reach.step _ h hn
  simp only [next, guard_eq_some] at hn
  obtain ⟨⟨_, hst, hfrom, _⟩, rfl⟩ := hn
  have hfrom' : givenBack r.status = false := by
    simp only [List.all_eq_true] at hfrom
    have h1 := hfrom d hd
    simp [hr] at h1
    split at h1 <;> simp [h1, givenBack]
  refine ⟨((p36_job h hr).2).mpr (by simp [hfrom']), ?_⟩
  have hx : ∃ r', (finalOut (Cfg.real cal) s ds st refund).rows d = some r' ∧ r'.job = r.job ∧ r'.spent = r.spent ∧
      r'.status = st := by
    simp [finalOut, hd, hr]
  obtain ⟨r', h1, h2, h3, h4⟩ := hx
  exact ((p36_job h' h1).1).mpr ⟨h2 ▸ hj, h3 ▸ hs, h4 ▸ hst⟩

/-- **P-36, a publish.** A publication that was given back has every copy failed, expired or cancelled: none is
waiting, in flight or delivered. -/
theorem p36_publish {cal : Cal} {s : State} (h : Reach (.real cal) s) {p : Pub} {pr : PubRow} (hp : s.pubs p = some pr)
    (hg : s.pgave p = 1) : ∀ d, d ∈ pr.copyIds → ∃ r, s.rows d = some r ∧ givenBack r.status = true := by
  obtain ⟨a1, a2, a3⟩ := (inv h).pub p pr hp
  have hrf : pr.refunded = true := by
    cases hx : pr.refunded with
    | true => rfl
    | false => rw [hx] at a1; simp at a1; omega
  intro d hd
  obtain ⟨r, hr, _⟩ := a3 d hd
  exact ⟨r, hr, a2 hrf d hd r hr⟩

/-- **P-36, by name.** What a give-back does to one balance of a name: nothing when there is none (the refund is
dropped), and otherwise the balance that is there now gets it, up to its capacity. -/
theorem p36_by_name (cal : Cal) (bs : BName → Option Bal) (m : BName → Option Int) (now : Nat) (n : BName) :
    (bs n = none → giveMap true cal bs m now n = none) ∧
    (∀ b a, bs n = some b → m n = some a → giveMap true cal bs m now n = some (giveRow true cal b a now)) ∧
    (m n = none → giveMap true cal bs m now n = bs n) := by
  refine ⟨?_, ?_, ?_⟩
  · intro h; unfold giveMap; cases m n <;> simp [h]
  · intro b a hb hm; simp [giveMap, hb, hm]
  · intro h; simp [giveMap, h]

/-! ## P-37: the bounds of a balance -/

/-- **P-37, never above its capacity.** In every reachable state, every balance holds at most its capacity. -/
theorem p37_never_above {cal : Cal} {s : State} (h : Reach (.real cal) s) {A : App} {b : BName} {bal : Bal}
    (hb : s.bals A b = some bal) : bal.amount ≤ bal.capacity ∧ 1 ≤ bal.capacity :=
  ⟨((inv h).cap A b bal hb).2, ((inv h).cap A b bal hb).1⟩

/-- Every amount a row or a publication holds as spent is 1 or more. -/
structure Pos (s : State) : Prop where
  rows : ∀ d r, s.rows d = some r → amountsOk r.spent = true
  pubs : ∀ p pr, s.pubs p = some pr → amountsOk pr.spent = true

theorem amountsOk_share (bs : BName → Option Bal) {l : Spend} (h : amountsOk l = true) : amountsOk (share bs l) = true := by
  simp only [amountsOk, share, List.all_eq_true] at *
  intro e he
  exact h e (List.mem_filter.mp he).1

theorem pos_step {c : Cfg} {s s' : State} {a : Act} (P : Pos s) (h : next c s a = some s') : Pos s' := by
  cases a with
  | tick dt => simp only [next, Option.some.injEq] at h; subst h; exact ⟨P.rows, P.pubs⟩
  | clearKey A k => simp only [next, Option.some.injEq] at h; subst h; exact ⟨P.rows, P.pubs⟩
  | create A b cap r start => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact ⟨P.rows, P.pubs⟩
  | delete A b => simp only [next, Option.some.injEq] at h; subst h; exact ⟨P.rows, P.pubs⟩
  | take A l => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; split <;> exact ⟨P.rows, P.pubs⟩
  | give A l => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; split <;> exact ⟨P.rows, P.pubs⟩
  | charge A l => simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; split <;> exact ⟨P.rows, P.pubs⟩
  | pace R b => simp only [next, Option.some.injEq] at h; subst h; split <;> exact ⟨P.rows, P.pubs⟩
  | send A ds spend key full stop =>
    simp only [next, guard_eq_some] at h; obtain ⟨⟨_, _, _, hl⟩, rfl⟩ := h
    unfold sendOut
    split; · exact P
    split; · exact P
    split; · exact P
    split
    · exact P
    · split
      · split <;> exact ⟨P.rows, P.pubs⟩
      · refine ⟨?_, P.pubs⟩
        intro d r hr
        by_cases hd : d ∈ ds
        · simp [hd] at hr; subst hr; exact amountsOk_share _ hl
        · simp [hd] at hr; exact P.rows d r hr
  | publish A p ds spend key stop =>
    simp only [next, guard_eq_some] at h; obtain ⟨⟨_, _, _, hl⟩, rfl⟩ := h
    unfold publishOut
    split; · exact P
    split; · exact P
    split
    · exact P
    · split
      · split <;> exact ⟨P.rows, P.pubs⟩
      · refine ⟨?_, ?_⟩
        · intro d r hr
          by_cases hd : d ∈ ds
          · simp [hd] at hr; subst hr; simp [amountsOk]
          · simp [hd] at hr; exact P.rows d r hr
        · intro p' pr hp
          by_cases e : p' = p
          · subst e
            simp only [upd_same, Option.some.injEq] at hp; subst hp
            simp only
            split
            · simp [amountsOk]
            · exact amountsOk_share _ hl
          · simp only [upd_other _ _ e] at hp; exact P.pubs p' pr hp
  | claim d =>
    simp only [next] at h
    split at h
    · rename_i r hr
      simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      refine ⟨?_, P.pubs⟩
      intro d' r' hr'
      by_cases e : d' = d
      · subst e; simp [setRow] at hr'; subst hr'; exact P.rows d' r hr
      · simp [setRow, upd_other _ _ e] at hr'; exact P.rows d' r' hr'
    · simp at h
  | back d =>
    simp only [next] at h
    split at h
    · rename_i r hr
      simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      refine ⟨?_, P.pubs⟩
      intro d' r' hr'
      by_cases e : d' = d
      · subst e; simp [setRow] at hr'; subst hr'; exact P.rows d' r hr
      · simp [setRow, upd_other _ _ e] at hr'; exact P.rows d' r' hr'
    · simp at h
  | delivered d =>
    simp only [next] at h
    split at h
    · rename_i r hr
      simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      refine ⟨?_, P.pubs⟩
      intro d' r' hr'
      by_cases e : d' = d
      · subst e; simp [setRow] at hr'; subst hr'; exact P.rows d' r hr
      · simp [setRow, upd_other _ _ e] at hr'; exact P.rows d' r' hr'
    · simp at h
  | final ds st refund =>
    simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
    refine ⟨?_, P.pubs⟩
    intro d r' hr'
    by_cases hd : d ∈ ds
    · cases hr : s.rows d with
      | none => simp [finalOut, hd, hr] at hr'
      | some r => simp [finalOut, hd, hr] at hr'; subst hr'; exact P.rows d r hr
    · simp [finalOut, hd] at hr'; exact P.rows d r' hr'
  | settle p =>
    simp only [next] at h
    split at h
    · rename_i pr hpr
      simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      refine ⟨P.rows, ?_⟩
      intro p' pr' hp
      by_cases e : p' = p
      · subst e; simp only [upd_same, Option.some.injEq] at hp; subst hp; exact P.pubs p' pr hpr
      · simp only [upd_other _ _ e] at hp; exact P.pubs p' pr' hp
    · simp at h
  | forgetCopies p =>
    simp only [next] at h
    split at h
    · rename_i pr hpr
      simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
      refine ⟨P.rows, ?_⟩
      intro p' pr' hp
      by_cases e : p' = p
      · subst e; simp only [upd_same, Option.some.injEq] at hp; subst hp; exact P.pubs p' pr hpr
      · simp only [upd_other _ _ e] at hp; exact P.pubs p' pr' hp
    · simp at h
  | refundPubs ps =>
    simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
    refine ⟨P.rows, ?_⟩
    intro p pr' hp'
    by_cases hp : p ∈ ps
    · cases hpr : s.pubs p with
      | none => simp [refundOut, hp, hpr] at hp'
      | some pr => simp [refundOut, hp, hpr] at hp'; subst hp'; exact P.pubs p pr hpr
    · simp [refundOut, hp] at hp'; exact P.pubs p pr' hp'

theorem pos {c : Cfg} {s : State} (h : Reach c s) : Pos s := by
  induction h with
  | init => constructor <;> simp [init]
  | step a _ hn ih => exact pos_step ih hn

theorem addUp_nonneg (xs : List (Option Int)) (hx : ∀ x v, x ∈ xs → x = some v → 0 ≤ v) :
    ∀ v, addUp xs = some v → 0 ≤ v := by
  have aux : ∀ (ys : List (Option Int)) (acc : Option Int), (∀ v, acc = some v → 0 ≤ v) →
      (∀ x v, x ∈ ys → x = some v → 0 ≤ v) →
      ∀ v, ys.foldl (fun acc x => match x with | some v => some (acc.getD 0 + v) | none => acc) acc = some v → 0 ≤ v := by
    intro ys
    induction ys with
    | nil => intro acc ha _ v hv; exact ha v (by simpa using hv)
    | cons y ys ih =>
      intro acc ha hy v hv
      simp only [List.foldl_cons] at hv
      refine ih _ ?_ (fun x v hx' => hy x v (List.mem_cons_of_mem _ hx')) v hv
      intro w hw
      cases y with
      | none => exact ha w (by simpa using hw)
      | some u =>
        have hu := hy (some u) u (by simp) rfl
        simp only [Option.some.injEq] at hw
        subst hw
        cases acc with
        | none => simpa using hu
        | some a0 => have := ha a0 rfl; simp only [Option.getD_some]; omega
  exact aux xs none (by simp) hx

/-- After the step, a balance that is below zero was there before, and no higher. -/
def NoLower (bs bs' : BName → Option Bal) : Prop :=
  ∀ b bal', bs' b = some bal' → bal'.amount < 0 → ∃ bal, bs b = some bal ∧ bal.amount ≤ bal'.amount

theorem noLower_refl (bs : BName → Option Bal) : NoLower bs bs := fun b bal' h _ => ⟨bal', h, Int.le_refl _⟩

theorem noLower_takeAll {cal : Cal} {bs bs' : BName → Option Bal} {l : Spend} {times now : Nat} {skip : Bool}
    (hb : ∀ n b, bs n = some b → Good b) (hl : amountsOk l = true) (h : takeAll cal bs l times now skip = some bs') :
    NoLower bs bs' := by
  intro n bal' hn hneg
  rcases takeAll_row h n with e | ⟨a, b0, b1, hlk, hb0, ht, hb1⟩
  · exact ⟨bal', e ▸ hn, Int.le_refl _⟩
  · rw [hb1] at hn
    simp only [Option.some.injEq] at hn
    subst hn
    have ha := amount_pos hl hlk
    have := (take_bounds (hb n b0 hb0) (Int.mul_nonneg (by omega) (Int.natCast_nonneg _)) ht).2.1
    omega

theorem noLower_giveMap (cal : Cal) {bs : BName → Option Bal} (m : BName → Option Int) (now : Nat)
    (hb : ∀ n b, bs n = some b → Good b) (hm : ∀ n a, m n = some a → 0 ≤ a) :
    NoLower bs (giveMap true cal bs m now) := by
  intro n bal' hn hneg
  unfold giveMap at hn
  cases hmn : m n with
  | none => simp [hmn] at hn; exact ⟨bal', hn, Int.le_refl _⟩
  | some a =>
    cases hb0 : bs n with
    | none => simp [hmn, hb0] at hn
    | some b0 =>
      simp [hmn, hb0] at hn
      subst hn
      refine ⟨b0, rfl, ?_⟩
      have hg := hb n b0 hb0
      have hr := refilled_le cal b0.refill b0.clock now hg.2
      have ha := hm n a hmn
      unfold giveRow Bal.asOf Good at *
      simp only [ite_true] at hneg ⊢
      omega

theorem noLower_upd {bals : App → BName → Option Bal} {A : App} {bs : BName → Option Bal}
    (h : NoLower (bals A) bs) : ∀ A', NoLower (bals A') (upd bals A bs A') := by
  intro A'
  by_cases e : A' = A
  · subst e; rw [upd_same]; exact h
  · rw [upd_other _ _ e]; exact noLower_refl _

/-- **P-37, below zero only by `charge`.** Take any step that is not a `charge`: a refill, a take, a give, a create,
a delete, a send, a publish, a paced attempt, a refund of jobs or of publications, or anything else. A balance
that is below zero after it was below zero before it, at that amount or lower. So a balance is never taken below
zero, or further below, by anything but a `charge`. -/
theorem p37_below_zero_only_by_charge {cal : Cal} {s s' : State} {a : Act} (hR : Reach (.real cal) s)
    (h : next (.real cal) s a = some s') (hc : ∀ A l, a ≠ .charge A l) : ∀ A, NoLower (s.bals A) (s'.bals A) := by
  have I := inv hR
  have P := pos hR
  cases a with
  | tick dt => simp only [next, Option.some.injEq] at h; subst h; exact fun A => noLower_refl _
  | clearKey A k => simp only [next, Option.some.injEq] at h; subst h; exact fun A => noLower_refl _
  | charge A l => exact absurd rfl (hc A l)
  | create A b cap r start =>
    simp only [next, guard_eq_some, Cfg.real] at h; obtain ⟨⟨hcap, hstart⟩, rfl⟩ := h
    refine noLower_upd ?_
    intro b' bal' hb' hneg
    by_cases e : b' = b
    · subst e
      rw [upd_same] at hb'; simp only [Option.some.injEq] at hb'; subst hb'
      cases hold : s.bals A b' with
      | none =>
        rw [hold] at hneg
        cases start with
        | none => simp [createRow] at hneg; omega
        | some x => simp [createRow] at hneg; simp at hstart; omega
      | some b0 =>
        refine ⟨b0, rfl, ?_⟩
        rw [hold] at hneg
        have hg := I.cap A b' b0 hold
        have hr := refilled_le cal b0.refill b0.clock s.now hg.2
        by_cases hd : b0.capacity = cap ∧ b0.refill = r
        · obtain ⟨rfl, rfl⟩ := hd; rw [create_same]; exact Int.le_refl _
        · rw [(create_differs cal b0 cap r start s.now hd).1] at hneg ⊢
          unfold Bal.asOf at *
          omega
    · rw [upd_other _ _ e] at hb'; exact ⟨bal', hb', Int.le_refl _⟩
  | delete A b =>
    simp only [next, Option.some.injEq] at h; subst h
    refine noLower_upd ?_
    intro b' bal' hb' hneg
    by_cases e : b' = b
    · subst e; simp at hb'
    · rw [upd_other _ _ e] at hb'; exact ⟨bal', hb', Int.le_refl _⟩
  | take A l =>
    simp only [next, guard_eq_some, Cfg.real] at h; obtain ⟨hl, rfl⟩ := h
    cases ht : takeAll cal (s.bals A) l 1 s.now false with
    | none => exact fun A => noLower_refl _
    | some bs => exact noLower_upd (noLower_takeAll (I.cap A) hl ht)
  | give A l =>
    simp only [next, guard_eq_some, Cfg.real] at h; obtain ⟨hl, rfl⟩ := h
    cases ht : giveAll true cal (s.bals A) l s.now with
    | none => exact fun A => noLower_refl _
    | some bs =>
      refine noLower_upd ?_
      unfold giveAll at ht
      split at ht
      · simp only [Option.some.injEq] at ht; subst ht
        exact noLower_giveMap cal _ s.now (I.cap A) (fun n a hn => by have := amount_pos hl hn; omega)
      · simp at ht
  | pace R b =>
    simp only [next, Option.some.injEq, Cfg.real] at h; subst h
    cases ht : takeAll cal (s.bals R) [(b, 1)] 1 s.now true with
    | none => exact fun A => noLower_refl _
    | some bs => exact noLower_upd (noLower_takeAll (I.cap R) (by simp [amountsOk]) ht)
  | send A ds spend key full stop =>
    simp only [next, guard_eq_some] at h; obtain ⟨⟨_, _, _, hl⟩, rfl⟩ := h
    rcases p35_send cal s A ds spend key full stop with ⟨e, _⟩ | ⟨bs, ht, e, _⟩
    · rw [e]; exact fun A => noLower_refl _
    · rw [e]; exact noLower_upd (noLower_takeAll (I.cap A) hl ht)
  | publish A p ds spend key stop =>
    simp only [next, guard_eq_some] at h; obtain ⟨⟨_, _, _, hl⟩, rfl⟩ := h
    rcases p35_publish cal s A p ds spend key stop with ⟨e, _⟩ | ⟨bs, ht, e, _⟩
    · rw [e]; exact fun A => noLower_refl _
    · rw [e]
      refine noLower_upd ?_
      split at ht
      · simp only [Option.some.injEq] at ht; subst ht; exact noLower_refl _
      · exact noLower_takeAll (I.cap A) hl ht
  | claim d =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact fun A => noLower_refl _
    · simp at h
  | back d =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact fun A => noLower_refl _
    · simp at h
  | delivered d =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact fun A => noLower_refl _
    · simp at h
  | settle p =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact fun A => noLower_refl _
    · simp at h
  | forgetCopies p =>
    simp only [next] at h
    split at h
    · simp only [guard_eq_some] at h; obtain ⟨_, rfl⟩ := h; exact fun A => noLower_refl _
    · simp at h
  | final ds st refund =>
    simp only [next, guard_eq_some] at h; obtain ⟨⟨_, _, _, href⟩, rfl⟩ := h
    have href' : refund = true := by simpa [Cfg.real] using href
    subst href'
    intro A
    have e : (finalOut (Cfg.real cal) s ds st true).bals A = giveMap true cal (s.bals A) (owedRows s.rows ds A) s.now := by
      simp [finalOut, Cfg.real]
    rw [e]
    refine noLower_giveMap cal _ s.now (I.cap A) ?_
    intro n v hv
    refine addUp_nonneg _ ?_ v hv
    intro x w hx hw
    subst hw
    simp only [List.mem_map] at hx
    obtain ⟨d, _, hd⟩ := hx
    cases hr : s.rows d with
    | none => simp [hr] at hd
    | some r =>
      simp [hr, owes] at hd
      have := amount_pos (P.rows d r hr) hd.2
      omega
  | refundPubs ps =>
    simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
    intro A
    have e : (refundOut (Cfg.real cal) s ps).bals A = giveMap true cal (s.bals A) (owedPubs s.pubs ps A) s.now := by
      simp [refundOut, Cfg.real]
    rw [e]
    refine noLower_giveMap cal _ s.now (I.cap A) ?_
    intro n v hv
    refine addUp_nonneg _ ?_ v hv
    intro x w hx hw
    subst hw
    simp only [List.mem_map] at hx
    obtain ⟨p, _, hd⟩ := hx
    cases hr : s.pubs p with
    | none => simp [hr] at hd
    | some pr =>
      simp [hr] at hd
      have := amount_pos (P.pubs p pr hr) hd.2
      omega

/-- **P-37, only a charge of the app itself.** A `charge` changes the balances of the app it names and no other. -/
theorem p37_charge_own {cal : Cal} {s s' : State} {A : App} {l : Spend}
    (h : next (.real cal) s (.charge A l) = some s') (A' : App) (hA : A' ≠ A) : s'.bals A' = s.bals A' := by
  simp only [next, guard_eq_some] at h; obtain ⟨_, rfl⟩ := h
  split
  · simp [upd_other _ _ hA]
  · rfl

/-! ## Example runs

Each is a sequence of steps the model takes, so the theorems above are about states that are reached. App 1 sends and
publishes; its balance 0 has capacity 5 and no refill unless said. -/

def cal0 : Cal := fun _ _ => 0
/-- A calendar whose boundary is always now: every tick passes one. -/
def calNow : Cal := fun _ now => now
def nv : Refill := ⟨.never, 0, 1⟩
def daily : Refill := ⟨.daily, 0, 1⟩
def c0 : Cfg := .real cal0

/-- The amount of a balance, or none when there is no such balance. -/
def amt (s : State) (A : App) (b : BName) : Option Int := (s.bals A b).map (·.amount)

def paid : List Act := [.create 1 0 5 nv none, .send 1 [10] [(0, 2)] none false .commit]

/-- **P-35.** A paid send: 2 are taken and the job waits, holding them. -/
theorem run_paid_send : ∃ s, Reach c0 s ∧
    (amt s 1 0 == some 3 && (s.rows 10).any (fun r => r.status == .pending && r.spent == [(0, 2)])) = true :=
  witness c0 paid _ (by decide)

/-- **P-35.** Three targets are charged three times. -/
theorem run_three_targets : ∃ s, Reach c0 s ∧
    (amt s 1 0 == some 2 && (s.rows 10).isSome && (s.rows 11).isSome && (s.rows 12).isSome) = true :=
  witness c0 [.create 1 0 5 nv none, .send 1 [10, 11, 12] [(0, 1)] none false .commit] _ (by decide)

/-- **P-35, 402.** Three targets at 2 each from 5: refused, nothing taken, nothing queued. -/
theorem run_short : ∃ s, Reach c0 s ∧
    (amt s 1 0 == some 5 && (s.rows 10).isNone && (s.rows 11).isNone && (s.rows 12).isNone &&
      (sendOut c0 s 1 [10, 11, 12] [(0, 2)] none false .commit).1 == .short) = true :=
  witness c0 [.create 1 0 5 nv none, .send 1 [10, 11, 12] [(0, 2)] none false .commit] _ (by decide)

/-- **P-35, a balance that does not exist** is passed over: the job is queued, and holds nothing. -/
theorem run_missing_balance : ∃ s, Reach c0 s ∧
    ((s.rows 10).any (fun r => r.status == .cancelled && r.spent == [] && !r.refunded) && s.gave 10 == 0) = true :=
  witness c0 [.send 1 [10] [(0, 2)] none false .commit, .final [10] .cancelled true] _ (by decide)

/-- **P-35, 503 with a key.** The answer to the commit is lost; the same key again queues and takes nothing more. -/
theorem run_key_again : ∃ s, Reach c0 s ∧ (amt s 1 0 == some 3 && (s.rows 10).isSome && (s.rows 11).isNone) = true :=
  witness c0 [.create 1 0 5 nv none, .send 1 [10] [(0, 2)] (some 7) false .lost,
    .send 1 [11] [(0, 2)] (some 7) false .commit] _ (by decide)

/-- **P-35, 503 without a key.** Sent again, it queues and charges a second time. -/
theorem run_no_key_twice : ∃ s, Reach c0 s ∧ (amt s 1 0 == some 1 && (s.rows 10).isSome && (s.rows 11).isSome) = true :=
  witness c0 [.create 1 0 5 nv none, .send 1 [10] [(0, 2)] none false .lost,
    .send 1 [11] [(0, 2)] none false .commit] _ (by decide)

/-- **P-35.** A send that stops after the take and before the commit took nothing. -/
theorem run_stop_after_take : ∃ s, Reach c0 s ∧ (amt s 1 0 == some 5 && (s.rows 10).isNone) = true :=
  witness c0 [.create 1 0 5 nv none, .send 1 [10] [(0, 2)] none false .afterTake] _ (by decide)

/-- **P-35.** A publish with no copy takes nothing, and a short balance does not refuse it. -/
theorem run_publish_no_copy : ∃ s, Reach c0 s ∧ (amt s 1 0 == some 0 && (s.pubs 7).isSome) = true :=
  witness c0 [.create 1 0 5 nv (some 0), .publish 1 7 [] [(0, 2)] none .commit] _ (by decide)

/-- **P-36.** A cancelled job gives its 2 back, once. -/
theorem run_refund : ∃ s, Reach c0 s ∧
    (amt s 1 0 == some 5 && s.gave 10 == 1 && (s.rows 10).any (fun r => r.refunded)) = true :=
  witness c0 (paid ++ [.final [10] .cancelled true]) _ (by decide)

/-- **P-36.** A job that failed after an attempt, and one put back for a retry and then delivered: the first gets
its credits back, the second none. -/
theorem run_failed_and_delivered : ∃ s, Reach c0 s ∧ (amt s 1 0 == some 3 && s.gave 10 == 1 && s.gave 11 == 0) = true :=
  witness c0 [.create 1 0 5 nv none, .send 1 [10, 11] [(0, 2)] none false .commit, .claim 10, .claim 11, .back 11,
    .claim 11, .delivered 11, .final [10] .failed true] _ (by decide)

/-- **P-36, never above capacity.** The balance was filled meanwhile: the refund is lost, and it still counts as
given. -/
theorem run_refund_lost : ∃ s, Reach c0 s ∧ (amt s 1 0 == some 5 && s.gave 10 == 1) = true :=
  witness c0 (paid ++ [.give 1 [(0, 2)], .final [10] .cancelled true]) _ (by decide)

/-- **P-36, the balance was deleted.** The refund is dropped. -/
theorem run_refund_dropped : ∃ s, Reach c0 s ∧ (amt s 1 0 == none && s.gave 10 == 1) = true :=
  witness c0 (paid ++ [.delete 1 0, .final [10] .cancelled true]) _ (by decide)

/-- **P-36, deleted and made again under the name.** The new balance, of capacity 1 and empty, receives the refund
of 2, up to its capacity. -/
theorem run_refund_to_new_balance : ∃ s, Reach c0 s ∧ (amt s 1 0 == some 1 && s.gave 10 == 1) = true :=
  witness c0 (paid ++ [.delete 1 0, .create 1 0 1 nv (some 0), .final [10] .cancelled true]) _ (by decide)

def published : List Act := [.create 1 0 5 nv none, .publish 1 7 [20, 21] [(0, 2)] none .commit]

/-- **P-35, P-36.** A publish with two copies takes the spend once. One copy cancelled gives nothing back, and the
publication is not yet due: the sweep's refund step cannot be taken. -/
theorem run_publish_one_copy_final : ∃ s, Reach c0 s ∧
    (amt s 1 0 == some 3 && s.gave 20 == 0 && s.pgave 7 == 0 && (next c0 s (.refundPubs [7])).isNone) = true :=
  witness c0 (published ++ [.final [20] .cancelled true]) _ (by decide)

/-- **P-36.** Once every copy is cancelled or expired, the sweep gives the publication back, once; a second sweep
finds nothing due. -/
theorem run_publish_refund : ∃ s, Reach c0 s ∧
    (amt s 1 0 == some 5 && s.pgave 7 == 1 && s.gave 20 == 0 && s.gave 21 == 0 &&
      (next c0 s (.refundPubs [7])).isNone) = true :=
  witness c0 (published ++ [.final [20] .cancelled true, .final [21] .expired true, .refundPubs [7]]) _ (by decide)

/-- **P-36.** A publication with a delivered copy is never due; the sweep settles it. -/
theorem run_publish_delivered : ∃ s, Reach c0 s ∧
    (amt s 1 0 == some 3 && s.pgave 7 == 0 && (next c0 s (.refundPubs [7])).isNone) = true :=
  witness c0 (published ++ [.claim 20, .delivered 20, .final [21] .cancelled true, .settle 7]) _ (by decide)

/-- **P-36, never refunded.** A publication whose copies were removed before any refund is not due. -/
theorem run_publish_never_refunded : ∃ s, Reach c0 s ∧
    (amt s 1 0 == some 3 && s.pgave 7 == 0 && (next c0 s (.refundPubs [7])).isNone) = true :=
  witness c0 (published ++ [.final [20, 21] .cancelled true, .forgetCopies 7]) _ (by decide)

/-- **P-36, a pace credit.** A paced attempt takes 1 from the receiver's balance; the attempt fails for good, the
sender's job is given back, and the receiver's credit is not. -/
theorem run_pace : ∃ s, Reach c0 s ∧ (amt s 2 0 == some 4 && amt s 1 0 == some 5 && s.gave 10 == 1) = true :=
  witness c0 (paid ++ [.create 2 0 5 nv none, .pace 2 0, .claim 10, .final [10] .failed true]) _ (by decide)

/-- **P-37.** A charge of 8 takes 5 to -3. A take of 1 and a paid send are then refused; a give of 4 brings it to
1. -/
theorem run_charge_below_zero : ∃ s, Reach c0 s ∧ (amt s 1 0 == some 1 && (s.rows 10).isNone) = true :=
  witness c0 [.create 1 0 5 nv none, .charge 1 [(0, 8)], .take 1 [(0, 1)], .send 1 [10] [(0, 1)] none false .commit,
    .give 1 [(0, 4)]] _ (by decide)

/-- **P-37.** The state in the middle of that run: the balance at -3. -/
theorem run_debt : ∃ s, Reach c0 s ∧ (amt s 1 0 == some (-3)) = true :=
  witness c0 [.create 1 0 5 nv none, .charge 1 [(0, 8)], .take 1 [(0, 1)]] _ (by decide)

/-- **P-37, a reset wipes a debt.** At -3, a boundary passes: the next take finds 5 and leaves 4. -/
theorem run_reset : ∃ s, Reach (.real calNow) s ∧ (amt s 1 0 == some 4) = true :=
  witness (.real calNow) [.create 1 0 5 daily none, .charge 1 [(0, 8)], .tick 10, .take 1 [(0, 1)]] _ (by decide)

/-- **P-37, `create` again.** With the same settings nothing changes; with a capacity of 2 the amount is cut to 2;
`start` is not looked at. -/
theorem run_create_again : ∃ s, Reach c0 s ∧ (amt s 1 0 == some 2) = true :=
  witness c0 [.create 1 0 5 nv none, .take 1 [(0, 1)], .create 1 0 5 nv (some 0), .create 1 0 2 nv (some 0)] _ (by decide)

/-- **P-37, a debt is kept** by a `create` with other settings. -/
theorem run_create_keeps_debt : ∃ s, Reach c0 s ∧ (amt s 1 0 == some (-3)) = true :=
  witness c0 [.create 1 0 5 nv none, .charge 1 [(0, 8)], .create 1 0 9 nv (some 9)] _ (by decide)

/-! ## Safeguards removed

Each run is taken by the model with one safeguard off, and ends in a state a theorem above rules out. -/

/-- **Not one transaction.** The take is committed and the process dies before the rows: charged, and no job. -/
theorem mutant_two_transactions : ∃ s, Reach { c0 with sendOneTxn := false } s ∧
    (amt s 1 0 == some 3 && (s.rows 10).isNone) = true :=
  witness _ [.create 1 0 5 nv none, .send 1 [10] [(0, 2)] none false .afterTake] _ (by decide)

/-- **The give-back in a transaction of its own.** The job is cancelled and the process dies before the give-back:
cancelled, and never given back. -/
theorem mutant_refund_apart : ∃ s, Reach { c0 with refundInTxn := false } s ∧
    (amt s 1 0 == some 3 && s.gave 10 == 0 && (s.rows 10).any (fun r => r.status == .cancelled)) = true :=
  witness _ (paid ++ [.final [10] .cancelled false]) _ (by decide)

/-- **The copies not all weighed.** One copy cancelled is enough: a publication with a delivered copy is given
back. -/
theorem mutant_one_copy_enough : ∃ s, Reach { c0 with weighCopies := false } s ∧
    (amt s 1 0 == some 5 && s.pgave 7 == 1 && (s.rows 20).any (fun r => r.status == .delivered)) = true :=
  witness _ (published ++ [.claim 20, .delivered 20, .final [21] .cancelled true, .refundPubs [7]]) _ (by decide)

/-- **No mark.** A publication is given back by two sweeps. -/
theorem mutant_no_mark : ∃ s, Reach { c0 with markRefunded := false } s ∧ (amt s 1 0 == some 5 && s.pgave 7 == 2) = true :=
  witness _ (published ++ [.final [20, 21] .cancelled true, .refundPubs [7], .take 1 [(0, 2)], .refundPubs [7]]) _
    (by decide)

/-- **A give that does not stop.** A balance of capacity 5 holds 7. -/
theorem mutant_uncapped : ∃ s, Reach { c0 with capped := false } s ∧ (amt s 1 0 == some 7) = true :=
  witness _ [.create 1 0 5 nv none, .give 1 [(0, 2)]] _ (by decide)

#print axioms refilled_le
#print axioms reset_fills
#print axioms take_bounds
#print axioms take_refused_in_debt
#print axioms give_bounds
#print axioms give_at_capacity
#print axioms charge_amount
#print axioms create_same
#print axioms create_differs
#print axioms create_keeps_debt
#print axioms inv
#print axioms takeAll_exact
#print axioms takeAll_others
#print axioms p35_send
#print axioms p35_refused_send
#print axioms p35_key_again
#print axioms p35_publish
#print axioms p35_publish_no_copy
#print axioms p36_at_most_once
#print axioms p36_job
#print axioms p36_same_transaction
#print axioms p36_publish
#print axioms p36_by_name
#print axioms p37_never_above
#print axioms p37_below_zero_only_by_charge
#print axioms p37_charge_own
#print axioms run_paid_send
#print axioms run_three_targets
#print axioms run_short
#print axioms run_missing_balance
#print axioms run_key_again
#print axioms run_no_key_twice
#print axioms run_stop_after_take
#print axioms run_publish_no_copy
#print axioms run_refund
#print axioms run_failed_and_delivered
#print axioms run_refund_lost
#print axioms run_refund_dropped
#print axioms run_refund_to_new_balance
#print axioms run_publish_one_copy_final
#print axioms run_publish_refund
#print axioms run_publish_delivered
#print axioms run_publish_never_refunded
#print axioms run_pace
#print axioms run_charge_below_zero
#print axioms run_debt
#print axioms run_reset
#print axioms run_create_again
#print axioms run_create_keeps_debt
#print axioms mutant_two_transactions
#print axioms mutant_refund_apart
#print axioms mutant_one_copy_enough
#print axioms mutant_no_mark
#print axioms mutant_uncapped

end Credits
