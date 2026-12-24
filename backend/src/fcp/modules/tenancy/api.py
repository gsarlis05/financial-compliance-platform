"""Public interface of the ``tenancy`` module: services for other modules and the HTTP router.

Workspace-scoped routes take the workspace from the URL path (``/api/w/{slug}/...``), never
from the request body (doc 04 §4 L1).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import cast
from uuid import UUID

from django.conf import settings
from django.db import connection
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from ninja import Field, Router, Schema, Status

from fcp.core.api.permissions import AUTHENTICATED, required_permission, requires
from fcp.core.errors import PermissionDeniedError
from fcp.modules.identity.api import User, require_recent_auth

from . import engagements, lifecycle, one_person, services
from .entitlements import Feature, Role, has_feature, require_feature
from .models import LegalEntity, Membership, Tenant, WorkspaceDeletion
from .services import WorkspaceContext, enter_workspace, get_entity, visible_entities


def permitted_entities(ctx: WorkspaceContext, permission: str) -> list[LegalEntity]:
    """The workspace's active entities the user holds ``permission`` for, by name (entity-scoped
    roles see only theirs). Read on every call, so a revoked role is gone at once."""
    rows = visible_entities(ctx, permission).filter(status=LegalEntity.Status.ACTIVE)
    return list(rows.order_by("legal_name"))


def engaged_clients(ctx: WorkspaceContext) -> list[Tenant]:
    """Client workspaces that granted this firm an engagement the user is staffed on (M5-4)."""
    return engagements.engaged_workspaces(ctx.tenant.id)


def self_approval_allowed(ctx: WorkspaceContext) -> bool:
    """True in a one-person workspace (V1-1): the person who prepared something may approve it.
    Callers record the approval as self-approved; the database checks the same rule."""
    return one_person.self_approval_allowed(ctx.tenant.id)


def set_multi_currency(ctx: WorkspaceContext, entity: LegalEntity, enabled: bool) -> None:
    """Switch foreign-currency transactions on or off for an entity (V1-2h). The caller checks
    the permission (``ledger.settings.manage``) and the conditions (an exchange-differences
    account)."""
    if entity.multi_currency_enabled != enabled:
        entity.multi_currency_enabled = enabled
        entity.save(update_fields=["multi_currency_enabled"])


# Used by the Invoicing & Payroll app (fcp.invoicepay), which sets a company up in one step.
open_workspace = services.create_workspace
set_one_person_enabled = one_person.set_enabled
on_workspace_export = lifecycle.on_export
on_workspace_purge = lifecycle.on_purge

__all__ = [
    "Feature",
    "LegalEntity",
    "MemberRef",
    "Role",
    "Tenant",
    "WorkspaceContext",
    "active_members",
    "all_tenant_ids",
    "engaged_clients",
    "enter_workspace",
    "get_entity",
    "on_workspace_export",
    "on_workspace_purge",
    "open_workspace",
    "permitted_entities",
    "require_feature",
    "router",
    "self_approval_allowed",
    "set_multi_currency",
    "set_one_person_enabled",
    "workspace_ctx",
]


@dataclass(frozen=True)
class MemberRef:
    user_id: UUID
    display_name: str
    email: str


def active_members(ctx: WorkspaceContext) -> list[MemberRef]:
    """Active members of the current workspace, to name them in a module (e.g. budget owners).
    Callers authorise the use; only names and e-mail addresses are returned."""
    rows = Membership.objects.filter(tenant=ctx.tenant, status=Membership.Status.ACTIVE)
    return [
        MemberRef(m.user.id, m.user.display_name, m.user.email)
        for m in rows.select_related("user").order_by("user__email")
    ]


def all_tenant_ids() -> list[UUID]:
    """IDs of all active workspaces, for platform jobs only (see migration 0003)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT app_tenant_ids()")
        return [row[0] for row in cursor.fetchall()]


router = Router(tags=["workspaces"])


def _user(request: HttpRequest) -> User:
    return cast(User, request.user)


def workspace_ctx(
    request: HttpRequest, slug: str, entity_id: UUID | None = None
) -> WorkspaceContext:
    """Enter the workspace in the URL and enforce the operation's declared permission.

    Every workspace-scoped operation in every module calls this first; the permission is the one
    declared with ``@requires``, so declaration and enforcement cannot diverge.
    """
    permission = required_permission(request)
    if permission is None:
        raise PermissionDeniedError("This operation declares no permission.")
    ctx = enter_workspace(_user(request), slug)
    ctx.authorize(permission, entity_id)
    return ctx


class WorkspaceIn(Schema):
    name: str = Field(min_length=1, max_length=200)
    kind: Tenant.Kind
    entity_name: str | None = Field(default=None, max_length=200)
    entity_type: LegalEntity.EntityType | None = None


class WorkspaceOut(Schema):
    id: UUID
    slug: str
    name: str
    kind: str
    roles: list[str] = Field(default_factory=list)
    via_engagement: str | None = Field(
        default=None, description="The firm and engagement, when opened through a grant (M5-4)"
    )
    deletion_due: datetime | None = Field(
        default=None, description="When a confirmed deletion will purge the workspace (M5-6)"
    )
    one_person: bool = Field(
        default=False,
        description="One-person workspace in force: whoever prepares may also approve (V1-1)",
    )


class EntityIn(Schema):
    legal_name: str = Field(min_length=1, max_length=200)
    entity_type: LegalEntity.EntityType
    registration_no: str = Field(default="", max_length=64)


class EntityOut(Schema):
    id: UUID
    legal_name: str
    entity_type: str
    registration_no: str
    jurisdiction: str
    functional_currency: str = Field(description="ISO 4217")
    reporting_currency: str = Field(description="ISO 4217; equal to functional in this release")
    multi_currency_enabled: bool = Field(description="Foreign currency allowed (V1-2h)")
    status: str


class InvitationIn(Schema):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role_key: Role
    legal_entity_id: UUID | None = None


class InvitationOut(Schema):
    id: UUID
    email: str
    role_key: str
    expires_at: datetime
    token: str = Field(description="Shown once. Send it to the invitee; only a hash is stored.")


class AcceptIn(Schema):
    token: str = Field(min_length=10, max_length=200)


def _workspace_out(ctx: WorkspaceContext) -> WorkspaceOut:
    t = ctx.tenant
    pending = lifecycle.deletion(t.id)
    return WorkspaceOut(id=t.id, slug=t.slug, name=t.name, kind=t.kind, roles=sorted(ctx.roles),
                        via_engagement=ctx.engagement,
                        deletion_due=pending.purge_after if pending else None,
                        one_person=one_person.self_approval_allowed(t.id))  # fmt: skip


@router.post("/workspaces", response={201: WorkspaceOut})
@requires(AUTHENTICATED)
def create_workspace(request: HttpRequest, payload: WorkspaceIn) -> Status[WorkspaceOut]:
    ctx = services.create_workspace(
        _user(request),
        name=payload.name,
        kind=payload.kind,
        entity_name=payload.entity_name,
        entity_type=payload.entity_type,
    )
    return Status(201, _workspace_out(ctx))


@router.get("/workspaces", response=list[WorkspaceOut])
@requires(AUTHENTICATED)
def list_workspaces(request: HttpRequest) -> list[WorkspaceOut]:
    own = services.list_workspaces(_user(request))
    known = {t.id for t in own}
    engaged = [t for t in engagements.engaged_workspaces() if t.id not in known]
    return [WorkspaceOut(id=t.id, slug=t.slug, name=t.name, kind=t.kind) for t in own] + [
        WorkspaceOut(id=t.id, slug=t.slug, name=t.name, kind=t.kind, via_engagement="firm")
        for t in engaged
    ]


@router.get("/w/{slug}", response=WorkspaceOut)
@requires("tenancy.workspace.read")
def get_workspace(request: HttpRequest, slug: str) -> WorkspaceOut:
    return _workspace_out(workspace_ctx(request, slug))


@router.get("/w/{slug}/entities", response=list[EntityOut])
@requires("tenancy.workspace.read")
def list_entities_route(request: HttpRequest, slug: str) -> list[LegalEntity]:
    return services.list_entities(workspace_ctx(request, slug))


@router.post("/w/{slug}/entities", response={201: EntityOut})
@requires("tenancy.entity.manage")
def create_entity_route(request: HttpRequest, slug: str, payload: EntityIn) -> Status[LegalEntity]:
    ctx = workspace_ctx(request, slug)
    entity = services.create_entity(
        ctx,
        legal_name=payload.legal_name,
        entity_type=payload.entity_type,
        registration_no=payload.registration_no,
    )
    return Status(201, entity)


@router.get("/w/{slug}/entities/{entity_id}", response=EntityOut)
@requires("tenancy.workspace.read")
def get_entity_route(request: HttpRequest, slug: str, entity_id: UUID) -> LegalEntity:
    return services.get_entity(workspace_ctx(request, slug, entity_id), entity_id)


@router.post("/w/{slug}/invitations", response={201: InvitationOut})
@requires("tenancy.members.manage")
def invite(request: HttpRequest, slug: str, payload: InvitationIn) -> Status[InvitationOut]:
    ctx = workspace_ctx(request, slug, payload.legal_entity_id)
    # Granting roles needs a recent sign-in (doc 04 §2 step-up).
    require_recent_auth(request.session, request.path)
    issued = services.invite_member(
        ctx, email=payload.email, role_key=payload.role_key, legal_entity_id=payload.legal_entity_id
    )
    inv = issued.invitation
    return Status(
        201,
        InvitationOut(
            id=inv.id,
            email=inv.email,
            role_key=inv.role_key,
            expires_at=inv.expires_at,
            token=issued.token,
        ),
    )


@router.post("/invitations/accept", response=WorkspaceOut)
@requires(AUTHENTICATED)
def accept(request: HttpRequest, payload: AcceptIn) -> WorkspaceOut:
    return _workspace_out(services.accept_invitation(_user(request), payload.token))


class RoleOut(Schema):
    id: UUID
    role_key: str
    legal_entity_id: UUID | None


class MemberOut(Schema):
    membership_id: UUID
    user_id: UUID
    email: str
    display_name: str
    status: str
    roles: list[RoleOut]


class RoleGrantIn(Schema):
    role_key: Role
    legal_entity_id: UUID | None = None


@router.get("/w/{slug}/members", response=list[MemberOut])
@requires("tenancy.members.manage")
def list_members(request: HttpRequest, slug: str) -> list[MemberOut]:
    return [
        MemberOut(
            membership_id=m.membership.id,
            user_id=m.user.id,
            email=m.user.email,
            display_name=m.user.display_name,
            status=m.membership.status,
            roles=[
                RoleOut(id=a.id, role_key=a.role_key, legal_entity_id=a.legal_entity_id)
                for a in m.assignments
            ],
        )
        for m in services.list_members(workspace_ctx(request, slug))
    ]


@router.post("/w/{slug}/members/{membership_id}/roles", response={201: RoleOut})
@requires("tenancy.members.manage")
def grant_role(
    request: HttpRequest, slug: str, membership_id: UUID, payload: RoleGrantIn
) -> Status[RoleOut]:
    ctx = workspace_ctx(request, slug, payload.legal_entity_id)
    require_recent_auth(request.session, request.path)
    a = services.grant_role(
        ctx, membership_id, role_key=payload.role_key, legal_entity_id=payload.legal_entity_id
    )
    return Status(201, RoleOut(id=a.id, role_key=a.role_key, legal_entity_id=a.legal_entity_id))


@router.delete("/w/{slug}/roles/{assignment_id}", response={204: None})
@requires("tenancy.members.manage")
def revoke_role(request: HttpRequest, slug: str, assignment_id: UUID) -> Status[None]:
    ctx = workspace_ctx(request, slug)
    require_recent_auth(request.session, request.path)
    services.revoke_role(ctx, assignment_id)
    return Status(204, None)


class OnePersonOut(Schema):
    enabled: bool = Field(description="The setting")
    active: bool = Field(description="In force now: the person who prepares may also approve")
    blockers: list[str] = Field(description="Why it cannot be turned on yet")


class OnePersonIn(Schema):
    enabled: bool


def _one_person_out(found: one_person.OnePerson) -> OnePersonOut:
    return OnePersonOut(enabled=found.enabled, active=found.active, blockers=found.blockers)


@router.get("/w/{slug}/one-person", response=OnePersonOut)
@requires("tenancy.members.manage")
def get_one_person(request: HttpRequest, slug: str) -> OnePersonOut:
    return _one_person_out(one_person.status(workspace_ctx(request, slug)))


@router.put("/w/{slug}/one-person", response=OnePersonOut)
@requires("tenancy.members.manage")
def set_one_person(request: HttpRequest, slug: str, payload: OnePersonIn) -> OnePersonOut:
    """Turn the one-person setting on or off. Needs a recent sign-in."""
    ctx = workspace_ctx(request, slug)
    require_recent_auth(request.session, request.path)
    return _one_person_out(one_person.set_enabled(ctx, payload.enabled))


@router.get("/w/{slug}/features", response=dict[str, bool])
@requires("tenancy.workspace.read")
def features(request: HttpRequest, slug: str) -> dict[str, bool]:
    ctx = workspace_ctx(request, slug)
    return {f.value: has_feature(ctx.tenant.kind, f) for f in Feature}


# --- engagement grants (M5-4) --------------------------------------------------------------------


class EngagementIn(Schema):
    firm_slug: str = Field(min_length=1, max_length=64, description="The firm's workspace address")
    scope_roles: list[str] = Field(min_length=1, max_length=3)
    valid_until: datetime
    legal_entity_id: UUID | None = Field(default=None, description="Omit for every entity")


class EngagementOut(Schema):
    id: UUID
    firm_name: str
    scope_roles: list[str]
    legal_entity_id: UUID | None
    valid_until: datetime
    created_at: datetime
    revoked_at: datetime | None
    active: bool


def _engagement_out(e: engagements.Engagement) -> EngagementOut:
    return EngagementOut(
        id=e.id, firm_name=e.firm_name, scope_roles=list(e.scope_roles),
        legal_entity_id=e.legal_entity_id, valid_until=e.valid_until, created_at=e.created_at,
        revoked_at=e.revoked_at,
        active=e.revoked_at is None and e.valid_until > timezone.now(),
    )  # fmt: skip


@router.get("/w/{slug}/engagements", response=list[EngagementOut])
@requires("tenancy.members.manage")
def list_engagements(request: HttpRequest, slug: str) -> list[EngagementOut]:
    """The firms this workspace has let in (client side)."""
    return [_engagement_out(e) for e in engagements.grants(workspace_ctx(request, slug))]


@router.post("/w/{slug}/engagements", response={201: EngagementOut})
@requires("tenancy.members.manage")
def grant_engagement(request: HttpRequest, slug: str,
                     payload: EngagementIn) -> Status[EngagementOut]:  # fmt: skip
    """Let a firm work in this workspace, within a scope and until a date."""
    ctx = workspace_ctx(request, slug)
    require_recent_auth(request.session, request.path)
    made = engagements.grant(ctx, engagements.GrantInput(
        firm_slug=payload.firm_slug, scope_roles=payload.scope_roles,
        valid_until=payload.valid_until, legal_entity_id=payload.legal_entity_id,
    ))  # fmt: skip
    return Status(201, _engagement_out(made))


@router.post("/w/{slug}/engagements/{engagement_id}/revoke", response=EngagementOut)
@requires("tenancy.members.manage")
def revoke_engagement(request: HttpRequest, slug: str, engagement_id: UUID) -> EngagementOut:
    """End a firm's access now: its next request is refused."""
    ctx = workspace_ctx(request, slug)
    require_recent_auth(request.session, request.path)
    return _engagement_out(engagements.revoke(ctx, engagement_id))


class StaffOut(Schema):
    id: UUID
    membership_id: UUID
    email: str
    display_name: str


class FirmEngagementOut(Schema):
    engagement_id: UUID
    client_slug: str
    client_name: str
    client_kind: str
    scope_roles: list[str]
    legal_entity_id: UUID | None
    valid_until: datetime
    staff: list[StaffOut]


class StaffIn(Schema):
    membership_id: UUID


@router.get("/w/{slug}/client-engagements", response=list[FirmEngagementOut])
@requires("tenancy.members.manage")
def list_client_engagements(request: HttpRequest, slug: str) -> list[FirmEngagementOut]:
    """Clients that have let this firm in, and who works on each (firm side)."""
    found = engagements.firm_engagements(workspace_ctx(request, slug))
    return [
        FirmEngagementOut(
            engagement_id=f.engagement_id, client_slug=f.client_slug, client_name=f.client_name,
            client_kind=f.client_kind, scope_roles=f.scope_roles,
            legal_entity_id=f.legal_entity_id, valid_until=f.valid_until,
            staff=[StaffOut(id=s.id, membership_id=s.membership_id, email=s.membership.user.email,
                            display_name=s.membership.user.display_name) for s in f.staff],
        )
        for f in found
    ]  # fmt: skip


@router.post("/w/{slug}/client-engagements/{engagement_id}/staff", response={201: StaffOut})
@requires("tenancy.members.manage")
def add_engagement_staff(request: HttpRequest, slug: str, engagement_id: UUID,
                         payload: StaffIn) -> Status[StaffOut]:  # fmt: skip
    ctx = workspace_ctx(request, slug)
    s = engagements.add_staff(ctx, engagement_id, payload.membership_id)
    return Status(201, StaffOut(id=s.id, membership_id=s.membership_id,
                                email=s.membership.user.email,
                                display_name=s.membership.user.display_name))  # fmt: skip


@router.post("/w/{slug}/client-engagements/staff/{staff_id}/remove", response={204: None})
@requires("tenancy.members.manage")
def remove_engagement_staff(request: HttpRequest, slug: str, staff_id: UUID) -> Status[None]:
    engagements.remove_staff(workspace_ctx(request, slug), staff_id)
    return Status(204, None)


# --- export and deletion (M5-6) ------------------------------------------------------------------


@router.post("/w/{slug}/export")
@requires("tenancy.workspace.export")
def export_workspace(request: HttpRequest, slug: str) -> HttpResponse:
    """Everything the workspace holds, as one ZIP with a manifest of counts and hashes."""
    ctx = workspace_ctx(request, slug)
    require_recent_auth(request.session, request.path)
    made = lifecycle.export(ctx)
    response = HttpResponse(made.content, content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{made.filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


class DeletionOut(Schema):
    status: str = Field(description="NONE, REQUESTED (not confirmed yet) or CONFIRMED")
    requested_at: datetime | None = None
    confirmed_at: datetime | None = None
    purge_after: datetime | None = Field(
        default=None, description="The workspace is deleted for good after this moment"
    )
    grace_days: int


class DeletionConfirmIn(Schema):
    workspace_name: str = Field(max_length=200, description="The workspace's exact name")


def _deletion_out(row: WorkspaceDeletion | None) -> DeletionOut:
    days = settings.WORKSPACE_DELETION_GRACE_DAYS
    if row is None:
        return DeletionOut(status="NONE", grace_days=days)
    return DeletionOut(
        status="CONFIRMED" if row.confirmed_at else "REQUESTED", requested_at=row.requested_at,
        confirmed_at=row.confirmed_at, purge_after=row.purge_after, grace_days=days,
    )  # fmt: skip


@router.get("/w/{slug}/deletion", response=DeletionOut)
@requires("tenancy.workspace.delete")
def get_deletion(request: HttpRequest, slug: str) -> DeletionOut:
    ctx = workspace_ctx(request, slug)
    return _deletion_out(lifecycle.deletion(ctx.tenant.id))


@router.post("/w/{slug}/deletion", response={201: DeletionOut})
@requires("tenancy.workspace.delete")
def request_deletion(request: HttpRequest, slug: str) -> Status[DeletionOut]:
    """Step 1: ask for the workspace to be deleted. Nothing happens until it is confirmed."""
    ctx = workspace_ctx(request, slug)
    return Status(201, _deletion_out(lifecycle.request_deletion(ctx)))


@router.post("/w/{slug}/deletion/confirm", response=DeletionOut)
@requires("tenancy.workspace.delete")
def confirm_deletion(request: HttpRequest, slug: str, payload: DeletionConfirmIn) -> DeletionOut:
    """Step 2: an owner confirms with a recent sign-in and the workspace's name. The grace
    period starts; the deletion can still be cancelled until it ends."""
    ctx = workspace_ctx(request, slug)
    require_recent_auth(request.session, request.path)
    return _deletion_out(lifecycle.confirm_deletion(ctx, workspace_name=payload.workspace_name))


@router.post("/w/{slug}/deletion/cancel", response=DeletionOut)
@requires("tenancy.workspace.delete")
def cancel_deletion(request: HttpRequest, slug: str) -> DeletionOut:
    ctx = workspace_ctx(request, slug)
    lifecycle.cancel_deletion(ctx)
    return _deletion_out(None)
