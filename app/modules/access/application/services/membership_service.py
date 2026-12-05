from collections.abc import Iterable

from app.kernel.errors import Unavailable
from app.kernel.locks import Locks
from app.kernel.logic.roles import MEMBER
from app.modules.access.application.logic.catalogs import known, open_to
from app.modules.access.application.logic.changes import bounded, part_way
from app.modules.access.application.ports.catalogs import Catalogs
from app.modules.access.application.ports.directory import Directory
from app.modules.access.application.ports.quotas import Quotas
from app.modules.access.application.ports.records import Records
from app.modules.access.application.ports.relations import Relations
from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.email import Email
from app.modules.access.domain.errors import AddressUnavailable, Interrupted, NotMember
from app.modules.access.domain.grant import Grant
from app.modules.access.domain.person import Person
from app.modules.access.domain.published import Member
from app.modules.access.domain.values import UserId

PER_INVITED_ADDRESS, PER_INBOX_A_DAY, INVITATIONS_A_DAY = 3, 10, 200
MINUTE, DAY = 60, 24 * 60 * 60


class MembershipService:
    """Every change holds the app's lock, so a removal cannot run between another change's check and its write."""

    def __init__(self, catalogs: Catalogs, directory: Directory, records: Records, relations: Relations, locks: Locks, quotas: Quotas):
        self._catalogs, self._directory = catalogs, directory
        self._records, self._relations, self._locks, self._quotas = records, relations, locks, quotas

    def invite(self, app: str, email: str, roles: Iterable[str], issued_at: int) -> UserId:
        """Invites as `_invite` does, within the app's limits on invitations: an address three times a minute, counting
        every attempt, and per day an inbox ten times and the app two hundred, keeping only invitations that succeed:
        each is counted before the invitation runs and given back if it fails. Each app has its own counts."""
        parsed = Email(email)
        self._quotas.count(f"invite:{app}:{parsed.inbox}", PER_INVITED_ADDRESS, MINUTE)
        taken = self._take(app, {parsed.address: parsed.inbox})
        try:
            return self._invite(app, email, roles, issued_at)
        except BaseException:
            self._give_back(taken, set())
            raise

    def _invite(self, app: str, email: str, roles: Iterable[str], issued_at: int, done: list[str] | None = None) -> UserId:
        """Only an account that never finished its setup is emailed, so an invitation cannot touch an active one.

        Someone who is not a member starts with only what the invitation gives: no item grant and no role of the app
        is left from before, since a membership removed by hand in the identity system, or an account deleted there,
        leaves both behind. If the setup link cannot be sent, the roles this invitation added are taken back: a member
        keeps the roles held before, and someone who was not a member is left with no role of the app.

        Given the `done` of a call with lists, a failure once an account was made or a write begun says that some
        changes may have been made (`part_way`).
        """
        roles = tuple(roles)
        address = Email(email).address
        with self._locks.hold(app):
            catalog = open_to(self._catalogs.get(app), issued_at)
            catalog.require_roles(roles)
            found = self._directory.find(address)
            user = found or self._directory.create(address)
            with part_way(done, writing=found is None):
                person = self._person(catalog, user)
                held = person.roles
                grants = None if MEMBER in held else self._records.grants_of(app, user)
                with part_way(done, writing=True):
                    if grants is not None:
                        self._drop_grants(catalog, grants)
                        self._directory.remove_roles(catalog, user, tuple(held))
                        held = frozenset()
                    added = tuple(role for role in dict.fromkeys((MEMBER, *roles)) if role not in held)
                    self._directory.add_roles(catalog, user, added)
                    if person.awaits_setup():
                        self._send_setup(catalog, user, added)
        return user

    def invite_each(self, app: str, emails: Iterable[str], roles: Iterable[str], issued_at: int) -> tuple[tuple[str, UserId], ...]:
        """Invites each address as `invite` would, and returns each address as given with its user ID; spellings of one
        address are invited once. Every address, the roles and the app are checked first, and so is that no other
        account holds an address as its sign-in name. Then each address takes the app's lock on its own, so a long list
        never keeps the app's other changes waiting for more than one invitation. Inviting again changes nothing for a
        member, and sends an unfinished account its setup link again: so the same call can be sent again after a
        failure part-way.

        The limits `invite` counts are counted for every address, after the checks and before any is invited, so a
        limit refuses the whole call and nothing is sent. If the call stops part-way, the daily counts of the addresses
        not invited are given back."""
        roles, given = tuple(roles), tuple(emails)
        addresses: dict[str, list[str]] = {}
        inboxes: dict[str, str] = {}
        for email in given:
            parsed = Email(email)
            addresses.setdefault(parsed.address, []).append(email)
            inboxes[parsed.address] = parsed.inbox
        bounded(len(addresses))
        open_to(self._catalogs.get(app), issued_at).require_roles(roles)
        if len(addresses) > 1:
            for address in addresses:
                if not self._directory.available(address):
                    raise AddressUnavailable()
        for inbox in inboxes.values():
            self._quotas.count(f"invite:{app}:{inbox}", PER_INVITED_ADDRESS, MINUTE)
        taken = self._take(app, inboxes)
        users: dict[str, UserId] = {}
        done: list[str] = []
        try:
            with part_way(done):
                for address, spellings in addresses.items():
                    user = self._invite(app, address, roles, issued_at, done)
                    for email in spellings:
                        users[email] = user
                    done.extend(spellings)
        except Interrupted:
            self._give_back(taken, {Email(email).address for email in done})
            raise
        except BaseException:
            self._give_back(taken, set())
            raise
        return tuple((email, users[email]) for email in dict.fromkeys(given))

    def _take(self, app: str, inboxes: dict[str, str]) -> list[tuple[str, str, int]]:
        """Takes the daily counts of each address, given with its inbox, and returns each with its address and window.
        A limit that refuses gives back what was taken before it."""
        taken: list[tuple[str, str, int]] = []
        try:
            for address, inbox in inboxes.items():
                for key, allowed in ((f"inbox-day:{app}:{inbox}", PER_INBOX_A_DAY), (f"invite-day:{app}", INVITATIONS_A_DAY)):
                    taken.append((address, key, self._quotas.take(key, allowed, DAY)))
        except BaseException:
            self._give_back(taken, set())
            raise
        return taken

    def _give_back(self, taken: list[tuple[str, str, int]], kept: set[str]) -> None:
        for address, key, window in taken:
            if address not in kept:
                self._quotas.give_back(key, window)

    def add_roles(self, app: str, user: UserId, roles: Iterable[str], issued_at: int, done: list[str] | None = None) -> None:
        """The roles are given in one call to the identity system. Given the `done` of a call with lists, a failure of
        that call says that some changes may have been made: a dependency that failed may have acted first."""
        roles = tuple(dict.fromkeys(roles))
        bounded(len(roles))
        if not roles:
            open_to(self._catalogs.get(app), issued_at)
            return
        with self._locks.hold(app):
            catalog = open_to(self._catalogs.get(app), issued_at)
            catalog.require_roles(roles)
            self._person(catalog, user).require_member()
            with part_way(done, writing=True):
                self._directory.add_roles(catalog, user, roles)

    def remove_roles(self, app: str, user: UserId, roles: Iterable[str], issued_at: int, done: list[str] | None = None) -> None:
        """A stranger and an unknown ID both have nothing to remove, so the answer tells an app nothing about accounts.

        Removing `member` removes the person from the app: item grants go first, so a failure leaves them a member.
        They go even when the identity system no longer counts the person a member, or no longer has the account.
        Given the `done` of a call with lists, a failure once they began to go, or of the write that takes the roles,
        says that some changes may have been made.
        """
        roles = tuple(dict.fromkeys(roles))
        bounded(len(roles))
        if not roles:
            open_to(self._catalogs.get(app), issued_at)
            return
        with self._locks.hold(app):
            catalog = open_to(self._catalogs.get(app), issued_at)
            catalog.require_roles(roles)
            grants = self._records.grants_of(app, user) if MEMBER in roles else None
            with part_way(done if grants is not None else None, writing=True):
                if grants is not None:
                    self._drop_grants(catalog, grants)
                person = self._directory.person(catalog, user)
                if person is None or not person.roles:
                    return
                with part_way(done, writing=True):
                    self._directory.remove_roles(catalog, user, tuple(person.roles) if MEMBER in roles else roles)

    def remove_each(self, app: str, users: Iterable[UserId], issued_at: int) -> None:
        """Removes each person from the app as removing `member` does, one person per hold of the app's lock, so a long
        list never keeps the app's other changes waiting for more than one removal. Nothing about a person can refuse
        a removal, so only the app is checked first. Removing again changes nothing: the same call can be sent again
        after a failure part-way."""
        users = tuple(dict.fromkeys(users))
        bounded(len(users))
        open_to(self._catalogs.get(app), issued_at)
        done: list[str] = []
        with part_way(done):
            for user in users:
                self.remove_roles(app, user, (MEMBER,), issued_at, done)
                done.append(user)

    def members(self, app: str) -> tuple[Member, ...]:
        """Read only, so it takes no lock. Someone holding a role without `member` is listed too."""
        catalog = known(self._catalogs.get(app))
        return tuple(sorted(self._directory.members(catalog), key=lambda member: (member.email or "", member.user_id)))

    def _drop_grants(self, catalog: Catalog, grants: tuple[Grant, ...]) -> None:
        self._relations.delete(catalog, grants)
        for grant in grants:
            self._records.remove_grant(catalog.app, grant)

    def _send_setup(self, catalog: Catalog, user: UserId, added: tuple[str, ...]) -> None:
        try:
            self._directory.send_setup(catalog, user)
        except Unavailable:
            self._directory.remove_roles(catalog, user, added)
            raise

    def _person(self, catalog: Catalog, user: UserId) -> Person:
        person = self._directory.person(catalog, user)
        if person is None:
            raise NotMember()
        return person
