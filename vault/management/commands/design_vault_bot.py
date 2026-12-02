"""디자인 봇(client_credentials 클라이언트) 등록·끄기.

키트 자원 서버는 `FederatedClient` 와 그 서비스 역할 배정이 있는 클라이언트만 받는다.
"""

from argparse import ArgumentParser

from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction
from sandcorp_kit.auth.models import ClientRoleAssignment, FederatedClient
from sandcorp_kit.core.clock import now
from sandcorp_kit.core.commands import KitCommand
from sandcorp_kit.core.context import default_tenant
from sandcorp_kit.perm.models import Role

ROLE_KEY = "design_bot"


class Command(KitCommand):
    help = "디자인 봇 클라이언트 등록(add)·끄기(disable)"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("action", choices=["add", "disable"])
        parser.add_argument("client_id")

    def handle(self, *args: object, **options: object) -> None:
        iss, client_id = settings.DESIGN_VAULT_OIDC_ISSUER, str(options["client_id"])
        if not iss:
            raise CommandError("OIDC_ISSUER 가 비어 있다")
        with transaction.atomic():
            if options["action"] == "disable":
                found = FederatedClient.objects.filter(iss=iss, client_id=client_id)
                if not found.update(active=False):
                    raise CommandError(f"없는 클라이언트: {client_id}")
                self.stdout.write(f"disabled {client_id}")
                return
            client, _ = FederatedClient.objects.update_or_create(
                iss=iss, client_id=client_id, defaults={"active": True, "name": client_id}
            )
            ClientRoleAssignment.objects.get_or_create(
                client=client,
                tenant=default_tenant(),
                role=Role.objects.get(key=ROLE_KEY, tenant__isnull=True),
                defaults={"granted_at": now()},
            )
        self.stdout.write(f"active {client_id} [{ROLE_KEY}]")
